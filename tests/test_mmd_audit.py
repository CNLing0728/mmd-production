#!/usr/bin/env python3
"""stdlib unittest：用合成的极小 PMX/VMD fixture 验证 mmd_audit.py。"""
from __future__ import annotations

import importlib.util
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "mmd_audit.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("mmd_audit", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(AUDIT)
sys.path.pop(0)


def ptext(s: str, encoding: int = 1) -> bytes:
    raw = s.encode("utf-8" if encoding else "utf-16-le")
    return struct.pack("<i", len(raw)) + raw


def make_pmx(texture: str, *, encoding: int = 1, vertices: int = 3) -> bytes:
    out = bytearray(b"PMX " + struct.pack("<fB", 2.0, 8))
    out += bytes([encoding, 0, 1, 1, 1, 1, 1, 1])  # no extra UV, 1-byte indices
    for s in ("测试模型", "TestModel", "fixture", "fixture"):
        out += ptext(s, encoding)
    out += struct.pack("<i", vertices)
    for _ in range(vertices):
        out += struct.pack("<3f3f2f", 0, 0, 0, 0, 1, 0, 0, 0)  # pos normal uv
        out += struct.pack("<B", 0) + bytes([0])              # BDEF1, bone 0
        out += struct.pack("<f", 1.0)                         # edge scale
    out += struct.pack("<i", 3) + bytes([0, 1, 2])
    out += struct.pack("<i", 1) + ptext(texture, encoding)
    out += struct.pack("<i", 1)  # material count
    return bytes(out)


def make_vmd() -> bytes:
    sig = b"Vocaloid Motion Data 0002"
    out = bytearray(sig.ljust(30, b"\x00") + "テスト".encode("cp932").ljust(20, b"\x00"))
    frames = [(b"\x8e\xae\x93\x5c\x83\x5c\x83\x93\x83\x5e\x83\x5c", 0),
              (b"\x8e\xae\x93\x5c\x83\x5c\x83\x93\x83\x5e\x83\x5c", 30)]
    out += struct.pack("<I", len(frames))
    for name, frame in frames:
        out += name.ljust(15, b"\x00") + struct.pack("<I3f4f", frame, 0, 0, 0, 0, 0, 0, 1)
        out += bytes(64)
    out += struct.pack("<I", 1) + b"a".ljust(15, b"\x00") + struct.pack("<If", 15, 0.8)
    out += struct.pack("<I", 1) + struct.pack("<I", 60) + bytes(57)
    return bytes(out)


class AuditTests(unittest.TestCase):
    def test_pmx_utf8_and_existing_texture(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tex").mkdir()
            (root / "tex" / "body.png").write_bytes(b"not-decoded-by-audit")
            p = root / "model.pmx"
            p.write_bytes(make_pmx("tex\\body.png"))
            d = AUDIT.inspect_pmx(p)
            self.assertEqual(d["model_name"], "测试模型")
            self.assertEqual(d["vertices"], 3)
            self.assertEqual(d["triangles"], 1)
            self.assertEqual(d["missing_textures"], [])

    def test_pmx_utf16_missing_texture(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "model.pmx"
            p.write_bytes(make_pmx("tex\\gone.png", encoding=0))
            d = AUDIT.inspect_pmx(p)
            self.assertEqual(d["model_name"], "测试模型")
            self.assertEqual(d["missing_textures"], ["tex\\gone.png"])

    def test_truncated_pmx_is_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.pmx"
            p.write_bytes(b"PMX " + b"\x00" * 16)
            with self.assertRaises(AUDIT.MmdFormatError):
                AUDIT.inspect_pmx(p)

    def test_vmd_counts_and_frame_span(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "motion.vmd"
            p.write_bytes(make_vmd())
            d = AUDIT.inspect_vmd(p)
            self.assertEqual(d["model_name"], "テスト")
            self.assertEqual(d["bone_frames"], 2)
            self.assertEqual(d["morph_frames"], 1)
            self.assertEqual(d["camera_frames"], 1)
            self.assertEqual(d["max_frame"], 60)
            self.assertEqual(d["duration_seconds_at_30fps"], 2.0)
            self.assertEqual(d["morphs"], ["a"])

    def test_cli_json_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ok.pmx").write_bytes(make_pmx(""))
            (root / "ok.vmd").write_bytes(make_vmd())
            proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(root), "--json"],
                                  capture_output=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
            payload = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(payload["summary"]["pmx_files"], 1)
            self.assertEqual(payload["summary"]["vmd_files"], 1)

            (root / "bad.pmx").write_bytes(make_pmx("missing.png"))
            proc = subprocess.run([sys.executable, "-B", str(SCRIPT), str(root), "--json"],
                                  capture_output=True, check=False)
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(payload["summary"]["missing_texture_refs"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
