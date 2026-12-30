#!/usr/bin/env python3
"""MMD 资产静态预检：读取 PMX 2.0/2.1 头与贴图引用，读取 VMD 2.0 轨道摘要。

只做文件和数据结构的静态检查，不启动 MMD、不判定动作好不好看。
用法:
    python mmd_audit.py PROJECT_DIR_OR_FILE [更多路径 ...] [--json]

退出码:
    0 = 解析成功且 PMX 的贴图引用全部找到
    1 = 未检出资产、静态解析失败、缺失或越界贴图，或格式不支持
    2 = 参数错误（argparse）
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

from mmd_probe import motion, texture_status


class MmdFormatError(ValueError):
    """PMX/VMD 截断、签名错误或字段超出正常范围。"""


class Reader:
    def __init__(self, data: bytes, label: str) -> None:
        self.data = memoryview(data)
        self.pos = 0
        self.label = label

    @property
    def remaining(self) -> int:
        return len(self.data) - self.pos

    def need(self, count: int) -> None:
        if count < 0 or self.pos + count > len(self.data):
            raise MmdFormatError(
                f"{self.label}: 数据在偏移 {self.pos} 处截断，需要 {count} 字节，"
                f"只剩 {self.remaining} 字节"
            )

    def read(self, count: int) -> bytes:
        self.need(count)
        out = bytes(self.data[self.pos:self.pos + count])
        self.pos += count
        return out

    def unpack(self, fmt: str) -> tuple[Any, ...]:
        size = struct.calcsize(fmt)
        self.need(size)
        out = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return out

    def i32(self) -> int:
        return int(self.unpack("<i")[0])

    def u32(self) -> int:
        return int(self.unpack("<I")[0])

    def f32(self) -> float:
        return float(self.unpack("<f")[0])

    def u8(self) -> int:
        return int(self.unpack("<B")[0])

    def text(self, encoding: str) -> str:
        length = self.i32()
        if length < 0 or length > self.remaining:
            raise MmdFormatError(
                f"{self.label}: 文本长度非法 ({length})，偏移 {self.pos}"
            )
        raw = self.read(length)
        codec = "utf-16-le" if encoding == "utf-16-le" else "utf-8"
        return raw.decode(codec, errors="replace").rstrip("\x00")


def inspect_pmx(path: Path, asset_root: Path | None = None) -> dict[str, Any]:
    label = path.name
    data = path.read_bytes()
    r = Reader(data, label)
    if r.read(4) != b"PMX ":
        raise MmdFormatError(f"{label}: 不是 PMX 文件（签名不是 'PMX '）")
    version = r.f32()
    if not (2.0 <= version <= 2.1):
        raise MmdFormatError(f"{label}: 不支持或异常的 PMX 版本 {version}")
    global_count = r.u8()
    if not (8 <= global_count <= 16):
        raise MmdFormatError(f"{label}: 全局字段数量异常 {global_count}")
    g = r.read(global_count)
    encoding = {0: "utf-16-le", 1: "utf-8"}.get(g[0])
    if encoding is None:
        raise MmdFormatError(f"{label}: 未知文本编码编号 {g[0]}")
    additional_uvs = g[1]
    sizes = {"vertex": g[2], "texture": g[3], "material": g[4],
             "bone": g[5], "morph": g[6], "rigid": g[7]}
    for key, size in sizes.items():
        if size not in (1, 2, 4):
            raise MmdFormatError(f"{label}: {key} 索引宽度异常 {size}")

    model_name = r.text(encoding)
    model_name_en = r.text(encoding)
    comment = r.text(encoding)
    comment_en = r.text(encoding)

    vertex_count = r.i32()
    if vertex_count < 0:
        raise MmdFormatError(f"{label}: 顶点数为负 ({vertex_count})")
    v_index = sizes["vertex"]
    b_index = sizes["bone"]
    for _ in range(vertex_count):
        r.need(32 + additional_uvs * 16 + 1)  # pos3 + normal3 + uv2 + extra UV + weight type
        r.pos += 32 + additional_uvs * 16
        weight_type = r.u8()
        if weight_type == 0:      # BDEF1
            weight_bytes = b_index
        elif weight_type == 1:    # BDEF2
            weight_bytes = 2 * b_index + 4
        elif weight_type in (2, 4):  # BDEF4 / QDEF
            weight_bytes = 4 * b_index + 16
        elif weight_type == 3:    # SDEF: two indices, weight, C, R0, R1
            weight_bytes = 2 * b_index + 4 + 36
        else:
            raise MmdFormatError(f"{label}: 未知权重类型 {weight_type}")
        r.need(weight_bytes + 4)  # + edge scale
        r.pos += weight_bytes + 4

    surface_index_count = r.i32()
    if surface_index_count < 0:
        raise MmdFormatError(f"{label}: 面索引数量为负")
    r.need(surface_index_count * v_index)
    r.pos += surface_index_count * v_index

    texture_count = r.i32()
    if texture_count < 0 or texture_count > 1_000_000:
        raise MmdFormatError(f"{label}: 贴图数量异常 ({texture_count})")
    textures: list[str] = []
    missing: list[str] = []
    outside: list[str] = []
    for _ in range(texture_count):
        rel = r.text(encoding)
        textures.append(rel)
        if not rel:
            continue
        status = texture_status(path.parent, rel, asset_root)
        if status == "outside_or_invalid":
            outside.append(rel)
        elif status == "missing":
            missing.append(rel)

    # This fast preflight stops after the material count.
    material_count = r.i32()
    if material_count < 0 or material_count > 1_000_000:
        raise MmdFormatError(f"{label}: 材质数量异常 ({material_count})")

    warnings: list[str] = []
    if surface_index_count % 3:
        warnings.append("面索引数量不是 3 的倍数")
    if not comment and not comment_en:
        warnings.append("PMX 内没有模型注释；授权信息可能只在外部 ReadMe")

    return {
        "kind": "pmx",
        "scan_depth": "through_material_count",
        "structure_complete_checked": False,
        "path": str(path.resolve()),
        "version": round(version, 3),
        "model_name": model_name,
        "model_name_en": model_name_en,
        "encoding": encoding,
        "vertices": vertex_count,
        "triangles": surface_index_count // 3,
        "materials": material_count,
        "textures": texture_count,
        "texture_paths": textures,
        "missing_textures": missing,
        "outside_or_invalid": outside,
        "warnings": warnings,
    }


def inspect_vmd(path: Path) -> dict[str, Any]:
    """Expose the original summary fields using the same six-track reader as the importer."""
    try:
        data = motion(path)
    except (ValueError, EOFError, struct.error) as exc:
        raise MmdFormatError(f"{path.name}: {exc}") from exc
    if data["invalid_samples"]:
        raise MmdFormatError(f"{path.name}: invalid pose or non-finite samples: {data['invalid_samples'][:3]}")
    if data["unread_bytes"]:
        raise MmdFormatError(f"{path.name}: {data['unread_bytes']} bytes after the last supported track")
    tracks = data["sections"]
    warnings = []
    if data["format"] == "legacy":
        warnings.append("旧式 VMD 头，请在宿主验证")
    if data["last_key"] is None:
        warnings.append("文件不包含关键帧")
    result = dict(kind="vmd", path=str(path.resolve()), format=data["format"], model_name=data["target"],
                  bones=tracks.get("bones", {}).get("names", []), morphs=tracks.get("morphs", {}).get("names", []),
                  max_frame=data["last_key"] or 0, last_key=data["last_key"],
                  last_key_seconds=data["last_key_seconds"], warnings=warnings)
    # Keep the old name for compatibility. It describes the time of the last key, not clip length.
    result["duration_seconds_at_30fps"] = round(result["max_frame"] / 30.0, 3)
    for key, label in (("bones", "bone"), ("morphs", "morph"), ("camera", "camera"),
                       ("lights", "light"), ("shadow", "shadow"), ("display_ik", "display_ik")):
        row = tracks.get(key, {})
        result[label + "_frames"] = row.get("keys", 0)
        result["max_" + label + "_frame"] = row.get("last") or 0
        if row.get("duplicate_keys"):
            warnings.append(f"{key} 有 {row['duplicate_keys']} 个重复键")
    return result


def collect_inputs(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            files.extend(
                x for x in p.rglob("*")
                if x.is_file() and x.suffix.lower() in (".pmx", ".vmd")
            )
        elif p.is_file():
            files.append(p)
        else:
            files.append(p)  # reported as an error below
    return sorted(set(files), key=lambda x: str(x).lower())


def run(inputs: list[str], asset_root: Path | None = None, *, require_assets: bool = True) -> dict[str, Any]:
    report: dict[str, Any] = {"assets": [], "errors": []}
    for path in collect_inputs(inputs):
        if not path.exists():
            report["errors"].append(f"{path}: 路径不存在")
            continue
        suffix = path.suffix.lower()
        try:
            if suffix == ".pmx":
                item = inspect_pmx(path, asset_root)
                report["assets"].append(item)
                for outside in item["outside_or_invalid"]:
                    report["errors"].append(f"{path.name}: 贴图超出允许范围或路径无效 {outside}")
                for missing in item["missing_textures"]:
                    report["errors"].append(f"{path.name}: 缺失贴图 {missing}")
            elif suffix == ".vmd":
                report["assets"].append(inspect_vmd(path))
            else:
                report["errors"].append(f"{path}: 只支持 .pmx / .vmd")
        except (OSError, MmdFormatError, struct.error) as exc:
            report["errors"].append(f"{path}: {type(exc).__name__}: {exc}")
    pmx = [a for a in report["assets"] if a["kind"] == "pmx"]
    vmd = [a for a in report["assets"] if a["kind"] == "vmd"]
    if require_assets and not report["assets"] and not report["errors"]:
        report["errors"].append("没有找到可检查的 PMX 或 VMD，请核对目录。PMD 请使用 mmd_probe.py。")
    report["summary"] = {
        "outside_or_invalid_refs": sum(len(a["outside_or_invalid"]) for a in pmx),
        "has_assets": bool(pmx or vmd),
        "pmx_files": len(pmx),
        "vmd_files": len(vmd),
        "missing_texture_refs": sum(len(a["missing_textures"]) for a in pmx),
        "warnings": sum(len(a["warnings"]) for a in report["assets"]),
        "errors": len(report["errors"]),
    }
    return report


def print_human(report: dict[str, Any]) -> None:
    for a in report["assets"]:
        if a["kind"] == "pmx":
            print(f"[PMX] {a['path']}")
            print(f"      {a['model_name']} / {a['model_name_en']}  v{a['version']}  "
                  f"编码 {a['encoding']}")
            print("      快扫至材质数量，未检查后续结构、父链或文件尾")
            print(f"      顶点 {a['vertices']}  三角面 {a['triangles']}  "
                  f"材质 {a['materials']}  贴图引用 {a['textures']}")
            for m in a["missing_textures"]:
                print(f"      [缺失] {m}")
            for w in a["warnings"]:
                print(f"      [提醒] {w}")
        else:
            print(f"[VMD] {a['path']}")
            print(f"      模型名 {a['model_name']!r}  骨骼帧 {a['bone_frames']}  "
                  f"表情帧 {a['morph_frames']}  相机帧 {a['camera_frames']}")
            print(f"      灯光帧 {a['light_frames']}  自阴影帧 {a['shadow_frames']}  显示/IK 帧 {a['display_ik_frames']}")
            if a["last_key"] is not None:
                print(f"      末键帧 {a['last_key']}  ≈ {a['last_key_seconds']:.3f} 秒 (30 Hz)")
            print(f"      骨骼轨道 {len(a['bones'])}  表情轨道 {len(a['morphs'])}")
            for w in a["warnings"]:
                print(f"      [提醒] {w}")
    for e in report["errors"]:
        print(f"[错误] {e}")
    s = report["summary"]
    print(f"汇总: PMX {s['pmx_files']} / VMD {s['vmd_files']} / "
          f"缺贴图 {s['missing_texture_refs']} / 错误 {s['errors']}")
    print("范围: 只验证文件头、帧计数、贴图路径；不替代 MMD/Blender 实机打开、授权核对或成片验收。")


def main() -> int:
    # Keep JSON and CJK names stable when stdout is a pipe on any OS locale.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="MMD PMX/VMD 静态预检")
    parser.add_argument("paths", nargs="+", help="资产文件或项目目录")
    parser.add_argument("--asset-root", type=Path, help="贴图允许的共享根目录，默认每个模型自己的目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()
    report = run(args.paths, args.asset_root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human(report)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
