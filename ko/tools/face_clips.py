"""Moving expression previews (owner 2026-12-16: "generate 3s@15fps previews of each facial
expression dynamically moving for reference"): for each expression, the face shot of a finished
render scene held at one moment, with that expression's shape keys animated over the clip:
eased in from the take's face, then moving (smooth per-key drift plus named oscillations).

    python tools/face_clips.py SCENE.blend T CLIPS.yaml OUT_DIR [--dur 3] [--fps 15]
        [--res 480 480] [--spp 12] [--zoom 2.8] [--only B,C]

CLIPS.yaml: {name: {note, keys: {key: value}, ramp: s, drift: frac, drift_hz: hz,
             osc: {key: [amplitude, hz, phase_deg]}}}. Writes OUT_DIR/<name>.mp4 (and frames).
The body and camera stay at T: this is a face reference, not the take. Values by eye.
"""
import argparse
import math
import os
import subprocess
import sys
import zlib

import bpy
import yaml

FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')


def vnoise(t, hz, seed):
    """smooth value noise in [-1, 1]"""
    x = t * hz
    i = math.floor(x)
    u = x - i
    u = u * u * (3 - 2 * u)

    def h(n):
        return (zlib.crc32(f'{seed}:{n}'.encode()) % 20001) / 10000.0 - 1.0
    return h(i) * (1 - u) + h(i + 1) * u


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('scene')
    ap.add_argument('t', type=float)
    ap.add_argument('clips')
    ap.add_argument('out')
    ap.add_argument('--dur', type=float, default=3.0)
    ap.add_argument('--fps', type=int, default=15)
    ap.add_argument('--res', type=int, nargs=2, default=(480, 480))
    ap.add_argument('--spp', type=int, default=12)
    ap.add_argument('--zoom', type=float, default=2.8)
    ap.add_argument('--only', default='')
    ap.add_argument('--body', default='Body')
    a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    clips = yaml.safe_load(open(a.clips))
    if a.only:
        clips = {k: v for k, v in clips.items() if k in a.only.split(',')}
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.scene), load_ui=False, use_scripts=False)
    sc = bpy.context.scene
    f = int(round(a.t * sc.render.fps)) + 1
    sc.frame_set(f)
    sk = bpy.data.objects[a.body].data.shape_keys
    snap = {kb.name: kb.value for kb in sk.key_blocks}
    if sk.animation_data:
        sk.animation_data.action = None
        for d in list(sk.animation_data.drivers):
            sk.animation_data.drivers.remove(d)
    sc.camera = bpy.data.objects['cam_face']
    sc.camera.data.lens *= a.zoom
    sc.render.resolution_x, sc.render.resolution_y = a.res
    sc.render.resolution_percentage = 100
    sc.cycles.samples = a.spp
    n = int(round(a.dur * a.fps))
    for name, c in clips.items():
        d = os.path.join(a.out, name)
        os.makedirs(d, exist_ok=True)
        tgt = {k: float(v) for k, v in (c.get('keys') or {}).items() if k in sk.key_blocks}
        osc = {k: v for k, v in (c.get('osc') or {}).items() if k in sk.key_blocks}
        names = set(tgt) | set(osc)
        ramp, drift, dhz = float(c.get('ramp', 0.6)), float(c.get('drift', 0.08)), float(c.get('drift_hz', 0.7))
        for i in range(n):
            t = i / a.fps
            u = min(1.0, t / ramp) if ramp > 0 else 1.0
            u = u * u * (3 - 2 * u)
            for k, v in snap.items():
                sk.key_blocks[k].value = v
            for k in names:
                v0 = snap.get(k, 0.0)
                v = v0 + (tgt.get(k, v0) - v0) * u
                v *= 1.0 + drift * vnoise(t, dhz, f'{name}:{k}') * u
                if k in osc:
                    amp, hz = osc[k][0], osc[k][1]
                    ph = math.radians(osc[k][2] if len(osc[k]) > 2 else 0.0)
                    v += amp * math.sin(2 * math.pi * hz * t + ph) * u
                sk.key_blocks[k].value = max(0.0, min(v, sk.key_blocks[k].slider_max))
            sc.render.filepath = os.path.join(d, f'{i:04d}.png')
            bpy.ops.render.render(write_still=True)
        mp4 = os.path.join(a.out, f'{name}.mp4')
        subprocess.run([FFMPEG, '-y', '-loglevel', 'error', '-framerate', str(a.fps),
                        '-i', os.path.join(d, '%04d.png'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-crf', '18', mp4], check=True)
        print('[face_clips]', name, mp4, n, 'frames')


if __name__ == '__main__':
    main()
