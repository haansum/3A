"""Placeholder character standing in for Izzy while her files are missing (owner 2026-12-10:
"find a temporary placeholder character model ... keep it as a separate preset so the real Izzy
files drop back in unchanged").

Source: MPFB 2 (MakeHuman plugin for Blender, extensions.blender.org/add-ons/mpfb, GPL-3 code)
generates the body; the base mesh, targets and rig weights are CC0, as are the MakeHuman system
assets used here (skin, eyes, brows, lashes, teeth, tongue, braid hair), from
files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip.
Both downloads are kept local (assets_cache/placeholder/, gitignored like every other asset).

What it builds (nothing here touches Izzy's files or presets):
  body     female, athletic, ~1.72 m, MPFB 'default' rig (163 deforming bones, face included)
  names    the bones the KO face/breathing/mouthguard layers address are renamed to the
           Genesis 8 / MHX names those layers expect (lowerJaw, lipUpperMiddle, nostril.L,
           upperTeeth ...), so the same take renders on either character
  leotard  a one-piece cut from the body's own surface and pushed 2.5 mm out (no CC0 leotard
           exists in the pack), navy; skinned with the body's weights; the coverage gate runs
  groups   KO_bust_apex, KO_crotch_outer for the gate (as tools/prep_izzy.py does)
  morphs   PBMRibcageSize / PBMStomachDepth equivalents (procedural, by eye) on body + leotard,
           under the same names, for ko/render/breathing.py

    python tools/prep_placeholder.py OUT.blend      (Blender as a module: bpy)
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, '..', 'assets_cache', 'placeholder')
MPFB_ZIP = os.path.join(CACHE, 'mpfb.zip')
SYS = os.path.join(CACHE, 'mpfb_user', 'data')     # MakeHuman CC0 system assets, unpacked
out = os.path.abspath(sys.argv[-1])

MACRO = {'gender': 0.0, 'age': 0.42, 'muscle': 0.68, 'weight': 0.45, 'proportions': 0.8,
         'height': 0.62, 'cupsize': 0.45, 'firmness': 0.6,
         'race': {'asian': 0.0, 'caucasian': 1.0, 'african': 0.0}}


def ensure_mpfb():
    mods = [m for m in bpy.context.preferences.addons.keys() if m.endswith('.mpfb')]
    if not mods:
        bpy.ops.extensions.package_install_files(filepath=MPFB_ZIP, repo='user_default',
                                                 enable_on_install=True)
        mods = [m for m in bpy.context.preferences.addons.keys() if m.endswith('.mpfb')]
    # system assets: MPFB looks under <user data>/data; link the unpacked pack there
    user = bpy.utils.extension_path_user(mods[0])
    dst = os.path.join(user, 'data')
    if not os.path.exists(dst):
        os.symlink(os.path.abspath(SYS), dst)
    return mods[0]


# MPFB 'default' rig face bones -> the Genesis 8 / MHX names the KO face layers address
# (picked from bone positions on the generated head, 2026-12-10; '<-' MPFB name)
FACE_NAMES = {
    'jaw': 'lowerJaw',
    'oris05': 'lipUpperMiddle', 'oris03.L': 'lipUpperInner.L', 'oris03.R': 'lipUpperInner.R',
    'oris01': 'lipLowerMiddle', 'oris07.L': 'lipLowerInner.L', 'oris07.R': 'lipLowerInner.R',
    'levator05.L': 'lipCorner.L', 'levator05.R': 'lipCorner.R',
    'levator06.L': 'nostril.L', 'levator06.R': 'nostril.R',
    'risorius03.L': 'cheekLower.L', 'risorius03.R': 'cheekLower.R',
    'risorius02.L': 'cheekUpper.L', 'risorius02.R': 'cheekUpper.R',
    'oculi01.L': 'browInner.L', 'oculi01.R': 'browInner.R',
    'oculi02.L': 'browOuter.L', 'oculi02.R': 'browOuter.R',
    'orbicularis03.L': 'eyelidUpper.L', 'orbicularis03.R': 'eyelidUpper.R',
    'orbicularis04.L': 'eyelidLower.L', 'orbicularis04.R': 'eyelidLower.R',
}
# fingers -> the Rigify/MHX names the fist layer curls (MakeHuman finger1 is the thumb)
for _sd in 'LR':
    for _k in (1, 2, 3):
        FACE_NAMES[f'finger1-{_k}.{_sd}'] = f'thumb.0{_k}.{_sd}'
        for _i, _f in ((2, 'index'), (3, 'middle'), (4, 'ring'), (5, 'pinky')):
            FACE_NAMES[f'finger{_i}-{_k}.{_sd}'] = f'f_{_f}.0{_k}.{_sd}'
TORSO = ['root', 'spine01', 'spine02', 'spine03', 'spine04', 'spine05', 'breast.L', 'breast.R',
         'pelvis.L', 'pelvis.R']


def vgroup_weights(ob, names):
    gi = {g.name: g.index for g in ob.vertex_groups}
    idx = {gi[n] for n in names if n in gi}
    w = np.zeros(len(ob.data.vertices))
    for v in ob.data.vertices:
        for e in v.groups:
            if e.group in idx:
                w[v.index] += e.weight
    return w


def world_co(ob):
    return np.array([(ob.matrix_world @ v.co)[:] for v in ob.data.vertices])


def drop_helpers(body):
    """MPFB keeps fitting helpers (tights, skirt, joint cubes) in the body mesh behind a MASK;
    they would block the coverage gate's rays, so the working copy loses them"""
    import bmesh
    keep = vgroup_weights(body, ['body']) > 0.5
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(~keep)[0]], context='VERTS')
    bm.to_mesh(body.data)
    bm.free()
    for md in [m for m in body.modifiers if m.type == 'MASK']:
        body.modifiers.remove(md)


def rename_bones(arm, meshes):
    for old, new in FACE_NAMES.items():
        b = arm.data.bones.get(old)
        if b is None:
            continue
        b.name = new
        for ob in meshes:                      # vertex groups follow the bone
            vg = ob.vertex_groups.get(old)
            if vg is not None:
                vg.name = new


def eye_roll(arm):
    """MPFB's eye bones are rolled ~70 deg (local X points down), so the gaze layer's pitch came out
    as yaw. Roll them so local X is her left-right axis, like the Genesis eye bones."""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    for n in ('eye.L', 'eye.R'):
        eb = arm.data.edit_bones.get(n)
        if eb is not None:
            eb.align_roll(Vector((0.0, 0.0, -1.0)))
    bpy.ops.object.mode_set(mode='OBJECT')


def add_upper_teeth(arm, teeth):
    """upperTeeth: a non-deforming bone under head at the upper incisors, and a vertex group of
    the upper arch on the teeth mesh (KO mouthguard seating reads both)"""
    co = world_co(teeth)
    wj = vgroup_weights(teeth, ['lowerJaw'])
    upper = np.nonzero(wj < 0.5)[0]
    c = co[upper].mean(0)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones.new('upperTeeth')
    inv = arm.matrix_world.inverted()
    eb.head = inv @ Vector(c)
    eb.tail = inv @ Vector((c[0], c[1] - 0.01, c[2]))
    eb.parent = arm.data.edit_bones['head']
    eb.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    vg = teeth.vertex_groups.new(name='upperTeeth')
    vg.add([int(i) for i in upper], 1.0, 'REPLACE')
    return len(upper)


def genesis_rest(arm, meshes):
    """re-rest the rig like a Genesis 8 neutral: straight knees and elbows, legs nearly vertical,
    arms 45 deg down. The sim's joint angles are measured from the rest pose, so MPFB's own rest
    (elbows ~40 deg bent forward, knees ~8 deg bent, feet splayed) shifted every controller
    target (placeholder F failed its outcome gate, 2026-12-10). Meshes keep their shape: the
    pose is baked into them, then made the rest pose."""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    r45 = math.radians(45)
    aims = {}
    for s_, sd in ((1.0, 'L'), (-1.0, 'R')):
        leg = Vector((0.03 * s_, 0.0, -1.0)).normalized()
        armd = Vector((s_ * math.cos(r45), 0.0, -math.sin(r45)))
        aims.update({f'upperleg01.{sd}': leg, f'lowerleg01.{sd}': leg,
                     f'upperarm01.{sd}': armd, f'lowerarm01.{sd}': armd})
    order = sorted(aims, key=lambda n: len(arm.pose.bones[n].parent_recursive))
    from mathutils import Matrix
    for n in order:
        pb = arm.pose.bones[n]
        bpy.context.view_layer.update()
        cur = (pb.tail - pb.head).normalized()
        R = cur.rotation_difference(aims[n]).to_matrix().to_4x4()
        T = Matrix.Translation(pb.head)
        pb.matrix = T @ R @ T.inverted() @ pb.matrix
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode='OBJECT')
    for ob in meshes:
        md = next((m for m in ob.modifiers if m.type == 'ARMATURE'), None)
        if md is None:
            continue
        bpy.context.view_layer.objects.active = ob
        if ob.data.shape_keys:
            bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
        name, obj_ = md.name, md.object
        bpy.ops.object.modifier_apply(modifier=name)
        nm = ob.modifiers.new(name, 'ARMATURE')
        nm.object = obj_
        with bpy.context.temp_override(object=ob):
            bpy.ops.object.modifier_move_to_index(modifier=name, index=0)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT')


def cover_groups(body):
    """KO_bust_apex (forward-most 3 cm of each breast) and KO_crotch_outer (the genital region's
    outer skin), as tools/prep_izzy.py builds them. Facing -Y."""
    co = world_co(body)
    apex = []
    for side in 'LR':
        sel = np.nonzero(vgroup_weights(body, [f'breast.{side}']) > 0.5)[0]
        tip = co[sel[np.argmin(co[sel, 1])]]
        apex += [int(i) for i in sel if np.linalg.norm(co[i] - tip) < 0.03]
    body.vertex_groups.new(name='KO_bust_apex').add(apex, 1.0, 'REPLACE')
    # MPFB's 'genitals' group lives on the (dropped) helper geometry: take the region by shape,
    # the midline from the lowest point between the legs up 9 cm, front and underside only
    mid = (np.abs(co[:, 0]) < 0.015) & (co[:, 2] > 0.6) & (co[:, 2] < 1.1)
    cz = co[mid, 2].min()
    yb = np.median(co[mid & (co[:, 2] < cz + 0.03), 1])
    crotch = [int(i) for i in np.nonzero((np.abs(co[:, 0]) < 0.045) & (co[:, 2] > cz - 0.01)
                                         & (co[:, 2] < cz + 0.09) & (co[:, 1] < yb + 0.02))[0]]
    body.vertex_groups.new(name='KO_crotch_outer').add(crotch, 1.0, 'REPLACE')
    return len(apex), len(crotch)


def make_leotard(body, arm):
    """sleeveless, high-neck, full-back one-piece with a moderate leg line, cut from the body's
    own surface: a smoothed membership field picks the region, the cut edge is relaxed into a
    clean curve, the fabric is smoothed (no skin detail through it) and set 2.5 mm off the skin.
    Shape by eye."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    me = body.data
    co = world_co(body)
    pel = arm.matrix_world @ arm.data.bones['spine05'].head_local
    trunk = vgroup_weights(body, TORSO + ['clavicle.L', 'clavicle.R'])
    limb = vgroup_weights(body, ['shoulder01.L', 'shoulder01.R', 'upperarm01.L', 'upperarm01.R',
                                 'upperarm02.L', 'upperarm02.R'])
    leg = vgroup_weights(body, ['upperleg01.L', 'upperleg01.R', 'upperleg02.L', 'upperleg02.R'])
    neck = vgroup_weights(body, ['neck01', 'neck02'])
    crotch = np.zeros(len(co))
    crotch[[v.index for v in me.vertices
            if any(e.group == body.vertex_groups['KO_crotch_outer'].index for e in v.groups)]] = 1.0
    # leg line: hip bone height at the side, dipping to the crotch at the midline; full seat
    hip_x = 0.16
    cz = co[crotch > 0, 2].min()               # gusset wraps under the lowest point
    legline = cz - 0.03 + 0.13 * np.clip((np.abs(co[:, 0]) - 0.05) / (hip_x - 0.05), 0, 1)
    seat = (co[:, 1] > pel.y) & (co[:, 2] > pel.z - 0.16)
    f = trunk - 1.5 * limb + 0.9 * (neck * (co[:, 2] < pel.z + 0.60)) + crotch
    f = np.where((leg > 0.2) & ~seat & (co[:, 2] < legline), -1.0, f)
    f = np.where(seat & (leg > 0.0), np.maximum(f, 1.0), f)
    # back: a smooth scoop below the shoulder blades instead of the ragged weight edge
    back = (co[:, 1] > pel.y + 0.02) & (co[:, 2] > pel.z) & (np.abs(co[:, 0]) < 0.13)
    f = np.where(back, np.where(co[:, 2] < pel.z + 0.40, np.maximum(f, 1.0), np.minimum(f, -0.5)), f)
    ed = np.array([e.vertices[:] for e in me.edges])
    nb = [[] for _ in range(len(co))]
    for i, j in ed:
        nb[i].append(j)
        nb[j].append(i)
    f = np.clip(f, -1, 1.5)
    for _ in range(12):                                    # diffuse: smooth cut line
        f = 0.5 * f + 0.5 * np.array([f[n].mean() if n else f[i] for i, n in enumerate(nb)])
    sel = f > 0.45
    keep = crotch > 0                                      # the gate's groups are never left out,
    for _ in range(3):                                     # with a margin of three rings
        k2 = keep.copy()
        k2[ed[keep[ed[:, 0]], 1]] = True
        k2[ed[keep[ed[:, 1]], 0]] = True
        keep = k2
    sel |= keep
    sel[[v.index for v in me.vertices
         if any(e.group == body.vertex_groups['KO_bust_apex'].index for e in v.groups)]] = True
    lt = body.copy()
    lt.data = body.data.copy()
    lt.name = lt.data.name = 'PH Leotard'
    body.users_collection[0].objects.link(lt)
    if lt.data.shape_keys:
        lt.shape_key_clear()
    bm = bmesh.new()
    bm.from_mesh(lt.data)
    bm.faces.ensure_lookup_table()
    dead = [fc for fc in bm.faces if not all(sel[v.index] for v in fc.verts)]
    bmesh.ops.delete(bm, geom=dead, context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    # keep only the biggest connected piece (stray islands at the cut)
    seen, parts = set(), []
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, part = [v], []
        seen.add(v.index)
        while stack:
            x = stack.pop()
            part.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y.index not in seen:
                    seen.add(y.index)
                    stack.append(y)
        parts.append(part)
    parts.sort(key=len)
    for part in parts[:-1]:
        bmesh.ops.delete(bm, geom=part, context='VERTS')
    polys = [tuple(p.vertices) for p in me.polygons]
    tree = BVHTree.FromPolygons([Vector(c) for c in co], polys)
    # the fabric rests on a smoothed copy of the skin (no nipple or navel detail through it);
    # skin that pokes past it is masked by the coverage gate's under-garment mask
    sm = co.copy()
    for _ in range(20):
        sm = 0.5 * sm + 0.5 * np.array([sm[n].mean(0) if n else sm[i] for i, n in enumerate(nb)])
    tree_s = BVHTree.FromPolygons([Vector(c) for c in sm], polys)
    inv = lt.matrix_world.inverted()
    M = lt.matrix_world

    def settle(v, off=0.0025, pull=False, surf=None):
        # push out to at least `off` off the skin; pull=True also snaps back onto it (cut edge)
        p = M @ v.co
        loc, n, _, _ = (surf or tree).find_nearest(p)
        if loc is None:
            return
        n = n.normalized()
        h = (p - loc).dot(n)
        if pull or h < off:
            v.co = inv @ (loc + n * off)
    bnd = [v for v in bm.verts if v.is_boundary]
    for _ in range(25):                                    # relax the cut edge along itself
        new = {}
        for v in bnd:
            ns = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(ns) == 2:
                new[v] = 0.5 * v.co + 0.25 * (ns[0].co + ns[1].co)
        for v, c in new.items():
            v.co = c
        for v in bnd:
            settle(v, 0.001, pull=True)
    for _ in range(10):                                    # fabric spans skin detail
        new = {v: sum((e.other_vert(v).co for e in v.link_edges), Vector()) / len(v.link_edges)
               for v in bm.verts if not v.is_boundary}
        for v, c in new.items():
            v.co = 0.4 * v.co + 0.6 * c
    # only the bust rests on the smoothed skin: elsewhere (crotch, seat) smoothing shrinks the
    # surface away from the body and the fabric would float off it (coverage gate, 2026-12-10)
    dl = bm.verts.layers.deform.active
    gb = {lt.vertex_groups[n].index for n in ('breast.L', 'breast.R') if n in lt.vertex_groups}
    for v in bm.verts:
        bw = sum(w for g, w in v[dl].items() if g in gb) if dl is not None else 0.0
        if v.is_boundary or bw < 0.1:
            settle(v, pull=True)          # smoothing bridged the groin by up to 3 cm: back onto the skin
        else:
            settle(v, 0.003, pull=True, surf=tree_s)
            settle(v, 0.0008)
    bm.to_mesh(lt.data)
    bm.free()
    for md in [m for m in lt.modifiers if m.type != 'ARMATURE']:
        lt.modifiers.remove(md)
    so = lt.modifiers.new('thickness', 'SOLIDIFY')
    so.thickness, so.offset = 0.0012, 1.0
    for p in lt.data.polygons:
        p.use_smooth = True
    mat = bpy.data.materials.new('PH Leotard navy')
    mat.use_nodes = True
    bs = mat.node_tree.nodes['Principled BSDF']
    bs.inputs['Base Color'].default_value = (0.012, 0.03, 0.16, 1.0)
    bs.inputs['Roughness'].default_value = 0.32
    for k, v in (('Coat Weight', 0.35), ('Sheen Weight', 0.2)):
        if k in bs.inputs:
            bs.inputs[k].default_value = v
    lt.data.materials.clear()
    lt.data.materials.append(mat)
    return lt


def breathing_morphs(ob, arm):
    """PBMRibcageSize / PBMStomachDepth stand-ins at value 1.0 (Genesis: rib ~17 mm, belly ~23 mm):
    the rib cage swells out from the spine and lifts a little; the belly pushes forward. Shaped
    by the rig's own trunk weights; by eye"""
    co = world_co(ob)
    sp = {n: arm.matrix_world @ arm.data.bones[n].head_local for n in ('spine01', 'spine03', 'spine05')}
    yc = float(np.mean([p.y for p in sp.values()]))
    rib = np.clip(vgroup_weights(ob, ['spine01', 'spine02']) + 0.6 * vgroup_weights(ob, ['breast.L', 'breast.R'])
                  + 0.5 * vgroup_weights(ob, ['spine03']), 0, 1)
    bel = np.clip(vgroup_weights(ob, ['spine04']) + 0.7 * vgroup_weights(ob, ['spine05'])
                  + 0.4 * vgroup_weights(ob, ['spine03']), 0, 1)
    ob.data.calc_normals_split() if hasattr(ob.data, 'calc_normals_split') else None
    nrm = np.array([v.normal[:] for v in ob.data.vertices])
    front = np.clip(-nrm[:, 1], 0, 1) ** 1.5
    if not ob.data.shape_keys:
        ob.shape_key_add(name='Basis', from_mix=False)
    inv = ob.matrix_world.inverted().to_3x3()
    for name, fn in (('PBMRibcageSize', 'rib'), ('PBMStomachDepth', 'belly')):
        kb = ob.shape_key_add(name=name, from_mix=False)
        for i, v in enumerate(ob.data.vertices):
            if fn == 'rib' and rib[i] > 0:
                r = Vector((co[i, 0], co[i, 1] - yc, 0.0))
                d = (r.normalized() * 0.017 + Vector((0, 0, 0.004))) * rib[i] if r.length > 1e-6 else Vector()
            elif fn == 'belly' and bel[i] > 0:
                d = Vector((0.15 * co[i, 0], -1.0, 0.0)) * (0.023 * bel[i] * front[i])
            else:
                continue
            kb.data[i].co = v.co + inv @ d
        kb.slider_max = 2.0


def main():
    pkg = ensure_mpfb()
    import importlib
    HS = importlib.import_module(pkg + '.services.humanservice').HumanService
    bpy.ops.wm.read_factory_settings(use_empty=True)
    base = HS.create_human(macro_detail_dict=MACRO)
    HS.add_builtin_rig(base, 'default')
    for f, kind in (('eyes/high-poly/high-poly.mhclo', 'Eyes'),
                    ('eyebrows/eyebrow010/eyebrow010.mhclo', 'Eyebrows'),
                    ('eyelashes/eyelashes02/eyelashes02.mhclo', 'Eyelashes'),
                    ('teeth/teeth_base/teeth_base.mhclo', 'Teeth'),
                    ('tongue/tongue01/tongue01.mhclo', 'Tongue'),
                    ('hair/braid01/braid01.mhclo', 'Hair')):
        HS.add_mhclo_asset(os.path.join(SYS, f), base, asset_type=kind, subdiv_levels=0)
    HS.set_character_skin(os.path.join(SYS, 'skins/young_caucasian_female/young_caucasian_female.mhmat'), base)
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    arm.name = 'KO_skeleton'
    names = {'Human': 'PH Body', 'Human.teeth_base': 'PH Teeth', 'Human.braid01': 'PH Hair',
             'Human.high-poly': 'PH Eyes', 'Human.eyebrow010': 'PH Brows',
             'Human.eyelashes02': 'PH Lashes', 'Human.tongue01': 'PH Tongue'}
    for o in list(bpy.data.objects):
        if o.name in names:
            o.name = names[o.name]
    body, teeth = bpy.data.objects['PH Body'], bpy.data.objects['PH Teeth']
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    # MPFB keeps the body shape as live shape keys (macro targets); bake them, so the leotard,
    # groups and morphs below are built on the shape that renders, not on the neutral base mesh
    bpy.context.view_layer.objects.active = body
    if body.data.shape_keys:
        bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
    drop_helpers(body)
    genesis_rest(arm, [o for o in bpy.data.objects if o.type == 'MESH'])
    rename_bones(arm, meshes)
    eye_roll(arm)
    n_teeth = add_upper_teeth(arm, teeth)
    n_apex, n_crotch = cover_groups(body)
    lt = make_leotard(body, arm)
    breathing_morphs(body, arm)
    breathing_morphs(lt, arm)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print('placeholder', out)
    print('objects', sorted((o.name, len(o.data.vertices)) for o in bpy.data.objects if o.type == 'MESH'))
    print('bones', len(arm.data.bones), 'upper teeth verts', n_teeth, 'bust apex', n_apex, 'crotch', n_crotch)


if __name__ == '__main__':
    main()
