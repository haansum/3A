"""Expression channels on the Genesis 8 face bones, keyed from an event timeline (render stage).

Owner 2026-11-18: "try and see what expressions could sell the effect". Method from the
ko-impact-face-rig skill: offsets in mm in a head-local frame (up, fwd = her face direction,
side = her left), converted every frame into each bone's posed parent space and keyed as the
bone's location on KO_skeleton (the bake leaves face bones unkeyed). Channels, each 0..1:

  knit     inner brows down 2.5 mm and in 1.5 mm, centre brow down 1 mm      (strain)
  raise    all brows up 3 mm                                                   (worry, confusion)
  droop    upper lids down 3 mm                                                (fading, half-lidded)
  squint   lower lids up 1.5 mm, upper cheeks up 1.5 mm                        (effort)
  grimace  lip corners out 3 mm and back 1.5 mm, upper lip up 1.5 mm,
           lower lip down 1.2 mm                                               (clenched teeth)
  press    upper lip down 1 mm, lower lip up 1 mm                              (lips pressed)
  slack    lip corners down 2 mm                                               (out)

Timeline entries: {at: event, dt: s, <channel>: value}; values are smoothstep-interpolated
between entries, per channel, from the entries that name it. Every amount is by eye.

Organic layers (2026-12-07, owner: "more organic and realistic facial expressions"). The
timeline may be a dict {keys: [entries], asym: ..., noise: ..., blinks: ...} instead of a list:
  asym    {near: L|R, k: 0.3}: bones on her `near` side (the struck side) move (1 + k) x, the far
          side (1 - k) x; a real face never moves both halves the same
  noise   {amp: 0.08, hz: 0.6, seed: 0}: each active channel drifts by +-amp (smooth value noise,
          independent per channel and per side), so the face is never frozen between keys
  gain    bone offsets x gain (the base mm are the choke's subtle values; ~2 reads at face range);
          not the lid droop, which is tuned with the gaze so ~30% of the pupil shows (owner rule)
  morphs  true: drive the crease morphs in MORPHS from the channels
  blinks  {until: event, gap: [2.0, 4.5], dur: 0.14, seed: 0}: irregular blinks (upper lids down
          `full` x droop, 3 = 9 mm) while she is conscious, none after `until` (eyes stay open once out)
"""
import math
import zlib

import numpy as np
from mathutils import Vector

# (bones, [(axis, mm)]) per channel; axis in the head frame: 'up', 'fwd', 'in' (toward the midline)
CH = {
    'knit': [(['browInner.L', 'browInner.R'], [('up', -2.5), ('in', 1.5)]), (['centerBrow'], [('up', -1.0)])],
    'raise': [(['browInner.L', 'browInner.R', 'browMid.L', 'browMid.R', 'browOuter.L', 'browOuter.R', 'centerBrow'],
               [('up', 3.0)])],
    'droop': [(['eyelidUpper.L', 'eyelidUpper.R', 'eyelidUpperInner.L', 'eyelidUpperInner.R',
                'eyelidUpperOuter.L', 'eyelidUpperOuter.R'], [('up', -3.0)])],
    'squint': [(['eyelidLower.L', 'eyelidLower.R', 'eyelidLowerInner.L', 'eyelidLowerInner.R',
                 'eyelidLowerOuter.L', 'eyelidLowerOuter.R'], [('up', 1.5)]),
               (['cheekUpper.L', 'cheekUpper.R'], [('up', 1.5)])],
    'grimace': [(['lipCorner.L', 'lipCorner.R'], [('in', -3.0), ('fwd', -1.5)]),
                (['lipUpperMiddle', 'lipUpperInner.L', 'lipUpperInner.R', 'lipUpperOuter.L', 'lipUpperOuter.R'], [('up', 1.5)]),
                (['lipLowerMiddle', 'lipLowerInner.L', 'lipLowerInner.R', 'lipLowerOuter.L', 'lipLowerOuter.R'], [('up', -1.2)])],
    'press': [(['lipUpperMiddle', 'lipUpperInner.L', 'lipUpperInner.R'], [('up', -1.0)]),
              (['lipLowerMiddle', 'lipLowerInner.L', 'lipLowerInner.R'], [('up', 1.0)])],
    'slack': [(['lipCorner.L', 'lipCorner.R'], [('up', -2.0)])],
}

# skin creases coupled to the channels (2026-12-07): bone offsets move features, these morphs fold
# the skin the way a real face does. (name prefix, weight per unit channel, side or 'C'); a sided
# morph follows that side's channel value, so the asymmetry shows in the creases too. By eye.
MORPHS = {
    'knit': [('PHMBrowCompression', 1.0, 'C'), ('eJCMFrown', 0.35, 'C')],
    'squint': [('ePHMCheekCreaseL', 0.8, 'L'), ('ePHMCheekCreaseR', 0.8, 'R')],
    'grimace': [('PHMNoseCompression', 0.5, 'C'), ('PHMCheeksDimpleCreaseL', 0.7, 'L'),
                ('PHMCheeksDimpleCreaseR', 0.7, 'R')],
    'slack': [('PHMUnderMouthSlack', 0.7, 'C')],
}


def _curve(pts, t):
    if not pts:
        return 0.0
    if t <= pts[0][0]:
        return pts[0][1]
    for (ta, a), (tb, b) in zip(pts, pts[1:]):
        if t <= tb:
            u = (t - ta) / max(tb - ta, 1e-6)
            return a + (b - a) * u * u * (3 - 2 * u)
    return pts[-1][1]


def _vnoise(t, hz, seed):
    """smooth value noise in [-1, 1]: cosine-interpolated random lattice values at `hz`"""
    x = t * hz
    i = int(math.floor(x))
    u = x - i
    r = lambda k: (((k * 73856093) ^ (seed * 19349663)) % 100003) / 50001.5 - 1.0   # noqa: E731
    w = 0.5 - 0.5 * math.cos(math.pi * u)
    return r(i) * (1 - w) + r(i + 1) * w


def blink_times(cfg, events, T):
    """-> [(t0, dur)] irregular blinks from cfg['first'] (+0..0.5 s) until cfg['until'] (or T)"""
    if not cfg:
        return []
    end = events.get(cfg.get('until', ''), T)
    rng = np.random.default_rng(int(cfg.get('seed', 0)))
    g0, g1 = cfg.get('gap', [2.0, 4.5])
    out, t = [], float(cfg.get('first', 0.15)) + rng.uniform(0, 0.5)
    while t < end - 0.05:
        out.append((t, float(cfg.get('dur', 0.14))))
        t += rng.uniform(g0, g1)
    return out


def apply(sc, skel, root, timeline, events, fps, n):
    """key the channels on `skel` for frames 1..n. -> {channel: max value} actually used"""
    opts = timeline if isinstance(timeline, dict) else {}
    timeline = opts.get('keys', []) if isinstance(timeline, dict) else timeline
    asym, noise = opts.get('asym'), opts.get('noise')
    blinks = blink_times(opts.get('blinks'), events, n / fps)
    bl_full = float((opts.get('blinks') or {}).get('full', 3.0))   # x 3 mm of upper-lid travel
    pts = {}
    for e in timeline:
        t0 = 0.0 if e.get('at', 'start') == 'start' else events.get(e['at'])
        if t0 is None:
            continue
        for ch in CH:
            if ch in e:
                pts.setdefault(ch, []).append((t0 + float(e.get('dt', 0.0)), float(e[ch])))
    for v in pts.values():
        v.sort()
    pb = skel.pose.bones
    bones = sorted({b for ch in pts for grp, _ in CH[ch] for b in grp if b in pb})
    head_name = next((nm for nm in ('head', 'DEF-spine.006', 'head.x') if nm in pb), None)
    if not bones or head_name is None:
        return {}
    k_scale = 1.0 / max(skel.matrix_world.to_scale()[0], 1e-9)   # armature units per metre
    if blinks:
        pts.setdefault('droop', [(0.0, 0.0)])
    used = {ch: max(v for _, v in p) for ch, p in pts.items()}
    gain = float(opts.get('gain', 1.0))
    mkeys = []                                  # (key block, weight, channel, side)
    if opts.get('morphs'):
        import bpy
        for ob in bpy.data.objects:
            if ob.type != 'MESH' or not ob.data.shape_keys:
                continue
            kbs = ob.data.shape_keys.key_blocks
            ad = ob.data.shape_keys.animation_data
            for ch, lst in MORPHS.items():
                if ch not in pts:
                    continue
                for pre, w, sd in lst:
                    kb = next((k for k in kbs if k.name.startswith(pre)), None)
                    if kb is None:
                        continue
                    if ad:                       # a driver would override the keys
                        for drv in [d for d in ad.drivers if d.data_path == f'key_blocks["{kb.name}"].value']:
                            ad.drivers.remove(drv)
                    mkeys.append((kb, w, ch, sd))
        if mkeys:
            used['morphs'] = sorted({k.name for k, *_ in mkeys})
    if blinks:
        used['blinks'] = len(blinks)
    rest = {b.name: b.matrix_local.copy() for b in skel.data.bones}
    for f in range(1, n + 1):
        sc.frame_set(f)
        t = (f - 1) / fps
        Hm = pb[head_name].matrix                               # armature space, posed
        up = Vector(Hm.col[1][:3]).normalized()                 # bone Y runs up the head
        mid = Hm.translation
        # face direction: from the head origin toward the eyes, made orthogonal to up
        eyes = [pb[e].head for e in ('eye.L', 'eye.R') if e in pb]
        fwd = ((sum(eyes, Vector()) / len(eyes)) - mid) if eyes else Vector((0, -1, 0))
        fwd = (fwd - fwd.dot(up) * up).normalized()
        left = up.cross(fwd).normalized()
        vals = {ch: _curve(p, t) for ch, p in pts.items()}
        blink = 0.0
        for t0_, d_ in blinks:                 # fast close, slower open
            if t0_ <= t <= t0_ + d_:
                u_ = (t - t0_) / d_
                blink = max(blink, min(1.0, u_ / 0.35) if u_ < 0.35 else 1.0 - (u_ - 0.35) / 0.65)
        def kval(ch, side, g=1.0):
            k0 = vals[ch]
            k = k0
            if noise and k0 > 1e-3:
                sd_ = zlib.crc32(f"{ch}{side}{int(noise.get('seed', 0))}".encode()) % 9973   # deterministic
                k = max(0.0, k0 + float(noise.get('amp', 0.08)) * _vnoise(t, float(noise.get('hz', 0.6)), sd_))
            k *= g
            if asym and side != 'C':
                k *= 1.0 + float(asym.get('k', 0.3)) * (1 if side == asym.get('near', 'L') else -1)
            if ch == 'droop' and blink > 0:
                k = k + (bl_full - k) * blink      # a blink closes both lids fully, from wherever they are
            return k
        for kb_, w_, ch, sd in mkeys:
            kb_.value = min(1.0, max(0.0, w_ * kval(ch, sd))) if ch in vals else 0.0
            kb_.keyframe_insert('value', frame=f)
        delta = {b: Vector() for b in bones}
        for ch in vals:
            for grp, moves in CH[ch]:
                for b in grp:
                    if b not in delta:
                        continue
                    side = 'L' if b.endswith('.L') else ('R' if b.endswith('.R') else 'C')
                    k = kval(ch, side, 1.0 if ch == 'droop' else gain)   # lid droop is tuned against the gaze (~30% pupil): never gained
                    if abs(k) < 1e-6:
                        continue
                    sgn_in = -1.0 if b.endswith('.L') else (1.0 if b.endswith('.R') else 0.0)   # 'in' = toward midline
                    for ax, mm in moves:
                        v = {'up': up, 'fwd': fwd, 'in': left * sgn_in}[ax]
                        delta[b] += v * (mm * 0.001 * k * k_scale)
        for b in bones:
            par = skel.data.bones[b].parent
            P = pb[par.name].matrix if par else rest[b] @ rest[b].inverted()
            rr = (rest[par.name].inverted() @ rest[b]) if par else rest[b]
            loc = (P @ rr).to_3x3().inverted() @ delta[b]
            pb[b].location = loc
            pb[b].keyframe_insert('location', frame=f)
    return used
