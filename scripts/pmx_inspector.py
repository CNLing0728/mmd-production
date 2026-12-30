#!/usr/bin/env python3
"""
PMX Inspector — Pure-Python (stdlib-only) PMX 2.0 / 2.1 Model Auditor & Physics Hazard Detector.

Audits any .pmx model file for:
  - Header & Globals (encoding, version, additional UVs, index byte sizes)
  - ReadMe / Author EULA metadata embedded in model comments
  - Geometry health (vertex/triangle counts, BDEF1/2/4 vs SDEF skinning ratios, zero-normal bad vertices)
  - Texture integrity (missing texture files, non-portable absolute paths)
  - Standard & Semi-Standard Japanese Bone completeness (identifies missing Groove, UpperBody2, Twist, IK bones)
  - Morph catalog (Vertex / UV / Bone / Material / Group morph counts & core lip/blink presence)
  - Bullet Physics safety (RigidBody Modes 0/1/2, crash-inducing dangling Joint references, unlocked skirt stretching joints)
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from mmd_probe import texture_status, validate_header, validate_parents

REQUIRED_STANDARD_BONES = [
    "センター",
    "下半身",
    "上半身",
    "首",
    "頭",
    "左肩",
    "左腕",
    "左ひじ",
    "左手首",
    "右肩",
    "右腕",
    "右ひじ",
    "右手首",
    "左足",
    "左ひざ",
    "左足首",
    "左足ＩＫ",
    "左つま先ＩＫ",
    "右足",
    "右ひざ",
    "右足首",
    "右足ＩＫ",
    "右つま先ＩＫ",
]

RECOMMENDED_SEMI_STANDARD_BONES = [
    "全ての親",
    "グルーブ",
    "腰",
    "上半身2",
    "両目",
    "左腕捩",
    "左手捩",
    "右腕捩",
    "右手捩",
    "左足IK親",
    "右足IK親",
]

CORE_FACIAL_MORPHS = ["まばたき", "笑い", "あ", "い", "う", "え", "お"]


class PmxReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0
        self.encoding = "utf-16-le"
        self.add_uv = 0
        self.idx_sizes: Dict[str, int] = {}

    def read_fmt(self, fmt: str) -> Tuple[Any, ...]:
        size = struct.calcsize(fmt)
        if self.offset + size > len(self.data):
            raise EOFError(f"Unexpected EOF at offset {self.offset} reading {fmt}")
        vals = struct.unpack_from(fmt, self.data, self.offset)
        self.offset += size
        return vals

    def skip(self, n: int) -> None:
        if n < 0 or self.offset + n > len(self.data):
            raise EOFError(f"Unexpected EOF at offset {self.offset} skipping {n} bytes")
        self.offset += n

    def read_text(self) -> str:
        (byte_len,) = self.read_fmt("<i")
        if byte_len < 0:
            raise ValueError("Negative PMX string length")
        if byte_len == 0:
            return ""
        raw = self.data[self.offset : self.offset + byte_len]
        self.skip(byte_len)
        return raw.decode(self.encoding, errors="replace")

    def read_index(self, kind: str) -> int:
        sz = self.idx_sizes[kind]
        if kind == "vertex":
            # PMX spec: Vertex indices are UNSIGNED for 1 & 2 byte sizes, signed 32-bit for 4 bytes
            fmt = {1: "<B", 2: "<H", 4: "<i"}[sz]
        else:
            # All other indices are SIGNED (-1 denotes nil/none)
            fmt = {1: "<b", 2: "<h", 4: "<i"}[sz]
        return self.read_fmt(fmt)[0]


def inspect_pmx(path: Path, asset_root: Path | None = None) -> Dict[str, Any]:
    raw = path.read_bytes()
    r = PmxReader(raw)

    magic, version = r.read_fmt("<4sf")
    if magic != b"PMX ":
        raise ValueError(f"Not a PMX 2.x file (magic={magic!r}). If magic is 'Pmd', convert to PMX in PmxEditor first.")

    (globals_count,) = r.read_fmt("<B")
    g = r.read_fmt(f"<{globals_count}B")
    validate_header(version, g)
    r.encoding = "utf-16-le" if g[0] == 0 else "utf-8"
    r.add_uv = g[1]
    r.idx_sizes = {
        "vertex": g[2],
        "texture": g[3],
        "material": g[4],
        "bone": g[5],
        "morph": g[6],
        "rigidbody": g[7],
    }

    name_jp = r.read_text()
    name_en = r.read_text()
    comment_jp = r.read_text()
    comment_en = r.read_text()

    # 1. Vertices
    (vertex_count,) = r.read_fmt("<i")
    deform_counts = {"BDEF1": 0, "BDEF2": 0, "BDEF4": 0, "SDEF": 0, "QDEF": 0}
    deform_names = {0: "BDEF1", 1: "BDEF2", 2: "BDEF4", 3: "SDEF", 4: "QDEF"}
    zero_normals = 0
    b_sz = r.idx_sizes["bone"]
    add_uv_bytes = r.add_uv * 16

    for _ in range(vertex_count):
        _px, _py, _pz, nx, ny, nz, _u, _v = r.read_fmt("<8f")
        if abs(nx) + abs(ny) + abs(nz) < 1e-6:
            zero_normals += 1
        if add_uv_bytes:
            r.skip(add_uv_bytes)
        (deform_type,) = r.read_fmt("<B")
        dkey = deform_names.get(deform_type, "BDEF1")
        deform_counts[dkey] = deform_counts.get(dkey, 0) + 1
        if deform_type == 0:  # BDEF1
            r.skip(b_sz)
        elif deform_type == 1:  # BDEF2
            r.skip(b_sz * 2 + 4)
        elif deform_type in (2, 4):  # BDEF4 / QDEF
            r.skip(b_sz * 4 + 16)
        elif deform_type == 3:  # SDEF
            r.skip(b_sz * 2 + 4 + 36)
        else:
            raise ValueError(f"Unknown vertex weight deform type: {deform_type}")
        r.skip(4)  # edge scale float

    # 2. Surfaces
    (surface_index_count,) = r.read_fmt("<i")
    r.skip(surface_index_count * r.idx_sizes["vertex"])

    # 3. Textures
    (texture_count,) = r.read_fmt("<i")
    textures: List[str] = []
    missing_textures: List[str] = []
    absolute_textures: List[str] = []
    outside: List[str] = []
    base_dir = path.parent

    for _ in range(texture_count):
        t_rel = r.read_text()
        textures.append(t_rel)
        norm_rel = t_rel.replace("\\", "/")
        if ":" in norm_rel or norm_rel.startswith("/"):
            absolute_textures.append(t_rel)
        if not t_rel:
            continue
        status = texture_status(base_dir, t_rel, asset_root)
        if status == "outside_or_invalid":
            outside.append(t_rel)
        elif status == "missing":
            missing_textures.append(t_rel)

    # 4. Materials
    (material_count,) = r.read_fmt("<i")
    materials: List[str] = []
    for _ in range(material_count):
        m_jp = r.read_text()
        _m_en = r.read_text()
        materials.append(m_jp)
        r.skip(16 + 12 + 4 + 12 + 1 + 16 + 4)  # diffuse, spec, spec_str, ambient, flags, edge_col, edge_size
        _tex_idx = r.read_index("texture")
        _env_idx = r.read_index("texture")
        (env_mode,) = r.read_fmt("<B")
        (toon_ref,) = r.read_fmt("<B")
        if toon_ref == 0:
            _toon_idx = r.read_index("texture")
        else:
            r.skip(1)
        _memo = r.read_text()
        (_face_idx_cnt,) = r.read_fmt("<i")

    # 5. Bones
    (bone_count,) = r.read_fmt("<i")
    bone_names: List[str] = []
    parents = []
    ik_bone_count = 0
    for _ in range(bone_count):
        b_jp = r.read_text()
        _b_en = r.read_text()
        bone_names.append(b_jp)
        r.skip(12)  # pos vec3
        parents.append(r.read_index("bone"))
        r.skip(4)  # transform layer
        (flags,) = r.read_fmt("<H")
        if flags & 0x0001:
            r.read_index("bone")
        else:
            r.skip(12)
        if flags & (0x0100 | 0x0200):
            r.read_index("bone")
            r.skip(4)
        if flags & 0x0400:
            r.skip(12)
        if flags & 0x0800:
            r.skip(24)
        if flags & 0x2000:
            r.skip(4)
        if flags & 0x0020:
            ik_bone_count += 1
            _ik_target = r.read_index("bone")
            _loops, _limit_rad, link_count = r.read_fmt("<ifi")
            for _ in range(link_count):
                _link_bone = r.read_index("bone")
                (has_limit,) = r.read_fmt("<B")
                if has_limit:
                    r.skip(24)

    # 6. Morphs
    (morph_count,) = r.read_fmt("<i")
    morph_names: List[str] = []
    v_sz = r.idx_sizes["vertex"]
    m_sz = r.idx_sizes["morph"]
    mat_sz = r.idx_sizes["material"]
    rb_sz = r.idx_sizes["rigidbody"]

    for _ in range(morph_count):
        mo_jp = r.read_text()
        _mo_en = r.read_text()
        morph_names.append(mo_jp)
        _panel, m_type, offset_cnt = r.read_fmt("<BBi")
        if m_type == 0:  # Group
            r.skip(offset_cnt * (m_sz + 4))
        elif m_type == 1:  # Vertex
            r.skip(offset_cnt * (v_sz + 12))
        elif m_type == 2:  # Bone
            r.skip(offset_cnt * (b_sz + 28))
        elif m_type in (3, 4, 5, 6, 7):  # UV / AddUV
            r.skip(offset_cnt * (v_sz + 16))
        elif m_type == 8:  # Material
            r.skip(offset_cnt * (mat_sz + 1 + 112))
        elif m_type == 9:  # Flip (PMX 2.1)
            r.skip(offset_cnt * (m_sz + 4))
        elif m_type == 10:  # Impulse (PMX 2.1)
            r.skip(offset_cnt * (rb_sz + 1 + 24))
        else:
            raise ValueError(f"Unknown morph type {m_type}")

    # 7. Display Frames
    (frame_count,) = r.read_fmt("<i")
    for _ in range(frame_count):
        r.read_text()
        r.read_text()
        (_special, elem_cnt) = r.read_fmt("<Bi")
        for _ in range(elem_cnt):
            (t_type,) = r.read_fmt("<B")
            r.read_index("bone" if t_type == 0 else "morph")

    # 8. Rigid Bodies
    rigid_body_count = 0
    rb_modes = {0: 0, 1: 0, 2: 0}
    unlinked_rbs: List[str] = []
    (rigid_body_count,) = r.read_fmt("<i")
    if rigid_body_count < 0:
        raise ValueError("Negative PMX rigid body count")
    for _ in range(rigid_body_count):
        rb_jp = r.read_text()
        _rb_en = r.read_text()
        rb_bone = r.read_index("bone")
        if rb_bone < 0 or rb_bone >= bone_count:
            unlinked_rbs.append(rb_jp)
        r.skip(1 + 2 + 1 + 12 + 12 + 12 + 20)  # group, mask, shape, size, pos, rot, 5 floats
        (phys_mode,) = r.read_fmt("<B")
        rb_modes[phys_mode] = rb_modes.get(phys_mode, 0) + 1

    # 9. Joints
    joint_count = 0
    crash_joints: List[str] = []
    unlocked_pos_joints: List[str] = []
    (joint_count,) = r.read_fmt("<i")
    if joint_count < 0:
        raise ValueError("Negative PMX joint count")
    for _ in range(joint_count):
        j_jp = r.read_text()
        _j_en = r.read_text()
        (j_type,) = r.read_fmt("<B")
        rb_a = r.read_index("rigidbody")
        rb_b = r.read_index("rigidbody")
        if rb_a < 0 or rb_b < 0 or rb_a >= rigid_body_count or rb_b >= rigid_body_count:
            crash_joints.append(f"{j_jp} (A={rb_a}, B={rb_b})")
        vals = r.read_fmt("<24f")  # pos(3), rot(3), pmin(3), pmax(3), rmin(3), rmax(3), sp_p(3), sp_r(3)
        pmin = vals[6:9]
        pmax = vals[9:12]
        max_stretch = max(abs(pmax[d] - pmin[d]) for d in range(3))
        if max_stretch > 0.5:
            unlocked_pos_joints.append(f"{j_jp} (stretch={max_stretch:.2f})")

    bone_set = set(bone_names)
    morph_set = set(morph_names)
    missing_std_bones = [b for b in REQUIRED_STANDARD_BONES if b not in bone_set]
    missing_semi_bones = [b for b in RECOMMENDED_SEMI_STANDARD_BONES if b not in bone_set]
    missing_core_morphs = [m for m in CORE_FACIAL_MORPHS if m not in morph_set]

    soft = r.read_fmt("<i")[0] if version > 2.05 else None
    if soft is not None and soft < 0:
        raise ValueError("Negative PMX soft body count")
    hazards: List[str] = []
    if soft or r.offset != len(raw):
        hazards.append(f"[TAIL] Soft bodies not parsed ({soft}), {len(raw)-r.offset} unread bytes")
    try:
        validate_parents(parents)
    except ValueError as exc:
        hazards.append(f"[PARENT] {exc}")
    if crash_joints:
        hazards.append(f"[CRITICAL CRASH] {len(crash_joints)} Joint(s) have invalid/empty RigidBody A/B references: {crash_joints[:5]}")
    if zero_normals > 0:
        hazards.append(f"[NORMALS] {zero_normals} vertices have zero-length normals. Check shading in the target renderer.")
    if missing_textures:
        hazards.append(f"[MISSING TEXTURES] {len(missing_textures)} texture file(s) not found on disk: {missing_textures[:5]}")
    if outside:
        hazards.append(f"[PATH] {len(outside)} texture path(s) outside the allowed root or invalid: {outside[:5]}")
    if absolute_textures:
        hazards.append(f"[PORTABILITY] {len(absolute_textures)} texture path(s) use absolute drive paths instead of relative paths.")
    if missing_std_bones:
        hazards.append(f"[RIGGING] Check which of these absent bones have active VMD channels: {missing_std_bones}")
    if missing_semi_bones:
        hazards.append(f"[SEMI-STANDARD BONES] Optional bones to check against the motion: {missing_semi_bones}")
    if unlocked_pos_joints:
        hazards.append(f"[PHYSICS STRETCH] {len(unlocked_pos_joints)} Joint(s) have large translation limits (>0.5), risking skirt/hair stretching.")

    return {
        "file": str(path),
        "pmx_version": round(version, 2),
        "scan_depth": "through_soft_body_count" if soft is not None else "through_joints",
        "soft_bodies_count_only": soft,
        "unread_bytes": len(raw) - r.offset,
        "encoding": r.encoding,
        "model_name_jp": name_jp,
        "model_name_en": name_en,
        "readme_comment_preview": (comment_jp or comment_en)[:400],
        "geometry": {
            "vertices": vertex_count,
            "triangles": surface_index_count // 3,
            "zero_normal_vertices": zero_normals,
            "skinning_breakdown": deform_counts,
        },
        "materials_and_textures": {
            "materials": material_count,
            "textures": texture_count,
            "missing_textures": missing_textures,
            "absolute_path_textures": absolute_textures,
            "outside_or_invalid": outside,
        },
        "rigging_and_morphs": {
            "bones": bone_count,
            "ik_chains": ik_bone_count,
            "morphs": morph_count,
            "missing_standard_bones": missing_std_bones,
            "missing_semi_standard_bones": missing_semi_bones,
            "missing_core_facial_morphs": missing_core_morphs,
        },
        "physics": {
            "rigid_bodies": rigid_body_count,
            "rigid_body_modes": {
                "mode_0_follow_bone": rb_modes.get(0, 0),
                "mode_1_physics_dynamic": rb_modes.get(1, 0),
                "mode_2_physics_bone_blend": rb_modes.get(2, 0),
            },
            "unlinked_rigid_bodies": len(unlinked_rbs),
            "joints": joint_count,
            "crash_joints": crash_joints,
        },
        "hazards": hazards,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect and audit a PMX 2.0/2.1 MMD model")
    parser.add_argument("input", help="Path to .pmx file")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    parser.add_argument("--asset-root", type=Path, help="Explicit shared texture root")
    args = parser.parse_args(argv)

    try:
        report = inspect_pmx(Path(args.input), args.asset_root)
    except (OSError, ValueError, EOFError, struct.error, IndexError, KeyError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(f"=== PMX Model Audit: {report['file']} ===")
    print(f"Model Name : {report['model_name_jp']} / {report['model_name_en']} (PMX v{report['pmx_version']}, {report['encoding']})")
    print(f"Scan depth : {report['scan_depth']}, {report['unread_bytes']} unread bytes")
    g = report["geometry"]
    print(f"Geometry   : {g['vertices']:,} verts, {g['triangles']:,} tris | Skinning: {g['skinning_breakdown']}")
    mt = report["materials_and_textures"]
    print(f"Materials  : {mt['materials']} materials, {mt['textures']} textures ({len(mt['missing_textures'])} missing)")
    rm = report["rigging_and_morphs"]
    print(f"Rigging    : {rm['bones']} bones ({rm['ik_chains']} IK), {rm['morphs']} morphs")
    ph = report["physics"]
    print(f"Physics    : {ph['rigid_bodies']} rigid bodies {ph['rigid_body_modes']}, {ph['joints']} joints")
    if report["readme_comment_preview"]:
        print("\n--- Embedded Model Comment / ReadMe Rules (Check EULA!) ---")
        print(report["readme_comment_preview"])
    print("\n--- Diagnostic Findings ---")
    if not report["hazards"]:
        print("[OK] Zero structural, texture, rigging, or crash hazards detected!")
    else:
        for h in report["hazards"]:
            print(f" - {h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
