"""Face camera eye lookup: deform rigs name eye bones in either case (Freya: Eye.L)."""
import pytest

pytest.importorskip('bpy')
from ko.render.render import eye_bones  # noqa: E402


def test_lower_and_title_case():
    assert eye_bones(['head', 'eye.L', 'eye.R']) == ('eye.L', 'eye.R')
    assert eye_bones(['DEF-spine.006', 'Eye.L', 'Eye.R', 'eyesLookAt']) == ('Eye.L', 'Eye.R')


def test_missing_pair():
    assert eye_bones(['Eye.L']) is None
    assert eye_bones(['eyesLookAt', 'Eyelid_L']) is None
