"""Gate cage_headkick_fence: contact-to-seated / contact-to-lying times against the clip
(~0.55 s / ~0.75 s), one strike, no friction slide, a beat upright, fence before lying, knees bent."""
import numpy as np

from ko.qa.gates import headkick_fence_rules, headkick_posture, headkick_posture_rules

GOOD = {'single_strike': True, 'no_friction_slide': True, 'contact_to_seated_s': 0.54,
        'contact_to_lying_s': 0.83, 'upright_beat_s': 0.26, 'fence_contact_before_lying': True,
        'knees_bent_end_deg': 116.0}


def test_good_passes():
    ok, v, lim = headkick_fence_rules(GOOD)
    assert ok and v['contact_to_seated_s'] == 0.54


def test_each_rule_can_fail():
    for k, bad in (('single_strike', False), ('no_friction_slide', False), ('contact_to_seated_s', 0.9),
                   ('contact_to_seated_s', 0.2), ('contact_to_lying_s', 1.4), ('contact_to_lying_s', None),
                   ('upright_beat_s', 0.02), ('fence_contact_before_lying', False), ('knees_bent_end_deg', 5.0)):
        assert not headkick_fence_rules(dict(GOOD, **{k: bad}))[0], k


def test_bands_overridable_from_outcome():
    assert not headkick_fence_rules(GOOD, {'contact_to_lying_s': [0.70, 0.80]})[0]


POSTURE = {'forward_pitch_until_hips_down_deg': 12.0, 'left_lean_at_hips_down_deg': 25.0, 'left_hand_on_mat_s': 0.55,
           'left_hand_peak_load_bw': 0.1, 'left_hand_load_falls': True,
           'landing_order_hips_hand_elbow_shoulder_head': True, 'rest_left_shoulder_below_right_m': 0.15,
           'rest_chest_off_up_deg': 55.0}


def test_posture_rules():
    assert headkick_posture_rules(POSTURE)[0]
    for k, bad in (('forward_pitch_until_hips_down_deg', 50.0), ('left_lean_at_hips_down_deg', -20.0),
                   ('left_hand_on_mat_s', None), ('left_hand_on_mat_s', 0.9), ('left_hand_peak_load_bw', 0.6),
                   ('left_hand_load_falls', False), ('landing_order_hips_hand_elbow_shoulder_head', False),
                   ('rest_left_shoulder_below_right_m', -0.1), ('rest_chest_off_up_deg', 5.0),
                   ('rest_chest_off_up_deg', 110.0)):
        assert not headkick_posture_rules(dict(POSTURE, **{k: bad}))[0], k


def _sim(angle, about, order=('pelvis', 'hand_L', 'forearm_L', 'upper_arm_L', 'head')):
    """a rigid figure tipped by `angle` deg about a world axis (she faces -y, her left is +x)"""
    b = ['pelvis', 'chest', 'thigh_L', 'thigh_R', 'upper_arm_L', 'upper_arm_R']
    p0 = np.array([[0, 0, 0], [0, 0, .3], [.1, 0, 0], [-.1, 0, 0], [.2, 0, .4], [-.2, 0, .4]])
    a = np.radians(angle)
    x, y, z = about
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    R = np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K
    q = np.r_[np.cos(a / 2), np.sin(a / 2) * np.array(about)]
    n, g = 1000, ['canvas'] + ['g_' + o for o in ('pelvis', 'hand_L', 'forearm_L', 'upper_arm_L', 'head')]
    C = [[int((0.5 + 0.05 * i) / 0.001), 0, g.index('g_' + o), 0.0, 100.0, 0.0] for i, o in enumerate(order)]
    return {'dt': 0.001, 'mass': 60.0, 'body_names': b, 'geom_names': g, 'contacts': np.array(C),
            'xpos': np.repeat((p0 @ R.T)[None], n, 0), 'xquat': np.tile(q, (n, len(b), 1))}


def test_posture_measurement_signs():
    # tipping toward -y is forward, toward +x is to her left
    m = headkick_posture(_sim(30, (1, 0, 0)), 0.0)
    assert abs(m['forward_pitch_until_hips_down_deg'] - 30) < 1 and abs(m['left_lean_at_hips_down_deg']) < 1
    m = headkick_posture(_sim(30, (0, 1, 0)), 0.0)
    assert abs(m['left_lean_at_hips_down_deg'] - 30) < 1 and abs(m['forward_pitch_until_hips_down_deg']) < 1
    assert m['landing_order_hips_hand_elbow_shoulder_head'] and m['rest_left_shoulder_below_right_m'] > 0.1
    assert abs(headkick_posture(_sim(90, (0, 1, 0)), 0.0)['rest_chest_off_up_deg'] - 90) < 1     # on her side
    assert headkick_posture(_sim(-90, (1, 0, 0)), 0.0)['rest_chest_off_up_deg'] < 1              # flat on her back
    m = headkick_posture(_sim(30, (0, 1, 0), ('pelvis', 'head', 'hand_L', 'forearm_L', 'upper_arm_L')), 0.0)
    assert not m['landing_order_hips_hand_elbow_shoulder_head']
