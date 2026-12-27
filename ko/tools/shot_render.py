"""Render one shot of a take over a time window, plus optional stills, without the full cut
(replaces the scratch lab tool lost with the 2026-12-10 container; owner reviews use it).
Bakes into OUT/bake_<shot>, renders frames through the render stage's still path, encodes an mp4.

    python tools/shot_render.py TAKE SHOT T0 T1 W H SPP --out DIR
        [--fps 12] [--stills t1,t2,...] [--xshots shotA,shotB] [--guard] [--expr face_expr.yaml] [--blur]

--guard   mouthguard worn (render override, not in the take)
--expr    face expression timeline (yaml/json) used as bake.face_expr (render override)
--stills  extra stills at these times, from SHOT and every --xshots shot
--blur    Cycles motion blur on (Blender's default shutter, 0.5 frame)
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from ko import cli  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    for a_ in ('take', 'shot'):
        ap.add_argument(a_)
    for a_ in ('t0', 't1'):
        ap.add_argument(a_, type=float)
    for a_ in ('w', 'h', 'spp'):
        ap.add_argument(a_, type=int)
    ap.add_argument('--out', required=True)
    ap.add_argument('--fps', type=int, default=12)
    ap.add_argument('--stills', default='')
    ap.add_argument('--xshots', default='')
    ap.add_argument('--guard', action='store_true')
    ap.add_argument('--expr')
    ap.add_argument('--blur', action='store_true')
    a = ap.parse_args()
    from ko.bake import bake as BK
    from ko.render import render as RD
    lock, dirs, ok = cli.build(a.take, to='qa')
    if not ok:
        sys.exit('QA failed: nothing rendered')
    L = json.loads(json.dumps(lock))
    L['render'] = dict(L['render'], fps=a.fps)
    if a.guard:
        L['render']['mouthguard'] = 'worn'
    if a.blur:
        L['render']['motion_blur'] = True
    if a.expr:
        L['bake'] = dict(L.get('bake') or {}, face_expr=yaml.safe_load(open(a.expr)))
    out = os.path.abspath(a.out)
    bd, rd = os.path.join(out, f'bake_{a.shot}'), os.path.join(out, f'render_{a.shot}')
    for d in (bd, rd):
        os.makedirs(d, exist_ok=True)
    BK.run(L, dirs['character'], dirs['sim'], bd)
    base = dict(L['render'])

    def go(times, shots, res, spp):
        L['render'] = dict(base, still_times=[t + 1e-3 for t in times], still_shots=shots,
                           res=list(res), samples=spp, still_sheet=False, face_check=False)
        RD.run(L, bd, dirs['sim'], rd, stills=True)
        f_ = lambda t: int(max(1, (t + 1e-3) * a.fps + 1))   # noqa: E731
        return [(sh, t, os.path.join(rd, f'still_{sh}_{f_(t):04d}.png')) for sh in shots for t in times]

    n = int(round((a.t1 - a.t0) * a.fps))
    times = [a.t0 + i / a.fps for i in range(n + 1)]
    frames = go(times, [a.shot], (a.w, a.h), a.spp)
    fdir = os.path.join(out, f'frames_{a.shot}')
    os.makedirs(fdir, exist_ok=True)
    for i, (_, _, p) in enumerate(frames):
        if os.path.exists(p):
            shutil.copy(p, os.path.join(fdir, f'{i:04d}.png'))
    vid = os.path.join(out, f'{a.shot}.mp4')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(a.fps), '-i',
                    os.path.join(fdir, '%04d.png'), '-c:v', 'libx264', '-crf', '18', '-pix_fmt',
                    'yuv420p', '-movflags', '+faststart', vid], check=True)
    print('[shot_render] video', vid, len(frames), 'frames')
    if a.stills:
        st = [float(x) for x in a.stills.split(',')]
        shots = [a.shot] + [s for s in a.xshots.split(',') if s]
        for sh, t, p in go(st, shots, (2 * a.w, 2 * a.h), 2 * a.spp):
            if os.path.exists(p):
                q = os.path.join(out, f'{sh}_{t:05.2f}s.png')
                shutil.copy(p, q)
                print('[shot_render] still', q)
    for p in glob.glob(os.path.join(rd, 'still_*.png')):
        os.remove(p)


if __name__ == '__main__':
    main()
