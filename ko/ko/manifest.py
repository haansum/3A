"""Manifest: one short take file + presets -> one fully resolved lock file with a hash.

Reuse layers: characters/ (locked once), arenas/ (once), archetypes/ (validated preset),
takes/ (a few overrides). Each stage's cache key hashes exactly the config it reads, the
upstream stage keys and the source code of that stage, so any stage reruns alone and a
review note is a diff to a take or archetype file, never a hand edit downstream.
"""
import copy
import hashlib
import json
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE_CODE = {
    'character': ['ko/character'],
    'body': ['ko/body'],
    'sim': ['ko/sim'],
    'qa': ['ko/qa', 'ko/beats'],
    'bake': ['ko/bake'],
    'render': ['ko/render'],
}
QUALITY = {
    'draft': {'engine': 'CYCLES', 'samples': 12, 'res': [640, 360], 'fps': 30,
              'motion_blur': False, 'dof': False, 'shots': ['live', 'tight'],
              'frame_step': 2, 'max_subdiv': 1},     # 15 fps, real-time playback
    'full': {'engine': 'CYCLES', 'samples': 192, 'res': [1920, 1080], 'fps': 30,
             'motion_blur': True, 'dof': True,
             'shots': ['live', 'referee', 'opponent', 'orbit', 'tight'],
             'frame_step': 1, 'max_subdiv': None},
}


def deep_merge(a, b):
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) \
            else copy.deepcopy(v)
    return out


def _yaml(*parts):
    with open(os.path.join(ROOT, *parts)) as f:
        return yaml.safe_load(f) or {}


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def code_hash(stage):
    h = hashlib.sha256()
    for d in STAGE_CODE[stage]:
        for base, _, files in sorted(os.walk(os.path.join(ROOT, d))):
            for f in sorted(files):
                if f.endswith(('.py', '.yaml')):
                    h.update(open(os.path.join(base, f), 'rb').read())
    return h.hexdigest()[:16]


def character_key(char):
    ck = [char['source'], char.get('bone_map'), char.get('outfit'), code_hash('character')]
    if char.get('hull_hair'):          # appended only when set: old keys unchanged
        ck.append({'hull_hair': char['hull_hair']})
    return sha(ck)[:12]


def load_take(take_path):
    """a take file; `base: <take path relative to ROOT>` starts from another take and overrides it
    (owner 2026-12-10: a placeholder character renders an existing take without copying it)"""
    take = yaml.safe_load(open(take_path)) or {}
    if take.get('base'):
        parent = load_take(os.path.join(ROOT, take.pop('base')))
        take = deep_merge(parent, take)
    return take


def resolve(take_path, quality=None):
    take = load_take(take_path)
    char = _yaml('presets', 'characters', take['character'] + '.yaml')
    arena = _yaml('presets', 'arenas', take['arena'] + '.yaml')
    if take.get('beats'):            # compiled from an owner-approved beat sheet
        from .beats import compile as bc
        arch, notes = bc.compile_sheet(_yaml(take['beats']))
        arena = deep_merge(arena, arch.pop('arena_overrides', None))
        arch['compile_notes'] = notes
    else:
        arch = _yaml('presets', 'archetypes', take['archetype'] + '.yaml')
    house = _yaml('presets', 'house.yaml') if os.path.exists(os.path.join(ROOT, 'presets', 'house.yaml')) else {}
    cfg = deep_merge(deep_merge({'bake': house.get('bake', {})}, arch), take.get('overrides'))
    cfg['arena'] = deep_merge(arena, (take.get('overrides') or {}).get('arena'))
    cfg['arena']['rope_y'] = -float(cfg['arena']['rope_distance'])
    cfg['sim']['seed'] = take.get('seed', 0)
    q = quality or take.get('quality', 'draft')
    rcfg = dict(QUALITY[q])
    hr = house.get('render', {})
    rcfg['shots'] = (take.get('shots') or hr.get('shots_' + q) or rcfg['shots'])
    rcfg['replay_tail_s'] = hr.get('replay_tail_s', 1.0)
    for k_, v_ in (take.get('render') or {}).items():
        rcfg[k_] = v_
    lock = {'take': os.path.splitext(os.path.basename(take_path))[0],
            'character': char, 'quality': q, **cfg, 'render': rcfg}
    src = os.path.join(ROOT, char['source']['file'])
    if os.path.exists(src):
        lock['character']['source']['sha256'] = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    k = {}
    k['character'] = character_key(lock['character'])
    if (lock.get('grapple') or {}).get('arms_from'):   # a hold's attacker: rendered arms only
        ach = _yaml('presets', 'characters', lock['grapple']['arms_from'] + '.yaml')
        asrc = os.path.join(ROOT, ach['source']['file'])
        if os.path.exists(asrc):
            ach['source']['sha256'] = hashlib.sha256(open(asrc, 'rb').read()).hexdigest()
        ak = character_key(ach)
        lock['attacker'] = {'character': ach, 'key': ak, 'dir': os.path.join(ROOT, 'build', 'character', ak)}
    bk = [k['character'], lock['character']['mass'], code_hash('body')]
    if lock['character'].get('hull'):
        bk.append({'hull': lock['character']['hull']})
    k['body'] = sha(bk)[:12]
    sk_ = [k['body'], lock['arena'], lock['sim'], lock['motion'], lock.get('strike'),
           lock.get('strikes'), lock['controller'], code_hash('sim')]
    if lock.get('grapple'):                         # appended only when set: old keys unchanged
        sk_.append({'grapple': lock['grapple']})
    k['sim'] = sha(sk_)[:12]
    sp_ = os.path.join(ROOT, 'takes', 'beats', lock['take'] + '.yaml')
    sheet_txt = open(sp_).read() if os.path.exists(sp_) else None     # a sheet edit re-runs QA
    k['qa'] = sha([k['sim'], lock.get('outcome'), sheet_txt, code_hash('qa')])[:12]
    k['bake'] = sha([k['sim'], k['character'], lock.get('bake'), lock['render']['fps'],
                     lock['character'].get('face'),
                     code_hash('bake')])[:12]
    rk = [k['bake'], lock['arena'], lock['render'], lock.get('strikes'), code_hash('render')]
    if lock.get('attacker'):                        # appended only when set: old keys unchanged
        rk.append({'attacker': lock['attacker']['key']})
    if lock['character'].get('texture_overrides'):
        rk.append({'texture_overrides': lock['character']['texture_overrides']})
    if lock['character'].get('floor_chains'):
        rk.append({'floor_chains': lock['character']['floor_chains']})
    k['render'] = sha(rk)[:12]
    lock['keys'] = k
    lock['hash'] = sha(lock)[:12]
    return lock


def stage_dir(lock, stage):
    return os.path.join(ROOT, 'build', stage, lock['keys'][stage])
