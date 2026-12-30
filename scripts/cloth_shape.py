"""Bound local rest-pose distortion of PMX clothing, using the float32 values written to disk."""
from __future__ import annotations

from collections import defaultdict
import math
import struct

XYZ = struct.Struct("<3f")


def delta(a, b):
    return a[0]-b[0], a[1]-b[1], a[2]-b[2]


def triangle(a, b, c):
    u, v = delta(b, a), delta(c, a)
    n = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
    lengths = (math.hypot(*u), math.hypot(*v), math.dist(b, c))
    area = math.hypot(*n)
    normal = tuple(x/area for x in n) if area else None
    return lengths, normal, area  # twice the area, for relative measurements


def quality(before, after):
    """Symmetric edge factor, dot of original and edited face normals, collapsed flag."""
    old, n = before[:2]
    new, m = after[:2]
    factor = 1.
    for a, b in zip(old, new):
        if a != b:
            if not min(a, b):
                return math.inf, -1., True
            factor = max(factor, a/b, b/a)
    if n is None:
        return factor, 1., False  # The original face has no defined normal.
    if m is None:
        return factor, -1., True
    return factor, max(-1., min(1., sum(x*y for x, y in zip(n, m)))), False


def limit_push(model, edits, options, *, zone_by_vertex=None):
    """Shrink offending displacements together, including coincident UV-split siblings."""
    if not isinstance(options, dict) or set(options) - {"max_angle_deg", "max_edge_ratio", "min_area_ratio"}:
        raise ValueError("shape_guard expects max_angle_deg, max_edge_ratio or min_area_ratio")
    floor = options.get("min_area_ratio", .25)
    if type(floor) not in (float, int) or not 0 < floor <= 1:
        raise ValueError("min_area_ratio must be in (0, 1]")
    zones = zone_by_vertex or {}
    angle = options.get("max_angle_deg", 50.)
    ratio = options.get("max_edge_ratio", 1.6)
    for x, low, high in ((angle, 1., 85.), (ratio, 1., 4.)):
        if type(x) not in (int, float) or not low <= x <= high:
            raise ValueError("invalid shape_guard limit")
    threshold = math.cos(math.radians(angle))
    pos = model.pos
    requested = {i: p for i, (_, p) in edits.items() if p is not None}
    groups = defaultdict(list)
    for i in requested:
        groups[pos[i]].append(i)
    faces = [(f, triangle(*(pos[i] for i in f)), mat, index)
             for mat, part in enumerate(model.parts) for index, f in enumerate(part)
             if any(i in requested for i in f)] if requested else []
    points = {i: XYZ.unpack(XYZ.pack(*p)) for i, p in requested.items()}
    factors = {}
    report = dict(max_angle_deg=angle, max_edge_ratio=ratio, min_area_ratio=floor,
                  checked_faces=len(faces),
                  original_degenerate_faces=sum(old[2] == 0 for _,old,_,_ in faces))
    # Recheck neighbours after each reduction. A final zero step guarantees a bounded fallback.
    for iteration in range(34):
        rejected = set()
        worst, cosine, invalid, reversed_count, collapsed = 1., 1., 0, 0, 0
        minimum, witness, area_violations = None, None, 0
        for face, old, mat, index in faces:
            new = triangle(*(points.get(i, pos[i]) for i in face))
            scale, alignment, flat = quality(old, new)
            worst, cosine = max(worst, scale), min(cosine, alignment)
            collapsed += int(flat)
            reversed_count += int(not flat and alignment <= 0)
            # Compare float32 coordinates against the original, never the previous retry.
            fraction = new[2] / old[2] if old[2] else None
            if fraction is not None and (minimum is None or fraction < minimum):
                minimum = fraction
                witness = dict(material_id=mat, face_in_material=index, vertex_indices=list(face),
                               zones=sorted({zones[i] for i in face if zones.get(i)}))
            too_small = fraction is not None and fraction < floor
            area_violations += int(too_small)
            if flat or too_small or alignment < threshold or scale > ratio:
                invalid += 1
                rejected.update(pos[i] for i in face if i in points and points[i] != pos[i])
        stats = dict(outside_limits=invalid, reversed_faces=reversed_count,
                     area_violations=area_violations, min_area_ratio=minimum, min_area_face=witness,
                     collapsed_faces=collapsed, max_angle_deg=math.degrees(math.acos(cosine)),
                     max_edge_ratio=worst if math.isfinite(worst) else None)
        if not iteration:
            report["proposed"] = stats
        if not invalid:
            report["applied"] = stats
            break
        if not rejected or iteration == 33:
            raise ValueError("unable to limit garment face distortion")
        if iteration == 32:
            # Keep other islands intact if one thin or highly constrained patch
            # never converges. Faces sharing a displaced point form a component.
            neighbors = defaultdict(set)
            for face, _, _, _ in faces:
                linked = {pos[i] for i in face if i in points and points[i] != pos[i]}
                for p in linked:
                    neighbors[p].update(linked)
            pending = list(rejected)
            while pending:
                adjacent = neighbors[pending.pop()] - rejected
                rejected.update(adjacent)
                pending.extend(adjacent)
        for p in rejected:
            f = factors[p] = factors.get(p, 1.) * .75 if iteration < 32 else 0.
            for i in groups[p]:
                candidate = tuple(a+(b-a)*f for a, b in zip(p, requested[i]))
                points[i] = XYZ.unpack(XYZ.pack(*candidate))
    limited = {i for p in factors for i in groups[p]}
    cancelled = set()
    for i in limited:
        skin, _ = edits[i]
        new = points[i]
        if new == pos[i]:
            cancelled.add(i)
            if skin is None:
                del edits[i]
                continue
            new = None
        edits[i] = skin, new
    report.update(limited_vertices=len(limited), cancelled_vertices=len(cancelled),
                  sample_ids=sorted(limited)[:20])
    return report, limited, cancelled

