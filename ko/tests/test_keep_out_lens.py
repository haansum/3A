"""Render framing guard: the pelvis is pushed out of frame by zooming in, never by zooming out."""
import numpy as np
import pytest

bpy = pytest.importorskip('bpy')
from ko.render.render import keep_out_lens  # noqa: E402


def in_frame(loc, aim, lens, p, radius, aspect=16 / 9):
    f = (aim - loc) / np.linalg.norm(aim - loc)
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
    u = np.cross(r, f)
    v = p - loc
    dz = v @ f
    pad = radius / dz
    return abs(v @ r) / dz - pad < 18 / lens and abs(v @ u) / dz - pad < 18 / lens / aspect


def test_pelvis_pushed_out_of_frame():
    loc = np.array([0.0, -1.75, 1.7])
    chest, pelvis = np.array([0.0, 0.0, 0.1]), np.array([0.55, 0.0, 0.1])     # lying along x
    aims = np.repeat(chest[None], 3, 0)
    assert in_frame(loc, chest, 50.0, pelvis, 0.18)
    out = keep_out_lens(loc, aims, np.full(3, 50.0), np.repeat(pelvis[None, None], 3, 0), radius=0.18)
    assert (out > 50.0).all()
    assert not in_frame(loc, chest, out[0], pelvis, 0.18)


def test_never_zooms_out_when_already_clear():
    loc = np.array([0.0, -1.75, 1.7])
    aims = np.array([[0.0, 0.0, 0.1]])
    far = np.array([[[3.0, 0.0, 0.1]]])
    assert keep_out_lens(loc, aims, np.array([70.0]), far)[0] == 70.0
