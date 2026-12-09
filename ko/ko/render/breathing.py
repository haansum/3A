"""Unconscious breathing (owner 2026-12-07: "simulate the heaving/snoring from unconscious
breathing"). Render-stage layer: the rigid-body sim cannot expand a chest, so the heave is the
character's own body morphs, and the snore is read on the face.

  chest     rib-cage and stomach-depth morphs on every mesh that carries them (body and leotard
            together, so the fabric follows), scaled by lung volume
  snore     on the inhale (noisy, partly blocked airway): nostrils flare, the jaw drops a little more;
            on the exhale (air pushed out past slack lips): lips part, the lower lip flutters, the
            lower cheeks puff
  The jaw and lip motions are added to whatever is already keyed there (strike reaction, face
  expression), never replacing it. Silent: the renders carry no audio.

Config (lock bake.breathing), every amount by eye:
  {after: head_impact, dt: 1.8,           start of breathing (s after the event)
   period: 3.4, jitter: 0.2, seed: 5,     cycle length and its irregularity (+-fraction)
   first: 1.4,                            depth of the first breaths (a gasping heave), settling to 1
   settle_s: 5.0,                         time over which the depth settles from heave to snore
   heave: {rib: 0.45, belly: 0.6},        morph values at full depth during the heave ...
   snore: {rib: 0.25, belly: 0.4},        ... and once settled (rib 1.0 = ~17 mm, belly 1.0 = ~23 mm)
   face: {jaw_deg: 3.0, nostril_mm: 0.8, part_mm: 0.8, puff_mm: 1.0, flutter_hz: 5.0, flutter_mm: 0.4}}
"""
import math

import numpy as np
from mathutils import Vector

RIB = ('PBMRibcageSize',)
BELLY = ('PBMStomachDepth',)


def cycles(cfg, t0, T):
    """-> [(start, period, depth_scale)] breath cycles from t0 to T"""
    rng = np.random.default_rng(int(cfg.get('seed', 5)))
    P, jit = float(cfg.get('period', 3.4)), float(cfg.get('jitter', 0.2))
    out, t, k = [], t0, 0
    while t < T:
        p = P * (1.0 + jit * rng.uniform(-1, 1))
        out.append((t, p, 1.0 + 0.5 * jit * rng.uniform(-1, 1)))
        t += p
        k += 1
    return out


def lung(cyc, t):
    """-> (volume 0..1, inhale flow 0..1, exhale flow 0..1, depth scale) at time t"""
    for s, p, dsc in cyc:
        if s <= t < s + p:
            u = (t - s) / p
            ss = lambda x: x * x * (3 - 2 * x)  # noqa: E731
            if u < 0.38:                         # inhale
                x = u / 0.38
                return ss(x), 6 * x * (1 - x) / 1.5, 0.0, dsc
            if u < 0.85:                         # exhale
                x = (u - 0.38) / 0.47
                return 1 - ss(x), 0.0, 6 * x * (1 - x) / 1.5, dsc
            return 0.0, 0.0, 0.0, dsc            # pause
    return 0.0, 0.0, 0.0, 1.0


def depth(cfg, tb, t, key):
    """morph amplitude for `key` (rib|belly): from the heave values down to the snore values"""
    h = (cfg.get('heave') or {}).get(key, {'rib': 0.45, 'belly': 0.6}[key])
    s_ = (cfg.get('snore') or {}).get(key, {'rib': 0.25, 'belly': 0.4}[key])
    first = float(cfg.get('first', 1.4))
    u = min(1.0, max(0.0, (t - tb) / max(float(cfg.get('settle_s', 5.0)), 1e-3)))
    w = u * u * (3 - 2 * u)
    return (h * first) * (1 - w) + s_ * w


def apply(sc, skel, cfg, events, fps, n):
    """key the breathing layer for frames 1..n -> report dict"""
    import bpy
    tb = events.get(cfg.get('after', 'head_impact'))
    if tb is None:
        return {}
    tb += float(cfg.get('dt', 1.8))
    T = n / fps
    cyc = cycles(cfg, tb, T)
    f0 = max(1, int(tb * fps) + 1)
    # chest: morphs on every mesh that has them (drivers removed: they would override the keys)
    mk = []
    for ob in bpy.data.objects:
        if ob.type != 'MESH' or not ob.data.shape_keys:
            continue
        kbs = ob.data.shape_keys.key_blocks
        ad = ob.data.shape_keys.animation_data
        for grp, key in ((RIB, 'rib'), (BELLY, 'belly')):
            for nm in grp:
                kb = kbs.get(nm)
                if kb is None:
                    continue
                if ad:
                    for drv in [d for d in ad.drivers if d.data_path == f'key_blocks["{nm}"].value']:
                        ad.drivers.remove(drv)
                mk.append((kb, key))
    for kb, key in mk:
        kb.slider_max = max(kb.slider_max, 2.0)     # deep heaves pass 1.0; Blender clamps at slider_max
        kb.value = 0.0
        kb.keyframe_insert('value', frame=1)
    # face: bones and their head-frame moves (mm), scaled by inhale or exhale flow
    fc = cfg.get('face') or {}
    pb = skel.pose.bones
    k_scale = 1.0 / max(skel.matrix_world.to_scale()[0], 1e-9)
    moves = {
        'nostril.L': ('in', -fc.get('nostril_mm', 0.8), 'in'), 'nostril.R': ('in', -fc.get('nostril_mm', 0.8), 'in'),
        'lipUpperMiddle': ('up', fc.get('part_mm', 0.8), 'ex'),
        'lipUpperInner.L': ('up', 0.7 * fc.get('part_mm', 0.8), 'ex'),
        'lipUpperInner.R': ('up', 0.7 * fc.get('part_mm', 0.8), 'ex'),
        'cheekLower.L': ('in', -fc.get('puff_mm', 1.0), 'ex'), 'cheekLower.R': ('in', -fc.get('puff_mm', 1.0), 'ex'),
        'lipLowerMiddle': ('fwd', fc.get('flutter_mm', 0.4), 'flutter'),
        'lipLowerInner.L': ('fwd', 0.7 * fc.get('flutter_mm', 0.4), 'flutter'),
        'lipLowerInner.R': ('fwd', 0.7 * fc.get('flutter_mm', 0.4), 'flutter'),
    }
    moves = {b: m for b, m in moves.items() if b in pb}
    jaw = pb.get('lowerJaw')
    if jaw is not None and jaw.rotation_mode != 'XYZ':
        jaw.rotation_mode = 'XYZ'
    rest = {b.name: b.matrix_local.copy() for b in skel.data.bones}
    head_name = next((nm for nm in ('head', 'DEF-spine.006') if nm in pb), None)
    # what is already keyed (strike reaction, expression), sampled before anything is written:
    # reading back mid-write would pick up this layer's own previous key and accumulate
    base_loc, base_jaw = {}, {}
    for f in range(f0, n + 1):
        sc.frame_set(f)
        base_loc[f] = {b: pb[b].location.copy() for b in moves}
        if jaw is not None:
            base_jaw[f] = jaw.rotation_euler.copy()
    vol_max = 0.0
    for f in range(f0, n + 1):
        sc.frame_set(f)
        t = (f - 1) / fps
        vol, fin, fex, dsc = lung(cyc, t)
        vol_max = max(vol_max, vol)
        for kb, key in mk:
            kb.value = vol * dsc * depth(cfg, tb, t, key)
            kb.keyframe_insert('value', frame=f)
        if head_name is None:
            continue
        Hm = pb[head_name].matrix
        up = Vector(Hm.col[1][:3]).normalized()
        eyes = [pb[e].head for e in ('eye.L', 'eye.R') if e in pb]
        fwd = ((sum(eyes, Vector()) / len(eyes)) - Hm.translation) if eyes else Vector((0, -1, 0))
        fwd = (fwd - fwd.dot(up) * up).normalized()
        left = up.cross(fwd).normalized()
        flut = math.sin(2 * math.pi * float(fc.get('flutter_hz', 5.0)) * t) * fex
        for b, (ax, mm, drive) in moves.items():
            w = {'in': fin, 'ex': fex, 'flutter': flut}[drive] * dsc
            sgn_in = -1.0 if b.endswith('.L') else (1.0 if b.endswith('.R') else 0.0)
            v = {'up': up, 'fwd': fwd, 'in': left * sgn_in}[ax] * (mm * 0.001 * w * k_scale)
            par = skel.data.bones[b].parent
            P = pb[par.name].matrix
            rr = rest[par.name].inverted() @ rest[b]
            pb[b].location = base_loc[f][b] + (P @ rr).to_3x3().inverted() @ v
            pb[b].keyframe_insert('location', frame=f)
        if jaw is not None:
            e = base_jaw[f].copy()                          # strike reaction / slack already keyed
            e[0] += math.radians(float(fc.get('jaw_deg', 3.0))) * (0.5 * vol + 0.5 * fin) * dsc
            jaw.rotation_euler = e
            jaw.keyframe_insert('rotation_euler', frame=f)
    return {'start_s': round(tb, 2), 'breaths': len(cyc), 'morph_keys': sorted({k.name for k, _ in mk}),
            'face_bones': sorted(moves) + (['lowerJaw'] if jaw is not None else [])}
