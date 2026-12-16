"""Expression option sheet (owner 2026-12-16: "show me facial expression options"): renders the
face shot of a finished render scene at one moment once per option, with that option's shape-key
values, and tiles the stills into one labelled sheet.

    python tools/face_options.py SCENE.blend T OPTIONS.yaml OUT_DIR [--res 900 900] [--spp 32] [--zoom 2.6]

SCENE.blend: render_<shot>/scene.blend from tools/shot_render.py (cameras, guard, lights built).
OPTIONS.yaml: {name: {note: str, keys: {shape_key: value}}}; keys not named keep the value the
take has at T. The scene file is only read; nothing is saved back.
"""
import argparse
import os
import sys

import bpy
import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('scene')
    ap.add_argument('t', type=float)
    ap.add_argument('options')
    ap.add_argument('out')
    ap.add_argument('--res', type=int, nargs=2, default=(900, 900))
    ap.add_argument('--spp', type=int, default=32)
    ap.add_argument('--body', default='Body')
    ap.add_argument('--zoom', type=float, default=1.0, help='face camera focal length x this')
    a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    opts = yaml.safe_load(open(a.options))
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.scene), load_ui=False, use_scripts=False)
    sc = bpy.context.scene
    f = int(round(a.t * sc.render.fps)) + 1
    sc.frame_set(f)
    body = bpy.data.objects[a.body]
    sk = body.data.shape_keys
    snap = {kb.name: kb.value for kb in sk.key_blocks}           # the take's face at T
    if sk.animation_data:
        sk.animation_data.action = None
        for d in list(sk.animation_data.drivers):
            sk.animation_data.drivers.remove(d)
    sc.camera = bpy.data.objects['cam_face']
    sc.camera.data.lens *= a.zoom
    sc.render.resolution_x, sc.render.resolution_y = a.res
    sc.render.resolution_percentage = 100
    sc.cycles.samples = a.spp
    stills = []
    for name, o in opts.items():
        for k, v in snap.items():
            sk.key_blocks[k].value = v
        missing = [k for k in (o.get('keys') or {}) if k not in sk.key_blocks]
        for k, v in (o.get('keys') or {}).items():
            if k in sk.key_blocks:
                sk.key_blocks[k].value = float(v)
        sc.frame_set(f)
        for k, v in (o.get('keys') or {}).items():        # frame_set must not re-key them
            if k in sk.key_blocks:
                sk.key_blocks[k].value = float(v)
        p = os.path.join(a.out, f'{name}.png')
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        stills.append((name, o.get('note', ''), p))
        print('[face_options]', name, 'missing keys:', missing)
    sheet(stills, os.path.join(a.out, 'sheet.png'))


def sheet(stills, out, cols=4):
    from PIL import Image, ImageDraw, ImageFont
    ims = [Image.open(p).convert('RGB') for _, _, p in stills]
    w, h = ims[0].size
    lab = 64
    rows = (len(ims) + cols - 1) // cols
    S = Image.new('RGB', (cols * w, rows * (h + lab)), 'white')
    dr = ImageDraw.Draw(S)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 26)
        small = ImageFont.truetype('DejaVuSans.ttf', 19)
    except OSError:
        font = small = ImageFont.load_default()
    for i, ((name, note, _), im) in enumerate(zip(stills, ims)):
        x, y = (i % cols) * w, (i // cols) * (h + lab)
        S.paste(im, (x, y + lab))
        dr.text((x + 12, y + 6), name, fill='black', font=font)
        dr.text((x + 12, y + 36), note, fill=(70, 70, 70), font=small)
    S.save(out)


if __name__ == '__main__':
    main()
