"""Independent checks of the optional gap measurement. No Blender needed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
try:
    import numpy as np
except ImportError:
    np = None
else:
    from surface_gap import closest_aligned, nearest


def simplex_check(a, b):
    """Independent reference using constrained affine combinations of the corners.
    Enumerate all pairs of non-empty vertex subsets, solve the unconstrained
    least-squares subproblem on their affine hulls and keep feasible witnesses.
    """
    best = float("inf")
    for mask in range(1, 8):
        x = a[[i for i in range(3) if mask & (1 << i)]]
        for mask2 in range(1, 8):
            y = b[[i for i in range(3) if mask2 & (1 << i)]]
            basis = np.vstack((x[1:] - x[0], y[0] - y[1:])).T
            delta = y[0] - x[0]
            weights = np.linalg.lstsq(basis, delta, rcond=1e-13)[0] if basis.shape[1] else np.empty(0)
            if (np.any(weights < -1e-11) or sum(weights[:len(x)-1]) > 1+1e-11 or
                    sum(weights[len(x)-1:]) > 1+1e-11):
                continue
            best = min(best, np.linalg.norm(basis @ weights - delta))
    return best


@unittest.skipUnless(np is not None, "NumPy needed")
class SurfaceGapTests(unittest.TestCase):
    def setUp(self):
        self.a = np.array([[[-1., 0, 0], [1, 0, 0], [0, -1, -1]]])
        self.b = np.array([[[0., -1, 1], [0, 1, 1], [0, 0, 2]]])

    def test_edges_beat_all_endpoints_and_range_is_inclusive(self):
        r = nearest(self.a, self.b, 1.)
        self.assertEqual(r["distance"], 1.)
        self.assertEqual(r["feature"], "edge-edge")
        self.assertEqual(r["points"], [[0, 0, 0], [0, 0, 1]])
        self.assertIsNone(nearest(self.a, self.b, .999999))

    def test_crossing_without_vertex_contact(self):
        r = nearest(self.a, self.b - [0, 0, 1.5], .01)
        self.assertEqual(r["feature"], "edge-face")
        self.assertEqual(r["distance"], 0.)
        self.assertEqual(r["points"][0], r["points"][1])

    def test_vertex_face(self):
        b = np.array([[[0., 1, -2], [1, -1, -2], [-1, -1, -2]]])
        a = np.array([[[0., 0, -1], [2, 2, 0], [3, -2, 1]]])
        for s, t, kind in [(a,b,"vertex-face"), (b,a,"face-vertex")]:
            r = nearest(s, t, 2)
            self.assertEqual((r["distance"], r["feature"]), (1., kind))

    def test_coplanar_parallel_and_degenerate(self):
        t = np.array([[[2., -1, 0], [-2, -1, 0], [0, 2, 0]]])
        self.assertLess(nearest(t, -t, .1)["distance"], 1e-12)
        self.assertAlmostEqual(nearest(t, -t+[0, 0, 1.5], 3)["distance"], 1.5)
        p = np.zeros_like(t)
        self.assertEqual(nearest(p, p+1, 2)["distance"], 3**.5)
        line = self.a.copy()
        line[0, 2] = line[0, 1]
        self.assertAlmostEqual(nearest(line, self.b, 1)["distance"], 1.)

    def test_no_false_exclusion_when_splitting_blocks(self):
        # The sole nearby pair is deliberately out of order and past the first block.
        a = self.a + np.arange(201)[:,None,None]*[4.,0,0]
        b = self.b + np.arange(200)[:,None,None]*[4.,0,0] + [2.,0,0]
        b[158] = self.b[0] + [800.,0,0]
        r = nearest(a, b, 1.01)
        self.assertEqual(r["faces"], [200,158])
        self.assertEqual(r["distance"], 1.)
        self.assertIsNone(nearest(a,b,.999))

    def test_random_triangles_against_affine_reference(self):
        rng = np.random.default_rng(8320)
        a, b = rng.normal(size=(2,96,3,3))
        b[:32] += [0, 0, 2.5]
        b[32:40,1] = b[32:40,0]
        expected = [simplex_check(x,y) for x,y in zip(a,b)]
        dist, x, y, _ = closest_aligned(a,b)
        np.testing.assert_allclose(np.sqrt(dist), expected, atol=1e-10, rtol=1e-10)
        np.testing.assert_allclose(np.linalg.norm(x-y,axis=1),expected,atol=1e-10,rtol=1e-10)
        d2 = closest_aligned(10*b+4,10*a+4)[0]
        np.testing.assert_allclose(np.sqrt(d2),10*np.sqrt(dist),atol=1e-9)

    def test_matches_all_pairs_in_small_cloud(self):
        rng = np.random.default_rng(2302)
        a, b = rng.normal(size=(17,3,3)), rng.normal(size=(21,3,3)) + [7,1,0]
        i,j = np.indices((17,21)).reshape(2,-1)
        d2 = closest_aligned(a[i],b[j])[0]
        goal = d2.min()**.5
        self.assertAlmostEqual(nearest(a,b,float(goal+.01))["distance"],goal)
        self.assertIsNone(nearest(a,b,float(goal-.01)))

    def test_bad_range_and_triangle_data(self):
        for value in (0,-.2,None,True,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                nearest(self.a,self.b,value)
        for t in ([],[1,2,3],self.b[0],self.b*np.nan):
            with self.assertRaises(ValueError):
                nearest(self.a,t,1)


if __name__ == "__main__":
    unittest.main()
