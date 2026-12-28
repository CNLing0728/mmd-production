"""Minimum unsigned distance within a finite range for two triangulated surfaces.
NumPy only. Points are in a common Cartesian frame. No cloth thickness, orientation,
volumetric penetration or continuous collision test is inferred.
"""
import math
import numpy as np


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def fraction(a, b):
    return np.divide(a, b, out=np.zeros_like(a), where=b != 0)


def closest_aligned(a, b):
    """For each aligned pair of triangles return squared distance, two witnesses and feature type."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or a.shape != b.shape or not len(a):
        raise ValueError("Expected two equally sized nonempty triangle lists")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("Non-finite triangle coordinates")
    n = len(a)
    rows = np.arange(n)
    best = np.full(n, np.inf)
    pa = np.zeros((n, 3))
    pb = np.zeros_like(pa)
    kind = np.empty(n, dtype="U16")

    def consider(p, q, valid, label, reverse=False):
        p, q = np.broadcast_arrays(p, q)
        delta = p - q
        d2 = np.where(valid, dot(delta, delta), np.inf).reshape(n, -1)
        j = np.argmin(d2, axis=1)
        vals = d2[rows, j]
        mask = vals < best
        if not np.any(mask):
            return
        if reverse:
            p, q = q, p
        ids = (rows[mask], j[mask])
        best[mask] = vals[mask]
        pa[mask], pb[mask] = p.reshape(n, -1, 3)[ids], q.reshape(n, -1, 3)[ids]
        kind[mask] = label

    u = a[:, [1, 2, 0]] - a
    v = b[:, [1, 2, 0]] - b
    for x, y, dx, dy, rev in ((a, b, u, v, False), (b, a, v, u, True)):
        # Project onto the plane, then check the three inward half-planes.
        base = y[:, :1]
        normal = np.cross(dy[:, :1], y[:, 2:3] - base)
        length2 = dot(normal, normal)
        inward = np.cross(normal, dy)

        def inside(p):
            return (length2 > 0) & np.all(
                dot(p[:, :, None, :] - y[:, None, :, :], inward[:, None, :, :]) >= 0, axis=2)

        plane = dot(x - base, normal)
        den = dot(dx, normal)
        t = fraction(-plane, den)
        cross = x + np.clip(t, 0, 1)[:, :, None] * dx
        consider(cross, cross, (den != 0) & (t >= 0) & (t <= 1) & inside(cross),
                 "edge-face", rev)
        projection = x - fraction(plane, length2)[:, :, None] * normal
        consider(x, projection, inside(projection), "face-vertex" if rev else "vertex-face", rev)
        # Project all endpoints onto opposing finite edges. Includes point edges.
        p = x[:, :, None]
        q, e = y[:, None], dy[:, None]
        t = np.clip(fraction(dot(p - q, e), dot(e, e)), 0, 1)
        consider(p, q + t[..., None] * e, True, "edge-vertex" if rev else "vertex-edge", rev)

    # Interior of each of the nine edge pairs. Parallel segments use endpoint tests.
    p, q = a[:, :, None], b[:, None]
    e, f = u[:, :, None], v[:, None]
    normal = np.cross(e, f)
    square = dot(normal, normal)
    s = fraction(dot(np.cross(q - p, f), normal), square)
    t = fraction(dot(np.cross(q - p, e), normal), square)
    valid = (square > 0) & (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)
    consider(p + s[..., None] * e, q + t[..., None] * f, valid, "edge-edge")
    if not np.isfinite(best).all():
        raise FloatingPointError("Could not evaluate triangles at this scale")
    return best, pa, pb, kind


def candidates(a, b, radius):
    """Enumerate a superset of all in-range triangle pairs with bounded block memory."""
    lo = (a.min(axis=1), b.min(axis=1))
    hi = (a.max(axis=1), b.max(axis=1))
    centers = tuple((p + q) * .5 for p, q in zip(lo, hi))
    todo = [(np.arange(len(a)), np.arange(len(b)))]
    while todo:
        x, y = todo.pop()
        for side in (0, 1):
            block, other = (x, y) if side == 0 else (y, x)
            left = lo[1 - side][other].min(axis=0) - radius
            right = hi[1 - side][other].max(axis=0) + radius
            keep = np.all((lo[side][block] <= right) & (hi[side][block] >= left), axis=1)
            if side == 0:
                x = block[keep]
            else:
                y = block[keep]
            if not len(x) or not len(y):
                break
        if not len(x) or not len(y):
            continue
        if len(x) * len(y) > 32768:
            side = int(len(y) > len(x))
            block = y if side else x
            pts = centers[side][block]
            axis = np.ptp(pts, axis=0).argmax()
            order = block[np.argsort(pts[:, axis], kind="stable")]
            for part in (order[:len(order)//2], order[len(order)//2:]):
                todo.append((x, part) if side else (part, y))
            continue
        dx = np.maximum(0., np.maximum(lo[0][x, None] - hi[1][None, y],
                                      lo[1][None, y] - hi[0][x, None]))
        i, j = np.nonzero(dot(dx, dx) <= radius * radius)
        for k in range(0, len(i), 1024):
            yield x[i[k:k+1024]], y[j[k:k+1024]]


def nearest(a, b, limit):
    """Return None above limit. Face numbers index the input triangle lists, starting at zero."""
    if type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0:
        raise ValueError("Specify a finite positive search distance")
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    for t in (a, b):
        if t.ndim != 3 or t.shape[1:] != (3, 3) or not len(t) or not np.isfinite(t).all():
            raise ValueError("Expected nz x 3 x 3 finite triangles")
    best = None
    # Round the broad-phase range outwards. Compare the final distance to the user's limit.
    extent = max(1., float(np.max(np.abs(a))), float(np.max(np.abs(b))), limit)
    radius = limit + np.finfo(float).eps * 32 * extent
    for i, j in candidates(a, b, radius):
        distances, p, q, kinds = closest_aligned(a[i], b[j])
        k = np.argmin(distances)
        d = math.sqrt(float(distances[k]))
        if d <= limit and (best is None or d < best["distance"]):
            best = dict(distance=d, faces=[int(i[k]), int(j[k])],
                        points=[p[k].tolist(), q[k].tolist()], feature=str(kinds[k]))
            if d == 0:
                return best
    return best
