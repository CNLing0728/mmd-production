"""Self-contained PMX tests, including posed contact, masks and byte preservation."""
import contextlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cloth_follow import Model, encode, fit, main, nearest, Tree

PLAN = dict(body=["skin"], cloth=["cloth"], radius=.2, strength=1.)


def pmx_fixture(size=1, uv=0, encoding="utf-8", kind=0, mode=0, shared=False, flip=False,
                repeated=False, special_source=False, extra=False, height=.05, seam=False):
    def string(s):
        b = s.encode(encoding)
        return struct.pack("<i", len(b)) + b

    def idx(*values):
        return struct.pack("<"+{1:"b", 2:"h", 4:"i"}[size]*len(values), *values)

    pack = struct.pack
    data = bytearray(b"PMX "+pack("<f", 2.1)+bytes([8, int(encoding=="utf-8"), uv, size, 1, 1, size, 1, 1]))
    data += string("布")+string("")*3
    points = [(-1,0,0),(1,0,0),(-1,2,0),(-.6,.2,height),(.4,.2,height),(-.6,.6,height)]
    if seam:
        points.append(points[3])
    data += pack("<i", len(points))
    for i, p in enumerate(points):
        data += pack("<8f", *p, 0, 0, -1 if i>=3 and flip else 1, .3, .2)+bytes(16*uv)
        skin = {0:bytes([0])+idx(0), 1:bytes([1])+idx(2,0)+pack("<f",.3),
                2:bytes([2])+idx(0,1,2,-1)+pack("<4f",.4,.2,.4,0),
                3:bytes([3])+idx(0,1)+pack("<f",.2)+bytes(36),
                4:bytes([4])+idx(0,1,2,-1)+pack("<4f",.4,.2,.4,0)}
        if i < 3:
            data += skin[3] if special_source else bytes([0])+idx(int(i==1))
        elif i == 3:
            data += skin[kind]
        else:
            data += bytes([0])+idx(3 if i == 5 and mode else 0)
        data += pack("<f", 1.)
    tris = [(0,1,2),(3,4,5)]
    if extra:
        tris.append((3 if shared else 6,1,2))
    data += pack("<i", len(tris)*3)+b"".join(idx(*tri) for tri in tris)
    data += pack("<ii",0,len(tris))
    for name in ["skin", "skin" if repeated else "cloth", "other"][:len(tris)]:
        data += string(name)+string("")+bytes(65)+bytes([255,255,0,1,0])+string("")+pack("<i",3)
    data += pack("<i",4)
    for i, name in enumerate(["base", "arm", "布", "hem"]):
        data += string(name)+string("")+bytes(12)+idx(2 if i==3 else -1)+pack("<iH3f",0,0x1a,0,1,0)
    data += pack("<iii",0,0,1)+string("rigid")+string("")+idx(2)+bytes(60)+bytes([mode])
    data += pack("<ii",0,0)
    return bytes(data)


class ClothTests(unittest.TestCase):
    def run_fit(self, plan=PLAN, **kwargs):
        before = Model(pmx_fixture(**kwargs))
        out, report = fit(before, plan)
        return before, Model(out), report

    def test_moving_surface(self):
        before, after, report = self.run_fit()
        self.assertEqual(report["rebound"], 3)
        self.assertEqual(after.pos, before.pos)
        self.assertEqual(after.skin[:3], before.skin[:3])
        self.assertEqual(after.data[after.spans[-1][0]+7:], before.data[before.spans[-1][0]+2:])
        # Body vertex 1 rises under translation. Plane z = translation * (x+1)/2.
        def signed(m, t):
            return [z+t*m.skin[i].get(1,0)-t*(x+1)*.5
                    for i,(x,y,z) in enumerate(m.pos) if i>=3]
        self.assertLess(min(signed(before, .15)), 0)
        self.assertGreater(max(signed(before, .15)), 0)
        for t in [0, .05, .15, 1., -.2]:
            for d in signed(after,t):
                self.assertAlmostEqual(d, .05, places=6)
        again, r = fit(after, PLAN)
        self.assertEqual(again, after.data)
        self.assertEqual(r["changed"], 0)

    def test_encodings_uv_and_index_sizes(self):
        for size in (1,2,4):
            for kind in (0,1,2):
                a,b,r = self.run_fit(size=size,kind=kind,uv=4,encoding="utf-16-le")
                self.assertEqual(a.info["name"],"布")
                self.assertEqual(a.parts,b.parts)
                self.assertEqual(r["changed"],3)
                self.assertAlmostEqual(b.skin[3][1],.2,places=6)
                self.assertEqual(r["output_sha256"],b.sha)

    def test_parent_check_before_fit(self):
        def with_parents(changes):
            data = bytearray(pmx_fixture())
            for index, parent in changes.items():
                label = ["base","arm","布","hem"][index].encode()
                tag = struct.pack("<i",len(label)) + label + bytes(16)
                struct.pack_into("<b", data, data.index(tag)+len(tag), parent)
            return bytes(data)
        for change in ({1:1}, {0:1,1:0}, {1:99}, {1:-2}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError,"[01]"):
                Model(with_parents(change))
        data, _ = fit(Model(with_parents({0:1})), PLAN)
        self.assertEqual(Model(data).info["rig"][0]["parent"], 1)

    def test_tail_counts_and_scan_depth(self):
        from mmd_audit import inspect_pmx as quick
        from pmx_inspector import inspect_pmx as deep
        from mmd_probe import model
        v21 = pmx_fixture()
        v20 = v21[:4]+struct.pack("<f",2.)+v21[8:-4]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"sample.pmx"
            for data, expected in ((v20,None),(v21,0)):
                path.write_bytes(data)
                self.assertEqual(Model(data).info["soft_bodies_count_only"],expected)
                self.assertEqual(deep(path)["soft_bodies_count_only"],expected)
                self.assertEqual(quick(path)["scan_depth"],"through_material_count")
            for data in (v21[:-4],v21[:-8],v20[:-4],v20[:-8]):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    Model(data)
                with self.assertRaises((ValueError,EOFError)):
                    deep(path)
                with self.assertRaises(ValueError):
                    model(path)

    def test_inspector_rejects_invalid_pmx_header(self):
        from pmx_inspector import inspect_pmx
        data=pmx_fixture()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"invalid.pmx"
            for offset,field in [(4,struct.pack("<f",float("nan"))),(4,struct.pack("<f",2.04)),
                                 (8,bytes([3])),(10,bytes([5])),(11,bytes([0]))]:
                with self.subTest(offset=offset), self.assertRaises(ValueError):
                    path.write_bytes(data[:offset]+field+data[offset+len(field):])
                    inspect_pmx(path)

    def test_deep_parent_chain_and_read_only_diagnostic(self):
        from mmd_probe import validate_parents
        from pmx_inspector import inspect_pmx
        chain=list(range(1,50000))+[-1]
        validate_parents(chain)
        chain[-1]=0
        with self.assertRaisesRegex(ValueError,"循环"):
            validate_parents(chain)
        data=bytearray(pmx_fixture())
        data[data.index(b"arm"+bytes(16))+19]=99
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"bad.pmx"
            path.write_bytes(data)
            self.assertTrue(any("[PARENT]" in h and "99" in h for h in inspect_pmx(path)["hazards"]))
            self.assertEqual(path.read_bytes(),data)

    def test_protect_dynamic_rigid_and_child(self):
        for mode in [1,2]:
            a,b,r=self.run_fit(kind=1,mode=mode)
            self.assertEqual(r["skipped"]["protected"],2)
            self.assertEqual(a.skin[3::2],b.skin[3::2])
            self.assertEqual(r["changed"],1)
            self.assertEqual(a.inventory()["materials"][1]["dynamic_vertices"],2)
        a,b,r=self.run_fit({**PLAN,"keep_bones":["布"]},kind=1)
        self.assertEqual(a.skin[3],b.skin[3])

    def test_special_binding_and_shared_seams(self):
        for kind in [3,4]:
            a,b,r=self.run_fit(kind=kind)
            self.assertEqual(r["skipped"]["sdef_qdef"],1)
            self.assertEqual(a.skin[3],b.skin[3])
        for shared in [True,False]:
            a,b,r=self.run_fit(extra=True,shared=shared,seam=not shared)
            self.assertEqual(r["skipped"]["shared_or_seam"],1)
            self.assertEqual(a.skin[3],b.skin[3])

    def test_filters(self):
        for plan, kw, why in [
                ({"source_bones":["arm"]}, {}, "source_bone"),
                ({"radius":.01}, {}, "too_far"),
                ({"y_range":[1,2]}, {}, "height"),
                ({}, {"flip":True}, "normal"),
                ({}, {"special_source":True}, "source_sdef_qdef")]:
            a,b,r=self.run_fit({**PLAN,**plan},**kw)
            self.assertEqual(a.data,b.data)
            self.assertEqual(r["skipped"][why],3)
        a,b,r=self.run_fit({**PLAN,"vertices":[4]})
        self.assertEqual(r["changed"],1)
        self.assertEqual(b.skin[3::2],a.skin[3::2])

    def test_same_material_requires_explicit_masks(self):
        m = Model(pmx_fixture())
        m.parts[0].extend(m.parts[1])
        m.parts[1] = []
        plan = {**PLAN, "cloth":[0], "vertices":[3,4,5], "body_vertices":[0,1,2]}
        _, r = fit(m,plan)
        self.assertEqual(r["rebound"],3)
        for invalid in [[0,1,2,3],[0,1,99],[0,1],[]]:
            with self.assertRaises(ValueError):
                fit(m,{**plan, "body_vertices":invalid})

    def test_blending_and_fades(self):
        _,b,_=self.run_fit({**PLAN,"strength":.5})
        self.assertAlmostEqual(b.skin[4][1],.35,places=6)
        _,b,_=self.run_fit({**PLAN,"y_range":[0,1],"y_fade":.4})
        self.assertAlmostEqual(b.skin[4][1],.35,places=6)
        self.assertAlmostEqual(b.skin[5][1],.2,places=6)
        _,b,_=self.run_fit(height=.15)
        self.assertAlmostEqual(b.skin[4][1],.35,places=6)

    def test_limited_push_and_extra_uv(self):
        a,b,r=self.run_fit({**PLAN,"gap":.02,"max_push":.012,"strength":0},height=-.01,uv=3)
        self.assertEqual(a.skin,b.skin)
        self.assertEqual(r["moved"],3)
        self.assertEqual(r["rebound"],0)
        self.assertAlmostEqual(b.pos[4][2],.002,places=6)
        self.assertEqual(a.pos[:3],b.pos[:3])
        a,b,r=self.run_fit({**PLAN,"gap":.02,"max_push":.1},height=.05)
        self.assertEqual(r["moved"],0)
        self.assertEqual(r["rebound"],3)

    def test_top_four(self):
        for n, expected in [(1,0),(2,1),(3,2),(4,2),(5,2)]:
            raw = encode({i:1 for i in range(n)},1)
            self.assertEqual(raw[0],expected)
            if n >= 3:
                self.assertAlmostEqual(sum(struct.unpack_from("<4f",raw,5)),1.)
                self.assertEqual(raw[1:4],bytes([0,1,2]))

    def test_edge_projection_and_tree(self):
        a,b,c=(0,0,0),(1,0,0),(0,1,0)
        for p,expect in [((0,0,1),(1,0,0)),((2,0,0),(0,1,0)),((0,2,0),(0,0,1)),
                         ((1,1,0),(0,.5,.5)),((.5,-1,0),(.5,.5,0)),((-1,.5,0),(.5,0,.5))]:
            self.assertEqual(nearest(p,a,b,c),expect)
        verts=[(x+5*i,y,z) for i in range(100) for x,y,z in [a,b,c]]
        tree=Tree([(i,i+1,i+2) for i in range(0,300,3)],verts)
        self.assertEqual(tree.search((75,.5,.01), (1,(),None,None))[1],(45,46,47))

    def test_fail_closed(self):
        m=Model(pmx_fixture())
        for invalid in [{"cloth":[0]}, {"body":[99]}, {"radius":0}, {"extra":1},
                        {"strength":float("nan")}, {"vertices":[1]}, {"sha256":"wrong"},
                        {"gap":.2},{"keep_bones":["missing"]},{"y_range":[1,0]},
                        {"y_fade":.01}, {"body":[True]}]:
            with self.assertRaises(ValueError):
                fit(m,{**PLAN,**invalid})
        with self.assertRaises(ValueError):
            fit(Model(pmx_fixture(repeated=True)),PLAN)
        with self.assertRaises(ValueError):
            Model(pmx_fixture()[:-8])
        with self.assertRaises(ValueError):
            Model(pmx_fixture()+bytes(4))
        with self.assertRaises(ValueError):
            Model(pmx_fixture(height=math.inf))

    def test_templates_and_inventory(self):
        m = Model(pmx_fixture())
        m.info["materials"] = ["Body","Shirt"]
        plan=json.loads((ROOT/"templates/cloth-follow.json").read_text(encoding="utf8"))
        data, report=fit(m, plan)
        self.assertEqual(report["rebound"],3)
        self.assertEqual(report["new_influences"],[dict(id=1, name="arm", count=3)])
        self.assertNotEqual(data,m.data)
        m.info["materials"] = ["Body","Skirt"]
        m.info["bones"][:3] = ["下半身","上半身","SkirtSwing"]
        m.pos = [(x,y+8,z) for x,y,z in m.pos]
        anchor=json.loads((ROOT/"templates/cloth-anchor.json").read_text(encoding="utf8"))
        self.assertEqual(fit(m,anchor)[1]["rebound"],3)
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"test.pmx"
            src.write_bytes(pmx_fixture())
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(src),"--list"]),0)
            self.assertEqual(json.loads(out.getvalue())["materials"][0]["name"],"skin")

    def test_cli_non_overwrite_and_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            p=Path(tmp)
            src=p/"原件.pmx"
            src.write_bytes(pmx_fixture())
            plan=p/"fit.json"
            plan.write_text(json.dumps(PLAN),encoding="utf8")
            args=[str(src),"--map",str(plan)]
            out=p/"follow.pmx"
            report=p/"preview.json"
            self.assertEqual(main(args+["--dry-run","--report",str(report)]),0)
            self.assertFalse(out.exists())
            self.assertEqual(main(args+["-o",str(src)]),2)
            self.assertEqual(main(args+["-o",str(p.parent/"other.pmx")]),2)
            self.assertEqual(main(args+["-o",str(out),"--report",str(report)]),2)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(args+["-o",str(out)]),0)
            self.assertEqual(Model(out.read_bytes()).sha,json.loads(report.read_text(encoding="utf8"))["output_sha256"])
            self.assertEqual(main(args+["-o",str(out)]),2)
            self.assertEqual(src.read_bytes(),pmx_fixture())
            plan.write_text('{"body":[0],"body":[1]}',encoding="utf8")
            self.assertEqual(main(args),2)


class ZonedClothTests(unittest.TestCase):
    def setUp(self):
        self.m = Model(pmx_fixture())
        self.zones = [dict(name="trim", cloth=[1], vertices=[3], strength=.5),
                      dict(name="panel", cloth=[1], vertices=[4,5])]
        self.plan = dict(body=[0], radius=.2, strength=1., zones=self.zones, sha256=self.m.sha)

    def test_single_splice_and_order(self):
        from unittest.mock import patch
        with patch.object(self.m, "rewrite", wraps=self.m.rewrite) as write:
            data, report = fit(self.m, self.plan)
            self.assertEqual(write.call_count, 1)
        prior = fit(self.m, {**PLAN, "vertices":[3], "strength":.5})[0]
        self.assertEqual(data, fit(Model(prior), {**PLAN, "vertices":[4,5]})[0])
        self.assertEqual(data, fit(self.m, {**self.plan, "zones":self.zones[::-1]})[0])
        self.assertEqual([r["changed"] for r in report["zones"]], [1, 2])
        self.assertEqual(report["new_influences"], [dict(id=1, name="arm", count=3)])
        self.assertEqual(report["output_sha256"], Model(data).sha)

    def test_zones_validate_before_write(self):
        from unittest.mock import patch
        for change in ({"zones":[]}, {"zones":[{}]}, {"zones":True}, {"cloth":[1]},
                       {"vertices":[3]}, {"sha256":"bad"}, {"zones":[1]},
                       {"zones":[{**self.zones[0],"strengtht":1}]},
                       {"zones":[{**self.zones[0],"name":"  "}]},
                       {"zones":[self.zones[0],{**self.zones[1],"name":" trim "}]},
                       {"zones":[self.zones[0],{**self.zones[1],"vertices":[3,4]}]},
                       {"zones":[{**self.zones[0],"body":[0]}]}):
            with self.subTest(change=change), patch.object(self.m,"rewrite") as write:
                with self.assertRaises(ValueError):
                    fit(self.m,{**self.plan,**change})
                write.assert_not_called()

    def test_disjoint_material_seam_kept_once(self):
        m = Model(pmx_fixture(extra=True,shared=True))
        plan = dict(body=[0],radius=.2,zones=[dict(name="a",cloth=[1]),dict(name="b",cloth=[2])])
        data,r = fit(m,plan)
        self.assertEqual(r["repeated_seam_entries"],1)
        self.assertEqual(r["selected"],5)
        self.assertEqual(r["skipped"]["shared_or_seam"],3)
        self.assertEqual(r["selected"],r["matched"]+sum(r["skipped"].values()))
        self.assertEqual(Model(data).skin[3],m.skin[3])

    def test_dominant_masks_and_tie_break(self):
        self.m.skin[3] = {2:.5, 0:.5}
        self.m.skin[4] = {2:.6, 0:.4}
        plan = dict(body=[0],radius=.2,zones=[dict(name="a",cloth=[1],dominant_bones=[0]),
                                             dict(name="b",cloth=[1],dominant_bones=["布"])])
        _,r = fit(self.m,plan)
        self.assertEqual([z["selected"] for z in r["zones"]],[2,1])
        with self.assertRaises(ValueError):
            fit(self.m,{**PLAN,"dominant_bones":["hem"]})

    def test_bone_limits_only_tighten(self):
        self.zones[0].update(keep_bones=[3],source_bones=[0,1])
        with self.assertRaises(ValueError):
            fit(self.m,{**self.plan,"source_bones":[0]})
        self.m.skin[3]={2:1.}
        _,r=fit(self.m,{**self.plan,"keep_bones":[2]})
        self.assertEqual(r["skipped"],{"protected":1})
        self.assertEqual(r["changed"],2)

    def test_source_tolerance_explicit_and_bounded(self):
        for k in range(3):
            self.m.skin[k] = {int(k==1):.9995, 2:.0005}
        plan = {**PLAN,"source_bones":[0,1]}
        self.assertEqual(fit(self.m,plan)[1]["skipped"],{"source_bone":3})
        data,r = fit(self.m,{**plan,"max_excluded_weight":.001})
        self.assertEqual(r["filtered_sources"],3)
        self.assertEqual(r["excluded_bones"],[dict(id=2,name="布",count=3)])
        self.assertAlmostEqual(r["max_excluded_weight"],.0005)
        self.assertTrue(all(2 not in w for w in Model(data).skin[3:]))
        for params in ({"max_excluded_weight":.011},{"max_excluded_weight":-1},
                       {"max_excluded_weight":True},{"max_excluded_weight":.001,"source_bones":[]},
                       {"max_excluded_weight":.001,"source_bones":None}):
            with self.assertRaises(ValueError):
                fit(self.m,{**plan,**params})
        with self.assertRaises(ValueError):
            fit(self.m,{**PLAN,"max_excluded_weight":.001})

    def test_never_prune_protection_or_excess_sum(self):
        for k in range(3):
            self.m.skin[k]={int(k==1):.9988, 2:.0006, 3:.0006}
        plan = {**PLAN,"source_bones":[0,1],"max_excluded_weight":.001}
        self.assertEqual(fit(self.m,plan)[1]["matched"],0)
        plan["max_excluded_weight"]=.002
        self.assertEqual(fit(self.m,{**plan,"keep_bones":[2]})[1]["matched"],0)
        self.m.dynamic.add(3)
        self.assertEqual(fit(self.m,plan)[1]["matched"],0)

    def test_spread_along_edges_only(self):
        from cloth_follow import _spread
        a,b,c=self.m.pos[3:]
        n=(0.,0.,1.)
        other=(-.59,.2,.05)
        pushes={a:(n,.22,.25),b:(n,0.,.25),c:(n,0.,.08),other:(n,0.,.25)}
        self.assertEqual(_spread(self.m,[1],pushes,3),{c})
        self.assertEqual(pushes[c][1],.08)
        self.assertEqual(pushes[other][1],0.)
        pushes[c]=((0.,0.,-1.),0.,.08)
        self.assertEqual(_spread(self.m,[1],pushes,2),set())

    def test_spread_and_limits_validate(self):
        for options in ({"spread_steps":1}, {"spread_steps":9}, {"spread_steps":True},
                        {"shape_guard":None}, {"shape_guard":{"max_angle_deg":90}},
                        {"shape_guard":{"max_angle_deg":float("nan")}},
                        {"shape_guard":{"max_edge_ratio":.8}}, {"shape_guard":{"oops":1}}):
            with self.assertRaises(ValueError):
                fit(self.m,{**PLAN,**options})

    def test_retain_area_after_round_trip(self):
        base = Model(pmx_fixture())
        points = [(-.7,.1,.05), (.3,.1,.05), (-.2,.1,-.05)]
        m = Model(base.rewrite({i:(None,p) for i,p in enumerate(points,3)}))
        plan = dict(body=["skin"],radius=.2,gap=.05,max_push=.09999,strength=1.,
                    zones=[dict(name="fold",cloth=["cloth"])])
        for limit in (.25,.51,1.):
            data, r = fit(m, dict(plan,shape_guard={"min_area_ratio":limit}))
            guard = r["shape_guard"]
            self.assertLess(guard["proposed"]["min_area_ratio"], .001)
            self.assertEqual(guard["proposed"]["area_violations"], 1)
            self.assertEqual(guard["proposed"]["min_area_face"]["zones"], ["fold"])
            self.assertEqual(guard["proposed"]["min_area_face"]["vertex_indices"], [3,4,5])
            self.assertEqual(guard["applied"]["outside_limits"], 0)
            # Base is horizontal and unchanged. Only vertex 5 changes height.
            after = Model(data)
            ratio = (after.pos[3][2]-after.pos[5][2])/(m.pos[3][2]-m.pos[5][2])
            self.assertGreaterEqual(ratio,limit)
            self.assertAlmostEqual(guard["applied"]["min_area_ratio"],ratio)
            self.assertGreater(r["limited_vertices"],0)
            self.assertEqual(r["rebound"],3)
        for x in (True, 0, -1, 1.01, float("nan")):
            with self.assertRaises(ValueError):
                fit(m,dict(plan,shape_guard={"min_area_ratio":x}))

    def test_area_rigid_translation_thin_and_zero(self):
        from cloth_shape import limit_push
        from types import SimpleNamespace
        for height in (1., 2.**-32, 0.):  # exact even after float32 encoding
            m=SimpleNamespace(pos=[(0.,0.,0.),(1.,0.,0.),(.5,height,0.)],parts=[[(0,1,2)]])
            edits={i:(None,(x,y,1.)) for i,(x,y,z) in enumerate(m.pos)}
            guard,limited,_=limit_push(m,edits,{})
            self.assertEqual(guard["original_degenerate_faces"],int(not height))
            self.assertFalse(limited)
            self.assertEqual(guard["applied"]["min_area_ratio"],1. if height else None)
            self.assertEqual(guard["applied"]["outside_limits"],0)

    def test_area_limits_split_seam_and_preserves_second_island(self):
        from types import SimpleNamespace
        from cloth_shape import limit_push
        m = SimpleNamespace(pos=[(0,0,0),(2,0,0),(1,.125,0),(1,.125,0),
                                 (3,0,0),(4,0,0),(3,1,0)],parts=[[(0,1,2)],[(4,5,6)]])
        edits={i:(b"skin",(1,.00001,0)) for i in (2,3)}
        edits.update({i:(None,(x,y,1)) for i,(x,y,z) in enumerate(m.pos) if i>=4})
        guard,limited,_=limit_push(m,edits,{})
        self.assertEqual(guard["proposed"]["area_violations"],1)
        self.assertEqual(limited,{2,3})
        self.assertEqual(edits[2],edits[3])
        self.assertEqual(edits[2][0],b"skin")
        self.assertGreaterEqual(guard["applied"]["min_area_ratio"],.25)
        self.assertTrue(all(edits[i][1][2]==1 for i in (4,5,6)))

    def test_fold_and_collapsed_triangle_are_limited(self):
        from cloth_shape import limit_push
        for p in [(0.,0.,-.05),self.m.pos[4]]:
            a,b,c=self.m.pos[3:]
            target = (b[0]+1.,c[1]+1.,a[2]) if p[2]<0 else p
            edits={3:(b"skin",target)}
            guard,limited,cancelled=limit_push(self.m,edits,{})
            self.assertEqual(guard["proposed"]["outside_limits"],1)
            self.assertEqual(guard["applied"]["outside_limits"],0)
            self.assertEqual(limited,{3})
            self.assertEqual(edits[3][0],b"skin")
            self.assertFalse(cancelled)
            json.dumps(guard,allow_nan=False)

    def test_guard_keeps_coincident_points_together(self):
        from cloth_shape import limit_push
        m=Model(pmx_fixture(seam=True))
        p=(.6,.8,m.pos[3][2])
        edits={3:(None,p),6:(None,p)}
        guard,limited,_=limit_push(m,edits,{})
        self.assertEqual(guard["proposed"]["reversed_faces"],1)
        self.assertEqual(limited,{3,6})
        self.assertEqual(edits[3],edits[6])
        self.assertLessEqual(guard["applied"]["max_angle_deg"],50.)

    def test_guard_counts_and_output_agree(self):
        m=Model(pmx_fixture(height=-.05))
        options={**PLAN,"radius":2.,"gap":1.,"max_push":1.,"strength":0.,"vertices":[3]}
        data,r=fit(m,options)
        self.assertEqual(r["limited_vertices"],1)
        self.assertEqual(r["moved"],1)
        self.assertAlmostEqual(math.dist(m.pos[3],Model(data).pos[3]),r["max_push"])
        data,r=fit(m,{**options,"shape_guard":{"max_edge_ratio":1.}})
        self.assertEqual(r["cancelled_vertices"],1)
        self.assertEqual(r["changed"],0)
        self.assertEqual(data,m.data)

    def test_guard_fallback_preserves_unrelated_islands(self):
        from types import SimpleNamespace
        from cloth_shape import limit_push
        # With an exact edge ratio, any nonzero deformation fails on the first
        # patch. A rigid translation of the independent second patch is valid.
        m = SimpleNamespace(pos=[(0.,0.,0.),(1.,0.,0.),(0.,1.,0.),
                                 (3.,0.,0.),(4.,0.,0.),(3.,1.,0.)],
                            parts=[[(0,1,2)],[(3,4,5)]])
        edits = {0:(b"skin",(0.,0.,1.))}
        edits.update({i:(None,(x,y,1.)) for i,(x,y,z) in enumerate(m.pos) if i >= 3})
        guard, limited, cancelled = limit_push(m, edits, {"max_edge_ratio":1.})
        self.assertEqual(limited, {0})
        self.assertEqual(cancelled, {0})
        self.assertEqual(edits[0], (b"skin", None))
        self.assertTrue(all(edits[i][1][2] == 1. for i in (3,4,5)))
        self.assertEqual(guard["applied"]["outside_limits"], 0)

    def test_zones_template(self):
        m=self.m
        m.info["materials"]=["Body","Shirt","Sleeves"]
        m.info["bones"]=["上半身","上半身2","左腕","右腕","左ひじ","右ひじ"]
        # Synthetic split by dominant bone for a template dry run.
        m.parts[1]=[(3,3,3)]
        m.parts.append([(4,5,5)])
        m.skin[4]={2:1.}
        m.skin[5]={3:1.}
        q=json.loads((ROOT/"templates/cloth-zones.json").read_bytes())
        _,r=fit(m,q)
        self.assertEqual([z["selected"] for z in r["zones"]],[1,1,1])
        self.assertEqual(r["skipped"],{"source_bone":2})
        self.assertEqual(r["changed"],1)



class CompareTests(unittest.TestCase):
    def report(self, data):
        r = dict(vertices=3, triangles=1, selection_sha256="c"*64)
        return dict(start=1, end=2, substeps=2, metres_per_unit=1,
                    regions={"A":r.copy(), "B":r.copy(), "C":r.copy()},
                    pairs=[dict(regions=["A","B"]), dict(regions=["A","C"])],
                    series=[dict(frame=1+i/2, pair_counts=row) for i,row in enumerate(data)])

    def test_clearance_by_name_and_subframe(self):
        from cloth_compare import compare
        a,b=(self.report([[0,0]]*3) for _ in range(2))
        b["pairs"].reverse()
        for report in (a,b):
            for pair in report["pairs"]:
                pair["clearance"]={"limit_mm":5}
            for row in report["series"]:
                row["clearance_mm"]=[3,None]
        b["pairs"][1]["regions"].reverse()
        for row,n in zip(b["series"],[2,1,.5]):
            row["clearance_mm"]=[None,n]
        self.assertNotIn("clearance",compare(a,b))
        r=compare(a,b,min_clearance_mm=2)
        self.assertFalse(r["review"] or r["any_increase"])
        self.assertEqual(r["clearance"]["status"],"insufficient")
        p=r["pairs"][0]["clearance"]
        self.assertEqual(p["before"]["minimum_mm"],3)
        self.assertEqual(p["after"]["minimum_mm"],.5)
        self.assertEqual(p["after"]["first_below"],1.5)
        self.assertEqual(p["after"]["runs"],[dict(start=1.5,end=2,samples=2)])
        self.assertEqual(r["pairs"][1]["clearance"]["after"]["status"],"pass")

    def test_unknown_clearance_and_threshold(self):
        from cloth_compare import compare
        a=self.report([[0,0]]*3)
        def check():
            return compare(a,a,min_clearance_mm=2)["pairs"][0]["clearance"]["after"]
        self.assertEqual(check()["status"],"unknown")
        for item in a["pairs"]:
            item["clearance"]={"limit_mm":1}
        for row in a["series"]:
            row["clearance_mm"]=[None,None]
        self.assertEqual(check()["unknown_frames"],[1,1.5,2])
        a["pairs"][0]["clearance"]["limit_mm"]=2
        self.assertIsNone(check()["minimum_mm"])
        self.assertEqual(check()["status"],"pass")
        a["series"][1].pop("clearance_mm")
        self.assertEqual(check()["status"],"unknown")
        for i in (0,2):
            a["series"][i]["clearance_mm"]=[1,None]
        self.assertEqual(len(check()["runs"]),2)
        self.assertEqual(check()["unknown_frames"],[1.5])
        for t in (0,-1,True,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                compare(a,a,min_clearance_mm=t)

    def test_match_by_names_and_new_hits(self):
        from cloth_compare import compare
        before = self.report([[12,3],[0,1],[0,0]])
        after = self.report([[2,1],[0,1],[1,0]])
        after["pairs"] = [dict(regions=["C","A"]), dict(regions=["B","A"])]
        result = compare(before,after)
        self.assertTrue(result["review"])
        self.assertEqual(result["pairs"][0]["new_hit_frames"], [1.5])
        self.assertEqual(result["pairs"][1]["increased_frames"], [2])
        self.assertEqual(result["pairs"][0]["after"]["total"],2)
        self.assertFalse(compare(before, self.report([[0,0]]*3))["review"])

    def test_reject_bad_series(self):
        from cloth_compare import compare
        a=self.report([[1,1]]*3)
        for k,v in [("substeps",4),("metres_per_unit",.08),("series",[]),("pairs",[])]:
            with self.assertRaises(ValueError):
                compare(a,{**a,k:v})
        b=self.report([[1,1]]*3)
        b["regions"]["A"]["selection_sha256"]="b"*64
        with self.assertRaises(ValueError):
            compare(a,b)
        for bad in [[1,-1],[1],[True,0]]:
            with self.assertRaises(ValueError):
                compare(a,self.report([bad]*3))

    def test_percent_and_worst_runs(self):
        from cloth_compare import compare, worst_runs
        a=self.report([[10,0],[1,0],[0,0]])
        b=self.report([[0,0],[3,2],[1,0]])
        r=compare(a,b)
        self.assertTrue(r["any_increase"])
        first,second=r["pairs"]
        self.assertEqual(first["total_delta"],-7)
        self.assertAlmostEqual(first["reduction_percent"],63.636)
        self.assertIsNone(second["reduction_percent"])
        self.assertEqual(first["improved_samples"],1)
        self.assertEqual(first["worst_increases"],[dict(start=1.5,end=2,samples=2,
                         peak_frame=1.5,peak_increase=2,before=1,after=3)])
        windows=worst_runs(range(15),[0]*15,[0,1,0,2,0,3,0,4,0,5,0,6,0,7,8])
        self.assertEqual([w["peak_increase"] for w in windows],[8,6,5,4,3])

    def test_reference_requires_identical_motion(self):
        from cloth_compare import compare
        a=self.report([[1,1]]*3)
        b=self.report([[1,0]]*3)
        with self.assertRaises(ValueError):
            compare(a,b,reference="A")
        for report in (a,b):
            report["regions"]["A"]["motion_sha256"]="a"*64
        self.assertEqual(compare(a,b,reference="A")["verified_reference"],"A")
        b["regions"]["A"]["motion_sha256"]="b"*64
        with self.assertRaises(ValueError):
            compare(a,b,reference="A")
        self.assertIsNone(compare(a,b)["verified_reference"])
        with self.assertRaises(ValueError):
            compare(a,b,reference="X")

    def test_non_numeric_frame_and_malformed_pair_counts(self):
        from cloth_compare import compare
        a=self.report([[1,1]]*3)
        for k,v in (("frame",True),("frame",float("nan")),("pair_counts",{"x":1,"y":2})):
            b=self.report([[1,0]]*3)
            b["series"][0][k]=v
            with self.assertRaises(ValueError):
                compare(a,b)
        b=self.report([[1,0]]*3)
        b["regions"]["A"]["triangles"]=True
        with self.assertRaises(ValueError):
            compare(a,b)

    def test_hotspots_count_once_per_sample(self):
        try:
            from blender_surface_audit import record_hits, top_hits
        except ImportError:
            self.skipTest("requires NumPy")
        table=({}, {})
        regions={"A":([5,2,4,3],[[1,0,2],[0,2,3]]),"B":([7,8,9,10],[[0,1,2],[1,2,3]])}
        record_hits(table,[(0,0),(0,1),(1,1)],1)
        record_hits(table,[(0,1)],1.5)
        result=top_hits(table,regions,["A","B"],1)
        self.assertEqual(result["A"],[dict(vertex_indices=[2,5,4],hit_samples=2,first_frame=1,last_frame=1.5)])
        self.assertEqual(result["B"][0]["vertex_indices"],[8,9,10])

    def test_cli_reference_mismatch_leaves_no_output(self):
        from cloth_compare import main as cli
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            p=Path(d)
            paths=[p/"before.json",p/"after.json"]
            for path,sign in zip(paths,["a","b"]):
                report=self.report([[0,0]]*3)
                report["regions"]["A"]["motion_sha256"]=sign*64
                path.write_text(json.dumps(report),encoding="utf8")
            out=p/"comparison.json"
            self.assertEqual(cli([*map(str,paths),"--reference","A","-o",str(out)]),2)
            self.assertFalse(out.exists())



    def test_selection_signature(self):
        try:
            from blender_surface_audit import selection_id
        except ImportError:
            self.skipTest("requires NumPy")
        tri=[[0,1,2]]
        self.assertNotEqual(selection_id([0,1,2],tri),selection_id([0,1,3],tri))
        self.assertNotEqual(selection_id([0,1,2],tri),selection_id([0,1,2],[[0,2,1]]))


if __name__ == "__main__":
    unittest.main()

