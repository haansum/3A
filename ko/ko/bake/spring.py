"""Spring-follow chains for hair (owner 2026-12-16: "make the hair move").

Each bone's tail is a point mass pulled toward where the bone would point if it were rigid
(a damped spring, natural frequency f, damping ratio zeta, damped relative to the target's own
motion so a rigid carry is not braked), under gravity, held at bone length from its head
(position-based constraint, velocity recomputed from the corrected position), pushed out of
sphere colliders on the body and kept above the canvas with tangential friction. The chain is
solved root to tip each sub-step (child heads ride the parent's simulated frame).

Fixed internal step (default 240 Hz) and the input frames interpolated in between, so a draft
(12 fps) and a full (24/30 fps) bake show the same motion at the same times.

Pure numpy: no bpy, so it is unit-tested (tests/test_spring.py). The bake converts the world
matrices it returns into pose-bone rotations. Parameters are by eye, not measured hair data.
"""
import numpy as np

G = 9.81


def quat_from_mat(R):
    t = np.trace(R)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = [0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = np.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        q = [(R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s]
    elif R[1, 1] > R[2, 2]:
        s = np.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        q = [(R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s]
    else:
        s = np.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        q = [(R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def mat_from_quat(q):
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def slerp(a, b, u):
    d = float(np.dot(a, b))
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        q = a + u * (b - a)
        return q / np.linalg.norm(q)
    th = np.arccos(d)
    return (np.sin((1 - u) * th) * a + np.sin(u * th) * b) / np.sin(th)


def rot_between(a, b):
    """smallest rotation taking unit vector a onto unit vector b"""
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.999999:                                   # opposite: any perpendicular axis
        p = np.cross(a, [1.0, 0, 0])
        if np.linalg.norm(p) < 1e-6:
            p = np.cross(a, [0, 1.0, 0])
        p /= np.linalg.norm(p)
        return 2 * np.outer(p, p) - np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def simulate_chain(parent_M, L, segs, fps, colliders=(), floor_z=None, freq=(2.5, 1.0),
                   zeta=0.3, gravity=1.0, radius=0.012, friction=0.3, hz=240, preroll=0.5,
                   face=None, max_angle=None, max_speed=None):
    """parent_M: (F, 4, 4) world matrix of the bone the chain hangs from, at each output frame.
    L: J local 4x4 matrices, bone j relative to bone j-1 (j=0: relative to the parent), at rest.
    segs: J strand segments, each in its bone's local frame (head -> next head). Not the bone
    axis: converted game rigs often point hair bones across the strand (Freya's point straight
    back while the strand hangs down, 2026-12-16), and the strand is what has to hang.
    colliders: [(centers (F, 3), r)] spheres following the body. floor_z: canvas height or None.
    freq: natural frequency (Hz) at the root and at the tip, geometric in between.
    face: optional keep-out in front of the face (owner 2026-12-16 "hair stays off her face"):
      (frames (F, 4, 4), half_width, (z_lo, z_hi)). Each frame's columns are her side, her
      forward and her up axes, its origin the skull centre. A strand point in front of it
      (forward > 0) within half_width to the side and between z_lo and z_hi is moved sideways
      to the nearer edge, so the hair parts around the face instead of hanging across it.
    max_angle: swing cone (degrees) of each segment about its rigid target direction. Hair has
      bending stiffness a point chain lacks; without a cone a head snap whips strands past
      ~150 deg, where the swing rotation is ill-defined and the cards spin (render 2026-12-16).
    max_speed: cap (m/s) on point speed. Position corrections (collisions, keep-out) become
      velocity in PBD; a large push otherwise flings the strand.
    Returns (F, J, 4, 4) world matrices of the chain bones."""
    parent_M = np.asarray(parent_M, float)
    F, J = len(parent_M), len(L)
    L = [np.asarray(m, float) for m in L]
    segs = np.asarray(segs, float).reshape(len(L), 3)
    fr = np.geomspace(freq[0], freq[1], J) if J > 1 else np.array([freq[0]])
    k = (2 * np.pi * fr) ** 2
    c = 2 * zeta * 2 * np.pi * fr
    gvec = np.array([0, 0, -G * gravity])
    cos_max = np.cos(np.radians(max_angle)) if max_angle is not None else None
    sin_max = np.sin(np.radians(max_angle)) if max_angle is not None else None
    n_sub = max(1, int(round(hz / fps)))
    dt = 1.0 / (fps * n_sub)
    pq = [quat_from_mat(m[:3, :3]) for m in parent_M]
    pp = parent_M[:, :3, 3]
    cols = [(np.asarray(cc, float), float(r)) for cc, r in colliders]
    if face is not None:
        fM = np.asarray(face[0], float)
        fq = [quat_from_mat(m[:3, :3]) for m in fM]
        fw, (flo, fhi) = float(face[1]), face[2]

    def parent_at(f, u):
        fa = None
        if f >= F - 1:
            if face is not None:
                fa = fM[F - 1]
            return parent_M[F - 1], [cc[F - 1] for cc, _ in cols], fa
        M = np.eye(4)
        M[:3, :3] = mat_from_quat(slerp(pq[f], pq[f + 1], u))
        M[:3, 3] = pp[f] + u * (pp[f + 1] - pp[f])
        if face is not None:
            fa = np.eye(4)
            fa[:3, :3] = mat_from_quat(slerp(fq[f], fq[f + 1], u))
            fa[:3, 3] = fM[f, :3, 3] + u * (fM[f + 1, :3, 3] - fM[f, :3, 3])
        return M, [cc[f] + u * (cc[f + 1] - cc[f]) for cc, _ in cols], fa

    # rigid start
    Ms = np.zeros((J, 4, 4))
    Mp = parent_M[0]
    for j in range(J):
        Ms[j] = Mp @ L[j]
        Mp = Ms[j]
    x = np.array([Ms[j, :3, 3] + Ms[j, :3, :3] @ segs[j] for j in range(J)])
    v = np.zeros((J, 3))
    T_last = x.copy()
    stats = {'floor_contacts': 0, 'collider_pushes': 0, 'face_pushes': 0}

    def step(Mpar, ccs, fa):
        Mp_ = Mpar
        for j in range(J):
            Mr = Mp_ @ L[j]
            head = Mr[:3, 3]
            sw = Mr[:3, :3] @ segs[j]
            length = np.linalg.norm(sw)
            axis = sw / length
            T = head + sw
            vT = (T - T_last[j]) / dt
            T_last[j] = T
            a = k[j] * (T - x[j]) - c[j] * (v[j] - vT) + gvec
            v[j] += a * dt
            xn = x[j] + v[j] * dt
            contact = False
            for _ in range(3):                    # length and collisions, projected in turn
                d = xn - head
                n = np.linalg.norm(d)
                xn = head + (d / n if n > 1e-9 else axis) * length
                if cos_max is not None:            # swing cone about the rigid direction
                    dn_ = (xn - head) / length
                    ca = dn_ @ axis
                    if ca < cos_max:
                        perp = dn_ - ca * axis
                        pn = np.linalg.norm(perp)
                        perp = perp / pn if pn > 1e-9 else np.cross(axis, [1.0, 0, 0]) / max(np.linalg.norm(np.cross(axis, [1.0, 0, 0])), 1e-9)
                        xn = head + (cos_max * axis + sin_max * perp) * length
                for (cc, r), cen in zip(cols, ccs):
                    e = xn - cen
                    m = np.linalg.norm(e)
                    if m < r + radius and m > 1e-9:
                        xn = cen + e / m * (r + radius)
                        stats['collider_pushes'] += 1
                if fa is not None:
                    # the whole segment, not only its tip: a strand whose ends sit either side of
                    # the face still crosses it. The segment is clipped to the slab in front of
                    # the face; its deepest point there swings the tip out by its overshoot over
                    # its lever (u), back to the side the segment is rooted on (the tip's side
                    # when the root is on the midline)
                    side = fa[:3, 0]
                    qh = fa[:3, :3].T @ (head - fa[:3, 3])
                    for _p in range(4):                  # swing, keep the length, re-test
                        qd = fa[:3, :3].T @ (xn - head)
                        u0, u1 = 0.0, 1.0                # clip the segment to the slab in front
                        for a_, b_ in ((qh[1], qd[1]), (qh[2] - flo, qd[2]), (fhi - qh[2], -qd[2])):
                            if abs(b_) < 1e-12:          # a_ + u*b_ > 0 must hold
                                if a_ <= 0:
                                    u0, u1 = 1.0, 0.0
                            elif b_ > 0:
                                u0 = max(u0, -a_ / b_)
                            else:
                                u1 = min(u1, -a_ / b_)
                        if u0 >= u1:
                            break
                        ref = qh[0] if abs(qh[0]) > 1e-3 else side @ (x[j] - fa[:3, 3])
                        sgn = np.sign(ref) or 1.0
                        # side coordinate is linear along the segment: its worst point is an end
                        us = u0 if sgn * (qh[0] + u0 * qd[0]) < sgn * (qh[0] + u1 * qd[0]) else u1
                        sw_ = qh[0] + us * qd[0]
                        if sgn * sw_ >= fw or us < 1e-3:  # clear, or the root itself is in front
                            break
                        xn = xn + side * (sgn * fw * 1.01 - sw_) / us
                        stats['face_pushes'] += 1
                        d = xn - head
                        xn = head + d / max(np.linalg.norm(d), 1e-9) * length
                if floor_z is not None and xn[2] < floor_z + radius:
                    xn[2] = floor_z + radius
                    contact = True
                    stats['floor_contacts'] += 1
            v[j] = (xn - x[j]) / dt
            if max_speed is not None:
                sp = np.linalg.norm(v[j])
                if sp > max_speed:
                    v[j] *= max_speed / sp
            if contact:
                v[j][:2] *= (1 - friction)
                v[j][2] = max(v[j][2], 0.0)
            x[j] = xn
            dn = (x[j] - head) / np.linalg.norm(x[j] - head)
            M = np.eye(4)
            M[:3, :3] = rot_between(axis, dn) @ Mr[:3, :3]
            M[:3, 3] = head
            Ms[j] = M
            Mp_ = M

    M0, c0, f0 = parent_at(0, 0.0)
    for _ in range(int(round(preroll / dt))):            # settle under gravity before frame 1
        step(M0, c0, f0)
    out = np.zeros((F, J, 4, 4))
    for f in range(F):
        out[f] = Ms
        if f < F - 1:
            for s in range(n_sub):
                Mpar, ccs, fa = parent_at(f, (s + 1) / n_sub)
                step(Mpar, ccs, fa)
    return out, stats
