"""Gate standing_ko_fold_back: out on her feet, then a backward collapse on the clip's timing; and
the balance reflex is internal and off unless asked for."""
import numpy as np

from ko.qa.gates import standing_ko_rules, standing_ko_teeter_rules

GOOD = {'single_strike': True, 'no_friction_slide': True, 'folded_tilt_deg': 70.0, 'pelvis_drop_while_out_m': 0.0,
        'foot_travel_while_out_m': 0.02, 'hands_below_shoulders_while_out': True, 'contact_to_hips_down_s': 3.01,
        'contact_to_back_down_s': 3.22, 'fell_backward_m': 0.6, 'supine_end': True}


def test_good_passes():
    assert standing_ko_rules(GOOD)[0]


def test_each_rule_can_fail():
    for k, bad in (('single_strike', False), ('no_friction_slide', False), ('folded_tilt_deg', 20.0),
                   ('pelvis_drop_while_out_m', 0.3), ('foot_travel_while_out_m', 0.4),
                   ('hands_below_shoulders_while_out', False), ('contact_to_hips_down_s', 1.7),
                   ('contact_to_hips_down_s', None), ('contact_to_back_down_s', 3.8), ('fell_backward_m', -0.5),
                   ('supine_end', False)):
        assert not standing_ko_rules(dict(GOOD, **{k: bad}))[0], k


def test_back_axis_sign():
    """lying on her back (rotated -90 deg... the way her back faces down) reads negative"""
    q = lambda a: np.array([np.cos(a / 2), np.sin(a / 2), 0, 0])     # noqa: E731  rotation about +x
    back_z = lambda q: 2 * (q[2] * q[3] + q[0] * q[1])               # noqa: E731
    # she faces -y: her front is local -y; on her back the front points up, so local +y points down
    assert back_z(q(-np.pi / 2)) < -0.99 and back_z(q(np.pi / 2)) > 0.99


def test_teeter_needs_straight_knees_and_one_follow_up():
    good = dict(GOOD, single_strike=False, knee_flex_until_hips_down_deg=30.0, one_follow_up=True,
                follow_up_after_head_down_s=0.5)
    assert standing_ko_teeter_rules(good)[0]
    for k, bad in (('knee_flex_until_hips_down_deg', 95.0), ('knee_flex_until_hips_down_deg', None),
                   ('one_follow_up', False), ('follow_up_after_head_down_s', -0.2),
                   ('follow_up_after_head_down_s', None), ('contact_to_hips_down_s', 1.7), ('supine_end', False)):
        assert not standing_ko_teeter_rules(dict(good, **{k: bad}))[0], k
