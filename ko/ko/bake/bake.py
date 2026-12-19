"""Stage 6: bake. sim.npz -> a named action on the untouched character rig, saved as take.blend.

Retarget rule: every sim body frame is world-aligned in the rig's neutral pose, so
    bone_world(t) = R_sim(t) * bone_world_neutral
with no per-rig axis or sign conventions. The stage measures its own round-trip error
(bone orientation and joint position vs the sim, every baked frame) and writes it to
bake.json; a convention bug shows up there as tens of degrees, not as a visual hunch.

The sim action sits on its own named action so hand tweaks can be layered on top in the NLA.
Spring-follow hair (character preset hair_spring, ko/bake/spring.py) when the rig has hair bones.
Not baked yet: fingers, soft tissue, cloth (they stay rigid) - listed in bake.json.
"""
import json
import math
import os
import re

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector


def resample(z, fps):
    t, dt = z['t'], float(z['dt'])
    n = int(t[-1] * fps) + 1
    ft = np.arange(n) / fps
    i0 = np.minimum((ft / dt).astype(int), len(t) - 1)
    i1 = np.minimum(i0 + 1, len(t) - 1)
    a = (ft / dt - i0)[:, None, None]
    pos = (1 - a) * z['xpos'][i0] + a * z['xpos'][i1]
    q0, q1 = z['xquat'][i0], z['xquat'][i1]
    q1 = np.where((q0 * q1).sum(-1, keepdims=True) < 0, -q1, q1)
    quat = (1 - a) * q0 + a * q1
    quat /= np.linalg.norm(quat, axis=-1, keepdims=True)
    rope = (1 - a) * z['rope'][i0] + a * z['rope'][i1] if z['rope'].shape[1] else z['rope'][i0]
    tone = z['tone'][i0]
    return ft, pos, quat, rope, tone, i0


def grapple_frames(z, ft):
    """attacker segment poses (track G) resampled to the frame times; {} for strike takes"""
    if 'grapple_seg' not in z:
        return {}
    dt, g = float(z['dt']), z['grapple_seg']
    i0 = np.minimum((ft / dt).astype(int), len(g) - 1)
    i1 = np.minimum(i0 + 1, len(g) - 1)
    a = (ft / dt - i0)[:, None, None]
    p = (1 - a) * g[i0, :, :3] + a * g[i1, :, :3]
    q0, q1 = g[i0, :, 3:], g[i1, :, 3:]
    q1 = np.where((q0 * q1).sum(-1, keepdims=True) < 0, -q1, q1)
    q = (1 - a) * q0 + a * q1
    q /= np.linalg.norm(q, axis=-1, keepdims=True)
    return {'grapple_pos': p, 'grapple_quat': q, 'grapple_names': z['grapple_names'],
            'grapple_len': z['grapple_len'], 'grapple_radius': z['grapple_radius']}


FIST_DEG = {'01': 78.0, '02': 95.0, '03': 62.0}          # per finger segment, full fist (eyeballed)
THUMB_DEG = {'01': 22.0, '02': 30.0, '03': 38.0}


def layer_env(cfg_, events, tt):
    """bake-layer weight 0..1: linear rise from the event; with `fade` set, held for `hold` s
    after the rise ends and then drained linearly over `fade` s (the sim controller's own fade
    shape, so a layer can release in step with the tonic phase that drives it)"""
    t0 = events.get(cfg_.get('after', 'ko'))
    if t0 is None or tt < t0:
        return 0.0
    a, rise = tt - t0, max(cfg_.get('rise', 0.2), 1e-3)
    w = min(1.0, a / rise)
    fade = cfg_.get('fade')
    if fade:
        end = rise + cfg_.get('hold', 0.0)
        if a > end:
            w *= max(0.0, 1.0 - (a - end) / max(fade, 1e-3))
    return w


def fist_weight(fc, events, tt):
    """0 = open (rest), 1 = closed fist. Windows (owner 2026-11-14): closed through the stance
    until the KO, then loosening to a relaxed curl; closing again with the tonic build after
    the head lands, held through the climax, then draining back to relaxed."""
    relax = fc.get('relaxed', 0.3)
    t_ko = events.get('ko', 0.0)
    rel = fc.get('release', 0.25)
    if tt <= t_ko:
        w = fc.get('stance', 1.0)
    else:
        u = min(1.0, (tt - t_ko) / rel)
        w = fc.get('stance', 1.0) + (relax - fc.get('stance', 1.0)) * u * u * (3 - 2 * u)
    ton = fc.get('tonic')
    t_hi = events.get(ton.get('after', 'head_impact')) if ton else None
    if ton and t_hi is not None:
        t0 = t_hi + ton.get('t', 0.5)
        t1 = t0 + ton.get('hold', 3.4)
        if tt > t0:
            a = 1.0 - math.exp(-(tt - t0) / max(ton.get('tau', 0.6), 1e-3))
            if tt > t1:
                a *= max(0.0, 1.0 - (tt - t1) / max(ton.get('fade', 2.5), 1e-3))
            w = max(w, relax + (ton.get('peak', 1.0) - relax) * a)
    return w


def finger_prefix(names):
    """'' for rigs naming fingers f_index.01.L (Rigify control / MHX), 'DEF-' for Rigify deform
    skeletons (DEF-f_index.01.L); '' when neither"""
    names = set(names)
    for pre in ('', 'DEF-'):
        if f'{pre}f_index.01.L' in names or f'{pre}f_index.01.R' in names:
            return pre
    return ''


def fist_layer(fc, arm, pbs, neutral, events, extra):
    """Curl the fingers (f_<finger>.0N.<side>) and thumb into a fist. The curl direction is
    measured per bone from the hand's own geometry: the palm normal comes from the knuckle row
    and the hand's long axis, and each segment bends about the local axis whose rotation swings
    its tip toward the palm. Nothing about the rig's axis conventions is assumed."""
    n = 0
    # Rigify deform skeletons prefix them DEF- (Freya, 2026-12-16: fists 0 before this)
    pre = finger_prefix(neutral.keys())
    for side in ('L', 'R'):
        def head(nm):
            return neutral[nm].to_translation() if nm in neutral else None
        idx, pin, mid = head(f'{pre}f_index.01.{side}'), head(f'{pre}f_pinky.01.{side}'), head(f'{pre}f_middle.01.{side}')
        hand = next((b for b in (f'{pre}hand.{side}', f'hand.{side}', f'hand.twk.{side}', f'hand.fk.{side}') if b in neutral), None)
        if None in (idx, pin, mid) or hand is None:
            continue
        a = (mid - neutral[hand].to_translation()).normalized()       # along the hand
        b = (idx - pin).normalized()                                    # across, toward the thumb
        palm = a.cross(b).normalized() * (1.0 if side == 'L' else -1.0)
        centre = mid + palm * 0.03 - a * 0.03
        for nm in [p for p in pbs.keys() if p.endswith('.' + side)]:
            m = re.match('^' + re.escape(pre) + r'(f_(index|middle|ring|pinky)|thumb)\.(0[123])\.' + side + '$', nm)
            if not m or nm not in neutral:
                continue
            seg = m.group(3)
            thumb = m.group(1) == 'thumb'
            N = neutral[nm].to_3x3().normalized()
            d = N.col[1].normalized()                                  # bone direction (local Y)
            best = None
            for k in ((0, 2) if thumb else (0,)):
                ax = N.col[k].normalized()
                for sgn in (1.0, -1.0):
                    d2 = Matrix.Rotation(sgn * math.radians(30), 3, ax) @ d
                    score = d2.dot(palm) if not thumb else -((neutral[nm].to_translation() + d2 * 0.04) - centre).length
                    if best is None or score > best[0]:
                        best = (score, k, sgn)
            _, k, sgn = best
            deg = (THUMB_DEG if thumb else FIST_DEG)[seg]
            axis_local = Vector([1.0 if i == k else 0.0 for i in range(3)])

            def f(tt, axis_local=axis_local, ang=sgn * math.radians(deg)):
                return Quaternion(axis_local, ang * fist_weight(fc, events, tt))
            extra[nm] = f
            n += 1
    return n


def spring_chains(arm, pattern, min_len=0.02):
    """root-to-tip chains of bones whose names match `pattern`: a chain starts where the parent
    does not match and follows a single matching child (a fork ends it). Leading stub bones
    shorter than min_len stay rigid (Freya's 1 cm side-lock roots sit on the scalp: as spring
    bones they shrank the head collider to 3.4 cm and could swing the whole lock)"""
    rx = re.compile(pattern)
    hit = {b.name for b in arm.data.bones if rx.search(b.name)}
    chains = []
    for b in arm.data.bones:
        if b.name in hit and b.parent is not None and b.parent.name not in hit:
            ch = [b]
            while True:
                kids = [c for c in ch[-1].children if c.name in hit]
                if len(kids) != 1:
                    break
                ch.append(kids[0])
            while ch and ch[0].length < min_len:
                ch.pop(0)
            if ch:
                chains.append(ch)
    return chains


def ribbon_half_width(arm, names, poly, q=90):
    """how far a hair chain's mesh spreads off its strand line at rest: the q-th percentile
    distance from the vertices weighted (> 0.3) to its bones to the polyline `poly` (world).
    Hair cards are wide ribbons; a keep-out that holds only the line lets the ribbon's edge in."""
    pts = []
    for o in bpy.data.objects:
        if o.type != 'MESH' or not any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers):
            continue
        gi = {o.vertex_groups[n].index for n in names if n in o.vertex_groups}
        if not gi:
            continue
        W = o.matrix_world
        pts += [(W @ v.co)[:] for v in o.data.vertices
                if any(e.group in gi and e.weight > 0.3 for e in v.groups)]
    if not pts:
        return 0.0
    P = np.array(pts)
    poly = np.asarray(poly, float)
    d = np.full(len(P), np.inf)
    for a, b in zip(poly[:-1], poly[1:]):
        ab = b - a
        t = np.clip((P - a) @ ab / max(ab @ ab, 1e-12), 0, 1)
        d = np.minimum(d, np.linalg.norm(P - (a + t[:, None] * ab), axis=1))
    return float(np.percentile(d, q))


def skin_colliders(arm, bones, Wa, head=None):
    """a sphere per body bone, inside the skin weighted to it: only exterior skin counts (these
    rigs carry mouth/eye-socket/anatomy interiors in the same groups), centre = its centroid in
    the bone's frame, radius = 5th-percentile distance to it (inscribed, so it never pushes hair
    that lies on the skin). Per-chain clamping is the caller's (hair that starts close to the
    face must not be pushed by the skull sphere).
    The head is different: anime rigs have little or no scalp skin under the hair, so the skin
    centroid sits at the face (Freya: 3 cm sphere, 2026-12-16). Its sphere is a least-squares fit
    to the cranium (exterior head skin above its median height), at 92 % of the fitted radius."""
    from mathutils.bvhtree import BVHTree
    meshes = [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render and
              any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers)]
    if not meshes:
        return {}
    body = max(meshes, key=lambda o: len(o.data.vertices))
    co = np.array([(body.matrix_world @ v.co)[:] for v in body.data.vertices])
    tree = BVHTree.FromPolygons([Vector(c) for c in co], [tuple(p.vertices) for p in body.data.polygons])
    dirs = [Vector((x, y, z_)).normalized() for x in (-1, 0, 1) for y in (-1, 0, 1)
            for z_ in (-1, 0, 1) if (x, y, z_) != (0, 0, 0)]
    out = {}
    for bn in bones:
        if bn not in body.vertex_groups or bn not in arm.data.bones:
            continue
        gi = body.vertex_groups[bn].index
        idx = [v.index for v in body.data.vertices if any(e.group == gi and e.weight > 0.5 for e in v.groups)]
        ext = [i for i in idx if sum(tree.ray_cast(Vector(co[i].tolist()) + d * 0.003, d, 0.6)[0] is None
                                      for d in dirs) >= 4]
        if len(ext) < 20:
            continue
        P = co[ext]
        if bn == head:
            Q = P[P[:, 2] > np.median(P[:, 2])]
            A = np.c_[2 * Q, np.ones(len(Q))]
            sol = np.linalg.lstsq(A, (Q ** 2).sum(1), rcond=None)[0]
            c = sol[:3]
            r = 0.92 * float(np.sqrt(sol[3] + c @ c))
        else:
            c = P.mean(0)
            r = float(np.percentile(np.linalg.norm(P - c, axis=1), 5))
        if r > 0.02:
            out[bn] = ((Wa @ arm.data.bones[bn].matrix_local).inverted() @ Vector(c.tolist()), r)
    return out

def run(lock, char_dir, sim_dir, out_dir, fps=None):
    bpy.context.preferences.filepaths.save_version = 0   # no .blend1 backups (filled the disk 2026-11-14)
    fps = fps or lock['render']['fps']
    skel = json.load(open(os.path.join(char_dir, 'skeleton.json')))
    z = np.load(os.path.join(sim_dir, 'sim.npz'))
    ft, pos, quat, rope, tone, _ = resample(z, fps)
    names = [str(n) for n in z['body_names']]

    bpy.ops.wm.open_mainfile(filepath=os.path.join(char_dir, 'character.blend'))
    sc = bpy.context.scene
    sc.render.fps = fps
    sc.frame_start, sc.frame_end = 1, len(ft)
    arm = bpy.data.objects[skel['armature']]
    tc = skel['to_canonical']
    Cinv = Matrix.Rotation(tc['yaw'], 4, 'Z')            # canonical -> blender world rotation
    origin = Vector(tc['origin'])
    s = tc['scale']
    Wa = arm.matrix_world.copy()
    Wa_inv = Wa.inverted()

    bone_of = skel['bone_map']
    body_of = {v: k for k, v in bone_of.items()}
    order = []                                           # parents before children

    def visit(b):
        order.append(b)
        for c in b.children:
            visit(c)

    for b in arm.data.bones:
        if b.parent is None:
            visit(b)
    pbs = arm.pose.bones
    neutral = {b.name: pbs[b.name].matrix.copy() for b in order}           # armature space
    basis0 = {b.name: pbs[b.name].matrix_basis.copy() for b in order}
    Lrest = {b.name: (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent
             else b.matrix_local.copy() for b in order}
    head_w = {k: Wa @ neutral[v].to_translation() for k, v in bone_of.items()}
    for v in bone_of.values():
        pbs[v].rotation_mode = 'QUATERNION'
        for c in pbs[v].constraints:
            c.mute = True

    arm.animation_data_create()
    act = bpy.data.actions.new(f"KO_{lock['take']}_{lock['keys']['sim']}")
    arm.animation_data.action = act

    # ---- directed layers on bones the sim does not own (eyes, toes) ----------------------
    # Each is a rotation given in HER axes (x = her left, -y = her front, z = up) at the
    # neutral pose, converted per bone, so no rig-specific axis or sign is ever guessed.
    bcfg = lock.get('bake') or {}
    events = dict(json.loads(str(z['events'])))
    events['ko'] = float(z['t_ko'])
    Carm = (Wa_inv @ Cinv).to_3x3()                   # canonical axes -> armature space

    def local_delta(bone, axis_canon, angle):
        if abs(angle) < 1e-6:
            return Quaternion()
        ax = (Carm @ Vector(axis_canon)).normalized()
        N = neutral[bone].to_3x3().normalized()
        return (N.inverted() @ Matrix.Rotation(angle, 3, ax) @ N).to_quaternion()

    def ramp(cfg_, tt):
        return layer_env(cfg_, events, tt)

    extra = {}                                        # bone -> f(t) -> local quaternion
    layers_used = []
    g = bcfg.get('gaze')
    eye_bones = (lock['character'].get('face') or {}).get('eye_bones') or \
        [b.name for b in order if re.match(r'^(left|right)eye$|^eye[._]?[lr]$|.*faceeye$', b.name, re.I)]
    eye_bones = [b for b in eye_bones if b in pbs]
    # Prefer the rig's own eye-look shape keys when it has them (flat anime eyes do not respond
    # to rotating an eye bone). Which key is 'up' and which is 'her left' is measured from what
    # each key does to the mesh, never read off its name. Drivers on keys we animate are
    # removed in this working copy, otherwise they override the keyframes.
    face_cfg = lock['character'].get('face') or {}
    gaze_keys = []
    if g:
        Cw = Cinv.to_3x3().inverted()                 # blender world -> her axes
        for ob in bpy.data.objects:
            if ob.type != 'MESH' or not ob.data.shape_keys:
                continue
            kbs = ob.data.shape_keys.key_blocks
            base = np.array([v.co for v in kbs[0].data])
            Mw = np.array(ob.matrix_world)[:3, :3]
            for kb in kbs:
                if not re.search(r'look', kb.name, re.I):
                    continue
                dlt = np.array([v.co for v in kb.data]) - base
                mv = np.linalg.norm(dlt, axis=1) > 1e-5
                if not mv.any():
                    continue
                d_her = np.array(Cw) @ (Mw @ dlt[mv].mean(0))
                want_side = 1.0 if g.get('side', 'her_left') == 'her_left' else -1.0
                if d_her[2] > 0.6 * np.linalg.norm(d_her):
                    gaze_keys.append((ob, kb.name, face_cfg.get('gaze_up', 0.6)))
                elif want_side * d_her[0] > 0.6 * np.linalg.norm(d_her):
                    gaze_keys.append((ob, kb.name, face_cfg.get('gaze_side', 0.35)))
    # face timeline (character preset): expression + gaze keyed to sim events, so the face
    # tracks her state (focused -> flinch -> slack -> tonic grimace -> fade). Replaces the
    # take-level gaze and the legacy KO-ramped keys when present.
    # a take/archetype can bring its own face timeline (e.g. a choke: fading -> out), which
    # replaces the character's strike timeline
    tl = bcfg.get('face_timeline') or face_cfg.get('timeline') or []
    tl_pts = []
    for ent in tl:
        t0_ = 0.0 if ent.get('at', 'start') == 'start' else events.get(ent['at'])
        if t0_ is None:
            continue
        tl_pts.append((t0_ + float(ent.get('dt', 0.0)), ent))
    tl_pts.sort(key=lambda x: x[0])
    if tl_pts:
        gaze_keys = []
        def tl_gaze(tt):
            pts = [(t_, e.get('gaze', [0, 0])) for t_, e in tl_pts]
            if tt <= pts[0][0]:
                return pts[0][1]
            for (ta, ga), (tb, gb) in zip(pts, pts[1:]):
                if tt <= tb:
                    u = (tt - ta) / max(tb - ta, 1e-6)
                    u = u * u * (3 - 2 * u)
                    return [ga[0] + (gb[0] - ga[0]) * u, ga[1] + (gb[1] - ga[1]) * u]
            return pts[-1][1]
        def tl_val(tt, key):
            pts = [(t_, float(e[key])) for t_, e in tl_pts if key in e]
            if not pts:
                return 0.0
            if tt <= pts[0][0]:
                return pts[0][1]
            for (ta, a_), (tb, b_) in zip(pts, pts[1:]):
                if tt <= tb:
                    u = (tt - ta) / max(tb - ta, 1e-6)
                    return a_ + (b_ - a_) * u * u * (3 - 2 * u)
            return pts[-1][1]
        jaw_ = next(iter(((face_cfg.get('impact') or {}).get('open_bones') or {'lowerJaw': 0})), 'lowerJaw')
        if any('jaw' in e for _, e in tl_pts) and jaw_ in pbs:
            def fj(tt):                               # jaw opening (deg) about her left axis
                return local_delta(jaw_, (1, 0, 0), math.radians(tl_val(tt, 'jaw')))
            extra[jaw_] = fj
            layers_used.append({'face_timeline_jaw': jaw_})
        if eye_bones:
            for eb_ in eye_bones:
                def f(tt, eb_=eb_):
                    up_, side_ = tl_gaze(tt)          # degrees; +side = her left
                    side_ *= float((lock['character'].get('face') or {}).get('eye_side_sign', 1.0))
                    return local_delta(eb_, (0, 0, 1), math.radians(side_)) @ \
                        local_delta(eb_, (1, 0, 0), -math.radians(up_))
                extra[eb_] = f
        layers_used.append({'face_timeline': len(tl_pts), 'gaze_bones': eye_bones})
        g = None
    if gaze_keys:
        layers_used.append({'gaze_keys': [k for _, k, _ in gaze_keys]})
    elif g and eye_bones:
        sgn = 1.0 if g.get('side', 'her_left') == 'her_left' else -1.0
        # rigs whose eye-bone frame turns +side toward her right (MakeHuman placeholder) say so
        sgn *= float((lock['character'].get('face') or {}).get('eye_side_sign', 1.0))
        up, side = math.radians(g['up_deg']), sgn * math.radians(g['side_deg'])
        for eb_ in eye_bones:
            def f(tt, eb_=eb_):
                w_ = ramp(g, tt)
                return local_delta(eb_, (0, 0, 1), side * w_) @ local_delta(eb_, (1, 0, 0), -up * w_)
            extra[eb_] = f
        layers_used.append({'gaze': eye_bones})
    tc_ = bcfg.get('toe_curl')
    if tc_:
        toes = []
        for key in ('toe_L', 'toe_R'):
            base = (skel.get('aux_bones') or {}).get(key)
            if base in pbs:
                stack = [(arm.data.bones[base], 0)]
                # rigs with one chain per toe (MakeHuman: toe1-1 .. toe5-1 under the foot) curl
                # every toe, not just the big toe the importer picked (character toe_chains)
                if lock['character'].get('toe_chains') and arm.data.bones[base].parent:
                    stack = [(b_, 0) for b_ in arm.data.bones[base].parent.children
                             if 'toe' in b_.name.lower()]
                while stack:
                    b_, depth = stack.pop()
                    toes.append((b_.name, depth))
                    stack += [(c, depth + 1) for c in b_.children if not c.children or 'toe' in c.name.lower()]
        for name_, depth in toes:
            def f(tt, name_=name_, depth=depth):
                ang = math.radians(tc_['deg']) * (0.4 if depth == 0 else 0.5) * ramp(tc_, tt)
                return local_delta(name_, (1, 0, 0), ang)     # about her left axis = curl under
            extra[name_] = f
        layers_used.append({'toe_curl': len(toes)})
    # pointe (owner 2026-11-14 "toes point like a ballerina"): the sim's ankle stops at -45 deg,
    # so the rest of the line comes from the midfoot (tarsal bone, not sim-owned) arching on top
    pt_ = bcfg.get('pointe')
    if pt_:
        n_p = 0
        for sd_ in ('L', 'R'):
            for nm_ in (f'tarsal.{sd_}', f'tarsal.twk.{sd_}'):
                if nm_ in pbs and nm_ not in body_of:
                    def f(tt, nm_=nm_):
                        return local_delta(nm_, (1, 0, 0), math.radians(pt_.get('tarsal_deg', 28)) * ramp(pt_, tt))
                    extra[nm_] = f
                    n_p += 1
                    break
        layers_used.append({'pointe': n_p})
    fc_ = bcfg.get('fists')
    if fc_:
        n_f = fist_layer(fc_, arm, pbs, neutral, events, extra)
        layers_used.append({'fists': n_f})
    # tonic arm muscles (owner 2026-12-18 "consider the muscles that would contract in a posture
    # like this"): arms flexed forward, rolled in, elbows locked, wrists flexed = anterior deltoid
    # + clavicular pectoralis (flexion), pectoralis / latissimus / teres major / subscapularis
    # (inward roll), triceps (lock), wrist and finger flexors (fists). The same drive recruits
    # what the sim has no joint for: serratus anterior + pectoralis minor protract the shoulder
    # blade and upper trapezius lifts it (the shoulder rides forward and up with the reach), and
    # pronator teres / quadratus turn the forearm palm-down with the inward roll (the extensor
    # posture's pronation). Driven by the sim's own arm tone, per side, so it builds, holds and
    # drains with the muscles that make the posture. Amounts by eye.
    sim_pre = {}                                      # sim-owned bone -> f(fi, Pp) -> rotation about its head
    girdle = set()
    ta_ = bcfg.get('tonic_arms')
    if ta_:
        ri = {'L': 2, 'R': 3}                         # REGIONS: neck trunk arm_L arm_R leg_L leg_R
        lo_, hi_ = ta_.get('tone_lo', 0.7), ta_.get('tone_hi', 1.0)
        fwd_a = (Carm @ Vector((0, -1, 0))).normalized()
        up_a = (Carm @ Vector((0, 0, 1))).normalized()
        pre_ = finger_prefix(neutral.keys())
        rep_ = {}

        def drive(side, fi):
            u = (float(tone[fi, ri[side]]) - lo_) / max(hi_ - lo_, 1e-6)
            u = min(1.0, max(0.0, u))
            return u * u * (3 - 2 * u)

        def toward(N, axis, want, lever):
            """sign (+1/-1) of a rotation about `axis` that moves `lever` toward `want`"""
            v2 = Matrix.Rotation(0.05, 3, axis) @ lever
            return 1.0 if (v2 - lever).dot(want) > 0 else -1.0
        fi_of = {float(t_): i_ for i_, t_ in enumerate(ft)}
        for k_, side in enumerate(('L', 'R')):
            sh = f'DEF-shoulder.{side}' if f'DEF-shoulder.{side}' in pbs else f'shoulder.{side}'
            if sh in pbs and sh not in body_of and sh in neutral:
                N = neutral[sh].to_3x3().normalized()
                lever = (neutral[sh] @ Vector((0, arm.data.bones[sh].length, 0))) - neutral[sh].to_translation()
                sp = toward(N, up_a, fwd_a, lever) * math.radians(ta_.get('protraction_deg', [12, 9])[k_])
                se = toward(N, fwd_a, up_a, lever) * math.radians(ta_.get('elevation_deg', [8, 6])[k_])

                def fg(tt, side=side, N=N, sp=sp, se=se):
                    w_ = drive(side, fi_of.get(float(tt), 0))
                    R = Matrix.Rotation(se * w_, 3, fwd_a) @ Matrix.Rotation(sp * w_, 3, up_a)
                    return (N.inverted() @ R @ N).to_quaternion()
                extra[sh] = fg
                girdle.add(sh)
                rep_[sh] = [round(math.degrees(sp), 1), round(math.degrees(se), 1)]
            fa = next((b for b in (f'DEF-forearm.{side}.001', f'forearm.{side}.001') if b in pbs and b not in body_of), None)
            hn = bone_of.get(f'hand_{side}')
            th = f'{pre_}thumb.01.{side}'
            if fa and hn in neutral and th in neutral and f'{pre_}f_index.01.{side}' in neutral:
                Nf = neutral[fa].to_3x3().normalized()
                d = Nf.col[1].normalized()                               # elbow -> wrist
                wr = neutral[hn].to_translation()
                a_ = (neutral[f'{pre_}f_middle.01.{side}'].to_translation() - wr).normalized()
                b_ = (neutral[f'{pre_}f_index.01.{side}'].to_translation()
                      - neutral[f'{pre_}f_pinky.01.{side}'].to_translation()).normalized()
                palm = a_.cross(b_).normalized() * (1.0 if side == 'L' else -1.0)
                # pronation carries the thumb toward the palm's side (palms forward -> to the thigh)
                sg = toward(Nf, d, palm, neutral[th].to_translation() - wr)
                ang = sg * math.radians(ta_.get('pronation_deg', [45, 35])[k_])
                share = ta_.get('forearm_twist_share', 0.6)

                def ff(tt, side=side, ang=ang, share=share):           # the forearm skin twists too
                    return Quaternion((0, 1, 0), ang * share * drive(side, fi_of.get(float(tt), 0)))
                extra[fa] = ff

                def fp(fi, Pp, side=side, ang=ang):                    # the hand turns with the radius
                    ax = Pp.to_3x3().col[1].normalized()
                    return Matrix.Rotation(ang * drive(side, fi), 4, ax)
                sim_pre[hn] = fp
                rep_[hn] = round(math.degrees(ang), 1)
        layers_used.append({'tonic_arms': rep_})
    for n_ in extra:
        pbs[n_].rotation_mode = 'QUATERNION'
        for c in pbs[n_].constraints:
            c.mute = True

    last_q = {}
    err_deg, err_mm, girdle_mm = 0.0, 0.0, 0.0
    for fi in range(len(ft)):
        P = {}
        for b in order:
            n = b.name
            Pp = P[b.parent.name] if b.parent else Matrix.Identity(4)
            if n in body_of:
                k = names.index(body_of[n])
                Rs = Quaternion(quat[fi, k]).to_matrix().to_4x4()
                Rw = Cinv @ Rs @ Cinv.inverted()
                pw = Cinv @ (Vector(pos[fi, k]) / s) + origin
                des = Matrix.Translation(pw) @ Rw @ Matrix.Translation(-head_w[body_of[n]]) \
                    @ Wa @ neutral[n]
                des = Wa_inv @ des
                if n in sim_pre:                      # muscle layer on a sim-owned bone: about its head
                    hd = des.to_translation()
                    des = Matrix.Translation(hd) @ sim_pre[n](fi, Pp) @ Matrix.Translation(-hd) @ des
                basis = (Pp @ Lrest[n]).inverted() @ des
                q = basis.to_quaternion()
                if n in last_q and last_q[n].dot(q) < 0:
                    q.negate()
                last_q[n] = q
                pb = pbs[n]
                pb.rotation_quaternion = q
                pb.keyframe_insert('rotation_quaternion', frame=fi + 1)
                if body_of[n] == 'pelvis':
                    pb.location = basis.to_translation()
                    pb.keyframe_insert('location', frame=fi + 1)
                    B = Matrix.Translation(pb.location) @ q.to_matrix().to_4x4()
                else:
                    B = Matrix.Translation(basis0[n].to_translation()) @ q.to_matrix().to_4x4()
                P[n] = Pp @ Lrest[n] @ B
                # round trip: what the rig will really do vs what the sim did
                got = Wa @ P[n]
                dq = (Wa @ des).to_quaternion().rotation_difference(got.to_quaternion())
                err_deg = max(err_deg, math.degrees(dq.angle))
                e_mm = (got.to_translation() - pw).length * s * 1000
                a_ = b.parent
                while a_ is not None and a_.name not in girdle:
                    a_ = a_.parent
                if a_ is None:
                    err_mm = max(err_mm, e_mm)
                else:                                 # rides the shoulder blade on purpose
                    girdle_mm = max(girdle_mm, e_mm)
            elif n in extra:
                qd = extra[n](ft[fi])
                B = basis0[n] @ qd.to_matrix().to_4x4()
                pb = pbs[n]
                pb.rotation_quaternion = B.to_quaternion()
                pb.keyframe_insert('rotation_quaternion', frame=fi + 1)
                P[n] = Pp @ Lrest[n] @ B
            else:
                P[n] = Pp @ Lrest[n] @ basis0[n]

    # ---- spring-follow hair (owner 2026-12-16 "make the hair move") ----------------------
    # Driven by the sim's head/neck/chest resampled at 120 Hz whatever the output fps, so draft
    # and full bakes move the same; the chains are keyed on top of the rigid pass above.
    hs = lock['character'].get('hair_spring')
    hs_rep = None
    if hs:
        from .spring import simulate_chain
        HZ_IN = 120
        _, pos_h, quat_h, _, _, _ = resample(z, HZ_IN)

        def sim_world(bn, k):
            kk = names.index(body_of[bn])
            Rw = Cinv @ Quaternion(quat_h[k, kk]).to_matrix().to_4x4() @ Cinv.inverted()
            pw = Cinv @ (Vector(pos_h[k, kk]) / s) + origin
            return Matrix.Translation(pw) @ Rw @ Matrix.Translation(-head_w[body_of[bn]]) @ Wa @ neutral[bn]

        def anc_world(bn, k):                       # rigid relative to its nearest sim bone
            a_ = bn
            while a_ not in body_of:
                a_ = arm.data.bones[a_].parent.name if arm.data.bones[a_].parent else None
                if a_ is None:
                    return None
            return sim_world(a_, k) @ neutral[a_].inverted() @ neutral[bn]

        radius = float(hs.get('radius', 0.012))
        chains = spring_chains(arm, hs.get('bones', r'(?i)hair'))
        col_bones = hs.get('colliders') or [bone_of[k] for k in ('head', 'neck', 'chest') if k in bone_of]
        cols = skin_colliders(arm, col_bones, Wa, head=bone_of.get('head'))
        col0 = {bn: np.array((Wa @ neutral[bn] @ loc)[:]) for bn, (loc, _) in cols.items()}
        nk = len(pos_h)
        col_c = {bn: np.array([(sim_world(bn, k) @ loc)[:] for k in range(nk)]) for bn, (loc, _) in cols.items()}
        floor_z = float(origin.z)
        # face keep-out (owner 2026-12-16 "add the face barrier so hair stays off her face"):
        # a frame on the skull centre with her side / forward / up axes, riding the head
        face_ = None
        fk = hs.get('face_keepout')
        hbn = bone_of.get('head')
        if fk and hbn in cols:
            Rh = (Wa @ neutral[hbn]).to_3x3().normalized()
            her = Matrix((Cinv.to_3x3() @ Vector((1, 0, 0)), Cinv.to_3x3() @ Vector((0, -1, 0)),
                          Vector((0, 0, 1)))).transposed()        # columns: side, forward, up (world)
            Rl = Rh.inverted() @ her
            locf = cols[hbn][0]
            FM = []
            for k in range(nk):
                H = sim_world(hbn, k)
                m = (H.to_3x3().normalized() @ Rl).to_4x4()
                m.translation = H @ locf
                FM.append(np.array(m))
            face_ = (np.array(FM), float(fk.get('half_width', 0.06)), tuple(fk.get('z', (-0.14, 0.05))))
        kmap = np.minimum(np.round(ft * HZ_IN).astype(int), nk - 1)
        hs_rep = {'chains': len(chains), 'bones': sum(len(c) for c in chains),
                  'colliders': {bn: round(r, 3) for bn, (_, r) in cols.items()}, 'per_chain_radii': {},
                  'floor_contacts': 0, 'collider_pushes': 0, 'face_pushes': 0,
                  'face_keepout': bool(fk and hbn in cols)}
        for ch in chains:
            par = ch[0].parent.name
            PW = [anc_world(par, k) for k in range(nk)]
            if PW[0] is None:
                continue
            Ls = [np.array(Lrest[b.name] @ basis0[b.name]) for b in ch]
            # strand segments: head -> next head in each bone's frame; the last continues the
            # one before it (a single bone uses its own axis). Not bone.length along +Y: these
            # rigs often point hair bones across the strand
            if len(ch) == 1:
                sg = [np.array([0.0, ch[0].length, 0.0])]
            else:
                sg = [Ls[j + 1][:3, 3].copy() for j in range(len(ch) - 1)]
                Rp = np.array(neutral[ch[-2].name].to_3x3().normalized())
                Rl = np.array(neutral[ch[-1].name].to_3x3().normalized())
                sg.append(Rl.T @ Rp @ sg[-1])            # each chain's spheres shrink so none of its tails starts inside one (rest stays rest)
            tl = np.array([(Wa @ neutral[b.name] @ Vector(sg_.tolist()))[:] for b, sg_ in zip(ch, sg)])
            rch = {bn: min(r, float(np.linalg.norm(tl - col0[bn], axis=1).min()) - radius - 0.003)
                   for bn, (_, r) in cols.items()}
            rch = {bn: r for bn, r in rch.items() if r > 0.02}
            hs_rep['per_chain_radii'][ch[0].name] = {bn: round(r, 3) for bn, r in rch.items()}
            fch = face_
            if face_ is not None:                # the ribbon's edge, not its centre line, stays out
                h0 = np.array((Wa @ neutral[ch[0].name]).translation[:])
                hw = ribbon_half_width(arm, [b.name for b in ch], np.vstack([h0, tl]))
                hw = min(hw, float(fk.get('max_ribbon', 0.04)))
                fch = (face_[0], face_[1] + hw, face_[2])
                hs_rep.setdefault('ribbon_half_width', {})[ch[0].name] = round(hw, 3)
            out_, st_ = simulate_chain(np.array([np.array(m) for m in PW]), Ls,
                                       sg, HZ_IN,
                                       colliders=[(col_c[bn], r) for bn, r in rch.items()],
                                       floor_z=floor_z, freq=tuple(hs.get('freq_hz', (2.5, 1.0))),
                                       zeta=float(hs.get('damping', 0.35)),
                                       gravity=float(hs.get('gravity', 1.0)), radius=radius,
                                       friction=float(hs.get('friction', 0.3)), face=fch,
                                       max_angle=hs.get('max_angle'), max_speed=hs.get('max_speed'))
            for kk_ in st_:
                hs_rep[kk_] += st_[kk_]
            for b in ch:
                pbs[b.name].rotation_mode = 'QUATERNION'
                for c in pbs[b.name].constraints:
                    c.mute = True
            lastq = {}
            for fi in range(len(ft)):
                k = kmap[fi]
                Pp = Wa_inv @ PW[k]
                for j, b in enumerate(ch):
                    Pj = Wa_inv @ Matrix(out_[k, j].tolist())
                    q = ((Pp @ Lrest[b.name]).inverted() @ Pj).to_quaternion()
                    if b.name in lastq and lastq[b.name].dot(q) < 0:
                        q.negate()
                    lastq[b.name] = q
                    pbs[b.name].rotation_quaternion = q
                    pbs[b.name].keyframe_insert('rotation_quaternion', frame=fi + 1)
                    Pp = Pj
        layers_used.append({'hair_spring': hs_rep})

    # face: shape keys named in the manifest, ramped in at the KO. Eyes stay open (house rule).
    t_ko = float(z['t_ko'])
    face_keys = []
    if tl_pts:
        allk = sorted({k for _, e in tl_pts for k in (e.get('keys') or {})})
        for ob in bpy.data.objects:
            if ob.type != 'MESH' or not ob.data.shape_keys:
                continue
            kbs_ = ob.data.shape_keys.key_blocks
            ad = ob.data.shape_keys.animation_data
            for kname in allk:
                kb = kbs_.get(kname)
                if kb is None:
                    continue
                if ad:
                    for drv in [d for d in ad.drivers if d.data_path == f'key_blocks["{kname}"].value']:
                        ad.drivers.remove(drv)
                for t_, e in tl_pts:
                    kb.value = float((e.get('keys') or {}).get(kname, 0.0))
                    kb.keyframe_insert('value', frame=max(1, int(round(t_ * fps)) + 1))
                face_keys.append(f'{ob.name}:{kname}')
    elif t_ko >= 0:
        fk = int(t_ko * fps) + 1
        for ob in bpy.data.objects:
            if ob.type != 'MESH' or not ob.data.shape_keys:
                continue
            want_keys = dict(bcfg.get('face_keys') or {})
            want_keys.update(face_cfg.get('ko_keys') or {})
            want_keys.update({k: v for o_, k, v in gaze_keys if o_ == ob})
            ad = ob.data.shape_keys.animation_data
            for kname, val in want_keys.items():
                kb = ob.data.shape_keys.key_blocks.get(kname)
                if kb is None:
                    continue
                if ad:
                    for drv in [d for d in ad.drivers if d.data_path == f'key_blocks["{kname}"].value']:
                        ad.drivers.remove(drv)
                kb.value = 0.0
                kb.keyframe_insert('value', frame=max(1, fk))
                kb.value = val
                kb.keyframe_insert('value', frame=fk + max(1, int(0.15 * fps)))
                face_keys.append(f'{ob.name}:{kname}')

    rep = {'action': act.name, 'frames': len(ft), 'fps': fps,
           'round_trip_max_rotation_error_deg': round(err_deg, 4),
           'round_trip_max_joint_position_error_mm': round(err_mm, 2),
           'girdle_shift_max_mm': round(girdle_mm, 1),
           'face_shape_keys_driven': face_keys, 'directed_layers': layers_used,
           'not_baked_yet': ['fingers'] + ([] if hs_rep else ['spring-bone hair']) + ['soft tissue', 'cloth']}
    np.savez_compressed(os.path.join(out_dir, 'frames.npz'), t=ft, rope=rope, tone=tone, bodies=pos,
                        pelvis=pos[:, names.index('pelvis')], head=pos[:, names.index('head')],
                        head_quat=quat[:, names.index('head')],
                        foot_L=pos[:, names.index('foot_L')], foot_R=pos[:, names.index('foot_R')],
                        t_ko=z['t_ko'], events=z['events'], strikes=z['strikes'], **grapple_frames(z, ft))
    json.dump(rep, open(os.path.join(out_dir, 'bake.json'), 'w'), indent=1)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, 'take.blend'), compress=True)
    print('[bake]', json.dumps(rep))
    return rep
