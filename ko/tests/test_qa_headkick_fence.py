"""Gate cage_headkick_fence: contact-to-seated / contact-to-lying times against the clip
(~0.55 s / ~0.75 s), one strike, no friction slide, a beat upright, fence before lying, knees bent."""
from ko.qa.gates import headkick_fence_rules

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
