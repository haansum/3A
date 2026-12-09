"""Bake-layer envelope: rise, optional hold + linear fade (pointe/toe curl release with the tonic)."""
import pytest

pytest.importorskip('bpy')
from ko.bake.bake import layer_env  # noqa: E402

EV = {'head_impact': 5.0}


def test_rise_only_holds_forever():
    c = {'after': 'head_impact', 'rise': 0.2}
    assert layer_env(c, EV, 4.9) == 0.0
    assert layer_env(c, EV, 5.1) == pytest.approx(0.5)
    assert layer_env(c, EV, 30.0) == 1.0


def test_fade_matches_controller_shape():
    c = {'after': 'head_impact', 'rise': 0.15, 'hold': 1.05, 'fade': 2.6}
    assert layer_env(c, EV, 5.0 + 1.2) == pytest.approx(1.0)
    assert layer_env(c, EV, 5.0 + 1.2 + 1.3) == pytest.approx(0.5)
    assert layer_env(c, EV, 5.0 + 3.8) == pytest.approx(0.0)
    assert layer_env(c, EV, 12.0) == 0.0


def test_missing_event():
    assert layer_env({'after': 'nope'}, EV, 9.0) == 0.0
