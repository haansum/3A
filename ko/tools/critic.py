"""Automated first-pass critic for a sim.npz: rule checks distilled from the owner's past notes.

It does not replace the QA gates (ko.qa.gates, which block) or the owner's eye. It ranks variants
so only the best few get rendered and looked at. Each rule names the owner note it comes from.
Every threshold here is tuned by eye against takes the owner accepted or rejected; none is a
measured physiological value.

    python tools/critic.py SIM.npz [--t0 S] [--t1 S] [--json OUT]
    python tools/critic.py --rank DIR1/sim.npz DIR2/sim.npz ...   # best first

Score = sum of penalties (lower is better). A rule with severity 'veto' excludes the variant.
"""
import argparse
import json
import sys

import numpy as np

# (rule, severity, owner note it encodes)
RULES = {
    'prone':        ('veto', 'face visible in replays: she must not end face-down'),
    'foot_high':    ('major', '"why does the leg raise so high?" (2026-12): foot stays low while groggy'),
    'knee_high':    ('minor', 'knee draw-ups modest while groggy; heel near the canvas'),
    'arm_ceiling':  ('major', 'arms rose to the ceiling on waking (rejected): no limb held up against gravity at low L'),
    'limit_hug':    ('major', 'no hyperextension or over-twist: prefer reduced range over clipping'),
    'rattle':       ('major', 'no rattle or limit chatter'),
    'dead_gap':     ('minor', 'waking must keep living: no long frozen stretches once she comes to'),
    'lockstep':     ('minor', 'organic: left and right sides must not move in lockstep'),
    'jerky':        ('minor', 'slow groggy moves: smooth, minimum-jerk-like'),
    'plank':        ('major', 'organic falls: no stiff plank or jackknife on the way down'),
    'hips_up':      ('veto', 'no crotch/butt framing: not folded face-down with her hips in the air (d1 2026-12-04)'),
}

TH = dict(prone_fz=-0.5, foot_high_m=0.30, knee_high_m=0.50, arm_ceiling_m=0.55, arm_L=0.5,
          limit_margin_deg=2.0, limit_frac=0.10, rattle_rad_s2=400.0, dead_gap_s=2.5, dead_speed=0.15,
          lockstep_r=0.9, jerk_p95=3.5e5, plank_deg=15.0)
PEN = {'veto': 1e6, 'major': 10.0, 'minor': 3.0}


def _quat_fwd(q):
    """chest facing in world: the body's -y axis, from wxyz quaternions."""
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    return -np.stack([2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)], -1)


def _runs(mask, t, min_s):
    """[(t_start, t_end)] of True runs at least min_s long."""
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if t[j - 1] - t[i] >= min_s:
                out.append((round(float(t[i]), 2), round(float(t[j - 1]), 2)))
            i = j
        else:
            i += 1
    return out


def critique(path, t0=None, t1=None):
    z = np.load(path, allow_pickle=True)
    t = z['t']
    sel = np.ones_like(t, bool)
    if t0 is not None:
        sel &= t >= t0
    if t1 is not None:
        sel &= t <= t1
    t = t[sel]
    dt = float(z['dt'])
    bn = [str(b) for b in z['body_names']]
    jn = [str(j) for j in z['joint_names']]
    xp, xq = z['xpos'][sel], z['xquat'][sel]
    qa, da = z['joint_qadr'], z['joint_dadr']
    q = z['qpos'][sel][:, qa]
    qd = z['qvel'][sel][:, da]
    L = z['L'][sel]
    rng = z['joint_range']
    H = lambda b: xp[:, bn.index(b), 2]
    # on the canvas: chest low, or head low (d1: kneeling folded forward kept the chest at 0.36 m)
    down = (H('chest') < 0.35) | (H('head') < 0.35)
    groggy = down & (L < TH['arm_L'])
    f = []

    def add(rule, when, detail):
        f.append({'rule': rule, 'severity': RULES[rule][0], 'when': when, 'detail': detail, 'why': RULES[rule][1]})

    fz = _quat_fwd(xq[:, bn.index('chest')])[:, 2]
    r = _runs(down & (H('pelvis') > H('chest') + 0.12) & (H('head') < 0.35) & (fz < 0.0), t, 0.5)
    if r:
        add('hips_up', r, 'folded face-down, pelvis above chest')
    r = _runs(down & (fz < TH['prone_fz']), t, 0.5)
    if r:
        add('prone', r, f'chest facing z min {fz.min():+.2f}')
    for s in 'LR':
        r = _runs(down & (H(f'foot_{s}') > TH['foot_high_m']), t, 0.1)
        if r:
            add('foot_high', r, f'foot_{s} up to {H(f"foot_{s}")[down].max():.2f} m')
        r = _runs(down & (H(f'shin_{s}') > TH['knee_high_m']), t, 0.2)
        if r:
            add('knee_high', r, f'knee_{s} up to {H(f"shin_{s}")[down].max():.2f} m')
        r = _runs(groggy & (H(f'hand_{s}' if f'hand_{s}' in bn else f'forearm_{s}') > TH['arm_ceiling_m']), t, 0.3)
        if r:
            add('arm_ceiling', r, f'arm {s} held up while L < {TH["arm_L"]}')
    m = np.radians(TH['limit_margin_deg'])
    lim = rng[:, 1] > rng[:, 0]
    over = lim & (((rng[:, 0] - q) > m) | ((q - rng[:, 1]) > m))      # pushed past the joint limit
    r = _runs(over.any(1), t, 0.05)
    if r:
        add('limit_hug', r[:5], 'past limit by >2 deg: ' + ', '.join(np.array(jn)[over.any(0)]))
    acc = np.diff(qd, axis=0) / dt
    sign_flip = (np.diff(np.sign(qd), axis=0) != 0)
    chatter = (np.abs(acc) > TH['rattle_rad_s2']) & sign_flip
    k = max(int(0.1 / dt), 1)
    rate = np.convolve(chatter.sum(1).astype(float), np.ones(k), 'same')
    r = _runs(rate > 3 * k / 10, t[1:], 0.1)
    if r:
        add('rattle', r[:5], f'{len(r)} chattering stretch(es)')
    awake = down & (L > 0.05)
    speed = np.abs(qd).sum(1)
    r = _runs(awake & (speed < TH['dead_speed']), t, TH['dead_gap_s'])
    if r:
        add('dead_gap', r, f'summed joint speed < {TH["dead_speed"]} rad/s')
    pairs = [(i, jn.index(n.replace('_L', '_R'))) for i, n in enumerate(jn) if n.endswith('_L') and n.replace('_L', '_R') in jn]
    w = int(2.0 / dt)
    lock = []
    for a, b in pairs:
        for s0 in range(0, len(t) - w, w):
            u, v = qd[s0:s0 + w, a], qd[s0:s0 + w, b]
            if awake[s0:s0 + w].all() and u.std() > 0.05 and v.std() > 0.05 and abs(np.corrcoef(u, v)[0, 1]) > TH['lockstep_r']:
                lock.append(jn[a].replace('_L', ''))
    if lock:
        add('lockstep', 'awake windows', 'L/R correlated: ' + ', '.join(sorted(set(lock))))
    if (awake).sum() > 10:
        jerk = np.abs(np.diff(acc, axis=0) / dt)[awake[2:]]
        p95 = float(np.percentile(jerk.max(1), 95))
        if p95 > TH['jerk_p95']:
            add('jerky', 'awake', f'p95 joint jerk {p95:.0f} rad/s^3')
    # plank: pelvis falling fast with hips and knees both near straight (rigid board)
    vz = np.gradient(H('pelvis'), dt)
    straight = [i for i, n in enumerate(jn) if n.startswith(('thigh_flex', 'shin_flex', 'knee'))]
    if straight:
        st = (np.degrees(np.abs(q[:, straight])) < TH['plank_deg']).all(1)
        r = _runs((vz < -1.0) & st, t, 0.15)
        if r:
            add('plank', r, 'falling with hips and knees locked straight')
    score = sum(PEN[x['severity']] for x in f)
    return {'sim': path, 'score': score, 'findings': f}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('sims', nargs='+')
    ap.add_argument('--t0', type=float)
    ap.add_argument('--t1', type=float)
    ap.add_argument('--json')
    ap.add_argument('--rank', action='store_true')
    a = ap.parse_args(argv)
    reps = [critique(s, a.t0, a.t1) for s in a.sims]
    if a.rank:
        reps.sort(key=lambda r: r['score'])
    for r in reps:
        print(f"{r['score']:>9.0f}  {r['sim']}")
        for x in r['findings']:
            print(f"           {x['severity']:5s} {x['rule']:11s} {x['when']}  {x['detail']}")
    if a.json:
        json.dump(reps, open(a.json, 'w'), indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
