"""Hair key tools. All fixtures are synthetic, with no external assets or GUI required."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from hair_motion import (IDENTITY, ZERO, actor, ease, editable_rotations, fk, inv, log_rotation, manual, mul,
                         quat, reduce_keys, rotate, sample)
from mmd_probe import Reader, pmx
from hair_rig import ancestry, auto_plan, follow_copy, inspect, keys, read_pmx, resolve
from vmd_hair import bake, main
from vmd_keys import compile_plan


def pmx_bytes(owner=2, parent=1, version=2.1, encoding="utf-8", bi=1):
    """Two connected hair bones, one accessory and unrelated dynamic bodies."""
    pack = struct.pack
    def field(value):
        raw = value.encode(encoding)
        return pack("<i", len(raw))+raw
    def idx(*values):
        return pack("<"+{1:"b", 2:"h", 4:"i"}[bi]*len(values), *values)
    data = bytearray(b"PMX "+pack("<f", version) +
                     bytes([8, int(encoding=="utf-8"), 0, 1, 1, 1, bi, 1, 1]))
    data += field("Test")+field("")*3
    verts = [idx(owner), idx(2,3)+pack("<f", .25), idx(2,3,-1,-1)+pack("<4f", .4,.6,0,0),
             idx(2,3)+pack("<f", 0)+bytes(36)]
    if version > 2:
        verts.append(idx(2,2,3,-1)+pack("<4f", .2,.3,.5,0))
    data += pack("<i", len(verts))
    for kind, row in enumerate(verts):
        data += bytes(32)+bytes([kind])+row+pack("<f", 1.)
    data += pack("<4i", 0,0,0,5)
    for name, alias, xyz, parent_i in (
            ("全ての親","hair",(0,0,0),-1), ("頭","head",(0,10,0),0),
            ("髪1","Hair1",(0,10,1),parent), ("髪2","Hair2",(0,8,1),2),
            ("髪飾り","Hairpin",(1,10,0),1)):
        data += field(name)+field(alias)+pack("<3f",*xyz)+idx(parent_i)
        data += pack("<iH3f", 0,0x1a,0,-1,0)
    data += pack("<3i",0,0,5)
    for bone, mode in [(0,0),(1,1),(2,1),(3,2),(4,2)]:
        data += field("")*2+idx(bone)+bytes(60)+bytes([mode])
    data += pack("<i",1)+field("")*2+bytes(99)
    if version > 2:
        data += bytes(4)
    return bytes(data)


def motion(turn=48., translation=0., extra=()):
    q = list(quat((0,math.radians(turn),0)))
    return bytes(compile_plan({
        "target":"Test",
        "bones":[{"name":"頭","frame":0},
                 {"name":"頭","frame":8,"quat":q,"pos":[translation,0,0]},
                 {"name":"頭","frame":90,"quat":q,"pos":[translation,0,0]}, *extra],
        "morphs":[{"name":"まばたき","frame":15,"weight":.8}],
        "display_ik":[{"frame":2,"visible":True,"ik":{"左足ＩＫ":False}}]}))


def key(f, z=0):
    return dict(frame=f, deg=[0.,0.,z])


def angle(q):
    return math.degrees(math.hypot(*log_rotation(q)))


class EditorTests(unittest.TestCase):
    def test_load_geometry_all_weights(self):
        for bi in (1, 2, 4):
            g = {}
            info = pmx(Reader(BytesIO(pmx_bytes(bi=bi))), rig=True, geometry=g)[0]
            self.assertEqual(info, read_pmx(pmx_bytes(bi=bi)))
            self.assertEqual(len(g["pn"]), 5*24)
            self.assertEqual((g["indices"], g["index_bytes"], g["parts"]), (b"", 1, []))
            rows = list(struct.iter_unpack("<4i4f", g["skin"]))
            self.assertEqual(len(rows), 5)
            self.assertEqual(rows[0], (2,0,0,0,1.,0.,0.,0.))
            self.assertEqual(rows[1], (2,3,0,0,.25,.75,0.,0.))
            self.assertEqual(rows[3], (2,3,0,0,0.,1.,0.,0.))
            for row in rows:
                self.assertAlmostEqual(sum(row[4:]), 1.)
        with self.assertRaises(ValueError):
            pmx(Reader(BytesIO(pmx_bytes())), geometry={})

    def test_linear_keeps_source_frames(self):
        rows, dense = editable_rotations(actor(motion(45))[3]["頭"])
        self.assertFalse(dense)
        self.assertEqual([r["frame"] for r in rows], [0,8,90])
        self.assertAlmostEqual(rows[1]["deg"][1], 45, places=4)

    def test_bezier_resamples_only_curved_interval(self):
        track = list(actor(motion(55))[3]["頭"])
        f,p,q,curves = track[1]
        track[1] = f,p,q,(*curves[:3], (10,65,78,118))
        rows, dense = editable_rotations(track)
        self.assertTrue(dense)
        self.assertEqual([r["frame"] for r in rows], [*range(9),90])
        for r in rows:
            self.assertAlmostEqual(r["deg"][1], angle(sample(track, r["frame"])[1]), places=5)

    def test_no_silent_position_loss(self):
        for track in (None, [], actor(motion(0,1))[3]["頭"]):
            with self.assertRaises(ValueError):
                editable_rotations(track)
        with self.assertRaises(ValueError):
            editable_rotations(actor(motion())[3]["頭"], limit_frame=89)

    def test_explicit_zero_key(self):
        plan = {"chains":[{"bones":["髪2"]}],"overrides":{"髪2":[key(0),key(8)]}}
        out, report = bake(read_pmx(pmx_bytes()), plan, physics_off=True)
        self.assertEqual([f for f, *_ in actor(out)[3]["髪2"]], [0,8])
        self.assertIn("回零", str(report))


class RigTests(unittest.TestCase):
    def test_real_sections_and_all_weight_formats(self):
        for e in ("utf-8","utf-16-le"):
            for bi in (1,2,4):
                for v in (2.,2.1):
                    with self.subTest(encoding=e, bi=bi, version=v):
                        info = read_pmx(pmx_bytes(version=v, encoding=e, bi=bi))
                        report, plan = inspect(info)
                        self.assertEqual((report["chains"], report["bones"],report["dynamic_bones"]),(1,2,2))
                        self.assertEqual(report["groups"][0]["weighted_counts"], [3,3] if v==2 else [4,4])
                        self.assertEqual(plan["chains"][0]["bones"], ["髪1","髪2"])
                        self.assertEqual(info["rig"][3]["tail"],(0,-1,0))
                        self.assertEqual(info["joints"],1)
                        self.assertEqual(info["unread_bytes"],0)

    def test_invalid_parent_cycle_vertex_and_boundaries(self):
        for raw in (pmx_bytes(parent=3), pmx_bytes(parent=-2), pmx_bytes(owner=100), pmx_bytes()[:-8]):
            with self.assertRaises(ValueError):
                read_pmx(raw)

    def test_invalid_hierarchy_and_missing_tail_block_follow(self):
        for data in (pmx_bytes(parent=2),pmx_bytes(parent=99),pmx_bytes()[:-4],pmx_bytes()[:-8]):
            with self.assertRaises(ValueError):
                read_pmx(data)
        info=read_pmx(pmx_bytes(parent=4))
        self.assertEqual(ancestry(info["rig"],2),[0,1,4,2])

    def test_auto_ignores_accessories_and_unweighted_leaves(self):
        rig = read_pmx(pmx_bytes())["rig"]
        rig[3].update(vertices=0,rigid=[])
        rig[4].update(vertices=2)
        self.assertEqual(auto_plan(rig)[0]["chains"][0]["bones"],["髪1"])
        rig[2]["vertices"]=0
        plan, skipped=auto_plan(rig)
        self.assertFalse(plan["chains"])
        self.assertTrue(skipped)

    def test_branch_and_duplicate_fail_closed(self):
        rig = read_pmx(pmx_bytes())["rig"]
        rig.append(dict(rig[3],name="髪分岐"))
        self.assertIn("分叉",auto_plan(rig)[1][0][1])
        rig.pop()
        rig[4].update(name=rig[2]["name"])
        self.assertIn("不唯一",auto_plan(rig)[1][0][1])

    def test_non_topological_order(self):
        rig = read_pmx(pmx_bytes())["rig"]
        rig[2],rig[3] = rig[3],rig[2]
        rig[2]["parent"]=3
        self.assertEqual(ancestry(rig,2), [0,1,3,2])
        self.assertEqual(auto_plan(rig)[0]["chains"][0]["bones"], ["髪1","髪2"])
        self.assertEqual(fk(rig,[0,1,3,2],{},0)[2][0],rig[2]["pos"])

    def test_reject_unsafe_names_and_flags(self):
        rig = read_pmx(pmx_bytes())["rig"]
        for name in ("髪"*8,"hair😀","髪\0"):
            rig[2]["name"] = name
            with self.assertRaisesRegex(ValueError, "CP932"):
                resolve(rig,dict(chains=[dict(bones=[name])]))
        rig[2]["name"]="髪1"
        for flags in (0,0x22,0x102,0x202,0x402):
            rig[2]["flags"]=flags
            with self.assertRaises(ValueError):
                resolve(rig,dict(chains=[dict(bones=["髪1"])]))

    def test_plan_rejects_bad_paths_unknown_fields_and_invalid_numbers(self):
        rig = read_pmx(pmx_bytes())["rig"]
        for chain in [dict(bones=names) for names in (["髪2","髪1"],["髪1","髪1"],["頭"],["全ての親"],["absent"],[])] + [
                dict(bones=["髪1"],lag=1), dict(bones=["髪1"],profile="other"),
                dict(bones=["髪1"],damping=0), dict(bones=["髪1"],strength=float("inf"))]:
            with self.assertRaises(ValueError):
                resolve(rig,dict(chains=[chain]))
        for plan in (dict(chains=[dict(bones=["髪1"]),dict(bones=["髪2"])]),
                     dict(chains=[dict(bones=["髪1"])],overrides={"髪2":[key(7)]}),
                     dict(chains=[dict(bones=["髪1"])],overrides={"髪1":[]})):
            with self.assertRaises(ValueError):
                resolve(rig,plan)

    def test_follow_changes_only_chosen_mode_bytes(self):
        raw=pmx_bytes()
        info = read_pmx(raw)
        chains=resolve(info["rig"],inspect(info)[1])[0]
        out, report=follow_copy(raw,info,chains)
        self.assertEqual(report["changed_bodies"],2)
        self.assertEqual([i for i,(a,b) in enumerate(zip(raw,out)) if a!=b],
                         [info["rig"][j]["rigid"][0][1] for j in (2,3)])
        self.assertEqual(len(out),len(raw))
        self.assertEqual(report["after"],{"0":3,"1":1,"2":1})
        self.assertFalse(inspect(read_pmx(out))[0]["dynamic_bones"])
        with self.assertRaises(ValueError):
            follow_copy(out,read_pmx(out),chains)
        with self.assertRaises(ValueError):
            follow_copy(raw+b"?",read_pmx(raw+b"?"),chains)


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.info=read_pmx(pmx_bytes())
        self.plan=inspect(self.info)[1]

    def make(self, plan=None, body=None, **options):
        return bake(self.info, plan or self.plan, body, physics_off=True, **options)

    def test_conflicting_physics_and_no_motion(self):
        with self.assertRaisesRegex(ValueError, "刚体"):
            bake(self.info,self.plan,motion())
        for data in (None,motion(0),compile_plan(dict(bones=[{"name":"other","frame":3}]))):
            with self.assertRaises(ValueError):
                self.make(body=data)

    def test_compound_rotations_match_successive_vector_rotations(self):
        p,q = quat((.31,.27,-.52)),quat((-.93,.8,.62))
        self.assertLess(angle(mul(inv(p), p)),1e-10)
        for v in ((1,0,0),(0,1,0),(0,0,1)):
            for x,y in zip(rotate(mul(p,q),v),rotate(p,rotate(q,v))):
                self.assertAlmostEqual(x,y,places=12)

    def test_turn_lag_and_settle(self):
        data, report=self.make(body=motion(48), tolerance=0)
        tracks=actor(data)[3]
        self.assertEqual(set(tracks),{"髪1","髪2"})
        self.assertEqual(report["hair_keys"],182)
        self.assertGreater(report["max_joint_deg"],2.)
        self.assertLess(report["final_joint_deg"],.02)
        self.assertLess(log_rotation(tracks["髪1"][3][2])[1],0)
        self.assertGreater(max(angle(r[2]) for r in tracks["髪2"]),
                           max(angle(r[2]) for r in tracks["髪1"]))
        self.assertEqual(self.make(body=motion(48), tolerance=0)[0],data)

    def test_root_translation_opposes_motion_then_swings_back(self):
        data, _=self.make(body=motion(0,2.), tolerance=0)
        z=[log_rotation(row[2])[2] for row in actor(data)[3]["髪2"]]
        self.assertLess(min(z[2:9]),0)
        self.assertGreater(max(z[10:40]),0)

    def test_curve_order_and_destination_interpolation(self):
        values = {"x":[1,2,3,4],"y":[5,6,7,8],"z":[9,10,11,12],"r":[80,1,120,100]}
        data=compile_plan({"bones":[{"name":"頭","frame":0},
                        {"name":"頭","frame":10,"pos":[1,2,3],"quat":list(quat((0,1,0))),
                         "curve":values}]})
        track=actor(data)[3]["頭"]
        self.assertEqual(track[1][3],tuple(bytes(v) for v in values.values()))
        pos,q=sample(track,5)
        self.assertAlmostEqual(pos[2], 3*ease(.5, values["z"]))
        self.assertAlmostEqual(log_rotation(q)[1],ease(.5,values["r"]),places=6)
        self.assertLess(angle(q),27.)
        self.assertEqual(sample(track,-1),(ZERO,IDENTITY))
        with self.assertRaises(ValueError):
            ease(.5,[1,200,90,90])

    def test_original_headers_records_morphs_and_ik_preserved(self):
        modern=motion()
        legacy=b"Vocaloid Motion Data file".ljust(30,b"\0")+modern[30:40]+modern[50:]
        for raw in (modern,legacy):
            _, start,stop,_=actor(raw)
            out,report=self.make(body=raw,merge=True,settle=12)
            info,a,b,tracks=actor(out)
            self.assertEqual(start,a)
            self.assertEqual(out[:a],raw[:start])
            self.assertEqual(out[a+4:stop],raw[start+4:stop])
            self.assertEqual(out[b:],raw[stop:])
            self.assertEqual(info["last_key"],102)
            self.assertEqual(info["sections"]["display_ik"]["keys"],1)
            self.assertEqual(report["replaced"],[])
            self.assertIn("頭",tracks)

    def test_existing_track_requires_explicit_replacement(self):
        src=motion(extra=[{"name":"髪1","frame":11,"quat":[0,0,1,0]},
                          {"name":"髪飾り","frame":12,"pos":[.5,0,0]}])
        with self.assertRaisesRegex(ValueError,"--replace"):
            self.make(body=src,merge=True)
        out,report=self.make(body=src,merge=True,replace=True)
        self.assertEqual(report["replaced"],["髪1"])
        old=actor(src)[3]
        new=actor(out)[3]
        self.assertNotEqual(old["髪1"],new["髪1"])
        self.assertEqual(old["髪飾り"],new["髪飾り"])
        self.assertEqual(old["頭"],new["頭"])

    def test_no_manual_track_reduction_or_automatic_blending_on_override(self):
        self.plan["overrides"]={"髪2":[key(0),key(9,22),key(10,22),key(20)]}
        out,report=self.make(body=motion(),tolerance=1)
        track=actor(out)[3]["髪2"]
        self.assertEqual(report["manual_tracks"],["髪2"])
        self.assertEqual([v[0] for v in track],[0,9,10,20])
        self.assertAlmostEqual(angle(track[1][2]),22.,places=5)
        self.assertAlmostEqual(angle(sample(track,4.5)[1]),11.,places=5)
        self.assertAlmostEqual(angle(sample(track,55)[1]),0.)

    def test_global_plus_local_bend_delay_and_clamp(self):
        self.plan["keys"]=[key(0),key(10,12),key(20)]
        self.plan["chains"][0].update(keys=[key(0),key(10,8),key(20)],
                                      limit_deg=15, delay=4)
        data,report=self.make(strength=0,settle=4,tolerance=0)
        tracks=actor(data)[3]
        self.assertEqual(report["signals"][0]["signal_peak_deg"],15)
        self.assertAlmostEqual(sum(angle(tracks[name][f][2]) for name,f in [("髪1",10),("髪2",14)]),15,places=5)
        self.assertGreater(angle(tracks["髪2"][14][2]),angle(tracks["髪2"][10][2]))
        self.assertEqual(tracks["髪2"][4][2],IDENTITY)
        self.assertEqual(report["last_key"],24)
        self.assertEqual(report["final_joint_deg"],0)

    def test_manual_interpolation_and_validation(self):
        track=keys([key(1),key(11,8)])
        for f,expected in ((0,0),(3.5,1.25),(6,4),(11,8),(50,8)):
            self.assertAlmostEqual(math.degrees(manual(track,f)[2]),expected)
        for values in ([key(2),key(2)],[key(1),key(0)],[key(-1)],[key(1.5)],[key(1,181)],
                       [key(1,float("nan"))], [dict(frame=2,deg=[1,2])]):
            with self.assertRaises(ValueError):
                keys(values)

    def test_reduction_error_bound_at_each_source_frame(self):
        dense=actor(self.make(body=motion(),tolerance=0)[0])[3]
        sparse=actor(self.make(body=motion(),tolerance=.08)[0])[3]
        for name in dense:
            self.assertLess(len(sparse[name]),len(dense[name]))
            for f,_,q,_ in dense[name]:
                error=angle(mul(inv(q),sample(sparse[name],f)[1]))
                self.assertLessEqual(error,.08001)
        series=[quat((.13*math.sin(i*.041), 0., .24*math.cos(i*.076))) for i in range(227)]
        kept=reduce_keys(series,.07)
        self.assertEqual((kept[0][0],kept[-1][0]),(0,226))

    def test_invalid_data_and_expansion_limit(self):
        raw=motion()
        bad=bytearray(raw)
        bad[54+111+15:54+111+19]=bytes(4)
        for value in (raw+b"?", raw[:-2], bad, compile_plan({"lights":[dict(frame=0,rgb=[1,1,1],direction=[0,-1,0])]})):
            with self.assertRaises(ValueError):
                actor(value)
        with self.assertRaises(ValueError):
            self.make(body=motion(),settle=301)
        with self.assertRaises(ValueError):
            self.make(body=motion(),tolerance=-1)
        self.plan["keys"]=[key(300001,3)]
        with self.assertRaisesRegex(ValueError,"分段"):
            self.make()

    def test_alias_controlled_bone_direct_override_without_body(self):
        self.plan={"chains":[{"bones":["髪2"]}],"overrides":{"髪2":[key(0),key(12,-32),key(28)]}}
        out,report=self.make()
        self.assertEqual(report["hair_keys"],3)
        self.assertAlmostEqual(math.degrees(log_rotation(actor(out)[3]["髪2"][1][2])[2]),-32.,places=5)
        with self.assertRaises(ValueError):
            self.make(merge=True)


class CliTests(unittest.TestCase):
    def invoke(self,*args,ok=True):
        out,err=StringIO(),StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            result=main([str(a) for a in args])
        self.assertEqual(result,0 if ok else 2, (out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue()) if ok else err.getvalue()

    def test_translation_loss_preview_and_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            mdl,body,out,plan=[Path(tmp)/n for n in ("a.pmx","b.vmd","c.vmd","p.json")]
            mdl.write_bytes(pmx_bytes())
            raw=motion(extra=[dict(name="髪1",frame=f,pos=[v,0,0]) for f,v in [(8,1),(9,0),(10,-.1)]]+
                             [dict(name="髪2",frame=9,pos=[0,0,1])])
            body.write_bytes(raw)
            cmd=["bake",mdl,body,"--physics-off","--replace","-o",out]
            self.assertEqual(self.invoke(*cmd,"--dry-run")["translation_loss"],[])
            preview=self.invoke(*cmd,"--merge","--dry-run")
            self.assertFalse(out.exists())
            self.assertEqual(preview["translation_loss"],[dict(bone="髪1",count=2,frames=[8,10]),
                                                         dict(bone="髪2",count=1,frames=[9])])
            self.assertTrue(any("位移" in x for x in preview["warnings"]))
            plan.write_text('{"chains":[],"chains":[]}',encoding="utf-8")
            self.assertIn("Duplicate",self.invoke(*cmd,"--merge","--plan",plan,ok=False))
            self.assertFalse(out.exists())
            self.assertEqual(preview["translation_loss"],self.invoke(*cmd,"--merge")["translation_loss"])
            self.assertEqual(body.read_bytes(),raw)
            self.assertFalse(any(any(p) for _,p,_,_ in actor(out.read_bytes())[3]["髪1"]))

    def test_inspect_follow_and_bake_new_paths_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            mdl, body, plan, new, out=[root/p for p in ("源模型.pmx","动作.vmd","方案.json","副本.pmx","发丝.vmd")]
            mdl.write_bytes(pmx_bytes())
            body.write_bytes(motion())
            self.assertEqual(self.invoke("inspect",mdl,"--plan",plan)["bones"],2)
            original=plan.read_bytes()
            self.invoke("inspect",mdl,"--plan",plan,ok=False)
            self.assertEqual(plan.read_bytes(),original)
            self.assertEqual(self.invoke("follow",mdl,"--plan",plan,"--dry-run")["changed_bodies"],2)
            self.invoke("follow",mdl,"-o",mdl,ok=False)
            (root/"away").mkdir()
            self.invoke("follow",mdl,"-o",root/"away"/"copy.pmx",ok=False)
            self.invoke("follow",mdl,"-o",new)
            self.invoke("bake",mdl,body,"--plan",plan,"-o",out,ok=False)
            self.assertTrue(self.invoke("bake",mdl,body,"--physics-off","--dry-run","-o",out)["dry_run"])
            self.assertFalse(out.exists())
            self.assertEqual(self.invoke("bake",new,body,"--plan",plan,"--merge","-o",out)["mode"],"merged")
            result=out.read_bytes()
            self.invoke("bake",new,body,"-o",out,ok=False)
            self.invoke("bake",new,body,"-o",body,ok=False)
            self.assertEqual(out.read_bytes(),result)
            self.assertEqual(mdl.read_bytes(),pmx_bytes())
            self.assertEqual(body.read_bytes(),motion())


class NaturalHairTests(unittest.TestCase):
    def setUp(self):
        self.info = read_pmx(pmx_bytes())
        self.plan_v1 = inspect(self.info)[1]
        self.plan_v2 = inspect(self.info, natural=True)[1]

    def test_natural_plan_validation_and_bounds(self):
        rig = self.info["rig"]
        chains, _, _ = resolve(rig, self.plan_v2)
        self.assertGreater(chains[0]["gravity"], 0)
        self.assertGreater(chains[0]["coupling"], 0)
        for bad in (dict(bones=["髪1"], gravity=-0.1), dict(bones=["髪1"], gravity=2.0),
                    dict(bones=["髪1"], coupling=1.5), dict(bones=["髪1"], flare=-1),
                    dict(bones=["髪1"], drag=3.0), dict(bones=["髪1"], collide=1.2)):
            with self.assertRaises(ValueError):
                resolve(rig, dict(chains=[bad]))

    def test_gravity_drape_under_held_head_tilt_with_zero_rest_drift(self):
        q_tilt = list(quat((0, 0, math.radians(32))))
        tilt = bytes(compile_plan({
            "target": "Test",
            "bones": [{"name": "頭", "frame": 0},
                      {"name": "頭", "frame": 10, "quat": q_tilt},
                      {"name": "頭", "frame": 80, "quat": q_tilt}],
        }))
        out1, r1 = bake(self.info, self.plan_v1, tilt, physics_off=True, tolerance=0)
        out2, r2 = bake(self.info, self.plan_v2, tilt, physics_off=True, tolerance=0)
        self.assertEqual(r1["solver"], "classic")
        self.assertEqual(r2["solver"], "coupled-chain")
        t1, t2 = actor(out1)[3], actor(out2)[3]
        # Frame 0 must preserve exact bind pose (zero drift).
        self.assertAlmostEqual(angle(t2["髪1"][0][2]), 0.0, places=6)
        self.assertAlmostEqual(angle(t2["髪2"][0][2]), 0.0, places=6)
        # At frame 75 (held 32deg Z tilt), v1 decays to ~0 while v2 hangs toward vertical (-Z).
        v1_z = sum(math.degrees(log_rotation(t1[b][75][2])[2]) for b in ("髪1", "髪2"))
        v2_z = sum(math.degrees(log_rotation(t2[b][75][2])[2]) for b in ("髪1", "髪2"))
        self.assertLess(abs(v1_z), 0.1)
        self.assertLess(v2_z, -5.0)
        self.assertGreater(v2_z, -33.0)

    def test_natural_turn_is_deterministic_and_settles(self):
        out_a, rep_a = bake(self.info, self.plan_v2, motion(48), physics_off=True, tolerance=0)
        out_b, _ = bake(self.info, self.plan_v2, motion(48), physics_off=True, tolerance=0)
        self.assertEqual(out_a, out_b)
        self.assertGreater(rep_a["max_joint_deg"], 1.5)
        self.assertLess(rep_a["final_joint_deg"], 0.1)

    def test_cli_natural_flag(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mdl, body, plan, out = [root/p for p in ("m.pmx", "b.vmd", "p.json", "h.vmd")]
            mdl.write_bytes(pmx_bytes())
            body.write_bytes(motion(45))
            out_buf, err_buf = StringIO(), StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = main(["inspect", str(mdl), "--natural", "--plan", str(plan)])
            self.assertEqual(rc, 0, err_buf.getvalue())
            loaded = json.loads(plan.read_text("utf-8"))
            self.assertIn("gravity", loaded["chains"][0])
            out_buf, err_buf = StringIO(), StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = main(["bake", str(mdl), str(body), "--natural", "--physics-off", "-o", str(out)])
            self.assertEqual(rc, 0, err_buf.getvalue())
            rep = json.loads(out_buf.getvalue())
            self.assertEqual(rep["solver"], "coupled-chain")

    def test_colliders_find_head_across_intermediate_hair_parent(self):
        from hair_motion import build_colliders
        rig = [
            {"name": "全ての親", "english": "root", "pos": (0, 0, 0), "parent": -1, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 1, 0)},
            {"name": "上半身2", "english": "upper2", "pos": (0, 6, 0), "parent": 0, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 2, 0)},
            {"name": "首", "english": "neck", "pos": (0, 8.5, 0), "parent": 1, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 1.5, 0)},
            {"name": "頭", "english": "head", "pos": (0, 10, 0), "parent": 2, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 2, 0)},
            {"name": "ツインテ親", "english": "twin_root", "pos": (1.2, 11.5, 0.4), "parent": 3, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, -1, 0)},
            {"name": "髪1", "english": "hair1", "pos": (1.3, 11.0, 0.4), "parent": 4, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)},
            {"name": "髪2", "english": "hair2", "pos": (1.4, 9.0, 0.4), "parent": 5, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)},
        ]
        chains = [{"ids": [5, 6], "profile": "long"}]
        cols = build_colliders(rig, chains)
        self.assertEqual([c["bone"] for c in cols], [3, 2, 1])
        self.assertEqual([c["kind"] for c in cols], ["head", "neck", "torso"])

    def test_one_sided_and_degenerate_hairstyle_colliders(self):
        from hair_motion import build_colliders
        base = [
            {"name": "全ての親", "english": "root", "pos": (0, 0, 0), "parent": -1, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 1, 0)},
            {"name": "頭", "english": "head", "pos": (0, 10, 0), "parent": 0, "flags": 2, "vertices": 0, "rigid": [], "tail": (0, 2, 0)},
        ]
        # 1. Back ponytail only (Z-only offset): rx must not collapse.
        rig_z = [*base,
                 {"name": "ポニテ1", "english": "pony1", "pos": (0.0, 11.5, 1.4), "parent": 1, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)},
                 {"name": "ポニテ2", "english": "pony2", "pos": (0.0, 10.0, 1.5), "parent": 2, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)}]
        rx, ry, rz = build_colliders(rig_z, [{"ids": [2, 3], "profile": "long"}])[0]["radii"]
        self.assertTrue(all(math.isfinite(r) and r > 0 for r in (rx, ry, rz)))
        self.assertGreaterEqual(rx, min(ry, rz) * 0.65 - 1e-9)
        self.assertGreater(rx, 0.5)
        # 2. Purely lateral side strands (X-only offset): rz must not collapse.
        rig_x = [*base,
                 {"name": "横髪1", "english": "side1", "pos": (1.4, 11.5, 0.0), "parent": 1, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)},
                 {"name": "横髪2", "english": "side2", "pos": (1.5, 10.0, 0.0), "parent": 2, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, -1, 0)}]
        rx2, ry2, rz2 = build_colliders(rig_x, [{"ids": [2, 3], "profile": "side"}])[0]["radii"]
        self.assertTrue(all(math.isfinite(r) and r > 0 for r in (rx2, ry2, rz2)))
        self.assertGreaterEqual(rz2, min(ry2, rx2) * 0.65 - 1e-9)
        self.assertGreater(rz2, 0.5)
        # 3. All-tuft hair (no non-tuft envelope samples): fallback radii must be finite and positive.
        rig_t = [*base,
                 {"name": "呆毛1", "english": "tuft1", "pos": (0.0, 12.0, 0.0), "parent": 1, "flags": 2, "vertices": 3, "rigid": [], "tail": (0, 1, 0)}]
        radii_t = build_colliders(rig_t, [{"ids": [2], "profile": "tuft"}])[0]["radii"]
        self.assertTrue(all(math.isfinite(r) and r > 0.3 for r in radii_t))

    def test_gravity_droops_all_orientations_symmetrically_and_fades_at_inversion(self):
        from hair_rig import apply_natural_preset

        def endpoint_delta_y(axis_deg, tilt_deg, profile, gravity=None, use_preset=True):
            info = read_pmx(pmx_bytes())
            rig = info["rig"]
            rad = math.radians
            u = (math.cos(rad(axis_deg)), math.sin(rad(axis_deg)), 0.0)
            rig[2]["pos"] = (0.0, 11.5, 0.0)
            rig[3]["pos"] = (u[0], 11.5 + u[1], 0.0)
            rig[2]["tail"] = u
            rig[3]["tail"] = u
            q_tilt = list(quat((0, 0, rad(tilt_deg))))
            mot = bytes(compile_plan({
                "target": "Test",
                "bones": [{"name": "頭", "frame": 0},
                          {"name": "頭", "frame": 10, "quat": q_tilt},
                          {"name": "頭", "frame": 180, "quat": q_tilt}],
            }))
            if use_preset:
                row = {"bones": ["髪1", "髪2"], "profile": profile}
                if gravity is not None:
                    row["gravity"] = gravity
                plan = apply_natural_preset({"chains": [row]})
            else:
                plan = {"chains": [{"bones": ["髪1", "髪2"], "profile": profile, "strength": 0.0,
                                    "gravity": gravity, "coupling": 0.0, "flare": 0.0, "drag": 0.0, "collide": 0.0}]}
            try:
                out, rep = bake(info, plan, mot, physics_off=True, tolerance=0)
            except ValueError as e:
                if "没有产生可见的发骨旋转" in str(e):
                    return 0.0, 0.0
                raise
            tr = actor(out)[3]
            self.assertAlmostEqual(angle(tr["髪1"][0][2]), 0.0, places=6)
            z1 = log_rotation(tr["髪1"][180][2])[2]
            z2 = log_rotation(tr["髪2"][180][2])[2]
            s = rad(axis_deg + tilt_deg) + z1
            y1 = math.sin(s) + math.sin(s + z2)
            y0 = 2.0 * math.sin(rad(axis_deg + tilt_deg))
            return y1 - y0, rep["max_joint_deg"]

        # Under full natural presets (gravity ON vs gravity=0), every orientation must droop downward (dY < 0)
        # and left-right mirrors must match symmetrically.
        mirror_pairs = [
            ((0, 32, "side"), (180, -32, "side")),
            ((0, -32, "side"), (180, 32, "side")),
            ((-10, 32, "side"), (-170, -32, "side")),
            ((-45, 32, "side"), (-135, -32, "side")),
            ((45, 32, "side"), (135, -32, "side")),
        ]
        for left, right in mirror_pairs:
            dy_l_on, _ = endpoint_delta_y(*left, gravity=None, use_preset=True)
            dy_l_off, _ = endpoint_delta_y(*left, gravity=0.0, use_preset=True)
            dy_r_on, _ = endpoint_delta_y(*right, gravity=None, use_preset=True)
            dy_r_off, _ = endpoint_delta_y(*right, gravity=0.0, use_preset=True)
            ch_l = dy_l_on - dy_l_off
            ch_r = dy_r_on - dy_r_off
            self.assertLess(ch_l, -0.02, f"left {left} lifted upward: {ch_l}")
            self.assertLess(ch_r, -0.02, f"right {right} lifted upward: {ch_r}")
            self.assertAlmostEqual(ch_l, ch_r, places=4)

        # Hanging (-90) and upward tuft (+90) must both droop downward under gravity.
        for axis_deg, profile in ((-90, "side"), (90, "tuft")):
            dy_on, _ = endpoint_delta_y(axis_deg, 32, profile, gravity=None, use_preset=True)
            dy_off, _ = endpoint_delta_y(axis_deg, 32, profile, gravity=0.0, use_preset=True)
            self.assertLess(dy_on - dy_off, -0.03)

        # Isolated gravity: zero at upright (0 deg), smooth fade approaching 180 deg, finite & zero at 180 deg.
        dy0, _ = endpoint_delta_y(-90, 0, "tuft", gravity=0.6, use_preset=False)
        self.assertAlmostEqual(dy0, 0.0, places=6)
        dy150, max150 = endpoint_delta_y(-90, 150, "tuft", gravity=0.6, use_preset=False)
        dy179, max179 = endpoint_delta_y(-90, 179, "tuft", gravity=0.6, use_preset=False)
        dy180_dn, max180_dn = endpoint_delta_y(-90, 180, "tuft", gravity=0.6, use_preset=False)
        dy180_up, max180_up = endpoint_delta_y(90, 180, "tuft", gravity=0.6, use_preset=False)
        self.assertLess(dy150, -0.1)
        self.assertLess(dy179, 0.0)
        self.assertLess(abs(dy179), abs(dy150) * 0.05)
        self.assertAlmostEqual(dy180_dn, 0.0, places=5)
        self.assertAlmostEqual(dy180_up, 0.0, places=5)
        self.assertTrue(all(math.isfinite(m) for m in (max150, max179, max180_dn, max180_up)))


if __name__ == "__main__":
    unittest.main()
