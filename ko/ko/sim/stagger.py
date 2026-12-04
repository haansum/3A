"""Stagger-and-recover reference (owner 2026-12-04, concept E: organic stagger / recover / impact).

The controller cannot balance by itself, so a stagger is authored as catch steps in the
reference that she follows with her current authority (consciousness driver `flash`: L dips at
the hit and comes back). Because she only follows the steps in proportion to L, a hard hit gives
short, sloppy, late steps and a light one gives crisp steps. Everything is generated from the
config and a seeded rng, so variants differ organically (step count, lengths, timing, which foot
goes first, knee dip, arm flail) without hand keys.

    stagger:
      t: 0.62            # s, the hit (normally strike.t)
      dir: -1            # -1 backward (along her back), +1 forward
      steps: 3           # catch steps
      first_m: 0.28      # first step length, m; each next one x decay
      decay: 0.55
      step_s: [0.30, 0.45]   # duration range of one step
      dip_deg: 18        # extra knee bend on the stance leg at the first plant, decays per step
      lean_deg: 10       # trunk lean against the travel (backward: chest falls back)
      flail: 0.6         # 0..1 arm flail (abduction out for balance)
      lead: auto         # foot that steps first: L | R | auto (the foot on the travel side)
      settle_s: 0.8      # back to `base` after the last step
      base: stance

Step poses are generated, registered in POSES under unique names, and returned as reference
keys. All numbers are animation choices tuned by eye, not measured.
"""
import numpy as np

from .reference import POSES


def _mix(*ds):
    out = {}
    for d in ds:
        for k, v in d.items():
            out[k] = out.get(k, 0.0) + v
    return out


def expand(cfg, keys, seed=0, tag='stg'):
    """-> new reference keys: the existing keys up to the hit, generated catch steps, then base"""
    rng = np.random.default_rng([int(seed), 4242])
    t0 = float(cfg['t'])
    dirn = float(cfg.get('dir', -1))
    n = int(cfg.get('steps', 3))
    base_name = cfg.get('base', 'stance')
    base = POSES[base_name]
    first, decay = float(cfg.get('first_m', 0.28)), float(cfg.get('decay', 0.55))
    s_lo, s_hi = cfg.get('step_s', [0.30, 0.45])
    dip0, lean, flail = float(cfg.get('dip_deg', 18)), float(cfg.get('lean_deg', 10)), float(cfg.get('flail', 0.6))
    before = [k for k in keys if k['t'] < t0]
    adv0 = before[-1].get('advance', 0.0) if before else 0.0
    lead = cfg.get('lead', 'auto')
    # stance: left foot forward. The first catch step is the foot on the travel side - going back,
    # the rear (right) foot steps further back under her (e1-e5: stepping the front foot back first
    # left her centre of mass behind both feet and she sat down); going forward, the front (left) foot
    side = ('R' if dirn < 0 else 'L') if lead == 'auto' else lead
    out = list(before) + [{'t': t0, 'pose': before[-1]['pose'] if before else base_name, 'advance': adv0}]
    plan = []                                         # (side, t_lift, t_plant, step m) for StepAssist
    t, adv = t0 + rng.uniform(0.04, 0.09), adv0       # reaction latency before the first step lifts
    for i in range(n):
        L_ = rng.uniform(0.85, 1.15) * first * decay ** i
        dur = rng.uniform(s_lo, s_hi) * (1.0 + 0.15 * i)
        st = 'R' if side == 'L' else 'L'
        dip = dip0 * (0.6 ** i) * rng.uniform(0.8, 1.2)
        fl = flail * (0.7 ** i)
        # swing: the stepping leg lifts (hip and knee flex), the stance knee gives
        swing = _mix(base, {f'thigh_{side}_flex': (22 if dirn > 0 else -6) * rng.uniform(0.8, 1.2) - base.get(f'thigh_{side}_flex', 0) * 0.5,
                            f'shin_{side}_flex': rng.uniform(40, 58) - base.get(f'shin_{side}_flex', 0),
                            f'shin_{st}_flex': dip, f'thigh_{st}_flex': 0.6 * dip,
                            'spine_flex': -dirn * -lean * 0.6, 'chest_flex': -dirn * -lean * 0.4,
                            'upper_arm_L_abd': 40 * fl, 'upper_arm_R_abd': 36 * fl,
                            'upper_arm_L_flex': -20 * fl, 'upper_arm_R_flex': -16 * fl,
                            'forearm_L_flex': -40 * fl, 'forearm_R_flex': -45 * fl,
                            'neck_flex': -dirn * -6 * fl})
        # plant: feet apart along the travel, both knees soft
        plant = _mix(base, {f'thigh_{side}_flex': (24 if dirn > 0 else -14) - base.get(f'thigh_{side}_flex', 0) * 0.5,
                            f'thigh_{st}_flex': (-10 if dirn > 0 else 20) - base.get(f'thigh_{st}_flex', 0) * 0.5,
                            f'shin_{side}_flex': 0.7 * dip, f'shin_{st}_flex': 0.8 * dip,
                            'spine_flex': lean * 0.3 * dirn, 'upper_arm_L_abd': 20 * fl, 'upper_arm_R_abd': 18 * fl,
                            'forearm_L_flex': -20 * fl, 'forearm_R_flex': -22 * fl})
        nm_s, nm_p = f'{tag}_{i}_swing', f'{tag}_{i}_plant'
        POSES[nm_s], POSES[nm_p] = swing, plant
        # the pelvis travels half of each step: it stays over the middle of her base (e7: the full
        # step length as the root target pulled her pelvis past the rear heel once L came back)
        adv += dirn * 0.5 * L_
        out.append({'t': t + 0.45 * dur, 'pose': nm_s, 'advance': adv - dirn * 0.25 * L_})
        out.append({'t': t + dur, 'pose': nm_p, 'advance': adv})
        plan.append((side, t, t + dur, dirn * L_, rng.uniform(-0.04, 0.04)))
        t += dur + rng.uniform(0.0, 0.12)        # an irregular pause before the next catch step
        side = st
    # gather (eh 2026-12-04: after a heavy stagger her feet were 0.6 m apart and she tipped once L came
    # back): the front foot steps in to stance width behind the rear one. Target found at run time.
    g = cfg.get('gather', {'gap_m': 0.48, 's': 0.4})
    if g:
        tg = t + rng.uniform(0.1, 0.25)
        plan.append(('L', tg, tg + float(g.get('s', 0.4)), None, float(g.get('gap_m', 0.48))))
        t = tg + float(g.get('s', 0.4))
    settle = float(cfg.get('settle_s', 0.8))
    out.append({'t': t + settle, 'pose': base_name, 'advance': adv})
    out.append({'t': t + settle + 30.0, 'pose': base_name, 'advance': adv})
    return out, plan


class StepAssist:
    """Capped PD force on the swing foot along a lift-and-place arc for each planned catch step.

    The controller has no foot placement, so without this she pivots over planted feet and falls
    (probe e1-e3 2026-12-04: feet never left the canvas). Like the root assist it is a logged,
    non-physical stand-in for balance control; cap and gains are tuned by eye.
    stagger.assist: {cap_frac: 0.35, hz: 4.0, lift_m: 0.07}"""

    def __init__(self, cfg, plan, m, fwd, mass):
        import mujoco
        self._mj = mujoco
        a = dict({'cap_frac': 0.35, 'hz': 4.0, 'lift_m': 0.07}, **(cfg.get('assist') or {}))
        self.cap = a['cap_frac'] * mass * 9.81
        self.w = 2 * np.pi * a['hz']
        self.lift = a['lift_m']
        self.m, self.mass_f = m, None
        self.fwd = np.asarray(fwd, float)
        self.lat = np.cross([0.0, 0.0, 1.0], self.fwd)
        self.plan = [list(p) + [None] for p in plan]    # + start position, latched at lift
        self.peak = 0.0
        self.bid = {s: m.body('foot_' + s).id for s in 'LR'}

    def apply(self, d, t):
        for st in self.plan:
            side, t0, t1, L_, lat, p0 = st
            if not (t0 <= t <= t1):
                continue
            b = self.bid[side]
            if p0 is None:
                p0 = st[5] = d.xpos[b].copy()
                p0[2] = max(p0[2], 0.0)
            T = t1 - t0
            u = (t - t0) / T
            s_ = u * u * (3 - 2 * u)
            ds = 6 * u * (1 - u) / T
            if L_ is None:      # gather: `lat` holds the stance gap; land that far ahead of the other foot
                o = d.xpos[self.bid['R' if side == 'L' else 'L']]
                p1 = p0 + ((o - p0) @ self.fwd + lat) * self.fwd
            else:
                p1 = p0 + L_ * self.fwd + lat * self.lat
            tgt = p0 + (p1 - p0) * s_ + np.array([0.0, 0.0, self.lift * np.sin(np.pi * u)])
            vt = (p1 - p0) * ds + np.array([0.0, 0.0, self.lift * np.pi / T * np.cos(np.pi * u)])
            mf = self.m.body_subtreemass[b] * 3.0     # foot + a share of the shank (effective)
            v = np.zeros(6)
            self._mj.mj_objectVelocity(self.m, d, self._mj.mjtObj.mjOBJ_BODY, b, v, 0)
            F = mf * (self.w ** 2 * (tgt - d.xpos[b]) + 2 * self.w * (vt - v[3:]))
            n = np.linalg.norm(F)
            if n > self.cap:
                F *= self.cap / n
            self.peak = max(self.peak, float(min(n, self.cap)))
            self._mj.mj_applyFT(self.m, d, F, np.zeros(3), d.xpos[b], b, d.qfrc_applied)
