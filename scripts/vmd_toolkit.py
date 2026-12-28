#!/usr/bin/env python3
"""
VMD Toolkit — Pure-Python (stdlib-only) Vocaloid Motion Data (.vmd) CLI & Library.

Capabilities (EXPERIMENTAL; outputs require playback/preview verification):
  1. inspect         : Inspect all six VMD 0002/legacy sections, including light, shadow and display/IK.
  2. generate-camera : Produce an editable starting point for a multi-shot 30fps camera; not a replacement for shot design.
  3. lipsync         : Heuristic RMS + zero-crossing-rate vowel envelope + optional blinks; NOT phoneme recognition.
  4. smooth          : Forward-backward EMA quaternion/position smoothing & tolerance decimation, bones only.
  5. transform       : Scale root translations/camera, multiply frame indices, or decode names with a selected codec.

Limits:
  - Use vmd_edit.py retime to adjust all six tracks. This script keeps trailing tracks as raw bytes.
  - This is not a full VMD authoring suite. Always keep originals and re-open the result in MMD/MMD Tools.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import wave
from fractions import Fraction
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence, Tuple
from mmd_probe import editable_motion, motion

VMD_HEADER_V2 = b"Vocaloid Motion Data 0002\x00\x00\x00\x00\x00"
VMD_HEADER_V1_PREFIX = b"Vocaloid Motion Data file"
CAMERA_MODEL_NAME_JP = "カメラ・照明"

# Bezier curve presets: (x1, y1, x2, y2) in 0..127 space
CURVE_PRESETS: Dict[str, Tuple[int, int, int, int]] = {
    "linear": (20, 20, 107, 107),
    "soft_s": (45, 5, 82, 122),
    "punchy_s": (75, 0, 52, 127),
    "fast_out_slow_in": (10, 85, 45, 127),
    "slow_in_fast_out": (82, 0, 118, 45),
}

TRANSLATABLE_ROOT_BONES = {
    "全ての親",
    "センター",
    "グルーブ",
    "腰",
    "左足ＩＫ",
    "右足ＩＫ",
    "左つま先ＩＫ",
    "右つま先ＩＫ",
}


def encode_sjis(text: str, length: int) -> bytes:
    # Keep code points intact: slicing raw multibyte CP932 can end in a lead byte.
    out = bytearray()
    for ch in text:
        b = ch.encode("cp932", errors="replace")
        if len(out) + len(b) > length:
            break
        out.extend(b)
    raw = bytes(out)
    return raw + b"\x00" * (length - len(raw))


def fixed_name(text: str, width: int) -> bytes:
    """Never collapse two tracks by truncating a full-width name or replacing characters."""
    encoded = text.encode("cp932")
    if "\0" in text or len(encoded) > width or encoded.decode("cp932") != text:
        raise ValueError(f"名称 {text!r} 不能无损写入 {width} 字节的 CP932 字段")
    return encoded.ljust(width, b"\0")


def decode_sjis(raw: bytes, fallback_encoding: str = "cp932") -> str:
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    try:
        return raw.decode(fallback_encoding)
    except UnicodeDecodeError:
        return raw.decode("cp932", errors="replace")


def pack_bone_interp(
    x: Tuple[int, int, int, int] = (20, 20, 107, 107),
    y: Tuple[int, int, int, int] = (20, 20, 107, 107),
    z: Tuple[int, int, int, int] = (20, 20, 107, 107),
    r: Tuple[int, int, int, int] = (20, 20, 107, 107),
) -> bytes:
    """Pack 4-channel Bezier curves into MMD's 64-byte shifted bone interpolation matrix.

    The matrix overlaps the X/Y/Z/rotation channels; it is NOT four independent
    rows of [x1,y1,x2,y2]. Layout cross-checked against MMD Tools' VMD exporter.
    Each curve tuple is (x1, y1, x2, y2).
    """
    xx1, xy1, xx2, xy2 = x
    yx1, yy1, yx2, yy2 = y
    zx1, zy1, zx2, zy2 = z
    rx1, ry1, rx2, ry2 = r
    values = [
        xx1, yx1, 0, 0, xy1, yy1, zy1, ry1, xx2, yx2, zx2, rx2, xy2, yy2, zy2, ry2,
        yx1, zx1, rx1, xy1, yy1, zy1, ry1, xx2, yx2, zx2, rx2, xy2, yy2, zy2, ry2, 0,
        zx1, rx1, xy1, yy1, zy1, ry1, xx2, yx2, zx2, rx2, xy2, yy2, zy2, ry2, 0, 0,
        rx1, xy1, yy1, zy1, ry1, xx2, yx2, zx2, rx2, xy2, yy2, zy2, ry2, 0, 0, 0,
    ]
    return bytes(int(max(0, min(127, v))) for v in values)


def pack_camera_interp(
    curve: Tuple[int, int, int, int] = (20, 20, 107, 107),
) -> bytes:
    """Pack 6-channel Bezier curves into MMD's 24-byte camera interpolation block [x1, x2, y1, y2] * 6."""
    x1, y1, x2, y2 = (int(max(0, min(127, v))) for v in curve)
    channel = bytes([x1, x2, y1, y2])
    return channel * 6


@dataclass
class BoneFrame:
    name: str
    frame: int
    pos: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rot: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    interp: bytes = field(default_factory=pack_bone_interp)


@dataclass
class MorphFrame:
    name: str
    frame: int
    weight: float


@dataclass
class CameraFrame:
    frame: int
    distance: float
    target: Tuple[float, float, float]
    rot: Tuple[float, float, float]  # (pitch_x, yaw_y, roll_z) in radians
    interp: bytes = field(default_factory=pack_camera_interp)
    fov: int = 30
    orthographic: int = 0


@dataclass
class VmdData:
    model_name: str = "初音ミク"
    bones: List[BoneFrame] = field(default_factory=list)
    morphs: List[MorphFrame] = field(default_factory=list)
    cameras: List[CameraFrame] = field(default_factory=list)
    # Raw bytes after Camera track (light / self-shadow / property etc.).
    # Kept opaque so inspect/smooth never silently discards those tracks.
    tail: bytes = b""

    @classmethod
    def load(cls, path: Path, source_encoding: str = "cp932", *, for_edit: bool = False) -> "VmdData":
        data = path.read_bytes()
        if for_edit:
            editable_motion(data)
        if len(data) < 48:
            raise ValueError(f"File too small to be a valid VMD: {path}")

        sig = data[:30]
        if sig.startswith(VMD_HEADER_V1_PREFIX):
            model_name = decode_sjis(data[30:40], source_encoding)
            offset = 40
        elif sig.split(b"\0", 1)[0] == b"Vocaloid Motion Data 0002":
            model_name = decode_sjis(data[30:50], source_encoding)
            offset = 50
        else:
            raise ValueError(f"Invalid VMD header magic: {sig!r}")

        vmd = cls(model_name=model_name)

        if offset + 4 > len(data):
            vmd.tail = data[offset:]
            return vmd
        (bone_count,) = struct.unpack_from("<I", data, offset)
        offset += 4
        for _ in range(bone_count):
            raw_name, frame, px, py, pz, rx, ry, rz, rw, interp = struct.unpack_from(
                "<15sI7f64s", data, offset
            )
            offset += 111
            vmd.bones.append(
                BoneFrame(
                    name=decode_sjis(raw_name, source_encoding),
                    frame=frame,
                    pos=(px, py, pz),
                    rot=(rx, ry, rz, rw),
                    interp=interp,
                )
            )

        if offset + 4 > len(data):
            vmd.tail = data[offset:]
            return vmd
        (morph_count,) = struct.unpack_from("<I", data, offset)
        offset += 4
        for _ in range(morph_count):
            raw_name, frame, weight = struct.unpack_from("<15sIf", data, offset)
            offset += 23
            vmd.morphs.append(
                MorphFrame(
                    name=decode_sjis(raw_name, source_encoding),
                    frame=frame,
                    weight=weight,
                )
            )

        if offset + 4 > len(data):
            vmd.tail = data[offset:]
            return vmd
        (cam_count,) = struct.unpack_from("<I", data, offset)
        offset += 4
        for _ in range(cam_count):
            frame, dist, tx, ty, tz, rx, ry, rz, interp, fov, ortho = struct.unpack_from(
                "<I7f24sIB", data, offset
            )
            offset += 61
            vmd.cameras.append(
                CameraFrame(
                    frame=frame,
                    distance=dist,
                    target=(tx, ty, tz),
                    rot=(rx, ry, rz),
                    interp=interp,
                    fov=fov,
                    orthographic=ortho,
                )
            )

        vmd.tail = data[offset:]
        return vmd

    def save(self, path: Path, *, check: bool = False) -> None:
        buf = bytearray()
        buf.extend(VMD_HEADER_V2)
        buf.extend(fixed_name(self.model_name, 20))

        buf.extend(struct.pack("<I", len(self.bones)))
        for b in self.bones:
            interp = b.interp if len(b.interp) == 64 else pack_bone_interp()
            buf.extend(
                struct.pack(
                    "<15sI7f64s",
                    fixed_name(b.name, 15),
                    b.frame,
                    b.pos[0], b.pos[1], b.pos[2],
                    b.rot[0], b.rot[1], b.rot[2], b.rot[3],
                    interp,
                )
            )

        buf.extend(struct.pack("<I", len(self.morphs)))
        for m in self.morphs:
            buf.extend(
                struct.pack(
                    "<15sIf",
                    fixed_name(m.name, 15),
                    m.frame,
                    float(m.weight),
                )
            )

        buf.extend(struct.pack("<I", len(self.cameras)))
        for c in self.cameras:
            interp = c.interp if len(c.interp) == 24 else pack_camera_interp()
            buf.extend(
                struct.pack(
                    "<I7f24sIB",
                    c.frame,
                    float(c.distance),
                    c.target[0], c.target[1], c.target[2],
                    c.rot[0], c.rot[1], c.rot[2],
                    interp,
                    int(c.fov),
                    int(c.orthographic),
                )
            )

        # Preserve opaque trailing tracks from the source; new files get zero counts.
        buf.extend(self.tail if self.tail else struct.pack("<III", 0, 0, 0))
        if check:
            editable_motion(buf)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(buf)


# ---------------------------------------------------------------------------
# Subcommand 1: Inspect
# ---------------------------------------------------------------------------
def cmd_inspect(args: argparse.Namespace) -> int:
    vmd = VmdData.load(Path(args.input), source_encoding=args.encoding)
    meta = motion(Path(args.input))
    if meta["invalid_samples"] or meta["unread_bytes"]:
        raise ValueError("Invalid samples or unexpected trailing bytes. Check with mmd_probe.py.")
    tracks = meta["sections"]
    max_frame = meta["last_key"] or 0
    unique_bones = sorted({b.name for b in vmd.bones})
    unique_morphs = sorted({m.name for m in vmd.morphs})
    garbled_suspects = [name for name in unique_bones + unique_morphs if "\ufffd" in name]

    report = {
        "file": str(args.input),
        "model_name": vmd.model_name,
        "is_camera_vmd": vmd.model_name.startswith("カメラ") or (len(vmd.cameras) > 0 and len(vmd.bones) == 0),
        "max_frame": max_frame,
        "last_key": meta["last_key"],
        "last_key_seconds": meta["last_key_seconds"],
        # Compatibility only. Last key time does not set the duration of an edit.
        "estimated_duration_30fps_sec": round(max_frame / 30.0, 2),
        "time_note": "Last key time at 30 Hz, not clip duration.",
        "counts": {
            "bone_keyframes": len(vmd.bones),
            "unique_bones": len(unique_bones),
            "morph_keyframes": len(vmd.morphs),
            "unique_morphs": len(unique_morphs),
            "camera_keyframes": len(vmd.cameras),
            "light_keyframes": tracks.get("lights", {}).get("keys", 0),
            "shadow_keyframes": tracks.get("shadow", {}).get("keys", 0),
            "display_ik_keyframes": tracks.get("display_ik", {}).get("keys", 0),
        },
        "unique_bones_sample": unique_bones[:30],
        "unique_morphs_sample": unique_morphs[:30],
        "garbled_name_warnings": garbled_suspects,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"=== VMD Inspection: {report['file']} ===")
        print(f"Target Model : {report['model_name']} (Camera VMD: {report['is_camera_vmd']})")
        print(f"Last key     : {meta['last_key']} at 30 Hz (not clip duration)")
        for key in ("light", "shadow", "display_ik"):
            print(f"{key:13}: {report['counts'][key + '_keyframes']}")
        print(f"Bone Frames  : {report['counts']['bone_keyframes']} across {report['counts']['unique_bones']} bones")
        print(f"Morph Frames : {report['counts']['morph_keyframes']} across {report['counts']['unique_morphs']} morphs")
        print(f"Camera Frames: {report['counts']['camera_keyframes']}")
        if unique_bones:
            print(f"Bones (sample): {', '.join(unique_bones[:15])}")
        if unique_morphs:
            print(f"Morphs(sample): {', '.join(unique_morphs[:15])}")
        if garbled_suspects:
            print(f"[WARNING] Detected garbled names: {garbled_suspects}. Try --encoding gbk with 'transform'.")
    return 0


# ---------------------------------------------------------------------------
# Subcommand 2: Procedural Beat-Synced Studio Camera Generator
# ---------------------------------------------------------------------------
def cmd_generate_camera(args: argparse.Namespace) -> int:
    fps = args.fps
    if fps != 30:
        raise ValueError("VMD 的整数帧时间基是 30fps；相机生成器只接受 --fps 30。渲染帧率请在导出/合成端调整。")
    offset = getattr(args, "beat_offset", 0.0)
    if not all(math.isfinite(v) for v in (args.bpm, args.duration, offset, args.head_y)):
        raise ValueError("BPM、时长、首拍时间和头部高度须为有限数值")
    if args.bpm <= 0 or not 0 <= offset < args.duration:
        raise ValueError("BPM 要大于零，首拍时间须落在片内")
    total_frames = round(Fraction(str(args.duration)) * fps)
    if not 1 <= total_frames <= 0x100000000:
        raise ValueError("时长超出 VMD 帧号范围或不足一帧")
    frames_per_beat = Fraction(60 * fps, 1) / Fraction(str(args.bpm))
    first_beat = Fraction(str(offset)) * fps
    # Cut every 4 beats (1 bar) for dynamic/idol, every 8 beats (2 bars) for cinematic
    beats_per_shot = 8 if args.style == "cinematic" else 4
    shot_len = frames_per_beat * beats_per_shot
    if shot_len < 2:
        raise ValueError("BPM 太高，每个镜头不足两个采样点")

    head_y = args.head_y
    chest_y = head_y * 0.80
    center_y = head_y * 0.62

    # Curated shot templates following MMD cinematography rules:
    # Close-ups ALWAYS use low FOV (15-20 deg) + further distance to avoid fisheye nose distortion!
    # Every shot has a start pose and a subtle/dynamic end pose ("Moving Hold") + 1-frame hard cut!
    shots = [
        # 0: Opening Hero Medium Push-in
        {
            "start": (-34.0, (0.0, chest_y, 0.0), (-0.05, 0.0, 0.0), 24),
            "end": (-26.5, (0.0, chest_y + 0.6, 0.0), (-0.03, 0.12, 0.02), 22),
            "curve": "fast_out_slow_in",
        },
        # 1: Crisp Long-Focal Face Close-up (Left angle + Dutch tilt)
        {
            "start": (-24.0, (-0.4, head_y - 0.3, 0.0), (0.04, -0.28, -0.05), 16),
            "end": (-22.0, (0.2, head_y - 0.1, 0.0), (0.02, -0.10, -0.02), 16),
            "curve": "soft_s",
        },
        # 2: Low-Angle Wide Stage Dynamic Sweep
        {
            "start": (-42.0, (0.0, center_y, 0.0), (0.16, 0.42, 0.04), 40),
            "end": (-36.0, (0.0, center_y + 1.2, 0.0), (0.08, -0.25, -0.03), 38),
            "curve": "punchy_s",
        },
        # 3: Right Profile Upper-Body Close-up
        {
            "start": (-25.5, (0.3, head_y - 0.8, 0.0), (-0.06, 0.35, 0.04), 18),
            "end": (-23.0, (0.0, head_y - 0.4, 0.0), (-0.02, 0.16, 0.01), 17),
            "curve": "fast_out_slow_in",
        },
        # 4: High-Angle Orbit Down to Center
        {
            "start": (-38.0, (0.0, chest_y, 0.0), (-0.26, -0.45, -0.04), 32),
            "end": (-30.0, (0.0, chest_y - 0.5, 0.0), (-0.08, 0.15, 0.02), 28),
            "curve": "punchy_s",
        },
        # 5: Dramatic Center Punch-Out (Chorus Drop)
        {
            "start": (-20.5, (0.0, head_y - 0.2, 0.0), (0.0, 0.0, 0.0), 18),
            "end": (-44.0, (0.0, center_y + 0.5, 0.0), (0.06, 0.0, 0.0), 38),
            "curve": "fast_out_slow_in",
        },
    ]

    cameras: List[CameraFrame] = []
    cur_frame = 0
    shot_idx = 0
    while cur_frame < total_frames:
        # VMD frames are zero-based and inclusive: for total_frames=150 the last valid frame is 149.
        # Quantize each absolute cut once. Repeating a rounded bar length drifts.
        next_cut = round(first_beat + (shot_idx + 1) * shot_len)
        end_frame = min(total_frames, next_cut) - 1
        tpl = shots[shot_idx % len(shots)]
        s_dist, s_tgt, s_rot, s_fov = tpl["start"]
        e_dist, e_tgt, e_rot, e_fov = tpl["end"]
        curve = CURVE_PRESETS[tpl["curve"]]

        # Start of shot (immediately 1 frame after previous shot's end -> clean hard cut!)
        cameras.append(
            CameraFrame(
                frame=cur_frame,
                distance=s_dist,
                target=s_tgt,
                rot=s_rot,
                interp=pack_camera_interp(CURVE_PRESETS["linear"]),
                fov=s_fov,
            )
        )
        if end_frame > cur_frame:
            cameras.append(
                CameraFrame(
                    frame=end_frame,
                    distance=e_dist,
                    target=e_tgt,
                    rot=e_rot,
                    interp=pack_camera_interp(curve),
                    fov=e_fov,
                )
            )
        cur_frame = end_frame + 1
        shot_idx += 1

    vmd = VmdData(model_name=CAMERA_MODEL_NAME_JP, cameras=cameras)
    out_path = Path(args.output)
    vmd.save(out_path, check=True)
    print(
        f"Generated studio camera VMD: {out_path} "
        f"({len(cameras)} keyframes, {shot_idx} beat-synced shots @ {args.bpm} BPM, {total_frames} frames)"
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommand 3: WAV Audio -> Natural Vowel Lip-Sync + Blink VMD Generator
# ---------------------------------------------------------------------------
def wav_envelope(path: Path, channel: int | None = None) -> Tuple[List[float], List[float]]:
    """Read one 30 Hz window at a time. No cumulative rounding or stereo cancellation."""
    rms_list, zcr_list = [], []
    with wave.open(str(path), "rb") as wf:
        channels, width, rate, count = wf.getparams()[:4]
        if width not in (1, 2) or rate < 30 or not count:
            raise ValueError("请提供非空的 8/16 位 PCM WAV，采样率至少为 30 Hz")
        if channel is not None and not 1 <= channel <= channels:
            raise ValueError(f"音轨有 {channels} 个声道，--channel 从 1 开始")
        choices = range(channels) if channel is None else [channel - 1]
        for frame in range((count * 30 + rate - 1) // rate):
            size = min(count, (frame + 1) * rate // 30) - frame * rate // 30
            raw = wf.readframes(size)
            if len(raw) != size * channels * width:
                raise ValueError(f"WAV 数据在第 {frame} 帧附近被截断")
            if width == 2:
                samples = struct.unpack(f"<{size * channels}h", raw)
            else:
                samples = tuple((x - 128) * 256 for x in raw)
            # Select a single coherent signal for both energy and zero crossings.
            energy, strongest = -1, ()
            for ch in choices:
                block = samples[ch::channels]
                score = sum(x * x for x in block)
                if score > energy:
                    energy, strongest = score, block
            zc = sum((a >= 0) != (b >= 0) for a, b in zip(strongest, strongest[1:]))
            rms_list.append(math.sqrt(energy / size) / 32768.0)
            zcr_list.append(zc / size)
    return rms_list, zcr_list


def cmd_lipsync(args: argparse.Namespace) -> int:
    fps = args.fps
    if fps != 30:
        raise ValueError("VMD 的整数帧时间基是 30fps；lipsync 只接受 --fps 30。")
    max_w = args.max_weight
    if not 0 <= max_w <= 1:
        raise ValueError("--max-weight 范围是 0 至 1")
    rms_list, zcr_list = wav_envelope(Path(args.wav), getattr(args, "channel", None))
    total_vmd_frames = len(rms_list)

    peak_rms = max(rms_list) if rms_list else 1.0
    if peak_rms < 1e-6:
        peak_rms = 1.0

    # Smooth RMS slightly (3-frame moving window)
    norm_rms = [min(1.0, r / (peak_rms * 0.85)) for r in rms_list]
    smooth_rms = [
        (norm_rms[max(0, i - 1)] + norm_rms[i] + norm_rms[min(len(norm_rms) - 1, i + 1)]) / 3.0
        for i in range(len(norm_rms))
    ]

    morphs: List[MorphFrame] = []
    vowels = ("あ", "い", "う", "お")
    noise_gate = 0.08

    # Heuristic starter envelope, not phoneme/lyric recognition: sample every 2 frames.
    for f in range(0, total_vmd_frames, 2):
        amp = smooth_rms[f]
        zcr = zcr_list[f]
        if amp < noise_gate:
            w_a = w_i = w_u = w_o = 0.0
        else:
            intensity = min(max_w, ((amp - noise_gate) / (1.0 - noise_gate)) * max_w)
            # Blend primary & secondary vowels using zero-crossing spectral brightness so mouth shape varies naturally
            if zcr > 0.14:
                w_a, w_i, w_u, w_o = intensity * 0.30, intensity * 0.65, 0.0, 0.0
            elif zcr < 0.05:
                w_a, w_i, w_u, w_o = intensity * 0.25, 0.0, intensity * 0.35, intensity * 0.45
            else:
                w_a, w_i, w_u, w_o = intensity * 0.78, intensity * 0.18, 0.0, intensity * 0.12

        for v_name, w in zip(vowels, (w_a, w_i, w_u, w_o)):
            morphs.append(MorphFrame(name=v_name, frame=f, weight=round(w, 4)))

    # Add natural asymmetric eye blinks ("まばたき": 2f close -> 1f hold -> 4f soft open) every ~3.8 seconds
    if not args.no_blink:
        blink_interval = int(round(3.8 * fps))
        f = int(round(1.5 * fps))
        while f + 7 < total_vmd_frames:
            morphs.extend(
                [
                    MorphFrame("まばたき", f, 0.0),
                    MorphFrame("まばたき", f + 2, 1.0),
                    MorphFrame("まばたき", f + 3, 1.0),
                    MorphFrame("まばたき", f + 7, 0.0),
                ]
            )
            f += blink_interval

    vmd = VmdData(model_name=args.model_name, morphs=morphs)
    out_path = Path(args.output)
    vmd.save(out_path, check=True)
    print(f"Generated lip-sync VMD: {out_path} ({len(morphs)} morph frames across {total_vmd_frames} frames)")
    return 0


# ---------------------------------------------------------------------------
# Subcommand 4: Forward-backward Mocap VMD Smoother & Decimator
# ---------------------------------------------------------------------------
def _normalize_quat(q: Sequence[float]) -> Tuple[float, float, float, float]:
    n = math.sqrt(sum(c * c for c in q))
    if n < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def _ema_pass(series: List[List[float]], alpha: float, is_quat: bool) -> List[List[float]]:
    if not series:
        return []
    out: List[List[float]] = [list(series[0])]
    for i in range(1, len(series)):
        prev = out[-1]
        cur = list(series[i])
        if is_quat:
            # Hemisphere alignment to prevent antipodal quaternion spin flips (q vs -q)!
            dot = sum(p * c for p, c in zip(prev, cur))
            if dot < 0.0:
                cur = [-c for c in cur]
        blended = [prev[d] * (1.0 - alpha) + cur[d] * alpha for d in range(len(cur))]
        if is_quat:
            blended = list(_normalize_quat(blended))
        out.append(blended)
    return out


def _smooth_track(frames, alpha):
    """Use key order (not elapsed seconds). Alpha=1 is a true bypass."""
    if alpha == 1.0 or len(frames) < 3:
        return frames

    def forward_backward(series, rotate):
        forward = _ema_pass(series, alpha, rotate)
        return _ema_pass(forward[::-1], alpha, rotate)[::-1]

    positions = forward_backward([list(k.pos) for k in frames], False)
    rotations = forward_backward([list(k.rot) for k in frames], True)
    out = []
    for key, pos, rot in zip(frames, positions, rotations):
        # Test the same endpoints a fresh VMD reader will see (float32).
        values = struct.unpack("<7f", struct.pack("<7f", *pos, *_normalize_quat(rot)))
        out.append(BoneFrame(key.name, key.frame, values[:3], values[3:], key.interp))
    return out


def _angular_error(a, b):
    """Shortest distance on SO(3), degrees. Inputs are unit XYZW quaternions."""
    if sum(x*y for x, y in zip(a, b)) < 0:
        b = tuple(-v for v in b)
    return math.degrees(4 * math.asin(min(1., math.dist(a, b) * .5)))


def _rotation_pair(a, b, t):
    """Compare both shortest-arc SLERP and normalized component interpolation."""
    d = sum(x*y for x, y in zip(a, b))
    if d < 0:
        b, d = tuple(-v for v in b), -d
    nlerp = _normalize_quat([(1-t)*x+t*y for x, y in zip(a, b)])
    if d >= 1.0 - 1e-13:
        return nlerp, nlerp
    theta = math.acos(d)
    left, right = math.sin((1-t)*theta), math.sin(t*theta)
    return nlerp, _normalize_quat([left*x+right*y for x, y in zip(a, b)])


def _reduce_track(frames, position_tol, angle_tol):
    """Bound local errors at input key times in linear spans only, after filtering."""
    last = len(frames)-1
    if position_tol == 0 or last < 2:
        return frames
    linear = pack_bone_interp()
    anchors = {0, last, *range(0, last, 90)}
    for i, key in enumerate(frames):
        if key.interp != linear:
            # Keep the full custom interval, including its two endpoints.
            anchors.update((max(0, i-1), i, min(last, i+1)))
    points = sorted(anchors)
    stack = list(zip(points, points[1:]))
    rotations = [_normalize_quat(k.rot) for k in frames]
    while stack:
        a, b = stack.pop()
        if b <= a+1:
            continue
        start, end = frames[a], frames[b]
        duration = end.frame-start.frame
        if duration <= 0:
            raise ValueError("减键需要严格递增的原始帧号")
        worst = 1.
        split = None
        if abs(sum(x*y for x, y in zip(rotations[a], rotations[b]))) < 1e-7:
            # Preserve the direction of an ambiguous half-turn.
            split = (a+b)//2
        else:
            for i in range(a+1, b):
                key = frames[i]
                t = (key.frame-start.frame)/duration
                position = tuple(x+(y-x)*t for x, y in zip(start.pos, end.pos))
                pos_err = math.dist(position, key.pos)
                estimates = _rotation_pair(rotations[a], rotations[b], t)
                rot_err = max(_angular_error(q, rotations[i]) for q in estimates)
                score = max(pos_err/position_tol, rot_err/angle_tol)
                if score > worst:
                    worst, split = score, i
        if split is not None:
            anchors.add(split)
            stack.extend([(a, split), (split, b)])
    return [frames[i] for i in sorted(anchors)]


def smooth_bytes(raw, *, alpha=.35, decimate=.002, rotation_deg=.02, only_bones=()):
    """Keep header, unselected bone records, source order and non-bone bytes intact."""
    if not all(math.isfinite(v) for v in (alpha, decimate, rotation_deg)):
        raise ValueError("平滑参数必须是有限数值")
    if not .05 <= alpha <= 1 or decimate < 0 or not 0 < rotation_deg <= 180:
        raise ValueError("要求 0.05 ≤ alpha ≤ 1，decimate ≥ 0，0 < rotation-deg ≤ 180")
    info = editable_motion(raw)
    count = info["sections"]["bones"]["keys"]
    if not count:
        raise ValueError("输入没有骨骼关键帧")
    offset = 50 if info["format"] == "0002" else 40
    begin = offset + 4
    end = begin + count*111
    selected = set(only_bones)
    if len(selected) != len(only_bones):
        raise ValueError("骨名重复")
    tracks = {}
    for index in range(count):
        start = begin + index*111
        label, f, *values, curve = struct.unpack_from("<15sI7f64s", raw, start)
        name = label.split(b"\0", 1)[0].decode("cp932")
        if not name.strip():
            raise ValueError("存在空骨名")
        if selected and name not in selected:
            continue
        if math.hypot(*values[3:]) < 1e-8:
            raise ValueError(f"{name} 第 {f} 帧的旋转四元数过小")
        key = BoneFrame(name, f, tuple(values[:3]), tuple(values[3:]), curve)
        tracks.setdefault(name, []).append((index, key))
    missing = selected - tracks.keys()
    if missing:
        raise ValueError(f"缺少指定骨轨 {sorted(missing)}")

    updates = {}
    stats = {}
    for name, track in tracks.items():
        track.sort(key=lambda pair: pair[1].frame)
        frames = [k for _, k in track]
        filtered = _smooth_track(frames, alpha)
        kept = _reduce_track(filtered, decimate, rotation_deg)
        retained = {k.frame:k for k in kept}
        changed = 0
        for index, key in track:
            k = retained.get(key.frame)
            if k is None:
                updates[index] = b""
            elif k is not key:
                start = begin + index*111
                old = raw[start:start+111]
                new = old[:19] + struct.pack("<7f", *k.pos, *k.rot) + old[47:]
                if new != old:
                    updates[index] = new
                    changed += 1
        stats[name] = dict(before=len(track), after=len(kept), edited_retained=changed)

    total = count - sum(1 for x in updates.values() if not x)
    buf = bytearray(raw[:offset])
    buf.extend(struct.pack("<I", total))
    for i in range(count):
        start = begin + 111*i
        buf.extend(updates[i] if i in updates else raw[start:start+111])
    buf.extend(raw[end:])
    out = bytes(buf)
    editable_motion(out)
    report = dict(before=count, after=total, alpha=alpha, decimate=decimate, rotation_deg=rotation_deg,
                  tracks=stats, sha256=hashlib.sha256(out).hexdigest(),
                  scope="Local errors at original key times after EMA. Verify contacts in the player.")
    return out, report


def cmd_smooth(args: argparse.Namespace) -> int:
    dry = getattr(args, "dry_run", False)
    if not dry and not args.output:
        raise ValueError("实写须指定新的输出文件，预检请使用 --dry-run")
    data, report = smooth_bytes(Path(args.input).read_bytes(), alpha=args.alpha,
                                decimate=args.decimate, rotation_deg=getattr(args, "rotation_deg", .02),
                                only_bones=getattr(args, "only_bone", None) or ())
    if not dry:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as file:
            file.write(data)
    print(json.dumps(dict(dry_run=dry, **report), ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Subcommand 5: Transform (Scale Height / Convert FPS / Fix Encoding)
# ---------------------------------------------------------------------------
def cmd_transform(args: argparse.Namespace) -> int:
    vmd = VmdData.load(Path(args.input), source_encoding=args.source_encoding, for_edit=True)
    p_scale = args.pos_scale
    f_scale = args.fps_scale
    if not math.isfinite(f_scale) or f_scale <= 0 or not math.isfinite(p_scale):
        raise ValueError("时间倍率须为正有限数，位置倍率须为有限数")
    if f_scale != 1.0 and (any(vmd.tail) or len(vmd.tail) not in (0, 4, 8, 12)):
        raise ValueError(
            "输入还有灯光、自阴影或显示/IK。请用 vmd_edit.py retime 同步调整所有轨道。"
        )

    factor = Fraction(str(f_scale))
    for b in vmd.bones:
        b.frame = round(b.frame * factor)
        if p_scale != 1.0 and (args.scale_all_bones or b.name in TRANSLATABLE_ROOT_BONES):
            b.pos = (b.pos[0] * p_scale, b.pos[1] * p_scale, b.pos[2] * p_scale)

    for m in vmd.morphs:
        m.frame = round(m.frame * factor)

    for c in vmd.cameras:
        c.frame = round(c.frame * factor)
        if p_scale != 1.0:
            c.distance *= p_scale
            c.target = (c.target[0] * p_scale, c.target[1] * p_scale, c.target[2] * p_scale)

    out_path = Path(args.output)
    vmd.save(out_path, check=True)
    print(
        f"Transformed VMD saved: {out_path} "
        f"(pos_scale={p_scale}, fps_scale={f_scale}, decoded_with={args.source_encoding} -> saved as standard CP932)"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MMD VMD 0002 Binary Toolkit")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect and diagnose a .vmd file")
    p_ins.add_argument("input", help="Path to input .vmd")
    p_ins.add_argument("--encoding", default="cp932", help="Decode bone names with encoding (default: cp932)")
    p_ins.add_argument("--json", action="store_true", help="Output JSON report")
    p_ins.set_defaults(func=cmd_inspect)

    p_cam = sub.add_parser("generate-camera", help="Generate beat-synced studio camera .vmd")
    p_cam.add_argument("output", help="Path to output camera .vmd")
    p_cam.add_argument("--bpm", type=float, default=128.0, help="Song BPM (default: 128)")
    p_cam.add_argument("--beat-offset", type=float, default=0.0, help="First downbeat in seconds. Opening shot includes any intro")
    p_cam.add_argument("--duration", type=float, default=30.0, help="Duration in seconds (default: 30)")
    p_cam.add_argument("--fps", type=int, default=30, help="Timeline FPS (default: 30, standard MMD)")
    p_cam.add_argument("--style", choices=["dynamic", "cinematic", "idol"], default="dynamic")
    p_cam.add_argument("--head-y", type=float, default=15.8, help="Character head height in MMD units (default: 15.8)")
    p_cam.set_defaults(func=cmd_generate_camera)

    p_lip = sub.add_parser("lipsync", help="Generate vowel lip-sync + eye-blink .vmd from .wav audio")
    p_lip.add_argument("wav", help="Input 8/16-bit PCM .wav file")
    p_lip.add_argument("output", help="Output lip-sync .vmd file")
    p_lip.add_argument("--fps", type=int, default=30, help="Timeline FPS (default: 30)")
    p_lip.add_argument("--max-weight", type=float, default=0.72, help="Peak vowel morph weight (default: 0.72)")
    p_lip.add_argument("--model-name", default="初音ミク", help="Header target model name")
    p_lip.add_argument("--no-blink", action="store_true", help="Disable automatic natural eye blinks")
    p_lip.add_argument("--channel", type=int, help="Use one WAV channel (1-based). Default uses the strongest channel per window")
    p_lip.set_defaults(func=cmd_lipsync)

    p_smo = sub.add_parser("smooth", help="Filter bone keys and verify local reduction error at input key times")
    p_smo.add_argument("input", help="Source .vmd")
    p_smo.add_argument("output", nargs="?", help="New .vmd (omit for --dry-run)")
    p_smo.add_argument("--alpha", type=float, default=0.35, help="Per-key EMA factor 0.05..1.0 (1 bypasses EMA)")
    p_smo.add_argument("--decimate", type=float, default=0.002, help="Position tolerance in VMD units (0 disables all key reduction)")
    p_smo.add_argument("--rotation-deg", type=float, default=0.02, help="Local reduction error in degrees, default 0.02")
    p_smo.add_argument("--only-bone", action="append", help="Exact bone name, repeat to select multiple tracks, default all")
    p_smo.add_argument("--dry-run", action="store_true", help="Report key counts and digest without writing")
    p_smo.set_defaults(func=cmd_smooth)

    p_tr = sub.add_parser("transform", help="Rescale bone translations, retime keys, or repair encoding")
    p_tr.add_argument("input", help="Input .vmd")
    p_tr.add_argument("output", help="Output .vmd")
    p_tr.add_argument("--pos-scale", type=float, default=1.0, help="Scale factor for root/IK translations & camera")
    p_tr.add_argument("--fps-scale", type=float, default=1.0, help="Multiply key times at 30 Hz (2 doubles duration, NOT output fps)")
    p_tr.add_argument("--source-encoding", default="cp932", help="Source name encoding (e.g. gbk to fix garbled names)")
    p_tr.add_argument("--scale-all-bones", action="store_true", help="Scale translations on all bones, not just root/IK")
    p_tr.set_defaults(func=cmd_transform)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, LookupError, EOFError, OverflowError, wave.Error, struct.error) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
