"""Organic face layers: blinks only while conscious, deterministic smooth drift."""
import pytest

pytest.importorskip('bpy')     # mathutils ships inside the bpy module
from ko.render import face_expr as FE  # noqa: E402


def test_blinks_stop_when_she_is_out():
    ev = {'hook_1': 1.05}
    bl = FE.blink_times({'until': 'hook_1', 'gap': [0.4, 0.6], 'seed': 3}, ev, 10.0)
    assert bl and all(t + 0.0 < 1.05 for t, _ in bl)
    assert FE.blink_times(None, ev, 10.0) == []


def test_blinks_deterministic():
    cfg = {'until': 'x', 'gap': [0.5, 1.5], 'seed': 7}
    assert FE.blink_times(cfg, {'x': 8.0}, 10.0) == FE.blink_times(cfg, {'x': 8.0}, 10.0)


def test_noise_bounded_smooth_deterministic():
    vals = [FE._vnoise(i / 120, 0.6, 11) for i in range(1200)]
    assert max(abs(v) for v in vals) <= 1.0
    assert max(abs(a - b) for a, b in zip(vals, vals[1:])) < 0.05      # no jumps frame to frame
    assert vals == [FE._vnoise(i / 120, 0.6, 11) for i in range(1200)]
