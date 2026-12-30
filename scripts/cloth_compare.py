#!/usr/bin/env python3
"""Compare triangle overlap counts from two matching blender_surface_audit --series reports."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys


def read_series(report):
    start, end = report["start"], report["end"]
    sub = report.get("substeps", 1)
    if (not all(type(i) is int for i in (start, end, sub)) or not start <= end < start+100000
            or sub not in (1, 2, 4, 8)):
        raise ValueError("invalid frame range or substeps")
    scale = report["metres_per_unit"]
    if type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("invalid scene scale")
    if not all(isinstance(report[k], list) for k in ("pairs", "series")):
        raise ValueError("pairs and series must be arrays")
    masks = {}
    pairs = {}
    for item in report["pairs"]:
        pair = item["regions"]
        if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(n, str) and n for n in pair)
                or pair[0] == pair[1] or tuple(sorted(pair)) in pairs):
            raise ValueError("ambiguous pair")
        for name in pair:
            region = report["regions"][name]
            signature = region.get("selection_sha256", "")
            if not re.fullmatch("[0-9a-f]{64}", signature):
                raise ValueError("missing selection signature, regenerate both reports with --series")
            if any(type(region[k]) is not int or region[k] <= 0 for k in ("vertices", "triangles")):
                raise ValueError("invalid region counts")
            masks[name] = (region["vertices"], region["triangles"], signature)
        pairs[tuple(sorted(pair))] = []
    if not pairs or len(report["series"]) != (end-start)*sub+1:
        raise ValueError("need pairs and all frames from --series")
    for j, row in enumerate(report["series"]):
        counts = row["pair_counts"]
        if (type(row["frame"]) not in (int, float) or row["frame"] != start+j/sub
                or not isinstance(counts, list) or len(counts) != len(pairs)
                or any(type(n) is not int or n < 0 for n in counts)):
            raise ValueError("series has invalid frame order or pair counts")
        for series, n in zip(pairs.values(), counts):
            series.append(n)
    return (start, end, sub, scale, masks), pairs


def worst_runs(frames, old, new):
    """Group consecutive increased samples, even when sampling at fractional frames."""
    runs, active = [], None
    for f, x, y in zip(frames, old, new):
        if y <= x:
            active = None
            continue
        if active is None:
            active = dict(start=f, end=f, samples=0, peak_frame=f, peak_increase=0)
            runs.append(active)
        active["end"] = f
        active["samples"] += 1
        if y-x > active["peak_increase"]:
            active.update(peak_frame=f, peak_increase=y-x, before=x, after=y)
    return sorted(runs, key=lambda r: (-r["peak_increase"], -r["samples"], r["start"]))[:5]


def compare(before, after, *, reference=None):
    spec, a = read_series(before)
    other, b = read_series(after)
    if spec != other or a.keys() != b.keys():
        raise ValueError("frame range, sampling rate, scale, selections or pairs differ")
    if reference is not None:
        if not isinstance(reference, str) or reference not in spec[4]:
            raise ValueError("reference must be a region in the comparison pairs")
        for report in (before, after):
            digest = report["regions"][reference].get("motion_sha256", "")
            if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("missing motion signature, regenerate both reports with --series")
        if before["regions"][reference]["motion_sha256"] != after["regions"][reference]["motion_sha256"]:
            raise ValueError(f"world coordinates changed in reference region {reference!r}")
    start, end, sub = spec[:3]
    results = []
    frames = [row["frame"] for row in before["series"]]
    for pair, old in a.items():
        new = b[pair]
        rose = [f for f, x, y in zip(frames, old, new) if y > x]
        first = [f for f, x, y in zip(frames, old, new) if x == 0 and y > 0]
        def stats(seq):
            peak = max(seq)
            return dict(total=sum(seq), hit_samples=sum(n > 0 for n in seq), peak=peak,
                        peak_frame=frames[seq.index(peak)] if peak else None)
        prior, current = stats(old), stats(new)
        delta = current["total"] - prior["total"]
        pct = round(-100*delta/prior["total"], 3) if prior["total"] else None
        results.append(dict(regions=list(pair), before=prior, after=current,
                            total_delta=delta, reduction_percent=pct,
                            improved_samples=sum(y < x for x, y in zip(old, new)),
                            increased_frames=rose, new_hit_frames=first,
                            worst_increases=worst_runs(frames, old, new)))
    return dict(start=start, end=end, substeps=sub, samples=len(frames), pairs=results,
                verified_reference=reference,
                any_increase=any(item["increased_frames"] for item in results),
                review=any(item["after"]["total"] for item in results),
                metric="Intersecting triangle pairs at sampled times. Verify same animation and physics.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("-o", "--output", type=Path, help="new JSON report")
    p.add_argument("--reference", help="require identical sampled world coordinates for this body region")
    args = p.parse_args(argv)
    try:
        report = compare(*(json.loads(path.read_text(encoding="utf-8-sig"))
                           for path in (args.before, args.after)), reference=args.reference)
        text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            if args.output.suffix.lower() != ".json":
                raise ValueError("output must be JSON")
            with args.output.open("x", encoding="utf8") as f:
                f.write(text+"\n")
        else:
            print(text)
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        print(f"cloth_compare: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

