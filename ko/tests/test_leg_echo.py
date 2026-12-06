"""jerks.LegEcho: an arm movement over the threshold brings one small, lagged leg kick-out."""
import types

import numpy as np

from ko.sim.control import REGIONS
from ko.sim.jerks import LegEcho


class _Ctl:
    jn = ['upper_arm_L_flex', 'forearm_L_flex', 'thigh_L_flex', 'shin_L_flex', 'thigh_R_flex', 'shin_R_flex']
    reg = np.array([REGIONS.index(r) for r in ('arm_L', 'arm_L', 'leg_L', 'leg_L', 'leg_R', 'leg_R')])
    dadr = np.arange(6)
    tmax = np.full(6, 100.0)


def _run(arm_speed, events, until=None):
    e = LegEcho({'until': until}, _Ctl(), np.random.default_rng(0))
    d = types.SimpleNamespace(qvel=np.zeros(6), qfrc_applied=np.zeros(6))
    knee = []
    for i in range(400):
        t = i * 0.002
        d.qvel[:2] = arm_speed if 0.1 <= t < 0.2 else 0.0
        d.qfrc_applied[:] = 0
        e.apply(d, t, events)
        knee.append(d.qfrc_applied[[3, 5]].copy())
    return e, np.array(knee)


def test_arm_move_kicks_one_leg_out():
    e, knee = _run(2.0, {'out': 0.0})
    assert len(e.log) == 1                                   # refractory: one kick per movement
    assert knee.min() < 0 and knee.max() <= 0                # knee driven toward straight only
    assert abs(knee.min()) <= 15.0 + 1e-9                    # small (amp 0.15 of the limit)
    assert (np.abs(knee).sum(1) > 0).sum() > 0 and (np.abs(knee) > 0).any(0).sum() == 1


def test_still_arms_or_before_event_do_nothing():
    assert not _run(1.0, {'out': 0.0})[0].log                # below threshold
    assert not _run(2.0, {})[0].log                          # before `after`
    assert not _run(2.0, {'out': 0.0, 'release': 0.0}, until='release')[0].log
