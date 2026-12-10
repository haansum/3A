"""Take inheritance: `base:` starts from another take, the child's keys win (deep merge)."""
import os

import yaml

from ko import manifest


def test_base_take_merges(tmp_path, monkeypatch):
    monkeypatch.setattr(manifest, 'ROOT', str(tmp_path))
    (tmp_path / 'a.yaml').write_text(yaml.safe_dump(
        {'character': 'izzy', 'seed': 1, 'render': {'fps': 12, 'res': [480, 270]}}))
    child = tmp_path / 'b.yaml'
    child.write_text(yaml.safe_dump({'base': 'a.yaml', 'character': 'ph', 'render': {'fps': 24}}))
    t = manifest.load_take(str(child))
    assert t == {'character': 'ph', 'seed': 1, 'render': {'fps': 24, 'res': [480, 270]}}


def test_placeholder_take_only_swaps_character():
    root = manifest.ROOT
    base = manifest.load_take(os.path.join(root, 'takes', 'izzy_gut_hook_tonic_001.yaml'))
    ph = manifest.load_take(os.path.join(root, 'takes', 'placeholder', 'izzy_gut_hook_tonic_001_ph.yaml'))
    assert ph.pop('character') == 'placeholder_mh'
    base.pop('character')
    pp = ph['overrides']['controller']['ko']['phases']
    bp = base['overrides']['controller']['ko']['phases']
    assert len(pp) == len(bp) and pp[1:] == bp[1:]       # only the stunned legs' rise differs
    assert {k: v for k, v in pp[0].items() if k != 'rise'} == {k: v for k, v in bp[0].items() if k != 'rise'}
    ps, bs = ph['overrides']['strikes'], base['overrides']['strikes']
    assert ps[0] == bs[0] and {k: v for k, v in ps[1].items() if k != 'impulse'} == \
        {k: v for k, v in bs[1].items() if k != 'impulse'}   # and hook 2's impulse
    for x in (pp, bp, ps, bs):
        x.clear()
    assert ph == base
