"""Regression tests for v2 plans and articulated character rigs."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from test_hair import key, motion, pmx_bytes
from hair_motion import actor, build_colliders, collider_groups
from hair_rig import (apply_natural_preset, auto_plan, inspect, natural_on,
                      read_pmx, resolve, switch_natural)
from vmd_hair import bake, main


class HairControlTests(unittest.TestCase):
    def setUp(self):
        self.info = read_pmx(pmx_bytes())
        self.rig = self.info["rig"]
        self.plan = inspect(self.info, natural=True)[1]

    def test_control_between_head_and_hair(self):
        # Parent order deliberately differs from array order.
        for name, parent in (("上半身２", 0), ("首", 5), ("CTRL", 1)):
            self.rig.append(dict(self.rig[1], name=name, english="", parent=parent))
        self.rig[1]["parent"] = 6
        self.rig[2]["parent"] = 7
        out, rep = bake(self.info, self.plan, motion(), physics_off=True)
        self.assertTrue(out)
        self.assertEqual(rep["signals"][0]["collision_bones"],
                         {"head": "頭", "neck": "首", "torso": "上半身２"})

    def test_two_heads_do_not_share_skull(self):
        self.rig.extend([dict(self.rig[1], name="Head"), dict(self.rig[2], name="hairB", parent=5)])
        chains = [{"ids": [2, 3]}, {"ids": [6]}]
        for order in (chains, chains[::-1]):
            self.assertEqual({i: c[0]["bone"] for i, c in collider_groups(self.rig, order).items()},
                             {1: 1, 5: 5})
        with self.assertRaises(ValueError):
            build_colliders(self.rig, chains)

    def test_no_fake_head(self):
        self.rig[1].update(name="Pivot", english="")
        self.assertFalse(build_colliders(self.rig, resolve(self.rig, self.plan)[0]))

    def test_interrupted_hair_path_preserves_valid_selection(self):
        self.rig[4].update(parent=2)
        self.rig[3].update(parent=4)
        report, plan = inspect(self.info)
        self.assertEqual(report["bones"], 1)
        self.assertEqual(report["skipped"][0][0], "髪2")
        resolve(self.rig, plan)

    def test_mixed_toggle_and_cached_custom_settings(self):
        row = self.plan["chains"][0]
        row.update(gravity=.17, collide=0)
        original = deepcopy(row)
        cache = {}
        switch_natural(row, True, cache)
        self.assertEqual(row, original)
        switch_natural(row, False, cache)
        self.assertFalse(natural_on(row))
        switch_natural(row, True, cache)
        self.assertEqual(row, original)

    def test_partial_preset_keeps_explicit_zero_and_does_not_mutate(self):
        plan = auto_plan(self.rig)[0]
        plan["chains"][0]["gravity"] = 0
        saved = deepcopy(plan)
        applied = apply_natural_preset(plan)
        self.assertEqual(plan, saved)
        self.assertEqual(applied["chains"][0]["gravity"], 0)
        self.assertGreater(applied["chains"][0]["drag"], 0)

    def test_invalid_natural_cli_plans_are_controlled_errors(self):
        with tempfile.TemporaryDirectory() as d:
            model, plan = Path(d)/"m.pmx", Path(d)/"p.json"
            model.write_bytes(pmx_bytes())
            for data in (None, [], {"chains": 8}, {"chains": [None]}, {"chains": [{"profile": []}]}):
                plan.write_text(json.dumps(data), encoding="utf-8")
                with redirect_stderr(StringIO()) as err:
                    code = main(["bake", str(model), "--plan", str(plan), "--natural", "--dry-run"])
                self.assertEqual(code, 2)
                self.assertNotIn("Traceback", err.getvalue())

    def test_zero_limit_keeps_follow_still_manual_override_is_reported(self):
        self.plan["chains"][0]["limit_deg"] = 0
        self.plan["overrides"] = {"髪2": [key(0), key(18, 28)]}
        data, rep = bake(self.info, self.plan, motion(), physics_off=True)
        self.assertTrue(all(row[2] == (0., 0., 0., 1.) for row in actor(data)[3]["髪1"]))
        peak = rep["signals"][0]
        self.assertEqual((peak["output_frame"], peak["output_bone"], peak["output_peak_deg"]),
                         (18, "髪2", 28.0))
