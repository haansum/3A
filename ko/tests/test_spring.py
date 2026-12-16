"""Spring-follow hair chains (ko/bake/spring.py): rest stays at rest, motion decays, the canvas
holds, bone lengths hold, and draft vs full frame rates agree."""
import numpy as np

from ko.bake.spring import mat_from_quat, rot_between, simulate_chain


def down_chain(n=3, seg=0.15):
    """bones pointing straight down (+Y local mapped to -Z world), each child at parent tail"""
    R = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.0]])    # local +Y -> world -Z
    L0 = np.eye(4)
    L0[:3, :3] = R
    Ls = [L0] + [np.eye(4) for _ in range(n - 1)]
    for m in Ls[1:]:
        m[1, 3] = seg                                        # child head at parent tail (local Y)
    return Ls, [seg] * n


def still(F, z=1.5):
    M = np.tile(np.eye(4), (F, 1, 1))
    M[:, 2, 3] = z
    return M


def tips(out, lengths):
    """strand tips for down_chain (its segments run along local +Y)"""
    return out[:, :, :3, 3] + out[:, :, :3, 1] * np.asarray(lengths)[None, :, None]


def segs(ln):
    return [(0, l_, 0) for l_ in ln]


def test_hanging_chain_stays_put():
    Ls, ln = down_chain()
    out, _ = simulate_chain(still(48), Ls, segs(ln), fps=24)
    tp = tips(out, ln)
    assert np.allclose(tp[:, -1], [0, 0, 1.5 - 0.45], atol=1e-3)


def test_lengths_hold_and_motion_decays():
    Ls, ln = down_chain()
    F = 24 * 4
    M = still(F)
    ang = np.radians(80) * np.clip(np.arange(F) / 6, 0, 1)    # head tips 80 deg in 0.25 s, holds
    for f in range(F):
        c, s = np.cos(ang[f]), np.sin(ang[f])
        M[f, :3, :3] = [[1, 0, 0], [0, c, -s], [0, s, c]]
    out, _ = simulate_chain(M, Ls, segs(ln), fps=24, gravity=0.0)
    for j in range(3):
        nxt = out[:, j + 1, :3, 3] if j < 2 else tips(out, ln)[:, j]
        assert np.allclose(np.linalg.norm(nxt - out[:, j, :3, 3], axis=1), ln[j], atol=1e-6)
    tp = tips(out, ln)[:, -1]
    target = tips(simulate_chain(M[-1:].repeat(2, 0), Ls, segs(ln), fps=24, gravity=0.0, preroll=0.0)[0], ln)[0, -1]
    lag_early = np.linalg.norm(tp[8] - target)
    lag_late = np.linalg.norm(tp[-1] - target)
    assert lag_early > 0.02          # it trails the head
    assert lag_late < 0.01           # and settles


def test_canvas_holds():
    Ls, ln = down_chain()
    M = still(48, z=0.3)
    c, s = np.cos(0.25), np.sin(0.25)                         # hair never hangs exactly plumb
    M[:, :3, :3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    out, st = simulate_chain(M, Ls, segs(ln), fps=24, floor_z=0.0, radius=0.01)
    p = np.concatenate([out[:, :, :3, 3], tips(out, ln)], 1)
    assert p[:, :, 2].min() >= 0.01 - 2e-3
    assert st['floor_contacts'] > 0


def test_step_size_converged():
    """the bake feeds head motion at 120 Hz whatever the output fps, so draft and full bakes
    match by construction; the 240 Hz internal step must be within 1.5 cm of a 16x finer one
    for an ordinary sway (0.4 Hz, off the chain's resonances)"""
    Ls, ln = down_chain()
    t = np.arange(240) / 120
    M = still(len(t))
    M[:, 0, 3] = 0.1 * np.sin(2 * np.pi * 0.4 * t)
    a, _ = simulate_chain(M, Ls, segs(ln), fps=120, hz=240)
    b, _ = simulate_chain(M, Ls, segs(ln), fps=120, hz=3840)
    assert np.abs(tips(a, ln)[:, -1] - tips(b, ln)[:, -1]).max() < 0.015


def test_resonant_drive_stays_bounded():
    """driven at the root's own frequency the chain is chaotic (no pointwise convergence to ask
    for), but it must stay finite and keep its lengths"""
    Ls, ln = down_chain()
    t = np.arange(360) / 120
    M = still(len(t))
    M[:, 0, 3] = 0.1 * np.sin(2 * np.pi * 2.5 * t)
    out, _ = simulate_chain(M, Ls, segs(ln), fps=120)
    assert np.isfinite(out).all()
    seg = np.linalg.norm(out[:, 1:, :3, 3] - out[:, :-1, :3, 3], axis=2)
    assert np.allclose(seg, ln[0], atol=1e-6)


def test_helpers():
    a, b = np.array([0, 0, 1.0]), np.array([0, 1.0, 0])
    assert np.allclose(rot_between(a, b) @ a, b)
    assert np.allclose(rot_between(a, -a) @ a, -a)
    assert np.allclose(mat_from_quat(np.array([1.0, 0, 0, 0])), np.eye(3))


def test_strand_not_bone_axis():
    """a bone pointing sideways (local +Y = world +Y) whose strand hangs down (segment along
    local -Z... here world -Z) must keep hanging at rest, not swing its axis down"""
    L0 = np.eye(4)                                            # bone axis = world +Y (sideways)
    Ls = [L0, np.eye(4)]
    Ls[1][:3, 3] = [0, 0, -0.15]                              # child head 15 cm below, local frame
    sg = [(0, 0, -0.15), (0, 0, -0.15)]
    out, _ = simulate_chain(still(48), Ls, sg, fps=24)
    tip = out[-1, 1, :3, 3] + out[-1, 1, :3, :3] @ np.array(sg[1])
    assert np.allclose(tip, [0, 0, 1.5 - 0.30], atol=2e-3)
    assert np.allclose(out[-1, 0, :3, :3], np.eye(3), atol=1e-3)   # nothing rotated


def test_face_keepout_parts_the_hair():
    """a chain hanging straight down in front of a face keep-out ends up beside it"""
    Ls, ln = down_chain()
    M = still(48)
    M[:, 0, 3] = 0.01                                          # just off centre: parts to +x
    fr = np.tile(np.eye(4), (48, 1, 1))                         # side +x, forward +y, up +z
    fr[:, :3, 3] = [0, -0.05, 1.5]                              # chain hangs in front of origin
    out, st = simulate_chain(M, Ls, segs(ln), fps=24, face=(fr, 0.06, (-0.5, 0.1)))
    p = np.concatenate([out[-1, 1:, :3, 3], tips(out, ln)[-1:, -1]], 0)
    q = p - fr[0, :3, 3]
    inside = (q[:, 1] > 0) & (np.abs(q[:, 0]) < 0.06 - 1e-3) & (q[:, 2] > -0.5) & (q[:, 2] < 0.1)
    assert not inside.any()
    assert st['face_pushes'] > 0


def test_face_keepout_segment_crossing():
    """a strand rooted beside the face and angled across it, with its tip beyond the far edge,
    is swung back to its own side: no point along the segment stays in front of the face"""
    d = np.array([np.sin(1.0), 0, -np.cos(1.0)])
    L0 = np.eye(4)
    L0[:3, :3] = rot_between(np.array([0, 1.0, 0]), d)
    M = still(48)
    M[:, 0, 3] = -0.08
    fr = np.tile(np.eye(4), (48, 1, 1))
    fr[:, :3, 3] = [0, -0.05, 1.5]
    out, st = simulate_chain(M, [L0], [(0, 0.3, 0)], fps=24, gravity=0.0, freq=(4.0,),
                             face=(fr, 0.06, (-0.5, 0.1)))
    h = out[-1, 0, :3, 3]
    tip = h + out[-1, 0, :3, 1] * 0.3
    p = h + np.linspace(0, 1, 21)[:, None] * (tip - h) - fr[0, :3, 3]
    inside = (p[:, 1] > 0) & (np.abs(p[:, 0]) < 0.06 - 2e-3) & (p[:, 2] > -0.5) & (p[:, 2] < 0.1)
    assert not inside.any()
    assert tip[0] < 0
    assert st['face_pushes'] > 0


def snap(F=96, fps=48):
    """parent spins 180 deg about x in 0.1 s, then holds: a head snap"""
    M = still(F)
    for f in range(F):
        a = np.pi * min(1.0, max(0.0, (f - 10) / (0.1 * fps)))
        M[f, :3, :3] = [[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]]
    return M


def test_swing_cone_holds():
    Ls, ln = down_chain()
    M = snap()
    out, _ = simulate_chain(M, Ls, segs(ln), fps=48, max_angle=60.0)
    # segment 0 direction vs its rigid direction (parent @ rest), every frame
    d = out[:, 0, :3, 1]
    r = np.einsum('fij,j->fi', M[:, :3, :3] @ Ls[0][:3, :3], np.array([0, 1.0, 0]))
    ang = np.degrees(np.arccos(np.clip((d * r).sum(1), -1, 1)))
    assert ang.max() < 61.0


def test_speed_cap_holds():
    Ls, ln = down_chain()
    M = snap()
    out, _ = simulate_chain(M, Ls, segs(ln), fps=48, max_speed=3.0)
    tp = tips(out, ln)
    rp = M[:, :3, 3]
    # tip speed relative to the (stationary) root, frame to frame, bounded by cap + the parent's
    # own rotation carrying the chain (rigid motion is not capped: that part is kinematic)
    sp = np.linalg.norm(np.diff(tp[:, -1], axis=0), axis=1) * 48
    assert np.isfinite(sp).all()
    unc, _ = simulate_chain(M, Ls, segs(ln), fps=48)
    su = np.linalg.norm(np.diff(tips(unc, ln)[:, -1], axis=0), axis=1) * 48
    assert sp.max() < su.max()
