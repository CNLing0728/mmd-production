#!/usr/bin/env python3
"""mmd_agent.py 的核心行为测试；不安装/不启动 MMD。"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location("mmd_agent", SCRIPTS / "mmd_agent.py")
AGENT = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(AGENT)


class AgentTests(unittest.TestCase):
    def test_probe_shape_and_ffmpeg(self) -> None:
        r = AGENT.probe(None, deep=False)
        for key in ("tools", "ffmpeg", "capabilities", "python_modules", "policy"):
            self.assertIn(key, r)
        self.assertIsInstance(r["tools"]["mmd"], list)
        self.assertIsInstance(r["capabilities"]["blender_present"], bool)
        self.assertIsInstance(r["capabilities"]["blender_candidates_found"], bool)
        self.assertTrue(r["capabilities"]["offline_asset_audit"])
        self.assertIsInstance(r["ffmpeg"]["encoders_present"], dict)

    def test_registry_candidate_validation(self):
        from unittest.mock import patch
        with patch.object(Path,"is_file",return_value=True), patch.object(AGENT,"_run") as run:
            resolve=AGENT.registered_blender
            for label,location in [("Other","D:/app"),("Blender","./app"),
                                   ("Blender",r"\\remote\share"),("Blender","D:/a/../app"),
                                   ("Blender",None),("Blender","D:/x.exe /quiet")]:
                self.assertIsNone(resolve(label,location))
            self.assertEqual(resolve("Blender 4.5 LTS","D:/app"),Path("D:/app")/"blender.exe")
            run.assert_not_called()

    def test_init_record_status_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            out = AGENT.init_project(root, "unit-test")
            self.assertEqual(out["stage"], "intake")
            for d in ("00_source", "10_work", "20_render/stills", "40_delivery"):
                self.assertTrue((root / d).is_dir(), d)
            with self.assertRaises(FileExistsError):
                AGENT.init_project(root, "again")

            (root / "audit.json").write_text('{"errors":[]}', encoding="utf-8")
            AGENT.record(root, "assets_audited", "passed", ["audit.json"], "zero errors")
            state = AGENT.load_state(root)
            self.assertEqual(state["current_stage"], "assets_audited")
            self.assertEqual(state["artifacts"], ["audit.json"])
            self.assertEqual(len(state["history"]), 1)
            # A failed stage is recorded without advancing current_stage.
            AGENT.record(root, "physics_ready", "failed", [], "skirt passes through")
            state = AGENT.load_state(root)
            self.assertEqual(state["current_stage"], "assets_audited")
            self.assertEqual(state["last_result"], "failed")

    def test_rejects_unknown_stage_or_result(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            AGENT.init_project(root, "x")
            with self.assertRaises(ValueError):
                AGENT.record(root, "done", "passed", [])
            with self.assertRaises(ValueError):
                AGENT.record(root, "intake", "maybe", [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
