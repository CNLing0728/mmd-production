#!/usr/bin/env python3
"""Regression tests for merged pure-Python VMD toolkit (no MMD required)."""
from __future__ import annotations

import importlib.util
import math
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import vmd_toolkit as tk  # noqa: E402


class VmdToolkitTests(unittest.TestCase):
    def test_sjis_truncation_keeps_whole_characters(self) -> None:
        raw = tk.encode_sjis("あいうえおかきくけこ", 15)
        self.assertEqual(len(raw), 15)
        self.assertTrue(raw.endswith(b"\x00"))
        prefix = raw.rstrip(b"\x00")
        self.assertEqual(len(prefix) % 2, 0)
        decoded = prefix.decode("cp932")
        self.assertTrue("あいうえおかきくけこ".startswith(decoded))

    def test_bone_matrix_layout_is_full_shifted_matrix(self) -> None:
        # Distinct values make a wrong "four independent rows" layout fail.
        b = tk.pack_bone_interp((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16))
        self.assertEqual(len(b), 64)
        self.assertEqual(list(b[:16]), [1, 5, 0, 0, 2, 6, 10, 14, 3, 7, 11, 15, 4, 8, 12, 16])
        self.assertEqual(list(b[16:32]), [5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15, 4, 8, 12, 16, 0])
        self.assertEqual(list(b[32:48]), [9, 13, 2, 6, 10, 14, 3, 7, 11, 15, 4, 8, 12, 16, 0, 0])
        self.assertEqual(list(b[48:]), [13, 2, 6, 10, 14, 3, 7, 11, 15, 4, 8, 12, 16, 0, 0, 0])

    def test_camera_generation_counts_and_fps_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "camera.vmd"
            ns = type("NS", (), dict(output=str(out), bpm=128.0, duration=5.0, fps=30,
                                     style="dynamic", head_y=15.8))()
            self.assertEqual(tk.cmd_generate_camera(ns), 0)
            v = tk.VmdData.load(out)
            self.assertEqual(len(v.cameras), 6)
            self.assertEqual(max(c.frame for c in v.cameras), 149)
            self.assertTrue(all(c.orthographic == 0 for c in v.cameras))  # 0 = perspective
            ns.fps = 60
            with self.assertRaises(ValueError):
                tk.cmd_generate_camera(ns)

    def test_lipsync_heuristic_returns_a_i_u_o_and_blink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wavp = Path(td) / "tone.wav"
            sr, seconds = 16000, 2.0
            frames = []
            for i in range(int(sr * seconds)):
                t = i / sr
                env = 0.6 if 0.15 < t < 1.1 else 0.0
                frames.append(int(32767 * env * math.sin(2 * math.pi * 440 * t)))
            with wave.open(str(wavp), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack("<" + "h" * len(frames), *frames))
            out = Path(td) / "lip.vmd"
            ns = type("NS", (), dict(wav=str(wavp), output=str(out), fps=30,
                                     max_weight=0.72, model_name="初音ミク", no_blink=False))()
            self.assertEqual(tk.cmd_lipsync(ns), 0)
            v = tk.VmdData.load(out)
            names = {m.name for m in v.morphs}
            self.assertTrue({"あ", "い", "う", "お", "まばたき"}.issubset(names))
            self.assertNotIn("え", names)
            self.assertTrue(any(m.name == "あ" and m.weight > 0.3 for m in v.morphs))
            ns.fps = 60
            with self.assertRaises(ValueError):
                tk.cmd_lipsync(ns)

    def test_tail_preserved_and_fps_transform_refuses_opaque_tracks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "with_track.vmd"
            v = tk.VmdData(model_name="x", tail=struct.pack("<III", 1, 0, 0) + b"X" * 28)
            v.save(p)
            loaded = tk.VmdData.load(p)
            self.assertEqual(loaded.tail, v.tail)
            out = Path(td) / "out.vmd"
            ns = type("NS", (), dict(input=str(p), output=str(out), source_encoding="cp932",
                                     pos_scale=1.0, fps_scale=2.0, scale_all_bones=False))()
            with self.assertRaises(ValueError):
                tk.cmd_transform(ns)

    def test_smooth_keeps_tail_and_runs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p, out = Path(td) / "in.vmd", Path(td) / "out.vmd"
            b = []
            for f in range(0, 11):
                b.append(tk.BoneFrame("センター", f, (f * 0.1, math.sin(f) * 0.01, 0)))
            tk.VmdData(model_name="x", bones=b, tail=struct.pack("<III", 0, 0, 0)).save(p)
            ns = type("NS", (), dict(input=str(p), output=str(out), alpha=0.35, decimate=0.0))()
            self.assertEqual(tk.cmd_smooth(ns), 0)
            loaded = tk.VmdData.load(out)
            self.assertEqual(len(loaded.bones), 11)
            self.assertEqual(len(loaded.tail), 12)
            self.assertTrue(all(len(x.interp) == 64 for x in loaded.bones))


if __name__ == "__main__":
    unittest.main(verbosity=2)
