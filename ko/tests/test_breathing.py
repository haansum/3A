"""Unconscious breathing layer: cycle timing and lung-volume waveform."""
import pytest

pytest.importorskip('bpy')     # mathutils ships inside the bpy module
from ko.render import breathing as BR  # noqa: E402


def test_cycles_cover_window_and_are_irregular():
    cyc = BR.cycles({'period': 3.4, 'jitter': 0.2, 'seed': 5}, 5.0, 14.0)
    assert cyc[0][0] == 5.0 and cyc[-1][0] + cyc[-1][1] >= 14.0
    ps = [p for _, p, _ in cyc]
    assert all(3.4 * 0.8 <= p <= 3.4 * 1.2 for p in ps) and len(set(round(p, 3) for p in ps)) > 1


def test_lung_waveform_inhale_exhale_pause():
    cyc = [(0.0, 4.0, 1.0)]
    v0, fin, fex, _ = BR.lung(cyc, 0.0)
    assert v0 == 0.0
    v_top, _, _, _ = BR.lung(cyc, 0.38 * 4.0 - 1e-6)
    assert v_top > 0.99
    _, fin_mid, fex_mid, _ = BR.lung(cyc, 0.19 * 4.0)
    assert fin_mid > 0.9 and fex_mid == 0.0
    _, fin2, fex2, _ = BR.lung(cyc, 0.6 * 4.0)
    assert fin2 == 0.0 and fex2 > 0.5
    assert BR.lung(cyc, 3.8)[:3] == (0.0, 0.0, 0.0)          # pause before the next breath
    assert BR.lung(cyc, 9.0)[0] == 0.0                         # outside any cycle


def test_depth_settles_from_heave_to_snore():
    cfg = {'heave': {'rib': 0.45, 'belly': 0.6}, 'snore': {'rib': 0.25, 'belly': 0.4}, 'first': 1.4, 'settle_s': 5.0}
    assert abs(BR.depth(cfg, 6.0, 6.0, 'belly') - 0.84) < 1e-9
    assert abs(BR.depth(cfg, 6.0, 20.0, 'belly') - 0.4) < 1e-9
