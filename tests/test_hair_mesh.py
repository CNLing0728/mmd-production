"""Optional mesh tests use tiny in-memory geometry and no OpenGL context."""
import math
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from hair_motion import IDENTITY, ZERO, quat

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy is only required for mesh preview")
class DualQuaternionTests(unittest.TestCase):
    def setUp(self):
        from hair_mesh import Skin
        self.rig = [dict(name=n, english="", parent=p, pos=ZERO)
                    for n, p in (("head", -1), ("hair-a", 0), ("hair-b", 0))]

        def mock_pmx(reader, rig, geometry):
            geometry.update(pn=struct.pack("<6f", 1, 0, 0, 1, 0, 0)*3,
                            skin=struct.pack("<4i4f", -1, 1, 2, -1, 0, .5, .5, 0)*3,
                            indices=bytes([0, 1, 2]), index_bytes=1,
                            parts=[(0, 3, [1, 1, 1, 1])])
            return [{"rig": self.rig}]
        with patch("hair_mesh.pmx", mock_pmx):
            self.skin = Skin(b"", [{"ids": [1]}, {"ids": [2]}], [1])

    def test_zero_weight_first_slot_does_not_flip_blend(self):
        poses = {0: (ZERO, IDENTITY), 1: (ZERO, quat((0, 0, math.radians(170)))),
                 2: (ZERO, quat((0, 0, math.radians(-170))))}
        with patch("hair_mesh.fk", return_value=poses):
            positions, normals, _ = self.skin.sample({}, 0, "dqs")
        np.testing.assert_allclose(positions, [[-1., 0, 0]]*3, atol=1e-6)
        np.testing.assert_allclose(normals, positions, atol=1e-6)

    def test_rigid_motion_agrees_with_linear_skinning(self):
        q = quat((0, 0, math.pi/2))
        poses = {i: ((2., -1., 3.), q) for i in range(3)}
        with patch("hair_mesh.fk", return_value=poses):
            for mode in ("lbs", "dqs"):
                pos, normal, _ = self.skin.sample({}, 0, mode)
                np.testing.assert_allclose(pos, [[2., 0., 3.]]*3, atol=1e-6)
                np.testing.assert_allclose(normal, [[0., 1., 0.]]*3, atol=1e-6)
