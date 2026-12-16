"""Fist layer finds fingers with or without the Rigify deform prefix (Freya: DEF-f_index.01.L)."""
import pytest

pytest.importorskip('bpy')
from ko.bake.bake import finger_prefix  # noqa: E402


def test_prefix():
    assert finger_prefix(['hand.L', 'f_index.01.L', 'thumb.01.L']) == ''
    assert finger_prefix(['DEF-hand.L', 'DEF-f_index.01.L', 'DEF-thumb.01.L']) == 'DEF-'
    assert finger_prefix(['spine', 'head']) == ''
