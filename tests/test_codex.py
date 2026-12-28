"""Reproduce workflow errors with tiny, synthetic fixtures. No user assets required."""
from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scripts"), str(HERE)]
try:
    import mmd_agent as agent
    import mmd_audit as audit
    import mmd_probe as probe
    import vmd_toolkit as toolkit
    from test_mmd_audit import make_pmx, make_vmd
finally:
    del sys.path[:2]


def lighting(frame=120):
    return (b"Vocaloid Motion Data 0002".ljust(50, b"\0")
            + struct.pack("<4II6f", 0, 0, 0, 1, frame, 1, 1, 1, 0, -1, 0))


class CodexChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.tools = {k: [] for k in ("blender", "ffmpeg", "ffprobe", "mmd", "pmxeditor", "nanoem")}

    def test_steam_libraries_with_spaces(self):
        steam = self.root / "Steam"
        second = self.root / "Game Library"
        expected = [lib / "steamapps/common/Blender/blender.exe" for lib in (steam, second)]
        for path in expected:
            path.parent.mkdir(parents=True)
            path.touch()
        (steam / "steamapps/libraryfolders.vdf").write_text(
            '"path" ' + json.dumps(str(second), ensure_ascii=False) + '\n"path" "relative"\n',
            encoding="utf-8")
        self.assertEqual(agent.steam_blenders(steam), expected)

    def test_candidate_never_auto_launched(self):
        self.tools["blender"] = ["unverified/blender.exe"]
        with patch.object(agent, "find_tools", return_value=self.tools), \
             patch.object(agent, "executable", return_value=None), patch.object(agent, "_run") as call:
            result = agent.probe(self.root, deep=True)
        call.assert_not_called()
        self.assertTrue(result["capabilities"]["blender_candidates_found"])
        self.assertFalse(result["capabilities"]["blender_present"])
        self.assertIsNone(result["blender_probe_ok"])
        self.assertFalse(result["project_audit"]["has_assets"])
        self.assertEqual(result["project_audit"]["errors"], 0)

    def test_failed_blender_is_not_a_plugin_result(self):
        with patch.object(agent, "find_tools", return_value=self.tools), \
             patch.object(agent, "executable", side_effect=lambda n: "configured" if n == "blender" else None), \
             patch.object(agent, "_run", return_value=(1, "MMD_TOOLS_LOADED=True\n")):
            result = agent.probe(deep=True)
        self.assertFalse(result["blender_probe_ok"])
        self.assertIsNone(result["mmd_tools_loaded"])
        self.assertTrue(result["blender_probe_error"])

    def test_passing_needs_actual_output(self):
        agent.init_project(self.root, "sample")
        (self.root / "empty.mp4").touch()
        for stage in ("preview_passed", "final_ready", "verified"):
            for paths in ([], ["missing.mp4"], ["empty.mp4"], ["40_delivery"]):
                with self.subTest(stage=stage, paths=paths), self.assertRaises(ValueError):
                    agent.record(self.root, stage, "passed", paths, "checked")
        self.assertEqual(agent.load_state(self.root)["history"], [])

    def test_verification_needs_notes(self):
        agent.init_project(self.root, "sample")
        (self.root / "a.txt").write_bytes(b"test")
        with self.assertRaises(ValueError):
            agent.record(self.root, "verified", "passed", ["a.txt"], "  ")

    def test_file_change_after_verification(self):
        agent.init_project(self.root, "sample")
        doc = self.root / "40_delivery/check.txt"
        doc.write_bytes(b"abc")
        agent.record(self.root, "verified", "passed", ["40_delivery/check.txt"], "Read back text")
        state = agent.load_state(self.root)
        self.assertTrue(agent.check_latest(self.root, state)["files_match"])
        doc.write_bytes(b"def")
        self.assertFalse(agent.check_latest(self.root, state)["files_match"])
        doc.unlink()
        self.assertFalse(agent.check_latest(self.root, state)["files_match"])

    def test_last_failure_and_old_state_are_not_verified(self):
        agent.init_project(self.root, "sample")
        file = self.root / "result.txt"
        file.write_bytes(b"test")
        agent.record(self.root, "verified", "passed", [str(file)], "Read back text")
        state = agent.load_state(self.root)
        self.assertTrue(agent.check_latest(self.root, state)["files_match"])
        del state["history"][-1]["file_evidence"]
        self.assertIsNone(agent.check_latest(self.root, state)["files_match"])
        agent.record(self.root, "verified", "failed", [], "Review again")
        self.assertIsNone(agent.check_latest(self.root, agent.load_state(self.root))["files_match"])

    def test_status_does_not_read_external_files_from_state(self):
        entry = dict(stage="verified", result="passed", file_evidence=[{}])
        with patch.object(agent, "artifact_evidence") as check:
            for path in (r"\\host\share\file", "../other", "x/../../other", "a:b"):
                entry["artifacts"] = [path]
                self.assertIsNone(agent.check_latest(self.root, {"history": [entry]})["files_match"])
        check.assert_not_called()

    def test_asset_scan_requires_inputs(self):
        data = audit.run([str(self.root)])
        self.assertFalse(data["summary"]["has_assets"])
        self.assertEqual(data["summary"]["errors"], 1)

    def test_shared_directory_only_with_explicit_root(self):
        model = self.root / "actor/dancer.pmx"
        model.parent.mkdir()
        model.write_bytes(make_pmx("../shared.png"))
        (self.root / "shared.png").write_bytes(b"fixture")
        self.assertEqual(audit.run([str(model)])["summary"]["outside_or_invalid_refs"], 1)
        self.assertEqual(audit.run([str(model)], self.root)["summary"]["errors"], 0)
        for bad in (r"\\host\share\a", "/etc/file", "C:relative", "tex/a:stream", "NUL.png", "a\0b"):
            self.assertEqual(probe.texture_status(model.parent, bad, self.root), "outside_or_invalid")

    def test_lighting_counts_in_all_readers(self):
        vmd = self.root / "light.vmd"
        vmd.write_bytes(lighting())
        self.assertEqual(probe.motion(vmd)["last_key"], 120)
        self.assertEqual(audit.inspect_vmd(vmd)["max_frame"], 120)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(toolkit.main(["inspect", str(vmd), "--json"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["last_key_seconds"], 4)
        self.assertEqual(data["counts"]["light_keyframes"], 1)

    def test_truncated_tail_is_invalid(self):
        vmd = self.root / "light.vmd"
        vmd.write_bytes(lighting()[:68])
        with self.assertRaises(audit.MmdFormatError):
            audit.inspect_vmd(vmd)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(toolkit.main(["inspect", str(vmd)]), 0)

    def test_shadow_and_ik_extend_timeline(self):
        vmd = self.root / "full.vmd"
        vmd.write_bytes(make_vmd() + struct.pack("<I", 0) + struct.pack("<IIBf", 1, 87, 0, 0.2)
                        + struct.pack("<IIBI", 1, 97, 1, 0))
        info = audit.inspect_vmd(vmd)
        self.assertEqual((info["max_frame"], info["shadow_frames"], info["display_ik_frames"]), (97, 1, 1))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(toolkit.main(["inspect", str(vmd), "--json"]), 0)
        meta = json.loads(out.getvalue())
        self.assertEqual(meta["last_key"], 97)
        self.assertEqual(meta["counts"]["display_ik_keyframes"], 1)
        self.assertEqual(meta["counts"]["shadow_keyframes"], 1)


if __name__ == "__main__":
    unittest.main()

