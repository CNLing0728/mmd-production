"""VMD 离线编辑。全轨改时或将口型、表情叠到已有动作，保留未选数据的原字节。"""
from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import struct
import sys

from mmd_probe import editable_motion, model, sjis


def frame_number(frame: int, offset: int, scale: Fraction = Fraction(1)) -> int:
    result = round(frame * scale) + offset
    if not 0 <= result <= 0xffffffff:
        raise ValueError(f"原帧 {frame} 换算后为 {result}，超出 0..4294967295。没有裁掉任何键。")
    return result


def retime(data: bytes, scale: Fraction, offset: int):
    """Only the original four-byte timestamp fields change, including variable-length IK rows."""
    if scale <= 0:
        raise ValueError("时间倍率必须大于零")
    result = bytearray(data)
    seen = set()

    def change(group, name, frame, position):
        new_frame = frame_number(frame, offset, scale)
        key = (group, name, new_frame)
        if key in seen:
            raise ValueError(f"{group} {name!r} 在第 {new_frame} 帧发生冲突，请调整倍率或先处理重复键。")
        seen.add(key)
        struct.pack_into("<I", result, position, new_frame)

    before = editable_motion(data, on_key=change)
    if before["last_key"] is None:
        raise ValueError("输入没有可调整的关键帧")
    after = editable_motion(result)
    return result, dict(scale=str(scale), offset_frames=offset, original_last=before["last_key"],
                        last_key=after["last_key"], keys={k: v["keys"] for k, v in after["sections"].items()})


def morph_section(data):
    info = editable_motion(data)
    sections = info["sections"]
    if (info["target"] == "カメラ・照明" or any(sections.get(k, {}).get("keys") for k in ("camera", "lights"))
            or not any(sections.get(k, {}).get("keys") for k in ("bones", "morphs", "display_ik"))):
        raise ValueError("请选择角色动作或表情 VMD，请将相机和灯光文件分开。")
    start = (50 if info["format"] == "0002" else 40) + 4 + sections["bones"]["keys"] * 111
    stop = start + 4 + sections["morphs"]["keys"] * 23
    rows = []
    for i in range(start + 4, stop, 23):
        name = sjis(data[i:i + 15])
        if not name or "\ufffd" in name:
            raise ValueError("表情名为空或无法按 CP932 读取，请先确认名称和编码。")
        rows.append((name, data[i:i + 23]))
    return info, start, stop, rows


def merge_face(body: bytes, face: bytes, *, mouth_only=False, morphs=(), conflict="error",
               offset=0, target_model=None):
    """Replace entire selected morph tracks, never unrelated keys on the same timeline."""
    base, start, stop, original = morph_section(body)
    donor, _, _, incoming = morph_section(face)
    available = {name for name, _ in incoming}
    selected = set(morphs) if morphs else available.copy()
    if mouth_only:
        selected.intersection_update("あいうえお")
    if not selected:
        raise ValueError("表情源中找不到所选通道。自定义嘴型请用 --morph 指定原名。")
    if missing := selected - available:
        raise ValueError(f"表情源缺少通道 {sorted(missing)}")
    overlap = selected.intersection(name for name, _ in original)
    if conflict not in {"keep", "replace", "error"}:
        raise ValueError("未知冲突策略")
    if overlap and conflict == "error":
        raise ValueError(f"同名表情 {sorted(overlap)}。用 --conflict keep 保留或 replace 整轨替换。")
    if conflict == "keep":
        selected -= overlap
    if not selected:
        raise ValueError("没有需要合并的新通道，原动作已包含全部所选表情。")
    if target_model is not None:
        ambiguous = set(target_model.get("morphs_duplicates", []))
        bad = (selected - set(target_model["morphs"])) | (selected & ambiguous)
        if bad:
            raise ValueError(f"目标模型缺少同名表情或名称不唯一 {sorted(bad)}")

    retained = [row for name, row in original if name not in selected]
    added = []
    for name, row in incoming:
        if name in selected:
            frame = struct.unpack_from("<I", row, 15)[0]
            new_frame = frame_number(frame, offset)
            added.append(row[:15] + struct.pack("<I", new_frame) + row[19:])
    result = (body[:start] + struct.pack("<I", len(retained) + len(added)) +
              b"".join(retained) + b"".join(added) + body[stop:])
    after = editable_motion(result)
    return result, dict(target=base["target"], source_target=donor["target"], model_checked=target_model is not None,
                        imported=sorted(selected), replaced=sorted(selected & overlap),
                        skipped=sorted(available - selected), imported_keys=len(added),
                        removed_keys=len(original) - len(retained), offset_frames=offset,
                        ignored_source_keys={k: v["keys"] for k, v in donor["sections"].items()
                                             if k != "morphs" and v["keys"]},
                        last_key=after["last_key"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    rt = sub.add_parser("retime", help="六类轨道一同调整时长和起点")
    rt.add_argument("input", type=Path)
    rt.add_argument("--scale", default="1", help="时间倍率，可用 3/2 或 1.5。大于 1 表示放慢")
    face = sub.add_parser("merge-face", help="从另一份角色 VMD 只导入表情轨")
    face.add_argument("body", type=Path)
    face.add_argument("face", type=Path)
    selector = face.add_mutually_exclusive_group()
    selector.add_argument("--mouth-only", action="store_true", help="只选源文件已有的 あいうえお")
    selector.add_argument("--morph", action="append", default=[], help="按原名选择，可重复")
    face.add_argument("--conflict", choices=("error", "keep", "replace"), default="error")
    face.add_argument("--model", type=Path, help="核对本次导入的表情是否存在且名称唯一")
    for command in (rt, face):
        command.add_argument("output", type=Path, nargs="?", help="新的 .vmd 路径，试算时可省")
        command.add_argument("--offset-frames", type=int, default=0, help="以 30 Hz 计，正数延后，负数提前")
        command.add_argument("--dry-run", action="store_true", help="试算并回读内存结果，不写文件")
    args = parser.parse_args(argv)
    if not args.dry_run and (not args.output or args.output.suffix.lower() != ".vmd"):
        parser.error("请选择新的 .vmd 输出路径，或使用 --dry-run")
    try:
        if args.operation == "retime":
            data, info = retime(args.input.read_bytes(), Fraction(args.scale), args.offset_frames)
        else:
            data, info = merge_face(args.body.read_bytes(), args.face.read_bytes(), mouth_only=args.mouth_only,
                                    morphs=args.morph, conflict=args.conflict, offset=args.offset_frames,
                                    target_model=model(args.model) if args.model else None)
        if not args.dry_run:
            with args.output.open("xb") as stream:
                stream.write(data)
        info.update(operation=args.operation, output=None if args.dry_run else str(args.output))
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, ZeroDivisionError, KeyError, struct.error) as exc:
        print(f"编辑失败，{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
