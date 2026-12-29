"""Stage 5: automated QA on sim.npz. Cheapest checks first; any FAIL stops the chain before
Blender is touched. Thresholds are first-guess starting values pending owner sign-off.

Not implemented yet (need the baked render mesh): render-mesh penetration, hair/cloth
stability, framing and occlusion. They are listed in the report as 'todo' so nobody reads a
pass as covering them.
"""
import json

import os

import numpy as np

TH = dict(limit_overshoot_deg=5.0, spike_rad_s=30.0, spike_window_s=0.033,
          spike_contact_window_s=0.05, foot_slide_m=0.02, planted_load_frac=0.2,
          sim_penetration_mm=5.0, flesh_penetration_mm=12.0, self_penetration_mm=10.0, jitter_deg_rms=0.5,
          assist_slack=1.02)


def stagger_recover(events, pelvis_z, oc):
    """-> (ok, value, limit): she never went down and ends with the pelvis up (concept E)"""
    fp = oc.get('final_pelvis_min_z', 0.8)
    ok = 'down' not in events and float(pelvis_z[-1]) >= fp
    return ok, {'down': 'down' in events, 'final_pelvis_z': round(float(pelvis_z[-1]), 3)}, {'down': False, 'final_pelvis_z': fp}


def canvas_penetration(gn, g1, g2, cd, flesh=None):
    """Deepest canvas penetration in mm -> (bony segments, fleshy segments).

    The rigid hulls stand in for a body whose pelvis, trunk, thighs and upper arms carry
    1-3 cm of compressible tissue. A flesh hull sinking ~1 cm into the canvas is the tissue
    flattening, which the render shows with the canvas-flattening deformer (nothing renders
    below the canvas); the same sink on a bony segment (head, hands, shins, feet) is clipping."""
    from ..sim.scene import FLESH_SEGMENTS
    fl = set('g_' + s for s in (flesh or FLESH_SEGMENTS))
    gn = list(gn)
    is_can = np.array([n == 'canvas' for n in gn])
    is_body = np.array([n.startswith('g_') for n in gn])
    is_fl = np.array([n in fl for n in gn])
    hit = (is_can[g1] & is_body[g2]) | (is_can[g2] & is_body[g1])
    fl_hit = hit & (is_fl[g1] | is_fl[g2])
    bone = hit & ~fl_hit
    mm = lambda b: float(-cd[b].min() * 1000) if b.any() else 0.0
    return max(mm(bone), 0.0), max(mm(fl_hit), 0.0)


def _band(q, dt, lo, hi, order=6):
    """Joint angles (radians, time x joints) -> the part between lo and hi Hz, in degrees.
    Zero-phase Butterworth (filtered forwards and backwards), so a large slow motion such as the
    fall only rings locally instead of leaking into every frequency."""
    from scipy.signal import butter, sosfiltfilt
    nyq = 0.5 / dt
    if hi >= nyq * 0.99:
        sos = butter(order, lo / nyq, 'highpass', output='sos')
    else:
        sos = butter(order, [lo / nyq, hi / nyq], 'bandpass', output='sos')
    return np.degrees(sosfiltfilt(sos, q, axis=0))


def jitter_rms(q, dt, excused, cutoff=12.0):
    """Worst joint's RMS of motion above `cutoff` Hz, over frames not excused by an impact."""
    hf = _band(q, dt, cutoff, 1.0 / (2 * dt))
    calm = ~excused[:len(hf)]
    return float(np.sqrt((hf[calm] ** 2).mean(axis=0)).max()) if calm.any() else 0.0


def band_rms(q, dt, excused, lo, hi):
    b = _band(q, dt, lo, hi)
    calm = ~excused[:len(b)]
    return float(np.sqrt((b[calm] ** 2).mean(axis=0)).max()) if calm.any() else 0.0


def _mask(names, pred):
    return np.array([pred(n) for n in names])


def cage_rules(m, oc=None):
    """Outcome cage_buckle_sit_topple (2026-12-19): the measurable cage-KO rules R1-R7 from the
    owner's reference stills. m: precomputed series (see check()). Every limit is an ESTIMATE from
    stills (no timing in them) or set by eye; R7 is adapted to a fence square behind her (she slides
    down it and reclines rather than falling flat back). Returns (ok, values, limits)."""
    oc = oc or {}
    lim = {'buckle_delay_s': oc.get('buckle_delay_s', [0.08, 0.40]),
           'knee_minus_hip_gain_deg': oc.get('knee_minus_hip_gain_deg', 0.0),
           'foot_travel_during_buckle_m': oc.get('foot_travel_m', 0.15),
           'trunk_tilt_at_down_deg': oc.get('trunk_tilt_at_down_deg', 45.0),
           'cage_contact_before_followup': True,
           'hand_post_max_bw': oc.get('hand_post_max_bw', 0.25),
           'hand_above_shoulder_s': oc.get('hand_above_shoulder_s', 0.0),
           'trunk_recline_end_up_z': oc.get('trunk_recline_end_up_z', 0.75),
           'hips_slide_out_m': oc.get('hips_slide_out_m', 0.08)}
    v = {'events_in_order': bool(m['events_in_order'])}
    if not v['events_in_order']:
        return False, v, lim
    v.update({k: m[k] for k in lim})
    ok = (lim['buckle_delay_s'][0] <= v['buckle_delay_s'] <= lim['buckle_delay_s'][1]
          and v['knee_minus_hip_gain_deg'] > lim['knee_minus_hip_gain_deg']
          and v['foot_travel_during_buckle_m'] <= lim['foot_travel_during_buckle_m']
          and v['trunk_tilt_at_down_deg'] <= lim['trunk_tilt_at_down_deg']
          and v['cage_contact_before_followup']
          and v['hand_post_max_bw'] <= lim['hand_post_max_bw']
          and v['hand_above_shoulder_s'] <= lim['hand_above_shoulder_s']
          and v['trunk_recline_end_up_z'] <= lim['trunk_recline_end_up_z']
          and v['hips_slide_out_m'] >= lim['hips_slide_out_m'])
    return bool(ok), v, lim


def headkick_fence_rules(m, oc=None):
    """Outcome cage_headkick_fence (2026-12-27): the owner's real-time cage clip (a head kick) read as
    rules K1-K6. Times are seconds from kick contact. The clip numbers (hips on the mat ~0.55 s, on
    her side/back ~0.75 s, +-0.05 s) were estimated from frames; the bands around them are set by eye.
    K4 (a hand reaches the mat as she sits) is reported, not gated. Returns (ok, values, limits)."""
    oc = oc or {}
    lim = {'single_strike': True, 'no_friction_slide': True,
           'contact_to_seated_s': oc.get('contact_to_seated_s', [0.40, 0.70]),
           'contact_to_lying_s': oc.get('contact_to_lying_s', [0.60, 0.95]),
           'upright_beat_s': oc.get('upright_beat_s', 0.10),
           'fence_contact_before_lying': True,
           'knees_bent_end_deg': oc.get('knees_bent_end_deg', 30.0)}
    v = {k: m.get(k) for k in lim}
    ok = (v['single_strike'] is True and v['no_friction_slide'] is True
          and v['contact_to_seated_s'] is not None and v['contact_to_lying_s'] is not None
          and lim['contact_to_seated_s'][0] <= v['contact_to_seated_s'] <= lim['contact_to_seated_s'][1]
          and lim['contact_to_lying_s'][0] <= v['contact_to_lying_s'] <= lim['contact_to_lying_s'][1]
          and v['upright_beat_s'] is not None and v['upright_beat_s'] >= lim['upright_beat_s']
          and v['fence_contact_before_lying'] is True
          and v['knees_bent_end_deg'] is not None and v['knees_bent_end_deg'] >= lim['knees_bent_end_deg'])
    return bool(ok), v, lim


HEADKICK_POSTURE = {                                  # name: [min, max]; estimates, see headkick_posture_rules
    'forward_pitch_until_hips_down_deg': [None, 25.0],
    'left_lean_at_hips_down_deg': [10.0, 45.0],
    'left_hand_on_mat_s': [0.45, 0.65],
    'left_hand_peak_load_bw': [None, 0.25],
    'left_hand_load_falls': [True, True],
    'landing_order_hips_hand_elbow_shoulder_head': [True, True],
    'rest_left_shoulder_below_right_m': [0.05, None],
    'rest_chest_off_up_deg': [30.0, 75.0]}


def headkick_posture_rules(m, oc=None):
    """Posture of the cage head-kick fall (2026-12-29). Targets read by eye from the owner's clip, her
    own left/right, +-0.05 s and +-15 deg: hips sink with the trunk near upright; she tips to her LEFT
    as she sits, never forward; the left hand touches without holding her up; elbow, shoulder, head
    follow; she rests on her left side with the chest turned partly up. Returns (ok, values, limits)."""
    lim = dict(HEADKICK_POSTURE, **{k: x for k, x in (oc or {}).items() if k in HEADKICK_POSTURE})
    v = {k: m.get(k) for k in lim}
    bad = [k for k, (lo, hi) in lim.items()
           if v[k] is None or (lo is not None and v[k] < lo) or (hi is not None and v[k] > hi)]
    return not bad, v, lim


def headkick_posture(z, tk):
    """Measurements for headkick_posture_rules from a sim.npz mapping; tk = kick contact time.
    Trunk line = hip midpoint to shoulder midpoint, split into forward pitch and left lean in the
    pelvis heading (horizontal part of her left axis)."""
    dt, W = float(z['dt']), float(z['mass']) * 9.81
    bn, gn = [str(n) for n in z['body_names']], [str(n) for n in z['geom_names']]
    X, Q, C = z['xpos'], z['xquat'], z['contacts']
    n, k0 = len(X), int(round(tk / dt))
    P = lambda b: X[:, bn.index(b)]                      # noqa: E731

    def axis(b, j):                                      # world direction of a body's local axis j
        w, x, y, zz = Q[:, bn.index(b)].T
        return np.stack([[1 - 2 * (y * y + zz * zz), 2 * (x * y + w * zz), 2 * (x * zz - w * y)],
                         [2 * (x * y - w * zz), 1 - 2 * (x * x + zz * zz), 2 * (y * zz + w * x)]][j], 1)
    left = axis('pelvis', 0) * [1.0, 1.0, 0.0]
    left /= np.linalg.norm(left, axis=1, keepdims=True) + 1e-9
    fwd = np.stack([left[:, 1], -left[:, 0], 0 * left[:, 0]], 1)
    u = 0.5 * (P('upper_arm_L') + P('upper_arm_R')) - 0.5 * (P('thigh_L') + P('thigh_R'))
    pitch = np.degrees(np.arctan2((u * fwd).sum(1), u[:, 2]))
    lean = np.degrees(np.arctan2((u * left).sum(1), u[:, 2]))
    cv = gn.index('canvas')
    step, on = C[:, 0].astype(int), np.where(C[:, 1] == cv, C[:, 2], C[:, 1]).astype(int)
    mat = (C[:, 1] == cv) | (C[:, 2] == cv)

    def load(*names):
        k = mat & np.isin(on, [gn.index('g_' + x) for x in names if 'g_' + x in gn])
        out = np.zeros(n)
        np.add.at(out, step[k], C[k, 4])
        return out / W

    def first(f, *names):
        i = np.nonzero(load(*names)[k0:] > f)[0]
        return round(float(i[0] * dt), 3) if len(i) else None
    def low(b, h):
        # joint centre within arm / shoulder thickness of the mat. Contact alone cannot tell the two
        # apart: the upper-arm capsule touches with its elbow end first
        i = np.nonzero(P(b)[k0:, 2] < h)[0]
        return round(float(i[0] * dt), 3) if len(i) else None
    t_ = {'hips': first(0.05, 'pelvis', 'thigh_L', 'thigh_R'), 'hand': first(0.0, 'hand_L'),
          'elbow': low('forearm_L', 0.08), 'shoulder': low('upper_arm_L', 0.12), 'head': first(0.0, 'head')}
    m = {'times': t_}
    seq = [t_[k] for k in ('hips', 'hand', 'elbow', 'shoulder', 'head')]
    # contacts closer than 20 ms count as together (the clip is 30 fps)
    m['landing_order_hips_hand_elbow_shoulder_head'] = None not in seq and all(b >= a - 0.02 for a, b in zip(seq, seq[1:]))
    if t_['hips'] is not None:
        ih = k0 + int(t_['hips'] / dt)
        m['forward_pitch_until_hips_down_deg'] = round(float(pitch[k0:ih + 1].max()), 1)
        m['left_lean_at_hips_down_deg'] = round(float(lean[ih]), 1)
    m['left_hand_on_mat_s'] = t_['hand']
    if t_['hand'] is not None:
        a = k0 + int(t_['hand'] / dt)
        # averaged over one clip frame (33 ms): support, not the 1-2 step spike of a hand landing
        nk = max(1, int(round(0.033 / dt)))
        w = np.convolve(load('hand_L'), np.ones(nk) / nk, 'same')[a:a + int(0.25 / dt)]
        m['left_hand_peak_load_bw'] = round(float(w.max()), 3)
        m['left_hand_load_falls'] = bool(w[len(w) // 2:].mean() <= w[:len(w) // 2].mean())
    m['rest_left_shoulder_below_right_m'] = round(float(P('upper_arm_R')[-1, 2] - P('upper_arm_L')[-1, 2]), 3)
    m['rest_chest_off_up_deg'] = round(float(np.degrees(np.arccos(np.clip(-axis('chest', 1)[-1, 2], -1, 1)))), 1)
    m['trace'] = {round(s_, 2): (round(float(pitch[min(n - 1, k0 + int(s_ / dt))])), round(float(lean[min(n - 1, k0 + int(s_ / dt))])))
                  for s_ in (0.0, 0.2, 0.35, 0.45, 0.55, 0.65, 0.78, 0.85)}
    return m


def standing_ko_rules(m, oc=None):
    """Outcome standing_ko_fold_back (2026-12-27): the owner's boxing clip read as rules S1-S5
    (presets/archetypes/standing_ko_fold_back.yaml). Seconds from punch contact. Clip: folded by
    ~0.8, knees give ~2.55, hips down ~3.05, back down ~3.2 (+-0.05, back +-0.1); the bands around
    them are set by eye. Returns (ok, values, limits)."""
    oc = oc or {}
    lim = {'single_strike': [True, True], 'no_friction_slide': [True, True],
           'folded_tilt_deg': [45.0, 95.0],            # chest from upright, 1.0-1.7 s after contact, min
           'pelvis_drop_while_out_m': [None, 0.08],    # still on her feet until the knees give
           'foot_travel_while_out_m': [None, 0.10],    # no step
           'hands_below_shoulders_while_out': [True, True],
           'contact_to_hips_down_s': [2.85, 3.25], 'contact_to_back_down_s': [3.0, 3.45],
           'fell_backward_m': [0.10, None], 'supine_end': [True, True]}
    lim.update({k: v for k, v in oc.items() if k in lim})
    v = {k: m.get(k) for k in lim}
    ok = all(v[k] is not None and (lo is None or v[k] >= lo) and (hi is None or v[k] <= hi)
             for k, (lo, hi) in lim.items())
    return bool(ok), v, lim


def standing_ko_teeter_rules(m, oc=None):
    """Outcome standing_ko_teeter_back (owner 2026-12-28: "knees don't buckle like that, she teeters
    down. add a follow-up shot"): the standing rules above, but the knees keep their bend until the
    hips land, and exactly one follow-up lands after her head is down. Limits by eye."""
    ok, v, lim = standing_ko_rules(dict(m, single_strike=True), oc)
    v.pop('single_strike'), lim.pop('single_strike')
    extra = {'knee_flex_until_hips_down_deg': [None, 45.0], 'one_follow_up': [True, True],
             'follow_up_after_head_down_s': [0.3, 0.9]}
    extra.update({k: x for k, x in (oc or {}).items() if k in extra})
    for k, (lo, hi) in extra.items():
        v[k] = m.get(k)
        ok = ok and v[k] is not None and (lo is None or v[k] >= lo) and (hi is None or v[k] <= hi)
    return bool(ok), v, dict(lim, **extra)


def check(sim_path, lock):
    z = np.load(sim_path, allow_pickle=False)
    t, dt = z['t'], float(z['dt'])
    gn = [str(n) for n in z['geom_names']]
    bn = [str(n) for n in z['body_names']]
    W = float(z['mass']) * 9.81
    t_ko = float(z['t_ko'])
    C = z['contacts']                       # step, geom1, geom2, dist, normal force
    cs, g1, g2, cd, cf, slip = (C[:, 0].astype(int), C[:, 1].astype(int), C[:, 2].astype(int),
                                C[:, 3], C[:, 4], C[:, 5])
    is_rope = _mask(gn, lambda n: n.startswith('rope'))
    is_body = _mask(gn, lambda n: n.startswith('g_'))
    is_canvas = _mask(gn, lambda n: n == 'canvas')
    rep = {'checks': [], 'metrics': {}}

    def add(gate, name, ok, value, limit, note=''):
        rep['checks'].append({'gate': gate, 'name': name, 'pass': bool(ok), 'value': value,
                              'limit': limit, 'note': note})

    # 1. sim sanity -------------------------------------------------------------------------
    add(1, 'finite_and_no_solver_warning', bool(z['ok']), bool(z['ok']), True)
    q = z['qpos'][:, z['joint_qadr']]
    ov = np.degrees(np.maximum(z['joint_range'][:, 0] - q, q - z['joint_range'][:, 1]))
    over = ov.max()
    wj = str(z['joint_names'][ov.max(axis=0).argmax()])
    add(1, 'joint_limit_overshoot_deg', over <= TH['limit_overshoot_deg'], round(float(over), 2),
        TH['limit_overshoot_deg'], f'worst joint {wj} at t={t[ov.max(axis=1).argmax()]:.2f}')

    qd = z['qvel'][:, z['joint_dadr']]
    w = max(1, int(TH['spike_window_s'] / dt))
    dv = np.abs(qd[w:] - qd[:-w]).max(axis=1)
    excused = np.zeros(len(t), bool)                 # a contact or the strike nearby explains it
    cw = int(TH['spike_contact_window_s'] / dt)
    load = np.zeros(len(t))                          # impacts = fast changes in total load
    np.add.at(load, cs, cf)
    hard = np.nonzero(np.abs(load[cw:] - load[:-cw]) > 0.25 * W)[0] + cw
    for s in np.concatenate([hard, np.nonzero(z['struck'])[0]]).astype(int):
        excused[max(0, s - cw):s + cw + w] = True
    bad = (dv > TH['spike_rad_s']) & ~excused[w:]
    add(1, 'unexplained_velocity_spikes', not bad.any(), int(bad.sum()), 0,
        f'max change {dv.max():.1f} rad/s per {TH["spike_window_s"] * 1000:.0f} ms')

    a = np.linalg.norm(z['assist'][:, :3], axis=1) / W
    cap = lock['motion'].get('assist_cap', 0.15)
    post = t >= t_ko if t_ko >= 0 else np.zeros(len(t), bool)
    ev_ = json.loads(str(z['events'])) if 'events' in z else {}
    if 'recovered' in ev_:                    # consciousness came back (flash / scripted driver)
        post &= t < ev_['recovered']
    add(1, 'root_assist_within_cap', a.max() <= cap * TH['assist_slack'], round(float(a.max()), 3), cap,
        f'mean {a[~post].mean():.3f} of body weight before the KO')
    cons_ = (lock.get('controller') or {}).get('consciousness') or {}
    if cons_.get('assist', 'cut' if cons_.get('driver', 'strike') == 'strike' else 'scale') == 'scale' and 'L' in z:
        lim = cap * TH['assist_slack'] * z['L'] + 1e-6         # balance returns with consciousness
        add(1, 'root_assist_scaled_by_L', not (a[post] > lim[post]).any(),
            round(float((a[post] - lim[post]).max()) if post.any() else 0, 4), 0)
    else:
        add(1, 'root_assist_zero_after_ko', not a[post].any(), round(float(a[post].max()) if post.any() else 0, 4), 0)

    # contacts between body and ropes / canvas
    b_rope = (is_rope[g1] & is_body[g2]) | (is_rope[g2] & is_body[g1])
    b_can = (is_canvas[g1] & is_body[g2]) | (is_canvas[g2] & is_body[g1])
    torso = _mask(gn, lambda n: n in ('g_chest', 'g_spine', 'g_pelvis', 'g_upper_arm_L',
                                      'g_upper_arm_R', 'g_forearm_L', 'g_forearm_R', 'g_neck'))
    t_rope = b_rope & (torso[g1] | torso[g2]) & (cf > 1.0)
    chest_z = z['xpos'][:, bn.index('chest'), 2]
    # 'propped' means held up by the ropes: chest still well off the canvas while in contact
    prop_h = (lock.get('outcome') or {}).get('propped_min_chest_z', 0.55)
    rope_steps = np.unique(cs[t_rope])
    rope_time = len(rope_steps) * dt
    propped_time = int((chest_z[rope_steps] > prop_h).sum()) * dt if len(rope_steps) else 0.0
    pelvis_z = z['xpos'][:, bn.index('pelvis'), 2]
    oc = lock.get('outcome') or {}
    if oc.get('name') == 'propped_then_down':
        ok = propped_time >= oc['rope_contact_min_s'] and pelvis_z[-1] <= oc['final_pelvis_max_z']
        add(1, 'outcome_propped_then_down', ok,
            {'rope_contact_s': round(propped_time, 2), 'final_pelvis_z': round(float(pelvis_z[-1]), 3)},
            {'rope_contact_s': oc['rope_contact_min_s'], 'final_pelvis_z': oc['final_pelvis_max_z']})

    if oc.get('name') == 'stagger_recover':
        # stagger and recover (concept E, 2026-12-04): she never goes down and ends on her feet
        import json as _json
        add(1, 'outcome_stagger_recover', *stagger_recover(_json.loads(str(z['events'])), pelvis_z, oc))

    if oc.get('name') == 'stiff_back_escalate':
        import json as _json
        ev = _json.loads(str(z['events']))
        hgi = gn.index('g_head')
        hm = b_can & ((g1 == hgi) | (g2 == hgi)) & (cf > 0.05 * W)
        hsteps = np.unique(cs[hm])
        # a bounce = the head leaving the canvas and striking it again hard (> half body weight);
        # resting back down after the core curls is not a bounce
        hload = np.zeros(len(t))
        np.add.at(hload, cs[hm], cf[hm])
        episodes = 0
        if len(hsteps):
            cuts = np.nonzero(np.diff(hsteps) > int(0.04 / dt))[0]
            for seg in np.split(hsteps, cuts + 1):
                episodes += int(hload[seg].max() > 0.5 * W)
        head_p = z['xpos'][:, bn.index('head')]
        ik0 = int(t_ko / dt)
        ih = int(ev['head_impact'] / dt) if 'head_impact' in ev else None
        jn = [str(n) for n in z['joint_names']]
        knee = np.degrees(q[:, [jn.index('shin_L_flex'), jn.index('shin_R_flex')]])
        tone_m = z['tone'].mean(axis=1)
        hip = np.degrees(q[:, [jn.index('thigh_L_flex'), jn.index('thigh_R_flex')]])

        def axes(i, body):
            w, x, y, zz = z['xquat'][i, bn.index(body)]
            up = np.array([2 * (x * zz + y * w), 2 * (y * zz - x * w), 1 - 2 * (x * x + y * y)])
            back = np.array([2 * (x * y - zz * w), 1 - 2 * (x * x + zz * zz), 2 * (y * zz + x * w)])
            return up, -back                     # body up axis, body front axis (world)
        i_pre = (ih - 10) if ih else len(t) - 1
        up_pre, _ = axes(i_pre, 'chest')
        _, front_end = axes(len(t) - 1, 'chest')
        val = {'head_impact_t_after_ko': round(ev['head_impact'] - t_ko, 2) if ih else None,
               'backward_travel_m': round(float(head_p[-1, 1] - head_p[ik0, 1]), 2),
               'max_knee_flex_before_impact_deg': round(float(knee[ik0 + int(0.3 / dt):ih].max()), 1) if ih else None,
               'head_bounces': max(0, episodes - 1),
               'tone_before_impact': round(float(tone_m[ih - 25:ih].mean()), 2) if ih else None,
               'tone_after_impact': round(float(tone_m[ih + 60:ih + 200].mean()), 2) if ih else None,
               'final_chest_z': round(float(z['xpos'][-1, bn.index('chest'), 2]), 2),
               # a statue topple: hips stay extended, the trunk tips toward +y (her back),
               # and she comes to rest face-up
               'max_hip_flex_before_impact_deg': round(float(hip[ik0 + int(0.3 / dt):ih].max()), 1) if ih else None,
               'trunk_tips_backward': round(float(up_pre[1]), 2),
               'face_up_at_rest': round(float(front_end[2]), 2)}
        lim = {'backward_travel_m': oc.get('min_backward_m', 0.8),
               'max_knee_flex_before_impact_deg': oc.get('max_knee_flex_deg', 30),
               'head_bounces': 1, 'final_chest_z': 0.35, 'max_hip_flex_before_impact_deg': 35,
               'trunk_tips_backward': 0.5, 'face_up_at_rest': 0.5}
        ok = (ih is not None and val['backward_travel_m'] >= lim['backward_travel_m']
              and val['max_knee_flex_before_impact_deg'] <= lim['max_knee_flex_before_impact_deg']
              and val['head_bounces'] <= 1 and val['tone_after_impact'] > val['tone_before_impact']
              and val['final_chest_z'] <= lim['final_chest_z']
              and val['max_hip_flex_before_impact_deg'] <= lim['max_hip_flex_before_impact_deg']
              and val['trunk_tips_backward'] >= lim['trunk_tips_backward']
              and val['face_up_at_rest'] >= lim['face_up_at_rest'])
        add(1, 'outcome_stiff_back_escalate', ok, val, lim)
        if ih:
            # legs were bent in the stance at the KO instant; 'stiff' is judged once the
            # extensor tone has had 0.3 s to straighten them
            rep['metrics']['head_rebound_height_m'] = round(float(
                head_p[ih + 5:ih + 150, 2].max() - head_p[ih:ih + 15, 2].min()), 3)
            # peak head speed over the 60 ms before the event (the event fires on force, a few
            # ms after first touch, by which time the head has already slowed)
            hv = np.linalg.norm(np.diff(head_p[max(0, ih - 30):ih + 1], axis=0), axis=1) / dt
            rep['metrics']['head_impact_speed_m_s'] = round(float(hv.max()), 2)

    if oc.get('name') == 'teeter_back_gnp':
        import json as _json
        ev = _json.loads(str(z['events']))
        jn = [str(n) for n in z['joint_names']]
        tone_m = z['tone'].mean(axis=1)
        need = ('head_impact', 'followup_1')
        val = {'events_in_order': all(k in ev for k in need) and t_ko < ev.get('head_impact', -1) < ev.get('followup_1', -1)}
        if val['events_in_order']:
            ih, i_f = int(ev['head_impact'] / dt), int(ev['followup_1'] / dt)
            ik0 = int(t_ko / dt)

            def R(i, body):
                w, x, y, zz = z['xquat'][i, bn.index(body)]
                return np.array([[1 - 2 * (y * y + zz * zz), 2 * (x * y - zz * w), 2 * (x * zz + y * w)],
                                 [2 * (x * y + zz * w), 1 - 2 * (x * x + zz * zz), 2 * (y * zz - x * w)],
                                 [2 * (x * zz - y * w), 2 * (y * zz + x * w), 1 - 2 * (x * x + y * y)]])
            el = np.degrees(q[:, [jn.index('forearm_L_flex'), jn.index('forearm_R_flex')]])
            wr = np.degrees(q[:, [jn.index('hand_L_flex'), jn.index('hand_R_flex')]])
            sp = np.degrees(q[:, jn.index('spine_flex')] + q[:, jn.index('chest_flex')])
            mid = (ik0 + ih) // 2
            Rp = R(len(t) - 1, 'pelvis')                    # ankles crossed, judged in HER frame
            fl = Rp.T @ (z['xpos'][-1, bn.index('foot_L')] - z['xpos'][-1, bn.index('pelvis')])
            fr_ = Rp.T @ (z['xpos'][-1, bn.index('foot_R')] - z['xpos'][-1, bn.index('pelvis')])
            i_c = min(i_f + int(1.5 / dt), len(t) - 1)
            Rc = R(i_c, 'pelvis')
            flc = Rc.T @ (z['xpos'][i_c, bn.index('foot_L')] - z['xpos'][i_c, bn.index('pelvis')])
            frc = Rc.T @ (z['xpos'][i_c, bn.index('foot_R')] - z['xpos'][i_c, bn.index('pelvis')])
            val.update({
                'standing_elbow_asymmetry_deg': round(float(el[mid, 1] - el[mid, 0]), 1),
                'standing_wrist_flex_deg': round(float(wr[mid].mean()), 1),
                'standing_trunk_slump_deg': round(float(sp[mid]), 1),
                'trunk_tips_backward': round(float(R(ih - 10, 'chest')[1, 2]), 2),
                'tone_standing': round(float(tone_m[mid]), 2),
                'tone_after_head_impact': round(float(tone_m[ih + 150:i_f - 10].mean()), 2),
                'tone_after_followup': round(float(tone_m[i_f + 100:i_f + 600].mean()), 2),
                'ankle_gap_after_followup_m': round(float(flc[0] - frc[0]), 3),   # <= 0 means crossed
                'face_up_at_rest': round(float(-R(len(t) - 1, 'chest')[2, 1]), 2),
                'max_foot_height_after_followup_m': round(float(z['xpos'][i_f:, [bn.index('foot_L'), bn.index('foot_R')], 2].max()), 2),
            })
            ok = (val['standing_elbow_asymmetry_deg'] >= 15 and val['standing_wrist_flex_deg'] >= 15
                  and 8 <= val['standing_trunk_slump_deg'] <= 30 and val['trunk_tips_backward'] >= 0.3
                  and val['tone_standing'] < val['tone_after_head_impact'] < val['tone_after_followup']
                  and val['ankle_gap_after_followup_m'] <= 0.02 and val['face_up_at_rest'] >= 0.5
                  and val['max_foot_height_after_followup_m'] <= 0.30)
        else:
            ok = False
        add(1, 'outcome_teeter_back_gnp', ok, val,
            {'standing_elbow_asymmetry_deg': '>=15', 'standing_wrist_flex_deg': '>=15',
             'standing_trunk_slump_deg': '8..30 (slight)', 'trunk_tips_backward': '>=0.3',
             'tone': 'standing < after head impact < after follow-up',
             'ankle_gap_after_followup_m': '<=0.02 (crossed)', 'max_foot_height_after_followup_m': '<=0.30', 'face_up_at_rest': '>=0.5'})

    if oc.get('name') == 'cage_buckle_sit_topple':
        ev = json.loads(str(z['events']))
        jn = [str(n) for n in z['joint_names']]
        is_cage = _mask(gn, lambda n: n == 'cage')
        mm = {'events_in_order': t_ko >= 0 and 'down' in ev and 'straight' in ev and t_ko < ev['down'] < ev['straight']}
        if mm['events_in_order']:
            ik0, idn, ist = int(t_ko / dt), int(ev['down'] / dt), int(ev['straight'] / dt)
            knee = np.degrees(q[:, [jn.index('shin_L_flex'), jn.index('shin_R_flex')]]).mean(axis=1)
            hip = np.degrees(q[:, [jn.index('thigh_L_flex'), jn.index('thigh_R_flex')]]).mean(axis=1)
            pz = z['xpos'][:, bn.index('pelvis'), 2]
            ib = ik0 + int(np.argmax(knee[ik0:] > knee[ik0] + 15.0))     # buckle onset (R1)
            i20 = ik0 + int(np.argmax(pz[ik0:] < pz[ik0] - 0.2))        # pelvis 20 cm down (R2)
            fx = z['xpos'][ik0:idn + 1][:, [bn.index('foot_L'), bn.index('foot_R')], :2]
            w, x, y, zz = z['xquat'][idn, bn.index('chest')]
            up_dn = 1 - 2 * (x * x + y * y)
            w, x, y, zz = z['xquat'][-1, bn.index('chest')]
            up_end = 1 - 2 * (x * x + y * y)
            b_cage = (is_cage[g1] & is_body[g2]) | (is_cage[g2] & is_body[g1])
            cc = cs[b_cage & torso[np.where(is_cage[g1], g2, g1)] & (cf > 0.02 * W)]
            hands = _mask(gn, lambda n: n in ('g_hand_L', 'g_hand_R'))
            hm = b_can & (hands[g1] | hands[g2])
            hl = np.zeros(len(t))
            np.add.at(hl, cs[hm], cf[hm])
            i_end = min(ist + int(1.5 / dt), len(t) - 1)
            # R6 hands raised toward the face: measured along her trunk's up axis, not world z
            # (lying on her back a hand resting on her hip is above the shoulder in world z)
            qc = z['xquat'][:, bn.index('chest')]
            upv = np.stack([2 * (qc[:, 1] * qc[:, 3] + qc[:, 2] * qc[:, 0]), 2 * (qc[:, 2] * qc[:, 3] - qc[:, 1] * qc[:, 0]),
                            1 - 2 * (qc[:, 1] ** 2 + qc[:, 2] ** 2)], 1)
            hp = z['xpos'][:, [bn.index('hand_L'), bn.index('hand_R')]]
            sp = z['xpos'][:, [bn.index('upper_arm_L'), bn.index('upper_arm_R')]]
            hz = np.einsum('tkc,tc->tk', hp - sp, upv)
            sz = np.zeros_like(hz)
            i6 = ik0 + int(0.2 / dt)
            fy = -float(lock['arena'].get('rope_distance', 0.0))
            mm.update({
                'buckle_delay_s': round(float((ib - ik0) * dt), 3),
                'knee_minus_hip_gain_deg': round(float((knee[i20] - knee[ik0]) - (hip[i20] - hip[ik0])), 1),
                'foot_travel_during_buckle_m': round(float(np.linalg.norm(fx - fx[0], axis=2).max()), 3),
                'trunk_tilt_at_down_deg': round(float(np.degrees(np.arccos(np.clip(up_dn, -1, 1)))), 1),
                'cage_contact_before_followup': bool(len(cc) and cc.min() < ist),
                # sustained load (100 ms mean): a landing hand's one-step impact spike is not a brace
                'hand_post_max_bw': round(float(np.convolve(hl, np.ones(max(1, int(0.1 / dt))) / max(1, int(0.1 / dt)),
                                                            'same')[idn:i_end].max() / W), 3),
                'hand_above_shoulder_s': round(float(((hz[i6:] > sz[i6:] + 0.10).any(axis=1)).sum() * dt), 3),
                'trunk_recline_end_up_z': round(float(up_end), 2),
                'hips_slide_out_m': round(float(abs(z['xpos'][-1, bn.index('pelvis'), 1] - fy)
                                                - abs(z['xpos'][ist, bn.index('pelvis'), 1] - fy)), 3)})
            # R3 (head lags the trunk): reported, not gated
            hd = z['xpos'][:, bn.index('head')] - z['xpos'][:, bn.index('chest')]
            rep['metrics']['head_chest_offset_change_after_ko_m'] = round(float(np.linalg.norm(hd[ik0 + int(0.15 / dt)] - hd[ik0])), 3)
        add(1, 'outcome_cage_buckle_sit_topple', *cage_rules(mm, oc))

    if oc.get('name') == 'cage_headkick_fence':
        ev = json.loads(str(z['events']))
        jn = [str(n) for n in z['joint_names']]
        sl = json.loads(str(z['strikes'])) if 'strikes' in z else []
        is_cage = _mask(gn, lambda n: n == 'cage')
        mm = {'single_strike': len(sl) == 1, 'no_friction_slide': not (lock.get('sim') or {}).get('slide')}
        if sl:
            tk = float(sl[0]['t'])
            ik = int(round(tk / dt))
            later = np.arange(len(t)) >= ik

            def first_canvas(names, frac):
                ids = _mask(gn, lambda n: n in names)
                mk = b_can & (ids[g1] | ids[g2]) & (cf > frac * W)
                s_ = cs[mk]
                s_ = s_[s_ >= ik]
                return round(float(s_.min() * dt - tk), 3) if len(s_) else None
            qc = z['xquat'][:, bn.index('chest')]
            upz = 1 - 2 * (qc[:, 1] ** 2 + qc[:, 2] ** 2)
            chz = z['xpos'][:, bn.index('chest'), 2]
            ly = np.nonzero((upz < 0.5) & (chz < 0.3) & later)[0]       # trunk >= 60 deg over, chest low
            pz = z['xpos'][:, bn.index('pelvis'), 2]
            dr = np.nonzero((pz < pz[ik] - 0.10) & later)[0]
            b_cage = (is_cage[g1] & is_body[g2]) | (is_cage[g2] & is_body[g1])
            cc = cs[b_cage & torso[np.where(is_cage[g1], g2, g1)] & (cf > 0.02 * W)]
            kn = np.degrees(q[-1, [jn.index('shin_L_flex'), jn.index('shin_R_flex')]]).mean()
            mm.update({'contact_to_seated_s': first_canvas(('g_pelvis',), 0.05),
                       'contact_to_lying_s': round(float(ly[0] * dt - tk), 3) if len(ly) else None,
                       'upright_beat_s': round(float(dr[0] * dt - tk), 3) if len(dr) else None,
                       'fence_contact_before_lying': bool(len(cc) and len(ly) and cc.min() < ly[0]),
                       'knees_bent_end_deg': round(float(kn), 1)})
            rep['metrics']['contact_to_hand_on_mat_s'] = first_canvas(('g_hand_L', 'g_hand_R'), 0.0)   # K4, not gated
            rep['metrics']['contact_to_head_on_mat_s'] = round(ev['head_impact'] - tk, 3) if 'head_impact' in ev else None
        add(1, 'outcome_cage_headkick_fence', *headkick_fence_rules(mm, oc))
        pm = headkick_posture(z, tk) if sl else {}
        rep['metrics']['headkick_landing_times_s'] = pm.get('times')
        rep['metrics']['headkick_trunk_pitch_leanleft_deg'] = pm.get('trace')
        add(1, 'posture_cage_headkick_fence', *headkick_posture_rules(pm, oc))

    if oc.get('name') in ('standing_ko_fold_back', 'standing_ko_teeter_back'):
        sl = json.loads(str(z['strikes'])) if 'strikes' in z else []
        mm = {'single_strike': len(sl) == 1, 'no_friction_slide': not (lock.get('sim') or {}).get('slide')}
        if sl:
            tk = float(sl[0]['t'])
            at = lambda u: min(len(t) - 1, int(round((tk + u) / dt)))   # noqa: E731
            X_ = z['xpos']
            pos = lambda n: X_[:, bn.index(n)]                          # noqa: E731
            qc = z['xquat'][:, bn.index('chest')]
            upz = 1 - 2 * (qc[:, 1] ** 2 + qc[:, 2] ** 2)
            back_z = 2 * (qc[:, 2] * qc[:, 3] + qc[:, 0] * qc[:, 1])    # chest's own back axis (+y), world z

            def first_down(names):
                ids = _mask(gn, lambda n: n in names)
                s_ = cs[b_can & (ids[g1] | ids[g2]) & (cf > 0.05 * W)]
                s_ = s_[s_ >= at(0)]
                return round(float(s_.min() * dt - tk), 3) if len(s_) else None
            out = slice(at(0.8), at(2.45))
            feet = max(float(np.linalg.norm(pos(f)[out, :2] - pos(f)[at(0.8), :2], axis=1).max())
                       for f in ('foot_L', 'foot_R'))
            hands = max(float((pos('hand_' + s_)[at(1.0):at(2.45), 2] - pos('upper_arm_' + s_)[at(1.0):at(2.45), 2]).max())
                        for s_ in 'LR')
            mm.update({
                'folded_tilt_deg': round(float(np.degrees(np.arccos(np.clip(upz[at(1.0):at(1.7)], -1, 1))).min()), 1),
                'pelvis_drop_while_out_m': round(float(pos('pelvis')[at(0), 2] - pos('pelvis')[out, 2].min()), 3),
                'foot_travel_while_out_m': round(feet, 3),
                'hands_below_shoulders_while_out': hands < 0.0,
                'contact_to_hips_down_s': first_down(('g_pelvis', 'g_thigh_L', 'g_thigh_R')),
                'contact_to_back_down_s': first_down(('g_chest', 'g_spine', 'g_upper_arm_L', 'g_upper_arm_R')),
                'fell_backward_m': round(float(pos('chest')[-1, 1] - pos('chest')[at(0), 1]), 3),   # she faces -y
                'supine_end': bool(back_z[-1] < -0.7)})
            if oc['name'] == 'standing_ko_teeter_back':
                hips = mm['contact_to_hips_down_s']
                kn = [list(z['joint_names']).index(f'shin_{s_}_flex') for s_ in 'LR']
                fu = [s_ for s_ in sl[1:] if ev_.get('head_impact') is not None]
                mm.update({
                    'knee_flex_until_hips_down_deg': None if hips is None else
                    round(float(np.degrees(q[at(1.0):at(hips)][:, kn]).max()), 1),
                    'one_follow_up': len(sl) == 2,
                    'follow_up_after_head_down_s': round(float(fu[0]['t']) - ev_['head_impact'], 3) if fu else None})
        fn_ = standing_ko_rules if oc['name'] == 'standing_ko_fold_back' else standing_ko_teeter_rules
        add(1, 'outcome_' + oc['name'], *fn_(mm, oc))

    # the owner's beat sheet for this take, when there is one (takes/beats/<take>.yaml or the
    # take's `sheet:` key): checked in addition to any archetype outcome (2026-11-17)
    sheet_ = oc.get('sheet') if oc.get('name') == 'beats' else None
    if sheet_ is None and lock.get('take'):
        import yaml as _yaml
        from .. import manifest as _mf
        sp_ = lock.get('sheet') or os.path.join(_mf.ROOT, 'takes', 'beats', lock['take'] + '.yaml')
        sp_ = sp_ if os.path.isabs(sp_) else os.path.join(_mf.ROOT, sp_)
        if os.path.exists(sp_):
            sheet_ = _yaml.safe_load(open(sp_))
    if sheet_ is not None:
        from ..beats import check as bcheck
        from ..beats.trace import Trace
        brep = bcheck.check(Trace.load(sim_path), sheet_)
        rep['beats'] = brep
        n = brep['summary']
        add(1, 'beats', brep['pass'], n, {'fail': 0},
            '; '.join(f"{r['beat']} {r['lever']}{'/' + r['side'] if r['side'] else ''}: {r['value']} (want {r['want']})"
                      for r in brep['rows'] if r['pass'] is False)[:900])
        add(1, 'beat_sheet_approved_by_owner', brep['approved'], brep['approved'], True,
            'set approved: true in the beat sheet once the owner has read it')

    # 2. motion quality ---------------------------------------------------------------------
    pen_rope = -cd[b_rope].min() * 1000 if b_rope.any() else 0.0
    pen_can, pen_flesh = canvas_penetration(gn, g1, g2, cd)
    b_self = is_body[g1] & is_body[g2]
    pen_self = -cd[b_self].min() * 1000 if b_self.any() else 0.0
    add(2, 'sim_penetration_rope_mm', pen_rope <= TH['sim_penetration_mm'], round(float(pen_rope), 1),
        TH['sim_penetration_mm'])
    add(2, 'sim_penetration_canvas_mm', pen_can <= TH['sim_penetration_mm'], round(float(pen_can), 1),
        TH['sim_penetration_mm'], 'bony segments (head, neck, forearms, hands, shins, feet)')
    add(2, 'sim_penetration_canvas_flesh_mm', pen_flesh <= TH['flesh_penetration_mm'], round(float(pen_flesh), 1),
        TH['flesh_penetration_mm'], 'pelvis, trunk, thighs, upper arms: tissue compression, drawn by the flattening deformer')
    add(2, 'sim_penetration_self_mm', pen_self <= TH['self_penetration_mm'], round(float(pen_self), 1),
        TH['self_penetration_mm'])

    slide, slide_note = 0.0, ''
    for f in ('foot_L', 'foot_R'):         # integrate sole slip speed while the foot is loaded
        g = gn.index('g_' + f)
        m = b_can & ((g1 == g) | (g2 == g))
        load = np.zeros(len(t))
        np.add.at(load, cs[m], cf[m])
        sp = np.zeros(len(t))
        cnt = np.zeros(len(t))
        np.add.at(sp, cs[m], slip[m])
        np.add.at(cnt, cs[m], 1)
        sp = sp / np.maximum(cnt, 1)
        planted = (load > TH['planted_load_frac'] * W) & ~post
        sl = float((sp * planted).sum() * dt)
        if sl > slide:
            slide, slide_note = sl, f'{f}, planted {planted.sum() * dt:.2f} s'
    add(2, 'foot_slide_while_planted_m', slide <= TH['foot_slide_m'], round(slide, 3), TH['foot_slide_m'], slide_note)

    # jitter: joint-angle content above 12 Hz, outside +-0.2 s of contacts/strike. Authored
    # tremor (5-9.5 Hz) is reported separately, never counted as jitter (2026-11-17: the old
    # 0.1 s moving-average residual passed ~77% of an 8 Hz tremor and failed tremor takes)
    jit = jitter_rms(q, dt, excused)
    add(2, 'jitter_deg_rms', jit <= TH['jitter_deg_rms'], round(jit, 3), TH['jitter_deg_rms'])
    rep['metrics']['tremor_band_deg_rms_max'] = round(band_rms(q, dt, excused, 5.0, 9.5), 3)

    for n in ('render_mesh_penetration', 'hair_cloth_stability', 'framing', 'occlusion'):
        rep['checks'].append({'gate': 3, 'name': n, 'pass': None, 'note': 'todo: not implemented'})

    # metrics for humans and for footage comparison later
    head = z['xpos'][:, bn.index('head')]
    hg = gn.index('g_head')
    hc = cs[b_can & ((g1 == hg) | (g2 == hg))]
    first_can = cs[b_can & ~(_mask(gn, lambda n: 'foot' in n)[g1] | _mask(gn, lambda n: 'foot' in n)[g2])]
    v = z['qvel'][:, :3]
    ik = int(t_ko / dt) if t_ko >= 0 else 0
    speed = np.linalg.norm(z['qvel'][:, :6], axis=1)
    rest = np.nonzero(speed > 0.15)[0]
    rep['metrics'].update({
        't_ko': round(t_ko, 3),
        'pelvis_velocity_at_ko': [round(float(x), 2) for x in v[ik]],
        'fall_azimuth_deg_from_forward': round(float(np.degrees(np.arctan2(
            -(head[-1, 0] - head[ik, 0]), -(head[-1, 1] - head[ik, 1])))), 1),
        'time_to_first_non_foot_canvas_contact': round(float((first_can.min() - ik) * dt), 2) if len(first_can) else None,
        'time_to_head_canvas_contact': round(float((hc.min() - ik) * dt), 2) if len(hc) else None,
        'time_to_rest': round(float((rest.max() - ik) * dt), 2) if len(rest) else 0.0,
        'torso_on_ropes_s': round(rope_time, 2),
        'propped_on_ropes_s': round(propped_time, 2),
        'max_rope_deflection_m': round(float(np.abs(z['rope'][:, :, 1] - z['rope'][0, :, 1]).max()), 3) if z['rope'].shape[1] else 0.0,
        'final_pelvis': [round(float(x), 2) for x in z['xpos'][-1, bn.index('pelvis')]],
        'final_head': [round(float(x), 2) for x in head[-1]],
        'validated_against_footage': False,
    })
    rep['pass'] = all(c['pass'] for c in rep['checks'] if c['pass'] is not None)
    return rep


def show(rep):
    if rep.get('beats'):
        from ..beats import check as bcheck
        bcheck.show(rep['beats'])
    for c in rep['checks']:
        s = 'todo' if c['pass'] is None else 'PASS' if c['pass'] else 'FAIL'
        print(f"  [{s}] gate {c['gate']} {c['name']}: {c.get('value', '')} (limit {c.get('limit', '-')}) {c.get('note', '')}")
    for k, v in rep['metrics'].items():
        print(f'  {k}: {v}')
