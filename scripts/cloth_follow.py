#!/usr/bin/env python3
"""Fit selected clothing to a body in one PMX. No external dependencies or texture access."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys

from cloth_shape import limit_push
from mmd_probe import Reader, pmx

EPS = 1e-7


def minus(p, q):
    return p[0]-q[0], p[1]-q[1], p[2]-q[2]


def dot(u, v):
    return u[0]*v[0] + u[1]*v[1] + u[2]*v[2]


def unit(v):
    length = math.sqrt(dot(v, v))
    return tuple(x / length for x in v) if length > 1e-12 else (0., 0., 0.)


def blend(points, weights):
    return tuple(sum(x*w for x, w in zip(axis, weights)) for axis in zip(*points))


def nearest(p, a, b, c):
    """Barycentrics of closest point on a nondegenerate triangle (including its edges)."""
    u, v, t = minus(b, a), minus(c, a), minus(p, a)
    d1, d2 = dot(u, t), dot(v, t)
    if d1 <= 0 and d2 <= 0:
        return 1., 0., 0.
    t = minus(p, b)
    d3, d4 = dot(u, t), dot(v, t)
    if d3 >= 0 and d4 <= d3:
        return 0., 1., 0.
    z = d1*d4 - d3*d2
    if z <= 0 and d1 >= 0 and d3 <= 0:
        k = d1 / (d1-d3)
        return 1-k, k, 0.
    t = minus(p, c)
    d5, d6 = dot(u, t), dot(v, t)
    if d6 >= 0 and d5 <= d6:
        return 0., 0., 1.
    y = d5*d2 - d1*d6
    if y <= 0 and d2 >= 0 and d6 <= 0:
        k = d2 / (d2-d6)
        return 1-k, 0., k
    x = d3*d6 - d5*d4
    if x <= 0 and d4 >= d3 and d5 >= d6:
        k = (d4-d3) / (d4-d3+d5-d6)
        return 0., 1-k, k
    s = x+y+z
    return x/s, y/s, z/s


def usable(a, b, c):
    u, v = minus(b, a), minus(c, a)
    return dot(u, u)*dot(v, v)*(1-1e-12) > dot(u, v)**2


class Tree:
    """Median-split AABB tree. Bound query distance before looking up surface weights."""
    def __init__(self, faces, pos):
        self.pos = pos
        self.bounds = []
        for i in range(3):
            axis = [pos[j][i] for face in faces for j in face]
            self.bounds.append((min(axis), max(axis)))
        self.children = ()
        if len(faces) <= 10:
            self.faces = faces
        else:
            k = max(range(3), key=lambda i: self.bounds[i][1]-self.bounds[i][0])
            faces.sort(key=lambda f: sum(pos[j][k] for j in f))
            mid = len(faces)//2
            self.children = Tree(faces[:mid], pos), Tree(faces[mid:], pos)

    def distance2(self, p):
        distance = 0.
        for (lo, hi), x in zip(self.bounds, p):
            if x < lo:
                distance += (lo-x)*(lo-x)
            elif x > hi:
                distance += (x-hi)*(x-hi)
        return distance

    def search(self, p, best):
        if self.children:
            a, b = self.children
            da, db = a.distance2(p), b.distance2(p)
            if db < da:
                a, b, da, db = b, a, db, da
            if da <= best[0]:
                best = a.search(p, best)
            if db <= best[0]:
                best = b.search(p, best)
        else:
            for face in self.faces:
                i, j, k = face
                a, b, c = self.pos[i], self.pos[j], self.pos[k]
                weights = nearest(p, a, b, c)
                x, y, z = weights
                delta = (p[0]-(a[0]*x+b[0]*y+c[0]*z),
                         p[1]-(a[1]*x+b[1]*y+c[1]*z),
                         p[2]-(a[2]*x+b[2]*y+c[2]*z))
                d = dot(delta, delta)
                if d < best[0] or (d == best[0] and face < best[1]):
                    best = d, face, weights, delta
        return best


def encode(weights, size):
    """Write normalized BDEF, keeping at most four nonzero influences."""
    top = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    top = [(i, w) for i, w in top if w > EPS]
    total = sum(w for _, w in top)
    if not total:
        raise ValueError("empty binding")
    ids, values = zip(*[(i, w/total) for i, w in top])
    fmt = {1: "b", 2: "h", 4: "i"}[size]
    if len(ids) == 1:
        return struct.pack("<B"+fmt, 0, *ids)
    if len(ids) == 2:
        return struct.pack("<B"+fmt*2+"f", 1, *ids, values[0])
    return struct.pack("<B"+fmt*4+"4f", 2, *ids, *([-1]*(4-len(ids))),
                       *values, *([0.]*(4-len(ids))))


def selection(names, values, key):
    if not isinstance(values, list) or not values:
        raise ValueError(f"{key} needs a nonempty array of exact names or zero-based IDs")
    ids = set()
    for x in values:
        if isinstance(x, str) and names.count(x) == 1:
            ids.add(names.index(x))
        elif type(x) is int and 0 <= x < len(names):
            ids.add(x)
        else:
            raise ValueError(f"missing, ambiguous or invalid {key}: {x!r}")
    return ids


class Model:
    def __init__(self, data):
        self.data = data
        self.sha = hashlib.sha256(data).hexdigest()
        g = {"spans": []}
        self.info, _ = pmx(Reader(io.BytesIO(data)), rig=True, geometry=g)
        if self.info["warnings"] or self.info["unread_bytes"] or self.info["soft_bodies_count_only"]:
            raise ValueError("check PMX warnings, trailing bytes or unsupported soft bodies")
        self.spans = g["spans"]
        self.size = g["bone_bytes"]
        self.prefix = 32 + 16*g["extra_uv"]
        self.pos, self.norm, self.skin = [], [], []
        for row in struct.iter_unpack("<6f", g["pn"]):
            if not all(map(math.isfinite, row)):
                raise ValueError("nonfinite PMX geometry")
            self.pos.append(row[:3])
            self.norm.append(unit(row[3:]))
        for row in struct.iter_unpack("<4i4f", g["skin"]):
            weights = defaultdict(float)
            for i, w in zip(row[:4], row[4:]):
                if w < -EPS or (w > 0 and not 0 <= i < len(self.info["bones"])):
                    raise ValueError("invalid PMX skin")
                if w > 0:
                    weights[i] += w
            total = sum(weights.values())
            if abs(total-1) > .001:
                raise ValueError("unnormalized PMX skin")
            self.skin.append({i: w/total for i, w in weights.items()})
        fmt = {1: "B", 2: "H", 4: "I"}[g["index_bytes"]]
        faces = list(struct.iter_unpack("<"+fmt*3, g["indices"]))
        if any(max(f) >= len(self.pos) for f in faces):
            raise ValueError("triangle index out of range")
        self.parts = [faces[start//3:(start+n)//3] for start, n, _ in g["parts"]]
        self.dynamic = set()
        children = defaultdict(list)
        for i, b in enumerate(self.info["rig"]):
            children[b["parent"]].append(i)
            if any(mode in (1, 2) for mode, _ in b["rigid"]):
                self.dynamic.add(i)
        pending = list(self.dynamic)
        while pending:
            for k in children[pending.pop()]:
                if k not in self.dynamic:
                    self.dynamic.add(k)
                    pending.append(k)

    def inventory(self):
        mats = []
        for index, faces in enumerate(self.parts):
            ids = {i for f in faces for i in f}
            hits = Counter(k for i in ids for k in self.skin[i])
            mats.append(dict(id=index, name=self.info["materials"][index], vertices=len(ids),
                             bounds_xyz=[[min(axis), max(axis)] for axis in zip(*(self.pos[i] for i in ids))],
                             dynamic_vertices=sum(not self.dynamic.isdisjoint(self.skin[i]) for i in ids),
                             influences=[dict(id=k, name=self.info["bones"][k], count=n,
                                              dynamic=k in self.dynamic) for k, n in hits.most_common()]))
        return dict(sha256=self.sha, materials=mats, units="PMX xyz, Y up")

    def rewrite(self, changes):
        """Splice byte ranges, never exporting or rebuilding unrelated PMX sections."""
        out = bytearray()
        cursor = 0
        sizes = (self.size, 2*self.size+4, 4*self.size+16)
        for i in sorted(changes):
            binding, point = changes[i]
            start, kind = self.spans[i]
            if point is not None:
                at = start-self.prefix
                out.extend(self.data[cursor:at])
                out.extend(struct.pack("<3f", *point))
                cursor = at+12
            if binding is not None:
                out.extend(self.data[cursor:start])
                out.extend(binding)
                cursor = start+1+sizes[kind]
        out.extend(self.data[cursor:])
        return bytes(out)


def smooth(x):
    t = min(1., max(0., x))
    return t*t*(3-2*t)


def number(x, key, lo=0., hi=math.inf):
    if type(x) not in (int, float) or not math.isfinite(x) or not lo <= x <= hi:
        raise ValueError(f"invalid {key}")
    return x


def normalized_delta(a, b):
    return .5*sum(abs(a.get(i, 0.)-b.get(i, 0.)) for i in a.keys() | b.keys())


PARAMETERS = {"radius", "strength", "keep_bones", "source_bones", "y_range", "y_fade",
              "min_dot", "gap", "max_push", "max_excluded_weight", "spread_steps"}
SOURCE = {"body", "body_vertices", "sha256", "shape_guard"}
TARGET = {"cloth", "vertices", "dominant_bones"}


def _plans(model, plan):
    if not isinstance(plan, dict):
        raise ValueError("expected a fit plan object")
    if "sha256" in plan and plan["sha256"] != model.sha:
        raise ValueError("PMX digest changed, inspect again")
    if "zones" not in plan:
        if set(plan) - (SOURCE | PARAMETERS | TARGET):
            raise ValueError("unknown fit parameter")
        return [(None, plan)]
    zones = plan["zones"]
    if set(plan) - (SOURCE | PARAMETERS | {"zones"}) or not isinstance(zones, list) or not zones:
        raise ValueError("use nonempty zones with cloth and vertices inside each zone")
    common = {k: v for k, v in plan.items() if k in PARAMETERS}
    names, result = set(), []
    for zone in zones:
        if not isinstance(zone, dict) or set(zone) - (PARAMETERS | TARGET | {"name"}):
            raise ValueError("expected a zone object with known parameters")
        label = zone.get("name")
        if not isinstance(label, str) or not label.strip() or label.strip() in names:
            raise ValueError("each zone needs a unique nonempty name")
        names.add(label.strip())
        params = {**common, **zone}
        # Defaults cannot silently undo global bone protections.
        for key in ("keep_bones", "source_bones"):
            if key in common and key in zone:
                base = selection(model.info["bones"], common[key], key)
                local = selection(model.info["bones"], zone[key], key)
                if key == "source_bones" and not base.issuperset(local):
                    raise ValueError(f"{label}: source_bones exceeds the global list")
                if key == "keep_bones":
                    params[key] = sorted(base | local)
        result.append((label.strip(), params))
    return result


def _surface(model, plan):
    body = selection(model.info["materials"], plan.get("body"), "body")
    surface = [f for k in sorted(body) for f in model.parts[k]]
    source_ids = None
    if "body_vertices" in plan:
        ids = plan["body_vertices"]
        vertices = {i for f in surface for i in f}
        if not isinstance(ids, list) or not ids or any(type(i) is not int or i not in vertices for i in ids):
            raise ValueError("body_vertices must be PMX indices of the body material")
        source_ids = set(ids)
        surface = [f for f in surface if source_ids.issuperset(f)]
    faces = [f for f in surface if usable(*(model.pos[i] for i in f))]
    if not faces:
        raise ValueError("no nondegenerate body triangles")
    tree = Tree(faces, model.pos)
    return body, source_ids, tree


def _spread(model, cloth, pushes, steps):
    """Propagate only along actual eligible edges, never across a nearby detached layer."""
    edges = set()
    for k in cloth:
        for a, b, c in model.parts[k]:
            for i, j in ((a, b), (b, c), (c, a)):
                p, q = model.pos[i], model.pos[j]
                if p != q and p in pushes and q in pushes:
                    edges.add((p, q) if p < q else (q, p))
    links = []
    for p, q in edges:
        align = dot(pushes[p][0], pushes[q][0])
        if align >= .5:
            links.append((p, q, min(align, 1.), math.dist(p, q)*.25))
    spread = set()
    for _ in range(steps):
        pending = {}
        for a, b, weight, falloff in links:
            for p, q in ((a, b), (b, a)):
                shift = min(pushes[p][2], pushes[q][1]*weight - falloff)
                if shift > pushes[p][1] + EPS and shift > pending.get(p, 0.):
                    pending[p] = shift
        if not pending:
            break
        for p, shift in pending.items():
            normal, _, cap = pushes[p]
            pushes[p] = normal, shift, cap
        spread.update(pending)
    return spread


def _fit_zone(model, plan, body, source_ids, tree, claimed):
    mats, bones = model.info["materials"], model.info["bones"]
    cloth = selection(mats, plan.get("cloth"), "cloth")
    if body & cloth and not (source_ids is not None and "vertices" in plan):
        raise ValueError("shared materials need explicit, disjoint body_vertices and vertices")
    radius = number(plan.get("radius"), "radius", 1.e-8, 1.e5)
    strength = number(plan.get("strength", .85), "strength", 0., 1.)
    min_dot = number(plan.get("min_dot", 0.), "min_dot", -1., 1.)
    gap = number(plan.get("gap", 0.), "gap", 0., radius)
    cap = number(plan.get("max_push", 0.), "max_push", 0., radius)
    if bool(gap) != bool(cap) or (not strength and not gap):
        raise ValueError("gap and max_push must be enabled together, choose at least one edit")
    steps = plan.get("spread_steps", 0)
    if type(steps) is not int or not 0 <= steps <= 8 or (steps and not gap):
        raise ValueError("spread_steps needs 0 to 8 rings and an enabled gap")
    y_fade = number(plan.get("y_fade", 0.), "y_fade")
    low, high = -math.inf, math.inf
    if "y_range" in plan:
        if not isinstance(plan["y_range"], list) or len(plan["y_range"]) != 2:
            raise ValueError("y_range needs [low, high]")
        low, high = [number(x, "y_range", -math.inf) for x in plan["y_range"]]
        if high <= low or 2*y_fade > high-low:
            raise ValueError("invalid y_range or y_fade")
    elif y_fade:
        raise ValueError("y_fade requires y_range")
    keep = set(model.dynamic)
    if "keep_bones" in plan:
        keep.update(selection(bones, plan["keep_bones"], "keep_bones"))
    allowed = set(range(len(bones)))
    if "source_bones" in plan:
        allowed = selection(bones, plan["source_bones"], "source_bones")
    allowed -= keep
    tolerance = number(plan.get("max_excluded_weight", 0.), "max_excluded_weight", 0., .01)
    if tolerance and "source_bones" not in plan:
        raise ValueError("max_excluded_weight requires source_bones")
    target, outside = set(), set()
    for k, faces in enumerate(model.parts):
        dest = target if k in cloth else outside
        dest.update(i for f in faces for i in f)
    if not target:
        raise ValueError("no cloth faces")
    if "vertices" in plan:
        ids = plan["vertices"]
        if not isinstance(ids, list) or not ids or any(type(i) is not int or i not in target for i in ids):
            raise ValueError("vertices must be PMX indices of selected clothing")
        outside.update(target.difference(ids))
        target.intersection_update(ids)
    if "dominant_bones" in plan:
        wanted = selection(bones, plan["dominant_bones"], "dominant_bones")
        selected = {i for i in target if min(model.skin[i], key=lambda k: (-model.skin[i][k], k)) in wanted}
        if not selected:
            raise ValueError("dominant_bones selected no clothing vertices")
        outside.update(target - selected)
        target = selected
    if source_ids is not None and not target.isdisjoint(source_ids):
        raise ValueError("explicit vertex masks must be disjoint")
    # A shared vertex across distinct materials is already protected by outside.
    # Re-selecting the same vertex on the same material is ambiguous and must fail.
    for k in sorted(cloth):
        part = {i for f in model.parts[k] for i in f if i in target}
        overlap = claimed[k] & part
        if overlap:
            raise ValueError(f"zones overlap at PMX vertex {min(overlap)}; split the target masks")
        claimed[k].update(part)
    groups = defaultdict(list)
    for i in sorted(target):
        groups[model.pos[i]].append(i)
    blocked = {model.pos[i] for i in outside}
    changes, skipped, transferred = {}, Counter(), Counter()
    introduced, excluded = Counter(), Counter()
    filtered, max_excluded = 0, 0.
    pushes = {}
    moved = rebound = reduced = matched = 0
    max_delta = max_shift = max_lost = 0.
    for p, ids in groups.items():
        y = p[1]
        if p in blocked:
            skipped["shared_or_seam"] += len(ids)
            continue
        if not low <= y <= high:
            skipped["height"] += len(ids)
            continue
        if any(model.spans[i][1] >= 3 for i in ids):
            skipped["sdef_qdef"] += len(ids)
            continue
        if any(not keep.isdisjoint(model.skin[i]) for i in ids):
            skipped["protected"] += len(ids)
            continue
        dist2, face, bary, delta = tree.search(p, (radius*radius, (), None, None))
        if not face:
            skipped["too_far"] += len(ids)
            continue
        normal = unit(blend([model.norm[i] for i in face], bary))
        if (not any(normal) or any(not any(model.norm[i]) or dot(normal, model.norm[i]) < min_dot
                                   for i in ids)):
            skipped["normal"] += len(ids)
            continue
        source = defaultdict(float)
        for i, factor in zip(face, bary):
            if factor > 0:
                for k, w in model.skin[i].items():
                    source[k] += factor*w
        if not allowed.issuperset(source):
            # Only unlisted static influences may be pruned, after interpolation.
            bad = source.keys() - allowed
            loss = math.fsum(source[k] for k in bad)
            if not tolerance or loss > tolerance or not keep.isdisjoint(bad):
                skipped["source_bone"] += len(ids)
                continue
            for k in bad:
                del source[k]
            total = math.fsum(source.values())
            if total <= EPS:
                skipped["source_bone"] += len(ids)
                continue
            source = {k: w/total for k, w in source.items()}
        else:
            bad = None
        if any(model.spans[i][1] >= 3 and w > EPS for i, w in zip(face, bary)):
            skipped["source_sdef_qdef"] += len(ids)
            continue
        if bad:
            filtered += len(ids)
            max_excluded = max(max_excluded, loss)
            for k in sorted(bad):
                excluded[k] += len(ids)
        edge = smooth(min(y-low, high-y)/y_fade) if y_fade else 1.
        fade = edge*smooth(2*(1-math.sqrt(dist2)/radius))
        mix = strength*fade
        push = min(cap, max(0., gap-dot(delta, normal)))*fade
        if gap and fade > 0:
            pushes[p] = (normal, push, cap*fade)
        matched += len(ids)
        for i in ids:
            old = model.skin[i]
            merged = {k: (1-mix)*old.get(k, 0.) + mix*source.get(k, 0.)
                      for k in old.keys() | source.keys()}
            top = sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
            total = sum(w for _, w in top if w > EPS)
            final = {k: w/total for k, w in top if w > EPS}
            deviation = normalized_delta(old, final)
            binding = None
            if mix and deviation > 1e-6:
                binding = encode(final, model.size)
                rebound += 1
                max_delta = max(max_delta, deviation)
                transferred.update(final.keys())
                introduced.update(sorted(final.keys() - old.keys()))
                if 1-total > EPS:
                    reduced += 1
                    max_lost = max(max_lost, 1-total)
            if binding:
                changes[i] = binding, None
    spread = _spread(model, cloth, pushes, steps) if steps else set()
    for p, (normal, push, _) in pushes.items():
        if push <= EPS:
            continue
        candidate = tuple(x + push*n for x, n in zip(p, normal))
        if struct.pack("<3f", *candidate) == struct.pack("<3f", *p):
            continue
        for i in groups[p]:
            changes[i] = changes.get(i, (None, None))[0], candidate
            moved += 1
        max_shift = max(max_shift, push)
    report = dict(selected=len(target), matched=matched, skipped=dict(skipped),
                  spread_candidates=sum(len(groups[p]) for p in spread),
                  filtered_sources=filtered, max_excluded_weight=max_excluded,
                  excluded_bones=[dict(id=k, name=bones[k], count=n) for k, n in excluded.most_common()],
                  changed=len(changes), rebound=rebound, moved=moved,
                  max_weight_delta=max_delta, max_push=max_shift,
                  reduced_to_four=reduced, max_dropped_weight=max_lost,
                  affected_bones=[dict(id=k, name=bones[k], count=n) for k, n in transferred.most_common()],
                  new_influences=[dict(id=k, name=bones[k], count=n) for k, n in introduced.most_common()],
                  sample_ids=sorted(changes)[:20], units="PMX", check="rest pose only")
    return changes, report


def fit(model, plan):
    """Compute every zone from the same input. Validate all targets before splicing once."""
    plans = _plans(model, plan)
    surface = _surface(model, plan)
    changes, reports, claimed = {}, [], defaultdict(set)
    zone_ids = []
    for name, params in plans:
        try:
            edits, summary = _fit_zone(model, params, *surface, claimed)
        except ValueError as exc:
            if name is None:
                raise
            raise ValueError(f"zone {name!r}: {exc}") from exc
        zone_ids.append(set(edits))
        changes.update(edits)
        reports.append(dict(name=name, **summary))
    zones = {i: row["name"] for ids, row in zip(zone_ids, reports) for i in ids}
    guard, limited, cancelled = limit_push(model, changes, plan.get("shape_guard", {}),
                                            zone_by_vertex=zones)
    for ids, row in zip(zone_ids, reports):
        row.update(limited_vertices=len(ids & limited), cancelled_vertices=len(ids & cancelled))
        if ids & limited:
            ids.intersection_update(changes)
            shifts = [math.dist(model.pos[i], changes[i][1]) for i in ids if changes[i][1] is not None]
            row.update(changed=len(ids), moved=len(shifts), max_push=max(shifts, default=0.),
                       sample_ids=sorted(ids)[:20])
    if "zones" in plan:
        report = dict(zones=reports, units="PMX", check="rest pose only",
                      sample_ids=sorted(changes)[:20])
        for key in ("selected", "matched", "changed", "rebound", "moved",
                    "reduced_to_four", "filtered_sources", "limited_vertices", "cancelled_vertices", "spread_candidates"):
            report[key] = sum(row[key] for row in reports)
        for key in ("max_weight_delta", "max_push", "max_dropped_weight", "max_excluded_weight"):
            report[key] = max(row[key] for row in reports)
        skipped = Counter()
        for row in reports:
            skipped.update(row["skipped"])
        unique = len(set().union(*claimed.values()))
        duplicates = report["selected"] - unique
        if duplicates:
            skipped["shared_or_seam"] -= duplicates
        report.update(selected=unique, repeated_seam_entries=duplicates, skipped=dict(skipped))
        for key in ("affected_bones", "new_influences", "excluded_bones"):
            counts = Counter()
            for row in reports:
                counts.update({b["id"]: b["count"] for b in row[key]})
            report[key] = [dict(id=k, name=model.info["bones"][k], count=n)
                           for k, n in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
    else:
        report = reports[0]
        report.pop("name")
    result = model.rewrite(changes)
    report.update(shape_guard=guard, input_sha256=model.sha, output_sha256=hashlib.sha256(result).hexdigest())
    return result, report


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON field")
    return data


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="list materials, bounds and bones")
    action.add_argument("--map", type=Path, help="UTF-8 fit plan")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="preview changes without writing PMX (default)")
    modes.add_argument("-o", "--output", type=Path, help="new sibling PMX, never overwritten")
    p.add_argument("--report", type=Path, help="save a new JSON report")
    args = p.parse_args(argv)
    try:
        if args.list and (args.output or args.dry_run):
            raise ValueError("use --list alone or with --report")
        if args.model.suffix.lower() != ".pmx":
            raise ValueError("input must be PMX")
        out = args.output
        if out and (out.parent.resolve() != args.model.parent.resolve() or out.suffix.lower() != ".pmx"
                    or out.exists() or out.is_symlink()):
            raise ValueError("choose a new .pmx beside the input to preserve relative textures")
        if args.report and (args.report.suffix.lower() != ".json" or args.report.exists()
                            or args.report.is_symlink() or not args.report.parent.is_dir()):
            raise ValueError("choose a new .json report")
        model = Model(args.model.read_bytes())
        if args.list:
            report = model.inventory()
        else:
            plan = json.loads(args.map.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
            result, report = fit(model, plan)
            report["dry_run"] = not out
            if out:
                if not report["changed"]:
                    raise ValueError("no changes, inspect the dry-run report")
                check = Model(result)
                if (check.info["bones"] != model.info["bones"] or check.parts != model.parts or
                        check.info["vertices"] != model.info["vertices"]):
                    raise ValueError("unexpected geometry or skeleton change")
                with out.open("xb") as f:
                    f.write(result)
                if out.read_bytes() != result:
                    raise ValueError("saved PMX failed readback")
        text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        if args.report:
            with args.report.open("x", encoding="utf8") as f:
                f.write(text + "\n")
        else:
            print(text)
        return 0
    except (ValueError, OSError, OverflowError, struct.error) as err:
        print(f"cloth_follow: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

