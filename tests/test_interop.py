"""Exercise the shipped examples across the three VMD tools, without a DCC host."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import mmd_agent
    import mmd_probe
    import vmd_keys
    import vmd_toolkit
finally:
    sys.path.pop(0)


class InteropTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        doc = (ROOT / "references/vmd.md").read_text(encoding="utf-8")
        self.body, self.camera = map(json.loads, re.findall(r"~~~json\n(.*?)\n~~~", doc, re.S))

    def read_plan(self, plan):
        path = self.folder / "原稿.vmd"
        path.write_bytes(vmd_keys.compile_plan(plan))
        data = mmd_probe.motion(path, include_lights=True)
        self.assertEqual(data["unread_bytes"], 0)
        self.assertFalse(data["invalid_samples"])
        self.assertFalse(any(x["duplicate_keys"] for x in data["sections"].values()))
        return data, vmd_toolkit.VmdData.load(path)

    def test_body_example_and_missing_tracks(self):
        data, raw = self.read_plan(self.body)
        self.assertEqual([b.frame for b in raw.bones], [0, 15, 30])
        self.assertAlmostEqual(raw.bones[1].pos[1], 0.7)
        self.assertEqual([m.weight for m in raw.morphs], [0, 1, 0])
        check = mmd_probe.match_names(data, {"bones": ["センター"], "morphs": [], "ik": []})
        self.assertFalse(check["bones"]["missing_active"])
        self.assertEqual(check["morphs"]["missing_active"], ["まばたき"])

    def test_model_ambiguity_by_channel(self):
        for group, plan in [
            ("bones", {"bones":[dict(name="x",frame=0)]}),
            ("morphs", {"morphs":[dict(name="x",frame=0,weight=1)]}),
            ("ik", {"display_ik":[dict(frame=0,ik={"x":True})]})]:
            data = mmd_probe.motion(vmd_keys.compile_plan(plan,{group:["x","y","y"]}))
            mdl = {group:["x","x"]}
            row = next(iter(mmd_probe.match_names(data,mdl).values()))
            self.assertEqual((row["exact"],row["unique"],row["ambiguous"]),(1,0,["x"]))
            with self.assertRaisesRegex(ValueError,"Ambiguous"):
                vmd_keys.compile_plan(plan,mdl)
            with self.assertRaisesRegex(ValueError,"Missing"):
                vmd_keys.compile_plan(plan,{group:[]})

    def test_duplicate_json_fields_no_output(self):
        import subprocess
        src, out = self.folder/"p.json", self.folder/"p.vmd"
        for raw in ('{"bones":[],"bones":[{"frame":0,"name":"a"}]}',
                    '{"bones":[{"frame":0,"frame":1,"name":"a"}]}',
                    '{"display_ik":[{"frame":0,"ik":{"a":true,"a":false}}]}'):
            src.write_text(raw,encoding="utf-8")
            result = subprocess.run([sys.executable,"-B",ROOT/"scripts/vmd_keys.py",src,out],
                                    capture_output=True,timeout=15)
            self.assertNotEqual(result.returncode,0)
            self.assertIn(b"Duplicate",result.stderr)
            self.assertFalse(out.exists())

    def test_camera_and_light_roundtrip(self):
        data, raw = self.read_plan(self.camera)
        self.assertEqual([c.frame for c in raw.cameras], [0, 15, 16, 30])
        self.assertEqual(data["sections"]["lights"]["keys"], 1)
        path = self.folder / "roundtrip.vmd"
        raw.save(path)
        check = mmd_probe.motion(path, include_lights=True)
        self.assertEqual(data["sections"], check["sections"])
        self.assertEqual(check["unread_bytes"], 0)

    def test_vmd_preflight_read_only(self):
        import subprocess
        path=self.folder/"body.vmd"
        raw=bytes(vmd_keys.compile_plan(self.body))
        path.write_bytes(raw)
        out=subprocess.check_output([sys.executable,"-X","utf8","-B",ROOT/"scripts/mmd_probe.py",
                                     "--motion",path],cwd=self.folder)
        self.assertEqual(json.loads(out)["motions"][0]["sections"]["bones"]["keys"],3)
        self.assertEqual([path],list(self.folder.iterdir()))
        self.assertEqual(path.read_bytes(),raw)

    def test_curve_layout(self):
        curves = [[11, 12, 13, 14], [21, 22, 23, 24], [31, 32, 33, 34], [41, 42, 43, 44]]
        encoded = vmd_keys.ease(dict(zip("xyzr", curves)))
        self.assertEqual(encoded, vmd_toolkit.pack_bone_interp(*curves))
        self.assertEqual(len(encoded), 64)
        self.assertEqual(encoded[4:12], bytes([12, 22, 32, 42, 13, 23, 33, 43]))
        self.assertEqual(vmd_keys.ease(curves[0], camera=True)[:4], bytes([11, 13, 12, 14]))

    def test_reject_zero_light_and_duplicate_keys(self):
        self.camera["lights"][0]["direction"] = [0, 0, 0]
        with self.assertRaises(ValueError):
            vmd_keys.compile_plan(self.camera)
        self.body["bones"].append(dict(self.body["bones"][0]))
        with self.assertRaises(ValueError):
            vmd_keys.compile_plan(self.body)

    def test_preserve_existing_file(self):
        path = self.folder / "keep.vmd"
        path.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            vmd_toolkit.VmdData().save(path)
        self.assertEqual(path.read_bytes(), b"keep")

    def test_no_auto_execution_from_working_folder(self):
        candidate = self.folder / ("blender.exe" if os.name == "nt" else "blender")
        candidate.touch(mode=0o700)
        with patch.dict(os.environ, {"PATH": str(self.folder), "MMD_BLENDER": ""}), \
                patch.object(Path, "cwd", return_value=self.folder):
            self.assertIsNone(mmd_agent.executable("blender"))
            os.environ["MMD_BLENDER"] = str(candidate)
            self.assertEqual(Path(mmd_agent.executable("blender")), candidate.resolve())
            os.environ["MMD_BLENDER"] = "./blender"
            with self.assertRaises(ValueError):
                mmd_agent.executable("blender")


if __name__ == "__main__":
    unittest.main()

