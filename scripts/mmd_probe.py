"""Local MMD preflight. Standard library only. Does not run or extract assets."""
import argparse
import collections
import io
import json
import math
import ntpath
import os
import stat
from pathlib import Path, PureWindowsPath
import struct
import unicodedata
import wave


class Reader:
    def __init__(self, f):
        self.f = f
        self.end = f.seek(0, 2)
        f.seek(0)

    def remaining(self):
        return self.end - self.f.tell()

    def read(self, n):
        if n < 0 or n > self.remaining():
            raise ValueError(f"Unexpected length {n} at byte {self.f.tell()}")
        data = self.f.read(n)
        if len(data) != n:
            raise ValueError("Short read")
        return data

    def skip(self, n):
        if n < 0 or n > self.remaining():
            raise ValueError(f"Truncated section near byte {self.f.tell()}")
        self.f.seek(n, 1)

    def num(self, fmt="i"):
        s = struct.Struct("<" + fmt)
        return s.unpack(self.read(s.size))[0]

    def count(self, minimum=1, fmt="i"):
        n = self.num(fmt)
        if n < 0 or n > self.remaining() // minimum:
            raise ValueError(f"Invalid count {n} at byte {self.f.tell()}")
        return n

    def string(self):
        n = self.count()
        if n > 16_777_216:
            raise ValueError("Excessively long PMX text field")
        return self.read(n).decode(self.encoding).rstrip("\0")


def sjis(raw):
    if raw[:1] == b"\0" and any(raw[1:]):
        return "\ufffd" + raw[1:].split(b"\0", 1)[0].decode("cp932", "replace")
    return raw.split(b"\0", 1)[0].decode("cp932", "replace")


def validate_parents(parents):
    """Validate a forest in linear time, including forward references and deep chains."""
    n = len(parents)
    state = bytearray(n)  # 0 unseen, 1 on this chain, 2 already proved to reach a root
    for start in range(n):
        if state[start]:
            continue
        node = start
        while node != -1 and not state[node]:
            state[node] = 1
            parent = parents[node]
            if not -1 <= parent < n:
                raise ValueError(f"PMX 骨 {node} 的父骨索引 {parent} 越界，骨总数 {n}")
            node = parent
        if node != -1 and state[node] == 1:
            raise ValueError(f"PMX 父骨循环，涉及骨索引 {node}，父骨 {parents[node]}")
        node = start
        while node != -1 and state[node] == 1:
            state[node] = 2
            node = parents[node]


def validate_header(version, h):
    if not math.isfinite(version) or min(abs(version - x) for x in (2, 2.1)) > 0.001:
        raise ValueError("Expected PMX 2.0 or 2.1")
    if len(h) < 8 or h[0] > 1 or h[1] > 4 or any(k not in (1, 2, 4) for k in h[2:8]):
        raise ValueError("Invalid PMX global data")


def pmx(r, *, rig=False, geometry=None):
    """Collect optional mesh buffers. Supply spans=[] to record editable PMX vertex offsets."""
    if geometry is not None and not rig:
        raise ValueError("PMX geometry needs skin bindings")
    if r.read(4) != b"PMX ":
        raise ValueError("Missing PMX signature")
    version = r.num("f")
    h = r.read(r.num("B"))
    validate_header(version, h)
    r.encoding = ("utf-16-le", "utf-8")[h[0]]
    uv, vi, ti, mi, bi, fi, ri = h[1:8]
    title, english = r.string(), r.string()
    r.string()
    r.string()
    weights = collections.Counter()
    influence = collections.Counter()
    bone_fmt = {1: "b", 2: "h", 4: "i"}[bi]
    nv = r.count(38)
    if geometry is not None:
        if nv > 800_000:
            raise ValueError("网格预览最多读取 80 万顶点，请改用骨架视图")
        geometry.update(pn=bytearray(), skin=bytearray(), index_bytes=vi, parts=[])
    spans = geometry.get("spans") if geometry is not None else None
    if spans is not None:
        geometry.update(bone_bytes=bi, extra_uv=uv)
    for _ in range(nv):
        if geometry is None:
            r.skip(32 + uv * 16)
        else:
            geometry["pn"].extend(r.read(24))
            r.skip(8 + uv * 16)
        kind = r.num("B")
        if spans is not None:
            spans.append((r.f.tell() - 1, kind))
        sizes = [bi, 2*bi+4, 4*bi+16, 2*bi+40, 4*bi+16]
        if kind >= len(sizes):
            raise ValueError("Unknown PMX weight type")
        weights[("BDEF1", "BDEF2", "BDEF4", "SDEF", "QDEF")[kind]] += 1
        if rig:
            raw = r.read(sizes[kind])
            n = (1, 2, 4, 2, 4)[kind]
            indices = struct.unpack_from("<" + n * bone_fmt, raw)
            if n == 1:
                values = (1.0,)
            elif n == 2:
                w = struct.unpack_from("<f", raw, n * bi)[0]
                values = (w, 1 - w)
            else:
                values = struct.unpack_from("<4f", raw, n * bi)
            if not all(map(math.isfinite, values)):
                raise ValueError("Invalid PMX skin weights")
            if geometry is not None:
                geometry["skin"].extend(struct.pack("<4i4f", *indices, *(0,)*(4-n),
                                                    *values, *(0.,)*(4-n)))
            influence.update({i for i, w in zip(indices, values) if w > 1e-6})
            r.skip(4)
        else:
            r.skip(sizes[kind] + 4)
    nind = r.count(vi)
    if geometry is None:
        r.skip(nind * vi)
    else:
        if nind > 4_800_000:
            raise ValueError("面数超出网格预览范围，请改用骨架视图")
        geometry["indices"] = r.read(nind * vi)
    refs = [r.string() for _ in range(r.count(4))]
    used = set()
    def tex():
        ix = r.num({1:"b", 2:"h", 4:"i"}[ti])
        if ix != -1:
            used.add(ix)
    faces = 0
    materials = []
    for _ in range(r.count(70)):
        materials.append(r.string())
        r.string()
        if geometry is None:
            r.skip(65)
        else:
            diffuse = struct.unpack("<4f", r.read(16))
            r.skip(49)
        tex()
        tex()
        r.skip(1)
        shared = r.num("B")
        if shared == 0:
            tex()
        elif shared == 1:
            r.skip(1)
        else:
            raise ValueError("Unknown toon reference")
        r.string()
        part_size = r.num()
        if geometry is not None:
            if part_size < 0 or part_size % 3 or not all(map(math.isfinite, diffuse)):
                raise ValueError("PMX 材质范围或颜色无效")
            geometry["parts"].append((faces, part_size, diffuse))
        faces += part_size
    bones, ik, rig_bones = [], [], []
    for _ in range(r.count(27)):
        bones.append(r.string())
        en = r.string()
        if rig:
            xyz = struct.unpack("<3f", r.read(12))
            if not all(map(math.isfinite, xyz)):
                raise ValueError("Invalid PMX bone position")
            parent = r.num(bone_fmt)
            r.skip(4)
        else:
            r.skip(16 + bi)
        flags = r.num("H")
        if rig:
            tail = (r.num(bone_fmt) if flags & 1 else struct.unpack("<3f", r.read(12)))
            if isinstance(tail, tuple) and not all(map(math.isfinite, tail)):
                raise ValueError("Invalid PMX bone endpoint")
            rig_bones.append(dict(name=bones[-1], english=en, parent=parent, pos=xyz,
                                  flags=flags, tail=tail, vertices=influence[len(bones)-1], rigid=[]))
        else:
            r.skip(bi if flags & 1 else 12)
        if flags & 0x0300:
            r.skip(bi + 4)
        if flags & 0x0400:
            r.skip(12)
        if flags & 0x0800:
            r.skip(24)
        if flags & 0x2000:
            r.skip(4)
        if flags & 0x0020:
            ik.append(bones[-1])
            r.skip(bi + 8)
            for _ in range(r.count(bi+1)):
                r.skip(bi)
                if r.num("B"):
                    r.skip(24)
    if rig:
        validate_parents([bone["parent"] for bone in rig_bones])
    morphs, kinds = [], collections.Counter()
    ms = [fi+4, vi+12, bi+28] + [vi+16]*5 + [mi+113, fi+4, ri+25]
    for _ in range(r.count(14)):
        morphs.append(r.string())
        r.string()
        r.skip(1)
        kind = r.num("B")
        if kind >= len(ms):
            raise ValueError(f"Unknown PMX morph type {kind}")
        kinds[("group","vertex","bone","uv","uv1","uv2","uv3","uv4","material","flip","impulse")[kind]] += 1
        r.skip(r.count(ms[kind]) * ms[kind])
    for _ in range(r.count(13)):
        r.string()
        r.string()
        r.skip(1)
        for _ in range(r.count(2)):
            r.skip(fi if r.num("B") else bi)
    modes = collections.Counter()
    for _ in range(r.count(8 + bi + 61)):
        r.string()
        r.string()
        owner = r.num(bone_fmt)
        r.skip(60)
        mode = r.num("B")
        if rig:
            if owner < -1 or owner >= len(bones) or mode > 2:
                raise ValueError("Invalid PMX rigid body binding")
            if owner >= 0:
                rig_bones[owner]["rigid"].append((mode, r.f.tell() - 1))
        modes[str(mode)] += 1
    joints = r.count(9 + ri * 2 + 96)
    for _ in range(joints):
        r.string()
        r.string()
        r.skip(1 + ri * 2 + 96)
    if version > 2.05 and r.remaining() < 4:
        raise ValueError("Truncated PMX 2.1: missing soft body count")
    soft = r.count() if version > 2.05 else None
    info = dict(version=round(version, 1), encoding=r.encoding, name=title, english_name=english,
                scan_depth="through_soft_body_count" if soft is not None else "through_joints",
                parents_checked=rig,
                vertices=nv, triangles=nind//3, weights=dict(weights), materials=materials,
                bones=bones, ik=ik, morphs=morphs, morph_types=dict(kinds),
                rigid_modes=dict(modes), rigids=sum(modes.values()), joints=joints,
                soft_bodies_count_only=soft, unread_bytes=r.remaining(), warnings=[])
    if faces != nind or nind % 3:
        info["warnings"].append("Triangle/material index totals disagree")
    if any(i < 0 or i >= len(refs) for i in used):
        info["warnings"].append("Invalid texture table index")
    info["unused_texture_count"] = len(set(range(len(refs))) - used)
    if rig:
        if any(i < 0 or i >= len(bones) for i in influence):
            raise ValueError("Invalid weighted bone index")
        info["rig"] = rig_bones
    return info, [refs[i] for i in sorted(used) if 0 <= i < len(refs)]


def pmd(r):
    if r.read(3) != b"Pmd":
        raise ValueError("Missing PMD signature")
    version = r.num("f")
    name = sjis(r.read(20))
    r.skip(256)
    nv = r.count(38, "I")
    r.skip(nv * 38)
    ni = r.count(2, "I")
    r.skip(ni * 2)
    nm = r.count(70, "I")
    refs = set()
    for _ in range(nm):
        r.skip(50)
        refs.update(x for x in sjis(r.read(20)).split("*") if x)
    bones, ik, morphs = [], [], []
    for _ in range(r.count(39, "H")):
        bones.append(sjis(r.read(20)))
        r.skip(19)
    for _ in range(r.count(11, "H")):
        idx = r.num("H")
        if idx < len(bones):
            ik.append(bones[idx])
        r.skip(2)
        chain = r.num("B")
        r.skip(6 + chain*2)
    for _ in range(r.count(25, "H")):
        n = sjis(r.read(20))
        vertices = r.num("I")
        if r.num("B"):
            morphs.append(n)
        r.skip(16 * vertices)
    return dict(name=name, version=version, encoding="cp932", vertices=nv,
                triangles=ni//3, materials_count=nm, bones=bones, ik=ik, morphs=morphs,
                unread_bytes=r.remaining(), warnings=["PMD summary stops after morphs. Toon table and physics not audited."]), sorted(refs)


def reserved_name(name):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def texture_status(folder, reference, root=None):
    """Only stat regular files inside a local root. Never follow a link from a model."""
    rel = reference.replace("\\", "/")
    parts = PureWindowsPath(rel)
    if (not rel or parts.anchor or ":" in rel or "\x00" in rel
            or any(v != ".." and (v.endswith((" ", ".")) or reserved_name(v))
                   for v in parts.parts)):
        return "outside_or_invalid"
    try:
        base = Path(folder).resolve()
        boundary = Path(root).resolve() if root else base
        # Normalize the text before touching a path derived from an untrusted model.
        local = Path(os.path.normpath(base / rel))
        if not local.is_relative_to(boundary) or not base.is_relative_to(boundary):
            return "outside_or_invalid"
        here = boundary
        for name in local.relative_to(boundary).parts:
            here /= name
            info = here.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                return "outside_or_invalid"
        return "found" if local.is_file() else "missing"
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except (OSError, RuntimeError, ValueError):
        return "outside_or_invalid"


def model(path, asset_root=None):
    path = Path(path).resolve()
    with path.open("rb") as f:
        data, refs = {".pmx": pmx, ".pmd": pmd}[path.suffix.lower()](Reader(f))
    status = {"missing": [], "outside_or_invalid": [], "found": []}
    for x in refs:
        status[texture_status(path.parent, x, asset_root)].append(x)
    data.update(path=str(path), textures=status)
    for group in ("bones", "morphs", "ik"):
        data[group + "_count"] = len(data[group])
        data[group + "_duplicates"] = [k for k, v in collections.Counter(data[group]).items() if v > 1]
    return data


def motion(path, include_lights=False, *, on_key=None):
    """Inspect a path or in-memory VMD. on_key receives the byte offset of each frame field."""
    sections = {}
    late, invalid, light_rows = [], [], []
    raw = isinstance(path, (bytes, bytearray))
    with (io.BytesIO(path) if raw else Path(path).open("rb")) as f:
        r = Reader(f)
        signature = r.read(30).split(b"\0", 1)[0]
        if signature not in (b"Vocaloid Motion Data 0002", b"Vocaloid Motion Data file"):
            raise ValueError("Unsupported VMD header")
        target = sjis(r.read(20 if signature.endswith(b"0002") else 10))
        for section, stride in [("bones",111), ("morphs",23), ("camera",61),
                                ("lights",28), ("shadow",9), ("display_ik",9)]:
            if not r.remaining() and section not in ("bones", "morphs"):
                break
            count = r.count(stride, "I")
            names, used, keys = set(), set(), set()
            duplicates, low, high = 0, None, None
            for _ in range(count):
                buf = r.read(stride)
                named = section in ("bones", "morphs")
                name = sjis(buf[:15]) if named else ""
                frame = struct.unpack_from("<I", buf, 15 if named else 0)[0]
                if on_key is not None:
                    on_key(section, name, frame, f.tell() - stride + (15 if named else 0))
                if (name, frame) in keys:
                    duplicates += 1
                keys.add((name, frame))
                if low is None or frame < low:
                    low = frame
                if high is None or frame > high:
                    high = frame
                if named:
                    names.add(name)
                    values = struct.unpack_from("<7f" if section == "bones" else "<f", buf, 19)
                    if not all(map(math.isfinite, values)) or (section == "bones" and not any(values[-4:])):
                        if len(invalid) < 20:
                            invalid.append([section,name,frame])
                    if any(abs(v) > 1e-6 for v in (values[:6] if section == "bones" else values)):
                        used.add(name)
                if section in {"camera","lights","shadow"}:
                    off,fmt = {"camera":(4,"<7f"),"lights":(4,"<6f"),"shadow":(5,"<f")}[section]
                    values = struct.unpack_from(fmt,buf,off)
                    if not all(map(math.isfinite,values)) and len(invalid)<20:
                        invalid.append([section,name,frame])
                    if section == "lights" and include_lights:
                        light_rows.append((frame,values[:3],values[3:]))
                if section == "display_ik":
                    for _ in range(struct.unpack_from("<I", buf, 5)[0]):
                        names.add(sjis(r.read(20)))
                        r.skip(1)
                    used.update(names)
            sections[section] = {"keys": count, "first": low, "last": high, "duplicate_keys": duplicates}
            if section == "lights" and include_lights:
                sections[section]["rows"] = light_rows
            if names:
                sections[section].update(names=sorted(names), active=sorted(used), tracks=len(names))
            if high is not None:
                late.append(high)
        last = max(late, default=None)
        return dict(path=None if raw else str(path), target=target, format="0002" if signature.endswith(b"0002") else "legacy",
                    fps=30, sections=sections,
                    last_key=last, last_key_seconds=None if last is None else last/30,
                    invalid_samples=invalid, unread_bytes=r.remaining())


def editable_motion(source, *, on_key=None):
    """Require a complete parse and one value per track/frame before writing a derivative."""
    info = motion(source, on_key=on_key)
    if info["invalid_samples"] or info["unread_bytes"]:
        raise ValueError("VMD 包含无效数值或未知尾段。请用 mmd_probe.py 检查原件。")
    for section, row in info["sections"].items():
        if row["duplicate_keys"]:
            raise ValueError(f"{section} 有 {row['duplicate_keys']} 个同轨同帧重复键，请先处理冲突。")
    return info


def unique_fields(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError(f"Duplicate JSON field: {name!r}")
        fields[name] = value
    return fields


def target_counts(mdl, field):
    return collections.Counter(mdl.get(field, ()))


def match_names(data, mdl):
    report = {}
    for sec, field, limit in [("bones","bones",15), ("morphs","morphs",15), ("display_ik","ik",20)]:
        tracks = data["sections"].get(sec,{})
        if not tracks.get("names"):
            continue
        counts = target_counts(mdl, field)
        full = set(counts)
        variants = collections.defaultdict(set)
        normalize = lambda s: unicodedata.normalize("NFKC", s).casefold()
        for n in full:
            variants[normalize(n)].add(n)
            try:
                variants[normalize(sjis(n.encode("cp932")[:limit]))].add(n)
            except UnicodeError:
                pass
        missing = sorted(set(tracks["names"]) - full)
        ambiguous = sorted(n for n in tracks["names"] if counts[n] > 1)
        exact = len(tracks["names"])-len(missing)
        report[sec] = dict(exact=exact, unique=exact-len(ambiguous), ambiguous=ambiguous, missing=missing,
                           missing_active=sorted(set(missing).intersection(tracks["active"])),
                           candidates={n:sorted(variants[normalize(n)]) for n in missing if normalize(n) in variants},
                           decoding_issues=[n for n in tracks["names"] if "\ufffd" in n or not n])
    return report


def inventory(folder):
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError(f"Not a directory: {folder}")
    exts = {".vmd", ".vpd", ".pmm", ".pmx", ".pmd", ".mpj", ".x", ".vac", ".emm", ".fx",
            ".fxsub", ".abc", ".fbx", ".bvh", ".vrm", ".blend", ".wav", ".mp3", ".flac",
            ".ogg", ".txt", ".md", ".vmdx", ".zip", ".7z", ".rar"}
    return sorted(str(q.relative_to(folder)) for q in folder.rglob("*")
                  if q.suffix.lower() in exts and q.is_file() and q.resolve().is_relative_to(folder))


def report(a):
    result = {}
    if a.inventory:
        result["inventory"] = {str(d): inventory(d) for d in a.inventory}
    if a.model:
        result["model"] = model(a.model, a.asset_root)
    if a.stage:
        result["stage"] = model(a.stage, a.asset_root)
    if a.motion:
        motions = []
        for path in a.motion:
            m = motion(path)
            if a.model:
                m["compatibility"] = match_names(m, result["model"])
            motions.append(m)
        result["motions"] = motions
    if a.audio:
        with wave.open(str(a.audio), "rb") as f:
            result["wav"] = dict(path=str(a.audio), rate=f.getframerate(), samples=f.getnframes(),
                                 channels=f.getnchannels(), seconds=f.getnframes()/f.getframerate())
    if not result:
        raise ValueError("Supply a model, motion, stage, audio or inventory folder")
    if a.motion or a.audio:
        mlast = max([m["last_key"] for m in result.get("motions",[]) if m["last_key"] is not None], default=None)
        audio = result.get("wav",{}).get("seconds")
        timing = dict(output_fps=a.fps, origin_frame=1)
        # This is a comparison, not an edit decision. A stray key or tail silence can dominate.
        if mlast is not None:
            timing["last_key_inclusive_frames"] = (mlast*a.fps+29)//30+1
            timing["last_key_time_s"] = mlast/30
        if audio is not None:
            timing["cover_audio_frames"] = math.ceil(audio*a.fps-1e-9)
            if mlast is not None:
                timing["audio_minus_last_key_s"] = round(audio-mlast/30, 6)
        result["timing"] = timing
    if not a.names:
        for k in ("model", "stage"):
            if k not in result:
                continue
            d = result[k]
            for field in ("bones","morphs","materials"):
                if field in d:
                    d[field + "_count"] = len(d.pop(field))
            d["textures"]["found_count"] = len(d["textures"].pop("found"))
        for m in result.get("motions", []):
            for comp in m.get("compatibility", {}).values():
                comp["missing_count"] = len(comp["missing"])
                if comp["missing"] != comp["missing_active"]:
                    comp.pop("missing")
            for s in m["sections"].values():
                s.pop("names", None)
                s.pop("active", None)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inventory", type=Path, action="append", help="List relevant filenames in one extracted package")
    ap.add_argument("--model", type=Path, help="Actor PMX or PMD")
    ap.add_argument("--stage", type=Path, help="Stage PMX or PMD")
    ap.add_argument("--motion", type=Path, action="append", help="VMD, repeat for face or camera")
    ap.add_argument("--audio", type=Path, help="PCM WAV")
    ap.add_argument("--asset-root", type=Path, help="Explicit boundary for texture lookup, default each model directory")
    ap.add_argument("--names", action="store_true", help="Show complete track and texture lists")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--json", type=Path, help="Write new report instead of stdout")
    a = ap.parse_args()
    if a.fps <= 0:
        ap.error("FPS must be positive")
    try:
        data = json.dumps(report(a), ensure_ascii=False, indent=2, allow_nan=False)
        if a.json:
            with a.json.open("x", encoding="utf-8") as fp:
                fp.write(data + "\n")
            print(a.json)
        else:
            print(data)
    except (OSError, ValueError, EOFError, KeyError, wave.Error, struct.error) as e:
        ap.error(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
