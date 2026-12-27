"""Moving live camera: starts at the fixed position, keeps its radius, ends on the keyed angle."""
import math

import numpy as np
import pytest

pytest.importorskip('bpy')
from ko.render.render import autoframe, orbit_path  # noqa: E402


def test_orbit_holds_turns_and_keeps_radius():
    p = orbit_path((2.0, 0.0, 1.0), (0.0, 0.0, 0.9), [[1.0, 0.0, 1.0], [2.0, 90.0, 1.5]], 73, 24)
    assert np.allclose(p[:25], [2.0, 0.0, 1.0])                # held before the first key
    assert np.allclose(p[48:], [0.0, 2.0, 1.5])                # held after the last
    assert np.allclose(np.hypot(p[:, 0], p[:, 1]), 2.0)
    a = np.degrees(np.arctan2(p[:, 1], p[:, 0]))
    assert (np.diff(a) >= -1e-9).all() and math.isclose(a[36], 45.0, abs_tol=1e-6)


def test_autoframe_fixed_position_equals_constant_path():
    pts = np.random.default_rng(0).normal(0, 0.4, (30, 6, 3))
    a0, l0 = autoframe((4.0, 0.0, 1.0), pts, 24)
    a1, l1 = autoframe(np.tile([4.0, 0.0, 1.0], (30, 1)), pts, 24)
    assert np.allclose(a0, a1) and np.allclose(l0, l1)
