"""Exercise the numeric review independently of the Blender installation."""
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from blender_rig_audit import contact_metrics, contact_specs, map_bones, motion_metrics, weight_stats


class RigAuditTests(unittest.TestCase):
    def test_mixamo_mmd_and_bone_helpers(self):
        names = ["mixamorig:LeftUpLeg", "mixamorig:LeftLeg", "左足首", "左足ＩＫ",
                 "右肩", "右腕", "右ひじ", "右腕捩"]
        result = map_bones(names, {})
        self.assertEqual(result["mapped"], dict(zip(
            ["thigh.L", "shin.L", "foot.L", "clavicle.R", "arm.R", "elbow.R"],
            names[:3]+names[4:7])))

    def test_ambiguous_not_guessed(self):
        names = ["thigh.L", "左足", "shin.L"]
        self.assertIn("thigh.L", map_bones(names, {})["ambiguous"])
        self.assertEqual(map_bones(names, {"thigh.L": "左足", "shin.L": None})["mapped"],
                         {"thigh.L": "左足"})
        for bad in ({"typo.L": "左足"}, {"thigh.L": "unknown"}, {"thigh.L": "shin.L"}):
            with self.assertRaises(ValueError):
                map_bones(names, bad)

    def test_knee_speed_and_reach(self):
        pose = {"thigh.L": (0, 0, 2), "shin.L": (0, 0, 1), "foot.L": (0, 0, 0)}
        result = motion_metrics([(6, pose), (7, {**pose, "foot.L": (0, 1, 1)})], 24)
        self.assertEqual(result["knee_speed_deg_s.L"]["max"], 2160)
        self.assertEqual(result["knee_flex_deg.L"]["max_frame"], 7)
        self.assertEqual(result["leg_reach.L"]["max"], 1)
        self.assertAlmostEqual(result["leg_reach.L"]["min"], .70711)
        self.assertNotIn("arm_lift_deg.L", result)

    def test_degenerate_frame_does_not_create_speed(self):
        pose = {"thigh.L": (0, 0, 2), "shin.L": (0, 0, 1), "foot.L": (0, 0, 0)}
        frames = [(0, pose), (1, {**pose, "shin.L": (0, 0, 0)}), (2, pose)]
        result = motion_metrics(frames, 30)
        self.assertEqual(result["knee_flex_deg.L"]["samples"], 2)
        self.assertNotIn("knee_speed_deg_s.L", result)

    def test_clavicle_is_measured_at_lift_peak(self):
        a = {"arm.R": (1, 0, 1), "elbow.R": (1, 0, 2), "clavicle.R": (0, 0, 1)}
        b = {**a, "elbow.R": (1, 0, 0), "clavicle.R": (0, 0, 0)}
        result = motion_metrics([(0, a), (1, b)], 30)
        self.assertEqual(result["arm_lift_deg.R"]["max"], 180)
        self.assertEqual(result["arm_lift_deg.R"]["clavicle_at_peak_deg"], 0)
        self.assertEqual(result["clavicle_slope_deg.R"]["max"], 45)

    def test_contact_drift_with_vertical_and_return(self):
        pts = [(8, (7, 3, 4)), (9, (10, 7, 3)), (10, (7, 3, 5))]
        rep = contact_metrics({"ground_z": 4}, pts, .01)
        self.assertEqual(rep["max_drift_cm"], 5)
        self.assertEqual(rep["drift_frame"], 9)
        self.assertEqual(rep["clearance_cm"]["min"], -1)
        self.assertEqual(rep["vertical_range_cm"], 2)
        self.assertNotIn("clearance_cm", contact_metrics({}, pts, 1))

    def test_invalid_intervals_units_and_bones(self):
        spec = {"bone": "sole", "start": 1, "end": 3}
        for patch in ({"start": True}, {"start": 3}, {"end": 4}, {"bone": "foot"},
                      {"offset": [0, 1]}, {"ground_z": float("nan")}, {"stop": 3}):
            with self.assertRaises(ValueError):
                list(contact_specs([{**spec, **patch}], ["sole"], 1, 3))
        self.assertEqual(list(contact_specs([spec], ["sole"], 1, 3))[0]["offset"], [0, 0, 0])

    def test_weight_budget_excludes_non_deforming_groups(self):
        def vert(i, *ws):
            return NS(index=i, groups=[NS(group=j, weight=w) for j, w in enumerate(ws)])
        vertices = [vert(0, 0, 0, 1.), vert(1, .2, .8), vert(2, .5)]
        info = weight_stats(vertices, {0, 1}, 1)
        self.assertEqual(info["example_indices"],
                         {"unweighted": [0], "non_unit_sum": [2], "over_budget": [1]})
