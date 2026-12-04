"""tools/critic.py: synthetic supine takes trip only the rule they break."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import critic  # noqa: E402

BODIES = ['pelvis', 'chest', 'head', 'shin_L', 'shin_R', 'foot_L', 'foot_R', 'hand_L', 'hand_R']
JOINTS = ['thigh_L_flex', 'thigh_R_flex', 'shin_L_flex', 'shin_R_flex']


def _take(tmp_path, face_up=True, foot_z=0.07, n=600, dt=0.01):
    t = np.arange(n) * dt
    xp = np.zeros((n, len(BODIES), 3))
    xp[:, :, 2] = 0.1
    xp[:, BODIES.index('chest'), 2] = 0.18
    xp[:, BODIES.index('foot_L'), 2] = foot_z
    s = np.sqrt(0.5)
    xq = np.zeros((n, len(BODIES), 4))
    xq[:] = [s, -s if face_up else s, 0, 0]       # body -y up = face up
    rng = np.random.default_rng(0)
    q = 0.3 + 0.2 * np.sin(np.outer(t, [1.0, 1.7, 2.3, 0.6]) + rng.uniform(0, 6, 4))
    qd = np.gradient(q, dt, axis=0)
    p = tmp_path / 'sim.npz'
    np.savez(p, t=t, dt=dt, body_names=BODIES, joint_names=JOINTS, xpos=xp, xquat=xq,
             joint_qadr=np.arange(4), joint_dadr=np.arange(4), qpos=q, qvel=qd,
             L=np.full(n, 0.3), joint_range=np.tile([-0.5, 2.5], (4, 1)))
    return str(p)


def test_clean_supine_scores_zero(tmp_path):
    assert critic.critique(_take(tmp_path))['score'] == 0


def test_face_down_is_vetoed(tmp_path):
    r = critic.critique(_take(tmp_path, face_up=False))
    assert [f['rule'] for f in r['findings']] == ['prone'] and r['score'] >= 1e6


def test_high_foot_flagged(tmp_path):
    r = critic.critique(_take(tmp_path, foot_z=0.4))
    assert [f['rule'] for f in r['findings']] == ['foot_high']


def test_face_down_hips_up_is_vetoed(tmp_path):
    p = _take(tmp_path, face_up=False)
    import numpy as np
    z = dict(np.load(p))
    z['xpos'][:, BODIES.index('pelvis'), 2] = 0.5
    z['xpos'][:, BODIES.index('chest'), 2] = 0.36
    np.savez(p, **z)
    assert 'hips_up' in [f['rule'] for f in critic.critique(p)['findings']]

