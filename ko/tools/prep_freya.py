"""Freya in fight wear (owner 2026-12-16: "Sports bra and fight shorts"): a working copy of her
file with the shipped outfit (bodysuit, collar, gloves, heels, leg cloth) removed and a sports
bra + mid-thigh compression shorts cut from her own body surface.

    python tools/prep_freya.py "assets_cache/freya/Freya Danchro.blend" assets_cache/freya/freya_fight.blend

The source file is opened read-only and never saved over. Garments are built on her body with
its shape keys mixed in (the shape that renders), from the bind pose, skinned with the body's own
weights (armature modifier on the same rig), so they deform exactly as the skin under them.
Interior anatomy geometry (these rigs carry it) is left out of the fabric and the holes it leaves
are bridged, so the gusset is closed cloth. The coverage gate (character import) decides.

Cut lines from her bones and body groups; shapes and colours by eye:
  bra     underband 2 cm under the lowest breast skin, scoop neck, straps over the shoulders,
          back panel 12 cm above the band; black, red underband
  shorts  waistband 2 cm under the lumbar bone (just below the navel), hem 1 cm over mid-thigh;
          black, red waistband
"""
import os
import sys

import bpy
import bmesh  # noqa: E402  (needs bpy first)
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OG_OUTFIT = 'OG Outfit'


def groups_w(ob, pred):
    idx = {g.index for g in ob.vertex_groups if pred(g.name)}
    w = np.zeros(len(ob.data.vertices))
    for v in ob.data.vertices:
        for e in v.groups:
            if e.group in idx:
                w[v.index] += e.weight
    return w


def named(*names):
    s = set(names)
    return lambda n: n in s


def neighbours(me):
    ed = np.array([e.vertices[:] for e in me.edges])
    nb = [[] for _ in range(len(me.vertices))]
    for i, j in ed:
        nb[i].append(j)
        nb[j].append(i)
    return ed, nb


def grow(mask, ed, rings):
    for _ in range(rings):
        m2 = mask.copy()
        m2[ed[mask[ed[:, 0]], 1]] = True
        m2[ed[mask[ed[:, 1]], 0]] = True
        mask = m2
    return mask


def exterior(co, tree, idx):
    """vertices with at least 4 of 26 ray directions free of the body are outside skin"""
    dirs = [Vector((x, y, z)).normalized() for x in (-1, 0, 1) for y in (-1, 0, 1)
            for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)]
    out = np.zeros(len(co), bool)
    for i in idx:
        p = Vector(co[i].tolist())
        free = sum(tree.ray_cast(p + d * 0.003, d, 0.6)[0] is None for d in dirs)
        out[i] = free >= 4
    return out


def boundary_loops(bm):
    left = {e for e in bm.edges if e.is_boundary}
    loops = []
    while left:
        e0 = left.pop()
        loop, v = [e0], e0.verts[1]
        while True:
            nxt = next((e for e in v.link_edges if e in left), None)
            if nxt is None:
                break
            left.discard(nxt)
            loop.append(nxt)
            v = nxt.other_vert(v)
        loops.append(loop)
    return loops


def cut_garment(src, sel, name, smooth_bust, trim, rgb, outline, ignore=None):
    """copy of the (shape-mixed) body keeping faces whose verts are all in `sel`; holes under
    20 cm round bridged; biggest piece kept; edge relaxed; fabric smoothed over skin detail and
    set 2.5 mm off it (the bust on a smoothed skin so it spans the cleavage, as a compression
    bra does); 1.2 mm thick. trim: ('below'|'above', z): faces past that height take the trim colour."""
    me = src.data
    co = np.array([(src.matrix_world @ v.co)[:] for v in me.vertices])
    ed, nb = neighbours(me)
    polys = [tuple(p.vertices) for p in me.polygons]
    tree = BVHTree.FromPolygons([Vector(c) for c in co], polys)
    sm = co.copy()
    for _ in range(20):
        sm = 0.5 * sm + 0.5 * np.array([sm[n].mean(0) if n else sm[i] for i, n in enumerate(nb)])
    tree_s = BVHTree.FromPolygons([Vector(c) for c in sm], polys)

    ob = src.copy()
    ob.data = src.data.copy()
    ob.name = ob.data.name = name
    src.users_collection[0].objects.link(ob)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not all(sel[v.index] for v in f.verts)],
                     context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    bridged = 0
    for loop in boundary_loops(bm):
        per = sum(e.calc_length() for e in loop)
        if per < 0.20:
            bmesh.ops.holes_fill(bm, edges=loop, sides=0)
            bridged += 1
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    seen, parts = set(), []
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, part = [v], []
        seen.add(v.index)
        while stack:
            x = stack.pop()
            part.append(x)
            for e in x.link_edges:
                y = e.other_vert(x)
                if y.index not in seen:
                    seen.add(y.index)
                    stack.append(y)
        parts.append(part)
    parts.sort(key=len)
    for part in parts[:-1]:
        bmesh.ops.delete(bm, geom=part, context='VERTS')
    inv, M = ob.matrix_world.inverted(), ob.matrix_world

    def settle(v, off=0.0025, pull=False, surf=None):
        p = M @ v.co
        loc, n, _, _ = (surf or tree).find_nearest(p)
        if loc is None:
            return
        n = n.normalized()
        h = (p - loc).dot(n)
        if pull or h < off:
            v.co = inv @ (loc + n * off)
    bnd = [v for v in bm.verts if v.is_boundary]
    for _ in range(25):                                    # relax the cut edge along itself
        new = {}
        for v in bnd:
            ns = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(ns) == 2:
                new[v] = 0.5 * v.co + 0.25 * (ns[0].co + ns[1].co)
        for v, c in new.items():
            v.co = c
        for v in bnd:
            settle(v, 0.001, pull=True)
    for _ in range(10):                                    # fabric spans skin detail
        new = {v: sum((e.other_vert(v).co for e in v.link_edges), Vector()) / len(v.link_edges)
               for v in bm.verts if not v.is_boundary}
        for v, c in new.items():
            v.co = 0.4 * v.co + 0.6 * c
    dl = bm.verts.layers.deform.active
    gb = {ob.vertex_groups[g.name].index for g in ob.vertex_groups if g.name.startswith('DEF-breast')}
    for v in bm.verts:
        bw = sum(w for g, w in v[dl].items() if g in gb) if dl is not None else 0.0
        if v.is_boundary:
            settle(v, 0.001, pull=True)
        elif smooth_bust and bw >= 0.1:
            settle(v, 0.003, pull=True, surf=tree_s)
            settle(v, 0.0008)
        else:                                              # snug, over the smoothed skin
            settle(v, 0.0025, pull=True, surf=tree_s)
            settle(v, 0.0012)
    # nearest-point settling can latch onto interior anatomy (these rigs carry it), leaving
    # fabric up to 1 cm under the visible skin, which then shows through (render 2026-12-16,
    # upper bust). hold_out: along the fabric normal nothing of the skin may lie outside it
    # (measured from 2 cm out inward, so the first hit is the outermost skin), then from the
    # skin's side: where the fabric spans a hollow (the cleavage) its faces cut the slopes
    # between fabric vertices, and skin found outside a face pushes that face's corners.
    # `ignore` skin (nipples, 2026-12-18) is left out: it is masked from render under the bra, so
    # the fabric spans it smoothly instead of tenting over it
    keep = np.ones(len(co), bool) if ignore is None else ~ignore
    tree_h = BVHTree.FromPolygons([Vector(c) for c in co], [p for p in polys if all(keep[k] for k in p)])
    sn = np.array([(src.matrix_world.to_3x3() @ v.normal).normalized()[:] for v in me.vertices])
    near = grow(sel, ed, 3)
    skin = np.nonzero(exterior(co, tree, np.nonzero(near)[0]) & keep)[0]      # no interior anatomy

    def hold_out(verts=None):
        for _ in range(3):
            bm.normal_update()
            moved = 0
            for v in (verts if verts is not None else bm.verts):
                p = M @ v.co
                n = (M.to_3x3() @ v.normal).normalized()
                if n.length < 0.5:
                    continue
                loc = tree_h.ray_cast(p + n * 0.02, -n, 0.02 + 0.004)[0]
                if loc is not None and (loc - p).dot(n) > -0.0008:
                    v.co = inv @ (loc + n * 0.0008)
                    moved += 1
            if not moved:
                break
        for _ in range(6):
            bm.faces.ensure_lookup_table()
            bt = BVHTree.FromBMesh(bm)
            bm.normal_update()
            push = {}
            for i in skin:
                p, n = Vector(co[i]), Vector(sn[i])
                hit = bt.ray_cast(inv @ (p - n * 1e-4), inv.to_3x3() @ -n, 0.012)
                if hit[0] is None or bt.ray_cast(inv @ (p + n * 1e-4), inv.to_3x3() @ n, 0.012)[0] is not None:
                    continue
                f = bm.faces[hit[2]]
                fn = (M.to_3x3() @ f.normal).normalized()
                d = (p - M @ hit[0]).dot(fn) + 0.0008
                if d > 0:
                    for v in f.verts:
                        push[v] = max(push.get(v, 0.0), d)
            if not push:
                break
            for v, d in push.items():
                v.co = inv @ (M @ v.co + (M.to_3x3() @ v.normal).normalized() * d)
    hold_out()
    if smooth_bust:
        # compression dome (2026-12-18); with the nipples ignored by hold_out nothing pins a
        # point into it (smoothing the whole cup pulled the cleavage span into the skin)
        cen = [co[ignore & (np.sign(co[:, 0]) == sg_)].mean(0) for sg_ in (1.0, -1.0)
               if ignore is not None and (ignore & (np.sign(co[:, 0]) == sg_)).any()]
        # the nipple patch is very dense (~900 fabric verts within 1.5 cm), so neighbour
        # smoothing cannot move a 1 cm point: the fabric within 2.5 cm of each nipple is pulled
        # onto a sphere fitted to the fabric 2.5-4 cm out wherever it stands above it, blended
        # in over 2.5 -> 1.5 cm
        for c_ in cen:
            vs = [(v, np.array((M @ v.co)[:])) for v in bm.verts]
            ring = np.array([p_ for v, p_ in vs if 0.025 < np.linalg.norm(p_ - c_) < 0.04])
            if len(ring) < 12:
                continue
            A_ = np.c_[2 * ring, np.ones(len(ring))]
            sol = np.linalg.lstsq(A_, (ring ** 2).sum(1), rcond=None)[0]
            cc_, R_ = sol[:3], float(np.sqrt(sol[3] + sol[:3] @ sol[:3]))
            for v, p_ in vs:
                dc = np.linalg.norm(p_ - c_)
                if dc >= 0.025 or v.is_boundary:
                    continue
                u = min(1.0, (0.025 - dc) / 0.01)
                w_ = u * u * (3 - 2 * u)
                r_ = np.linalg.norm(p_ - cc_)
                if r_ > R_:
                    q_ = cc_ + (p_ - cc_) / r_ * (R_ + (r_ - R_) * (1 - w_))
                    v.co = inv @ Vector(q_.tolist())
        hold_out()
    bm.to_mesh(ob.data)
    bm.free()
    me2 = ob.data
    # trim band: faces whose centre lies in the band (bind pose height)
    zt = np.array([(M @ p.center).z for p in me2.polygons])
    in_band = zt < trim[1] if trim[0] == 'below' else zt > trim[1]
    for md in [m for m in ob.modifiers if m.type != 'ARMATURE']:
        ob.modifiers.remove(md)
    so = ob.modifiers.new('thickness', 'SOLIDIFY')
    so.thickness, so.offset = 0.0012, 1.0
    if outline:                                            # same toon outline shell as her body
        ol = ob.modifiers.new('OH_OUTLINE', 'SOLIDIFY')
        ol.thickness, ol.use_flip_normals, ol.material_offset = -0.0005, True, 999
        ol.use_rim = False
    sub = ob.modifiers.new('Subdivision', 'SUBSURF')
    sub.levels, sub.render_levels = 1, 2
    for p in me2.polygons:
        p.use_smooth = True
    me2.materials.clear()
    for nm, c in ((name + ' fabric', rgb[0]), (name + ' trim', rgb[1])):
        m = bpy.data.materials.new(nm)
        m.use_nodes = True
        bs = m.node_tree.nodes['Principled BSDF']
        bs.inputs['Base Color'].default_value = (*c, 1.0)
        bs.inputs['Roughness'].default_value = 0.45
        if 'Sheen Weight' in bs.inputs:
            bs.inputs['Sheen Weight'].default_value = 0.25
        me2.materials.append(m)
    if outline:
        me2.materials.append(outline)
    for p, b_ in zip(me2.polygons, in_band):
        p.material_index = 1 if b_ else 0
    return ob, bridged


def main():
    src_path, out = os.path.abspath(sys.argv[-2]), os.path.abspath(sys.argv[-1])
    assert src_path != out, 'never write over the source file'
    bpy.ops.wm.open_mainfile(filepath=src_path, load_ui=False, use_scripts=False)
    gone = [o.name for o in list(bpy.data.collections[OG_OUTFIT].objects)]
    for n in gone:
        bpy.data.objects.remove(bpy.data.objects[n], do_unlink=True)
    body = bpy.data.objects['Body']
    # under a compression bra the nipple detail keys only print through the fabric: off, on the
    # body itself so the skin that renders matches the surface the bra is cut from
    for kn in ('Nipples Defined', 'Nipple Radius'):
        kb = body.data.shape_keys.key_blocks.get(kn) if body.data.shape_keys else None
        if kb is not None:
            kb.value = 0.0
    # compression (2026-12-18: the base mesh's nipples still printed through the bra with their
    # keys off): a compression bra flattens that tissue, so the body gets a 'KO compression' key
    # that presses the outer nipple skin onto a smooth surface fitted (quadratic) to the ring of
    # skin around it, and the bra is cut over that surface. Inward only, at most 12 mm
    tmp = body.copy()
    tmp.data = body.data.copy()
    body.users_collection[0].objects.link(tmp)
    if tmp.data.shape_keys and tmp.data.shape_keys.animation_data:
        for d in list(tmp.data.shape_keys.animation_data.drivers):
            tmp.data.shape_keys.animation_data.drivers.remove(d)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = tmp
    tmp.select_set(True)
    bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
    tmp.data.update()
    mix = np.array([v.co[:] for v in tmp.data.vertices])
    nrm = np.array([v.normal[:] for v in tmp.data.vertices])
    ed_c, nb_c = neighbours(tmp.data)
    bpy.data.objects.remove(tmp, do_unlink=True)
    nipw = groups_w(body, named('Nipple', 'Nipple.001'))
    tree_c = BVHTree.FromPolygons([Vector(c) for c in mix], [tuple(p.vertices) for p in body.data.polygons])
    cand = np.nonzero(grow(nipw > 0, ed_c, 2))[0]
    ext_c = exterior(mix, tree_c, cand)               # the nipple groups carry interior geometry
    dlt = np.zeros_like(mix)
    ids = []
    for sgn_ in (1.0, -1.0):                          # one breast at a time
        core = ext_c & (np.sign(mix[:, 0]) == sgn_)
        if core.sum() < 5:
            continue
        ring = grow(core, ed_c, 6) & ~grow(core, ed_c, 2)
        ring &= exterior(mix, tree_c, np.nonzero(ring)[0])
        P = mix[ring]
        n_ = nrm[ring].mean(0)
        n_ /= np.linalg.norm(n_)
        o_ = P.mean(0)
        u_ = np.cross(n_, [0.0, 0.0, 1.0])
        u_ /= np.linalg.norm(u_)
        v_ = np.cross(n_, u_)

        def feats(Q):
            a_, b_ = (Q - o_) @ u_, (Q - o_) @ v_
            return np.c_[np.ones(len(Q)), a_, b_, a_ * a_, a_ * b_, b_ * b_]
        coef = np.linalg.lstsq(feats(P), (P - o_) @ n_, rcond=None)[0]
        ci = np.nonzero(grow(core, ed_c, 1) & ~ring)[0]
        ci = ci[ext_c[ci] | core[ci]]
        h = (mix[ci] - o_) @ n_
        hf = feats(mix[ci]) @ coef
        push = np.clip(h - hf, 0.0, 0.012)            # inward only, at most 12 mm
        dlt[ci] = -push[:, None] * n_[None, :]
        ids += [int(k) for k, p_ in zip(ci, push) if p_ > 0]
    # ...and the breast shape itself (2026-12-18: the preset breasts are conical; the bra followed
    # the cone and its apex read as a point): the exterior breast skin smoothed inward, edge
    # pinned, at most 10 mm - a compression bra rounds the apex
    brw = groups_w(body, lambda n_: n_.startswith('DEF-breast'))
    rb = np.nonzero(brw > 0.3)[0]
    rb = rb[exterior(mix, tree_c, rb)[rb]]
    x_ = mix + dlt
    for _ in range(40):
        x_[rb] = 0.5 * x_[rb] + 0.5 * np.array([x_[nb_c[i]].mean(0) if nb_c[i] else x_[i] for i in rb])
    d2 = x_ - mix
    inw = -(d2 * nrm).sum(1)                          # > 0 = inward
    sc_ = np.where(inw > 0.010, 0.010 / np.maximum(inw, 1e-9), 1.0)
    d2 = np.where((inw > 0)[:, None], d2 * sc_[:, None], dlt)
    keep_ = np.zeros(len(mix), bool)
    keep_[rb] = True
    dlt = np.where(keep_[:, None], np.where((-(d2 * nrm).sum(1) < -(dlt * nrm).sum(1))[:, None], dlt, d2), dlt)
    ids = sorted(set(ids) | set(int(i) for i in rb))
    kc = body.shape_key_add(name='KO compression', from_mix=False)
    basis = body.data.shape_keys.reference_key
    for i in ids:
        kc.data[i].co = basis.data[i].co + Vector(dlt[i].tolist())
    kc.value = 1.0
    print('[prep_freya] compression verts', len(ids), 'max mm', round(float(np.linalg.norm(dlt, axis=1).max()) * 1000, 1))
    rig = next(m.object for m in body.modifiers if m.type == 'ARMATURE')

    # shape-mixed working copy (bind pose): the surface the garments are cut from
    src = body.copy()
    src.data = body.data.copy()
    src.name = 'KO cut source'
    body.users_collection[0].objects.link(src)
    ad = src.data.shape_keys.animation_data if src.data.shape_keys else None
    if ad:
        for d in list(ad.drivers):
            ad.drivers.remove(d)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = src
    src.select_set(True)
    bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
    for md in [m for m in src.modifiers if m.type != 'ARMATURE']:
        src.modifiers.remove(md)

    me = src.data
    co = np.array([(src.matrix_world @ v.co)[:] for v in me.vertices])
    ed, nb = neighbours(me)
    tree = BVHTree.FromPolygons([Vector(c) for c in co], [tuple(p.vertices) for p in me.polygons])
    W = rig.matrix_world
    bz = {n: (W @ rig.data.bones[n].head_local) for n in
          ('DEF-spine.001', 'DEF-spine.002', 'DEF-spine.003', 'DEF-spine.004', 'DEF-thigh.L.001')}
    breast = groups_w(src, lambda n: n.startswith('DEF-breast'))
    arm = groups_w(src, lambda n: any(n.startswith(p) for p in ('DEF-upper_arm', 'DEF-forearm', 'DEF-hand')))
    neck = groups_w(src, named('DEF-spine.004', 'DEF-spine.005', 'DEF-spine.006'))
    trunk = groups_w(src, named('DEF-spine', 'DEF-spine.001', 'DEF-spine.002', 'DEF-spine.003'))
    thigh = groups_w(src, lambda n: n.startswith(('DEF-thigh', 'DEF-pelvis')))
    shoulder = groups_w(src, lambda n: n.startswith('DEF-shoulder'))
    x, y, z = co[:, 0], co[:, 1], co[:, 2]
    zs = np.array([bz[k].z for k in ('DEF-spine.002', 'DEF-spine.003', 'DEF-spine.004')])
    ys = np.array([bz[k].y for k in ('DEF-spine.002', 'DEF-spine.003', 'DEF-spine.004')])
    yc = np.interp(z, zs, ys)
    front = y < yc
    bsel = breast > 0.3
    zb = z[bsel].min() - 0.02                        # underband
    ztop = z[bsel].max()
    sx = float(np.median(np.abs(x[bsel])))            # strap line over the breast centre
    # ---- bra -----------------------------------------------------------------------------
    neckline = ztop + 0.01 - 0.04 * np.clip(1 - np.abs(x) / 0.07, 0, 1)
    body_part = (arm < 0.3) & (neck < 0.5) & (z >= zb) & (z < bz['DEF-spine.004'].z + 0.02)
    panel = np.where(front, z <= neckline, z <= zb + 0.12)
    strap = (np.abs(np.abs(x) - sx) < 0.018) & (shoulder + trunk + breast > 0.3)
    f = np.where(body_part & (panel | strap), 1.0, -1.0)
    nip = groups_w(src, named('Nipple', 'Nipple.001')) > 0
    f = np.where(grow(nip, ed, 3), 1.5, f)
    for _ in range(6):
        f = 0.5 * f + 0.5 * np.array([f[n].mean() if n else f[i] for i, n in enumerate(nb)])
    sel_bra = (f > 0.0) | grow(nip, ed, 3)
    # ---- shorts --------------------------------------------------------------------------
    zw = bz['DEF-spine.001'].z - 0.02
    zh = bz['DEF-thigh.L.001'].z + 0.01
    gen = groups_w(src, named('Vagina and Anus')) > 0
    f = np.where((arm < 0.3) & (z >= zh) & (z <= zw) & (trunk + thigh > 0.3), 1.0, -1.0)
    f = np.where(grow(gen, ed, 3), 1.5, f)
    for _ in range(6):
        f = 0.5 * f + 0.5 * np.array([f[n].mean() if n else f[i] for i, n in enumerate(nb)])
    sel_sh = (f > 0.0) | grow(gen, ed, 3)
    # interior anatomy never becomes fabric
    cand = np.nonzero(sel_bra | sel_sh)[0]
    ext = exterior(co, tree, cand)
    sel_bra &= ext
    sel_sh &= ext
    outline = bpy.data.materials.get('OH_Outline_Material')
    black, red = (0.010, 0.010, 0.012), (0.42, 0.012, 0.018)
    bra, nb_ = cut_garment(src, sel_bra, 'KO Bra', True, ('below', zb + 0.025), (black, red), outline,
                          ignore=nip)
    sh, ns_ = cut_garment(src, sel_sh, 'KO Shorts', False, ('above', zw - 0.03), (black, red), outline)
    bpy.data.objects.remove(src, do_unlink=True)
    for o in (bra, sh):
        o.parent = body.parent
        o.matrix_parent_inverse = body.matrix_parent_inverse.copy()
    bpy.ops.wm.save_as_mainfile(filepath=out, relative_remap=True)
    print('[prep_freya]', {'removed': gone, 'bra_verts': len(bra.data.vertices),
                           'shorts_verts': len(sh.data.vertices), 'holes_bridged': [nb_, ns_],
                           'underband_z': round(zb, 3), 'neckline_top_z': round(ztop, 3),
                           'strap_x': round(sx, 3), 'waist_z': round(zw, 3), 'hem_z': round(zh, 3),
                           'interior_dropped': int((~ext[cand]).sum())})


if __name__ == '__main__':
    main()
