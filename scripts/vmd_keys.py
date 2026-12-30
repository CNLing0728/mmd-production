"""Write new VMD 0002 keys from an explicit UTF-8 plan in native MMD axes and 30 Hz."""
import argparse
import json
import math
from pathlib import Path
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mmd_probe import model, motion, target_counts, unique_fields
from vmd_toolkit import pack_bone_interp

LINE = [20, 20, 107, 107]
IDENTITY = [0, 0, 0, 1]


def known(obj, fields):
    if not isinstance(obj, dict) or not set(obj) <= set(fields.split()):
        raise ValueError(f"Expected only {fields} in {obj!r}")


def integer(n, low=0, high=0xffffffff):
    if type(n) is not int or not low <= n <= high:
        raise ValueError(f"Expected integer {low}..{high}: {n}")
    return n


def finite(q):
    if type(q) not in (int,float) or not math.isfinite(q):
        raise ValueError(f"Not a finite number: {q}")
    return q


def vec(values, count=3):
    if not isinstance(values, list) or len(values) != count:
        raise ValueError(f"Expected {count} components, got {values}")
    return [finite(x) for x in values]


def fixed(s, n):
    if not isinstance(s, str) or not s or "\0" in s:
        raise ValueError(f"Invalid field: {s!r}")
    b = s.encode("cp932")
    if len(b) > n or b.decode("cp932") != s:
        raise ValueError(f"Cannot round-trip {s!r} in {n} CP932 bytes")
    return b.ljust(n, b"\0")


def ease(spec, camera=False):
    channels = "xyzrdf" if camera else "xyzr"
    if isinstance(spec, list):
        spec = dict.fromkeys(channels, spec)
    if not isinstance(spec,dict) or set(spec) - set(channels):
        raise ValueError("Curve must be one [x1,y1,x2,y2] list or per-channel lists")
    vectors = []
    for k in channels:
        a,b,c,d = [integer(x, 0, 127) for x in vec(spec.get(k, LINE), 4)]
        vectors.append([a,c,b,d] if camera else [a,b,c,d])
    if camera:
        return bytes(v for row in vectors for v in row)
    return pack_bone_interp(*vectors)


def boolean(b):
    if type(b) is not bool:
        raise ValueError("Use JSON true or false for switches")
    return int(b)


def compile_plan(plan, mdl=None):
    known(plan, "target bones morphs camera lights display_ik")
    is_cam = bool(plan.get("camera") or plan.get("lights"))
    is_actor = bool(plan.get("bones") or plan.get("morphs") or plan.get("display_ik"))
    if is_cam == is_actor:
        raise ValueError("Choose model OR camera/light tracks, in separate files")
    if is_cam and ("target" in plan or mdl is not None):
        raise ValueError("No target or model for camera/light VMD")
    target = "カメラ・照明" if is_cam else plan.get("target","Model")
    if not is_cam and target == "カメラ・照明":
        raise ValueError("Reserved camera target")
    out = bytearray(b"Vocaloid Motion Data 0002".ljust(30,b"\0") + fixed(target,20))
    counts = {k:target_counts(mdl,k) for k in ("bones","morphs","ik")} if mdl is not None else {}

    def check_target(group, name):
        if mdl is None:
            return
        n = counts[group][name]
        if not n:
            raise ValueError(f"Missing {group} target on model: {name}")
        if n > 1:
            raise ValueError(f"Ambiguous {group} target on model: {name} ({n} matches)")

    previous = {}
    for group in ("bones", "morphs", "camera", "lights", "shadow", "display_ik"):
        rows = plan.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"{group} must be a list")
        named = group in ("bones", "morphs")
        seen = set()
        out += struct.pack("<I",len(rows))
        for row in sorted(rows, key=lambda d: integer(d["frame"])):
            f = integer(row["frame"])
            key = (row["name"] if named else "", f)
            if key in seen:
                raise ValueError(f"Duplicate {group} key {key}")
            seen.add(key)
            if named:
                name = key[0]
                check_target(group, name)
                out += fixed(name,15)
            out += struct.pack("<I", f)
            if group == "bones":
                known(row, "name frame pos quat curve")
                q = vec(row.get("quat", IDENTITY), 4)
                norm = math.hypot(*q)
                if norm < 1e-9 or not math.isfinite(norm):
                    raise ValueError("Invalid quaternion")
                q = [x/norm for x in q]
                if sum(x*y for x,y in zip(q,previous.get(name,IDENTITY))) < 0:
                    q = [-x for x in q]
                previous[name] = q
                out += struct.pack("<7f", *vec(row.get("pos",[0,0,0])), *q)
                out += ease(row.get("curve",{}))
            elif group == "morphs":
                known(row, "name frame weight")
                v = finite(row["weight"])
                if not 0 <= v <= 1:
                    raise ValueError("Morph weight must be within 0..1")
                out += struct.pack("<f", v)
            elif group == "camera":
                known(row, "frame distance target rotation_deg fov perspective curve")
                radians = [math.radians(x) for x in vec(row.get("rotation_deg",[0,0,0]))]
                out += struct.pack("<7f", finite(row["distance"]), *vec(row["target"]), *radians)
                out += ease(row.get("curve",{}),True)
                out += struct.pack("<IB", integer(row["fov"],1,179), 1-boolean(row.get("perspective",True)))
            elif group == "lights":
                known(row, "frame rgb direction")
                rgb = vec(row["rgb"])
                if min(rgb) < 0 or max(rgb) > 1:
                    raise ValueError("Light RGB must be within 0..1")
                direction = vec(row["direction"])
                if not any(direction):
                    raise ValueError("Light direction cannot be zero")
                out += struct.pack("<6f", *rgb, *direction)
            elif group == "display_ik":
                known(row, "frame visible ik")
                ik = row.get("ik",{})
                if not isinstance(ik,dict):
                    raise ValueError("ik must be an object")
                out += struct.pack("<BI", boolean(row.get("visible",True)), len(ik))
                for k,v in ik.items():
                    check_target("ik", k)
                    out += fixed(k,15).ljust(20,b"\0") + bytes([boolean(v)])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("plan", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--model", type=Path, help="Require each used model bone/morph/IK name exactly once")
    args = ap.parse_args()
    if args.output.suffix.lower() != ".vmd":
        ap.error("Use a new .vmd output path")
    try:
        data = compile_plan(json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields),
                            model(args.model) if args.model else None)
        with args.output.open("xb") as dst:
            dst.write(data)
        check = motion(args.output)
        print(json.dumps(check, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError, TypeError, IndexError, OverflowError, struct.error) as e:
        ap.error(str(e))


if __name__ == "__main__":
    main()
