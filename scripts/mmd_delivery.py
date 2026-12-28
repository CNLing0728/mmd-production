"""核对 Blender PNG 序列或本地成片。只读输入，不自动补帧、转码或登记验收。"""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import zlib

from mmd_agent import executable


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def inspect_png(path):
    """Check non-interlaced RGB/RGBA structure, CRCs, compressed scanlines and digest in one pass."""
    h = hashlib.sha256()
    with path.open("rb") as stream:
        def read(n):
            buf = stream.read(n)
            if len(buf) != n:
                raise ValueError("PNG 被截断")
            h.update(buf)
            return buf

        if read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("PNG 文件头错误")
        dec = zlib.decompressobj()
        shape = None
        idat = closed = palette = False
        produced = 0
        while True:
            length, kind = struct.unpack(">I4s", read(8))
            if length > 0x7fffffff or not re.fullmatch(rb"[A-Za-z]{2}[A-Z][A-Za-z]", kind):
                raise ValueError("PNG 块名或长度无效")
            crc = zlib.crc32(kind)
            if kind == b"IHDR":
                if shape or length != 13:
                    raise ValueError("IHDR 无效")
                raw = read(13)
                crc = zlib.crc32(raw, crc)
                w, height, bits, color, comp, filt, interlace = struct.unpack(">IIBBBBB", raw)
                if (not 1 <= w <= 65536 or not 1 <= height <= 65536 or bits not in (8, 16)
                        or color not in (2, 6) or comp or filt or interlace):
                    raise ValueError("只检查非交错的 8/16 位 RGB 或 RGBA PNG，宽高限 1..65536")
                shape = (w, height, bits, color)
                stride = 1 + w * (3 if color == 2 else 4) * (bits // 8)
                total = height * stride
            else:
                if not shape or (kind == b"IEND" and length):
                    raise ValueError("PNG 块顺序或长度错误")
                if kind == b"PLTE":
                    if palette or idat or length % 3 or not 3 <= length <= 768:
                        raise ValueError("PNG 调色板长度或顺序错误")
                    palette = True
                if kind in (b"acTL", b"fcTL", b"fdAT"):
                    raise ValueError("动画 PNG 不能作为单张渲染帧核对")
                if kind == b"IDAT":
                    if closed:
                        raise ValueError("IDAT 不连续")
                    idat = True
                elif idat:
                    closed = True
                if kind not in (b"IDAT", b"PLTE", b"IEND") and not (kind[0] & 32):
                    raise ValueError("未知 PNG 关键块")
                while length:
                    chunk = read(min(length, 65536))
                    length -= len(chunk)
                    crc = zlib.crc32(chunk, crc)
                    if kind != b"IDAT":
                        continue
                    while chunk:
                        raw = dec.decompress(chunk, min(1024 * 1024, total - produced + 1))
                        if dec.unused_data or produced + len(raw) > total:
                            raise ValueError("PNG 像素流有多余数据")
                        if any(b > 4 for b in raw[(-produced) % stride::stride]):
                            raise ValueError("PNG 行滤波类型无效")
                        produced += len(raw)
                        chunk = dec.unconsumed_tail
            if struct.unpack(">I", read(4))[0] != crc:
                raise ValueError(f"PNG {kind!r} CRC 不符")
            if kind == b"IEND":
                if not dec.eof or produced != total or stream.read(1):
                    raise ValueError("PNG 像素流不完整或文件末尾有多余数据")
                return shape, h.hexdigest()


def ranges(numbers):
    """Produce the inclusive frame syntax accepted by blender_review.py."""
    groups = []
    for n in numbers:
        if groups and n == groups[-1][1] + 1:
            groups[-1][1] = n
        else:
            groups.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in groups)


def regular(path):
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400


def audit_frames(a):
    if not a.directory.is_dir() or not 0 <= a.start <= a.end <= 1048574:
        raise ValueError("请指定序列目录和实际可见首尾帧，范围 0..1048574")
    errors, warnings = [], []
    manifest = a.directory / ".mmd-render.json"
    registered = None
    if manifest.exists() or manifest.is_symlink():
        if not regular(manifest):
            raise ValueError("渲染清单须为普通文件")
        doc = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict) or not isinstance(doc.get("frames"), dict) or not isinstance(doc.get("settings"), dict):
            raise ValueError("渲染清单格式无效")
        registered = doc["frames"]
        if a.blend and doc["settings"].get("sha256") != digest(a.blend):
            errors.append("工程文件与渲染清单的 SHA-256 不一致")
    elif a.require_manifest or a.blend:
        errors.append("缺少 .mmd-render.json，不能确认帧的来源")
    else:
        warnings.append("无渲染清单，仅检查编号、PNG 数据及尺寸，无法核对来源。")

    missing, blocked, untracked, changed, invalid, wrong_size = [], [], [], [], [], []
    details = []
    shape = None
    valid_count = 0
    for frame in range(a.start, a.end + 1):
        path = a.directory / f"{frame:06d}.png"
        try:
            if not regular(path):
                blocked.append(frame)
                continue
            current, actual = inspect_png(path)
        except FileNotFoundError:
            missing.append(frame)
            continue
        except (OSError, ValueError, zlib.error) as exc:
            invalid.append(frame)
            if len(details) < 20:
                details.append({"frame": frame, "error": str(exc)})
            continue
        valid_count += 1
        if registered is not None:
            if path.name not in registered:
                untracked.append(frame)
            elif registered[path.name] != actual:
                changed.append(frame)
        if (a.size and current[:2] != a.size) or (shape and current != shape):
            wrong_size.append(frame)
        elif shape is None:
            shape = current

    problems = dict(missing=missing, non_regular=blocked, invalid_png=invalid, changed=changed,
                    unregistered=untracked, size_or_format=wrong_size)
    labels = ["缺失", "非普通文件", "PNG 异常", "与清单不符", "未登记", "尺寸或格式不符"]
    for label, frames in zip(labels, problems.values()):
        if frames:
            errors.append(f"{label} {len(frames)} 帧")
    return dict(start=a.start, end=a.end, expected=a.end - a.start + 1, readable_png=valid_count,
                size=shape[:2] if shape else None, has_manifest=registered is not None,
                ranges={k: ranges(v) for k, v in problems.items() if v}, details=details,
                errors=errors, warnings=warnings)


def run_media(binary, args, timeout):
    command = executable(binary)
    if not command:
        raise ValueError(f"找不到可信的 {binary}，可指定 MMD_{binary.upper()} 的完整路径")
    try:
        proc = subprocess.run([command, *args], stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{binary} 运行超过 {timeout} 秒，尚未完成检查") from None
    if proc.returncode:
        reason = error_lines(proc.stderr) or proc.stderr.strip()
        raise ValueError(f"{binary} 退出码 {proc.returncode}，{reason[-1000:]}")
    return proc.stdout, proc.stderr


def error_lines(log):
    return "\n".join(line for line in log.splitlines()
                     if re.match(r"^(?:\[[^]]+\]\s*)?\[(?:error|fatal|panic)\]", line))


def scan_events(log):
    # Filter names distinguish real events from arbitrary text in media metadata.
    events = []
    active = {}
    for line in log.splitlines():
        tag = re.match(r"^\[(?:Parsed_)?(blackdetect|freezedetect|silencedetect)(?:_\d+)? @ [^]]+\]", line)
        if not tag:
            continue
        kind = tag[1][:-6]
        for action, value in re.findall(rf"{kind}_(start|end):\s*([-+.\deE]+)", line):
            t = float(value)
            if not math.isfinite(t):
                continue
            if action == "start":
                active[kind] = dict(kind=kind, start_s=t, end_s=None)
                events.append(active[kind])
            elif kind in active:
                active.pop(kind)["end_s"] = t
    return events


def stream_time(stream, key):
    try:
        value = float(stream[key])
        return value if math.isfinite(value) else None
    except (KeyError, ValueError, TypeError):
        return None


def audit_video(a):
    if not a.file.is_file() or not a.file.stat().st_size:
        raise ValueError("请选择非空本地视频文件")
    if any(x is not None and x <= 0 for x in (a.timeout, a.frames, a.channels, a.sample_rate)):
        raise ValueError("帧数、声道数、采样率和超时时间应为正数")
    if a.audio == "forbidden" and (a.sample_rate or a.channels):
        raise ValueError("无音轨模式不能同时要求音频参数")
    path = a.file.resolve()
    before = path.stat()
    fields = ("stream=index,codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,"
              "start_time,duration,nb_frames,sample_rate,channels:stream_disposition=attached_pic")
    # No network inputs. Select a real video stream instead of a cover picture.
    source = ["-protocol_whitelist", "file", "-i", str(path)]
    raw, log = run_media("ffprobe", ["-v", "error", "-show_entries", fields, "-of", "json", *source], a.timeout)
    if log.strip():
        raise ValueError(f"ffprobe 发现错误，{log.strip()[-800:]}")
    streams = json.loads(raw).get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if not videos:
        raise ValueError("未找到可播放画面，封面图不计为视频")
    video, audio = videos[0], audios[0] if audios else None
    problems, warnings = [], []
    if len(videos) > 1 or len(audios) > 1:
        warnings.append("有多条流，已检查第一条非封面视频和第一条音频，请确认其他轨道。")

    cmd = ["-nostdin", "-hide_banner", "-v", "level+info" if a.scan else "error", "-nostats",
           "-xerror", "-abort_on", "empty_output_stream", "-progress", "pipe:1",
           *source, "-map", f"0:{video['index']}"]
    if audio:
        cmd += ["-map", f"0:{audio['index']}"]
    if a.scan:
        cmd += ["-vf", "blackdetect=d=0.25,freezedetect=n=-55dB:d=1"]
        if audio:
            cmd += ["-af", "silencedetect=n=-55dB:d=1"]
    progress, log = run_media("ffmpeg", [*cmd, "-fps_mode", "passthrough", "-f", "null", "-"], a.timeout)
    progress = dict(row.split("=", 1) for row in progress.splitlines() if "=" in row)
    count = int(progress.get("frame", 0))
    if progress.get("progress") != "end" or count < 1:
        raise ValueError("FFmpeg 未报告完整解码或没有得到视频帧")
    logged_errors = error_lines(log) if a.scan else log.strip()
    if logged_errors:
        problems.append(f"FFmpeg 报告错误，{logged_errors[-800:]}")
    if any(int(progress.get(k, 0)) for k in ("drop_frames", "dup_frames")):
        problems.append("解码过程中发生丢帧或补帧，需复查时间戳")

    def expect(label, expected, actual):
        if expected is not None and expected != actual:
            problems.append(f"{label} 要求 {expected}，实测 {actual}")

    declared = str(video.get("nb_frames", ""))
    if declared.isdigit() and int(declared) > 0:
        expect("容器标记帧数", int(declared), count)
    expect("解码帧数", a.frames, count)
    expect("分辨率", a.size, (video.get("width"), video.get("height")))
    expect("像素格式", a.pix_fmt, video.get("pix_fmt"))
    try:
        fps = Fraction(video["avg_frame_rate"])
    except (KeyError, ValueError, TypeError, ZeroDivisionError):
        fps = None
    expect("平均帧率", a.fps, fps)
    if (a.audio == "required" or a.channels or a.sample_rate) and not audio:
        problems.append("缺少要求的音轨")
    if a.audio == "forbidden" and audio:
        problems.append("要求无音轨，但文件含音频")
    offsets = {}
    if audio:
        expect("声道数", a.channels, audio.get("channels"))
        expect("采样率", a.sample_rate, int(audio.get("sample_rate") or 0))
        start = [stream_time(s, "start_time") for s in (video, audio)]
        duration = [stream_time(s, "duration") for s in (video, audio)]
        if None not in start:
            offsets["start"] = round(start[1] - start[0], 6)
            if None not in duration:
                offsets["end"] = round(start[1] + duration[1] - start[0] - duration[0], 6)
        if len(offsets) < 2:
            warnings.append("未能从流信息核对完整的音画起止时间")
        if any(abs(v) > max(0.05, 1 / float(fps) if fps else 0) for v in offsets.values()):
            warnings.append("音画起止时间差超过 50 毫秒和一帧时长，请核对剪辑及尾音")
    events = scan_events(log) if a.scan else None
    if events:
        warnings.append(f"发现 {len(events)} 段黑场、停帧或静音候选，请结合镜头复看")
    sha = digest(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        problems.append("检查期间视频文件发生变化，请在写入结束后重查")
    return dict(file=path.name, sha256=sha, video=video, audio=audio, decoded_frames=count,
                audio_minus_video_s=offsets, events=events, errors=problems, warnings=warnings)


def dimensions(raw):
    match = re.fullmatch(r"([1-9]\d*)[xX×]([1-9]\d*)", raw)
    if not match:
        raise argparse.ArgumentTypeError("请用 1920x1080 这样的宽高格式")
    return tuple(map(int, match.groups()))


def rate(raw):
    try:
        value = Fraction(raw)
        if value > 0:
            return value
    except (ValueError, ZeroDivisionError):
        pass
    raise argparse.ArgumentTypeError("请使用正帧率，如 60 或 30000/1001")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="mode")
    frames = sub.add_parser("frames", help="检查补足六位的 PNG 序列，首尾均包含")
    frames.add_argument("directory", type=Path)
    frames.add_argument("--start", type=int, required=True)
    frames.add_argument("--end", type=int, required=True)
    frames.add_argument("--require-manifest", action="store_true", help="缺少渲染清单时判为失败")
    frames.add_argument("--blend", type=Path, help="比对清单记录的 .blend 文件 SHA-256")
    video = sub.add_parser("video", help="用 FFprobe 和 FFmpeg 核对参数并全程解码")
    video.add_argument("file", type=Path)
    video.add_argument("--fps", type=rate, help="期望的平均帧率，支持分数")
    video.add_argument("--frames", type=int, help="期望的实际解码帧数")
    video.add_argument("--pix-fmt")
    video.add_argument("--audio", choices=("required", "optional", "forbidden"), default="optional")
    video.add_argument("--sample-rate", type=int)
    video.add_argument("--channels", type=int)
    video.add_argument("--scan", action="store_true", help="标记黑场、停帧和静音候选时间")
    video.add_argument("--timeout", type=int, default=1800, help="单个外部程序的超时秒数")
    for action in (frames, video):
        action.add_argument("--size", type=dimensions, help="例如 1920x1080")
        action.add_argument("--json", type=Path, help="另存 UTF-8 报告，拒绝覆盖")
    args = parser.parse_args(argv)
    if args.json and args.json.exists():
        parser.error("报告已存在，请另选新路径")
    try:
        report = audit_frames(args) if args.mode == "frames" else audit_video(args)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired, RuntimeError) as exc:
        report = dict(errors=[str(exc)], warnings=[])
    report["mode"] = args.mode
    report["status"] = "failed" if report["errors"] else "review" if report["warnings"] else "passed"
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    print(text)
    if args.json:
        try:
            with args.json.open("x", encoding="utf-8") as fp:
                fp.write(text + "\n")
        except OSError as exc:
            print(f"无法保存报告，{exc}", file=sys.stderr)
            return 1
    return int(bool(report["errors"]))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
