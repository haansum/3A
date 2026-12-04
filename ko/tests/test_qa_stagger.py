"""QA outcome stagger_recover: passes when she stays up, fails when she went down or ends low."""
from ko.qa.gates import stagger_recover


def test_stays_up_passes():
    assert stagger_recover({}, [0.96, 0.95], {})[0]


def test_down_event_fails():
    assert not stagger_recover({'down': 2.0}, [0.9, 0.95], {})[0]


def test_ends_low_fails():
    assert not stagger_recover({}, [0.9, 0.5], {'final_pelvis_min_z': 0.8})[0]
