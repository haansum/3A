"""Cage KO (2026-12-19): the outcome gate cage_buckle_sit_topple and the simulated fence."""
import mujoco

from ko.qa.gates import cage_rules
from ko.sim import scene

GOOD = {'events_in_order': True, 'buckle_delay_s': 0.2, 'knee_minus_hip_gain_deg': 5.0,
        'foot_travel_during_buckle_m': 0.05, 'trunk_tilt_at_down_deg': 30.0,
        'cage_contact_before_followup': True, 'hand_post_max_bw': 0.05, 'hand_above_shoulder_s': 0.0,
        'trunk_recline_end_up_z': 0.2, 'hips_slide_out_m': 0.2}


def test_good_take_passes():
    assert cage_rules(dict(GOOD))[0]


def test_each_rule_can_fail():
    bad = {'buckle_delay_s': 0.6, 'knee_minus_hip_gain_deg': -5.0, 'foot_travel_during_buckle_m': 0.4,
           'trunk_tilt_at_down_deg': 80.0, 'cage_contact_before_followup': False, 'hand_post_max_bw': 0.6,
           'hand_above_shoulder_s': 0.3, 'trunk_recline_end_up_z': 0.95, 'hips_slide_out_m': 0.0}
    for k, v in bad.items():
        assert not cage_rules(dict(GOOD, **{k: v}))[0], k


def test_events_out_of_order_fails():
    assert not cage_rules({'events_in_order': False})[0]


def test_cage_wall_only_when_asked():
    frag = ('', '<body name="b" pos="0 0 1"><freejoint/><geom type="sphere" size="0.1"/></body>', '', '')
    with_ = mujoco.MjModel.from_xml_string(scene.build(frag, {'rope_y': -0.3, 'simulate_ropes': False,
                                                              'cage': {'height': 1.8}}))
    without = mujoco.MjModel.from_xml_string(scene.build(frag, {'rope_y': -0.3, 'simulate_ropes': False}))
    g = with_.geom('cage')
    assert abs(with_.geom_pos[g.id][1] + 0.3 + 0.025) < 1e-9 and abs(with_.geom_size[g.id][2] - 0.9) < 1e-9
    assert 'cage' not in [without.geom(i).name for i in range(without.ngeom)]
