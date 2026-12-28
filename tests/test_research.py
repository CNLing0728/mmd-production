"""Tests for region filters, sampling and evidence navigation."""
import json
from pathlib import Path
import re
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import numpy as np
except ImportError:
    np = None
else:
    from blender_surface_audit import selection, inspect, stats


class ResearchTests(unittest.TestCase):
    def timing_cases(self):
        page=(ROOT/'examples/cloth-timing.html').read_text('utf-8')
        data=json.loads(re.search(r'id="samples">([^<]+)</script>',page)[1])
        self.assertEqual(len(data),46)
        return {(a,d):r for a,d,r in data}

    def test_offline_timing_grid(self):
        data=self.timing_cases()
        self.assertEqual(set(data),{(0,0)}|{(a,d) for a in range(8,17) for d in range(-2,3)})
        for pair,rows in data.items():
            with self.subTest(pair=pair):
                self.assertEqual(len(rows),305)
                self.assertTrue(all((g is None or 0<=g<=15) and p>=0 and h>=0 and rest==0
                                    for g,p,h,rest in rows))
        self.assertEqual(sum(bool(r[2]) for r in data[0,0]),37)
        self.assertTrue(all(r[1]==0 for r in data[0,0]))

    def test_sampling_can_change_a_clearance_decision(self):
        study=self.timing_cases()[16,0]
        def minimum(step):
            return min((r[0],83+i/8) for i,r in enumerate(study) if r[0] is not None and i%step==0)
        self.assertEqual(minimum(2),(10.151414,97.25))
        self.assertEqual(minimum(1),(9.996247,97.375))
        self.assertTrue(minimum(1)[0]<10<minimum(2)[0])

    def test_timing_slack_changes_the_choice(self):
        data=self.timing_cases()
        for slack,count,choice in [(0,36,(9,0)),(1,20,(9,1)),(2,5,(12,0))]:
            options=[]
            for angle in range(8,17):
                for delay in range(-2+slack,3-slack):
                    scenario=[r for d in range(delay-slack,delay+slack+1) for r in data[angle,d]]
                    if all((r[0] is None or r[0]>=2) and not any(r[2:]) for r in scenario):
                        options.append((max(r[1] for r in scenario),angle,delay))
            self.assertEqual(len(options),count)
            self.assertEqual(min(options)[1:],choice)
        self.require_notes("cloth-keys","2.762 mm","VMD 91、98、105、113","9.996247 mm")

    def test_all_subjects_are_linked(self):
        md = (ROOT / "SKILL.md").read_text("utf8")
        subjects = list((ROOT/"references").glob("theory-*.md"))
        self.assertEqual(len(subjects), 10)
        for path in subjects:
            self.assertIn("references/" + path.name, md)
        self.assertIn("references/surface-audit.md", md)
        self.assertIn("templates/research-note.md", md)

    def test_all_sources_cited_in_text(self):
        refs = ROOT/"references"
        bibliography = (refs/"theory-sources.md").read_text("utf8")
        urls = re.findall(r'\*\*R(\d\d)\*\*[^\n]+\n\[[^\]]+\]\((https://[^)]+)\)', bibliography)
        self.assertEqual(len(urls), 55)
        self.assertEqual(len(set(u for n,u in urls)), 55)
        self.assertEqual([n for n,_ in urls], [f"{i:02d}" for i in range(1,56)])
        text = "".join(p.read_text("utf8") for p in refs.glob("theory-*.md") if p.name!="theory-sources.md")
        self.assertEqual(set(re.findall(r'\[R(\d\d)\]\((https://[^)]+)\)',text)), set(urls))
        self.assertNotRegex(text, r'\[\[\w+\]\]|\{\d+(?:,\d+)*\}')

    def test_vector_assets_are_local_and_accessible(self):
        assets = list((ROOT/"assets/research").glob("*.svg"))
        self.assertEqual(len(assets), 13)
        ns = "{http://www.w3.org/2000/svg}"
        for path in assets:
            root = ET.parse(path).getroot()
            self.assertEqual(root.tag, ns+"svg")
            self.assertTrue(root.findtext(ns+"title"))
            self.assertTrue(root.findtext(ns+"desc"))
            for e in root.iter():
                self.assertNotIn(e.tag, (ns+'script', ns+'image', ns+'foreignObject'))
                self.assertFalse(any(k.endswith('href') or k.startswith('on') for k in e.attrib))

    def require_notes(self, name, *terms):
        page = (ROOT/"references"/(name+".md")).read_text("utf8")
        for term in terms:
            self.assertIn(term, page, name)

    def test_explanation_is_a_complete_route(self):
        md = (ROOT/"SKILL.md").read_text("utf8")
        self.assertLess(md.index("只要知识时不启动制片"), md.index("实际制作时"))
        self.require_notes("theory-map", "理论路线与分层排障", "同一处穿模", "新模型复验清单", "假设")
        self.assertNotRegex(md, r"(?:必须|一律)先(?:出片|渲染|下载)")

    def test_limb_and_moving_reference_limits(self):
        self.require_notes("theory-motion", "换支点就重新计量", "19.27 mm", "0.57 mm", "三点屈膝角",
                           "72.49°", "69.23°", "不能直接把人体研究",
                           "在道具坐标中", "尚未在用户的游戏工程上实测")
        self.require_notes("advanced-engines-web", "平台世界矩阵的逆变换", "只减平移会误判",
                           "根位移", "重定向姿态", "控制器", "upperChest 依赖 chest")
        self.require_notes("motion-direction", "提跟后改查前掌", "特写可以完全静止")

    def test_face_and_audio_measure_different_things(self):
        self.require_notes("theory-face", "384 个顶点", "16.32 mm", "32.64 mm", "眼睑间距",
                           "不能规定眼睛永远领先固定帧数", "没有对应对白")
        self.require_notes("motion-direction", "无声画面无法验证同步", "不眨眼", "闭唇")
        self.require_notes("theory-render", "采样上限无法修复", "没发现左袖带相交")

    def test_cloth_kinematics_and_measurement_limits(self):
        self.require_notes("theory-cloth", "空骨没有有效影响时", "手先碰布", "掌心局部坐标", "双重控制")
        self.require_notes("cloth-keys", "--dry-run", "--replace", "无法替你修改物理", "每帧都须有原键")
        self.require_notes("theory-evidence", "上界", "第 106.25 帧", "2.62 mm", "1.94 mm")

    def test_reduction_and_filtering_are_not_interchangeable(self):
        self.require_notes("vmd", "--decimate 0", "--alpha 1", "--rotation-deg", "--only-bone",
                           "--dry-run", "平滑后的键", "世界坐标", "自定义补间")
        self.require_notes("theory-filter", "原键时刻", "57.14 mm", "0.11 mm", "0.432",
                           "16,664", "5,320", "单模型", "无法归因于单一参数")
        self.require_notes("advanced-ai-restyle", "稀疏键间隔不同", "0 关闭减键", "--only-bone")

    def test_cross_readings_use_existing_source_numbers(self):
        text = (ROOT/"references"/"reading-guide.md").read_text("utf8")
        self.assertEqual(re.findall(r"^## (0[1-7])",text,re.M),[f"{i:02d}" for i in range(1,8)])
        self.assertIn("references/reading-guide.md",(ROOT/"SKILL.md").read_text("utf8"))
        bib = (ROOT/"references"/"theory-sources.md").read_text("utf8")
        urls = dict(re.findall(r'\*\*R(\d\d)\*\*[^\n]+\n\[[^\]]+\]\((https://[^)]+)\)',bib))
        cited = re.findall(r'\[[^\]]*R(\d\d)[^\]]*\]\((https://[^)]+)\)',text)
        self.assertEqual(len(cited),text.count("](https://"))
        self.assertGreaterEqual(len(set(n for n,_ in cited)),12)
        for n,url in cited:
            expected = urls[n]
            if n=="17":
                expected = expected.removesuffix("html")+"pdf#page=2"
            self.assertEqual(url,expected)

    def test_step_reference_route(self):
        self.require_notes("theory-step", "鞋底中段", "抓点", "肩腕", "没有下楼实测",
                           "66.29", "156.54", "320.16", "555.43", "step-and-lift.html")
        data=(ROOT/"examples/step-and-lift.html").read_text("utf8")
        self.assertNotIn("<script src=",data)
        self.assertIn("未采集角色下楼数据",data)
        self.assertIn("references/theory-step.md",(ROOT/"SKILL.md").read_text("utf8"))
        guide=(ROOT/"references/reading-guide.md").read_text("utf8")
        self.assertTrue(all("R"+str(i) in guide for i in range(51,56)))

    def test_foot_edge_not_just_endpoints(self):
        import math
        a=(-55,37)
        b=(149,-48)
        v=(204,-85)
        self.assertEqual(math.hypot(*v),221)
        d=abs(a[0]*b[1]-b[0]*a[1])/math.hypot(*v)
        self.assertEqual(d,13)
        self.assertEqual([round(math.hypot(*p),2) for p in (a,b)],[66.29,156.54])
        self.assertAlmostEqual(a[0]+65/221*v[0],5)
        self.assertAlmostEqual(a[1]+65/221*v[1],12)

    def test_grasp_angular_and_length_limits_are_independent(self):
        import math
        for x,y,goal in [(210,200,(522.02,290.,223)),(250,200,(537.12,320.16,223)),
                         (160,250,(555.43,296.82,134))]:
            d=math.dist((0,370),(x-30,80-y))
            c=math.hypot(x,y)
            ok=[t for t in range(80,341) if 50 <= math.dist((0,370),(t-30,80-y)) <= 550 and math.hypot(t,y)<=300]
            self.assertEqual((round(d,2),round(c,2),max(ok)),goal)

    def test_moving_contact_template_is_explicit(self):
        plan = json.loads((ROOT/"templates/surface-relative.json").read_bytes())
        self.assertEqual(len(plan["relative_contacts"]),4)
        for row in plan["relative_contacts"]:
            self.assertIn(row["region"],plan["regions"])
            self.assertEqual(row["normal"],[0,0,1])
            self.assertEqual(row.get("bone"),"Palm" if row["reference"]=="GripRig" else None)
        self.require_notes("surface-audit","normal_change_mm","relative_contacts","初始间距","不能直接用勾股定理")
        self.require_notes("advanced-engines-web","relative_contacts","平台")

    def test_templates_have_named_regions(self):
        plan = json.loads((ROOT/"templates/surface-map.json").read_bytes())
        for pair in plan["pairs"]:
            self.assertEqual(len(set(pair)),2)
            self.assertTrue(set(pair) <= set(plan["regions"]))
        for row in plan['contacts']:
            self.assertIn(row['region'],plan['regions'])
            self.assertLess(row['start'],row['end'])


class Collection(list):
    def foreach_get(self, field, dst):
        dst[:] = [k for v in self for k in getattr(v,field)]


@unittest.skipUnless(np is not None,"NumPy needed for Blender-style arrays")
class SurfaceTests(unittest.TestCase):
    def setUp(self):
        vertices=Collection(NS(co=pt,groups=[NS(group=0,weight=.6),NS(group=1,weight=.35)] if j<3 else [])
               for j,pt in enumerate([(0,0,0),(1,0,0),(0,1,0),(0,0,1),(0,1,1),(1,0,1)]))
        tri=Collection([NS(vertices=(0,1,2),material_index=0),NS(vertices=(3,4,5),material_index=1)])
        data=NS(vertices=vertices,loop_triangles=tri,polygons=tri,materials=[NS(name='a'),NS(name='b')],
                 calc_loop_triangles=lambda:None)
        self.obj=NS(name='fixture',data=data,vertex_groups={'s':NS(index=0),'t':NS(index=1)})
        self.sc=NS(objects={},unit_settings=NS(scale_length=.5),frame_current=6,frame_subframe=.25)
        def frame_set(f,subframe=0.):
            self.sc.frame_current,self.sc.frame_subframe=f,subframe
        self.sc.frame_set=frame_set
        def evaluated(_):
            world=np.eye(4)
            world[0,3]=self.sc.frame_current*.01
            world[2,3]=-.05
            return NS(data=data,matrix_world=world)
        self.obj.evaluated_get=evaluated
        self.plan={'mesh':'fixture','regions':{'a':{'materials':['a']},'b':{'indices':[3,4,5]}},
                   'pairs':[['a','b']], 'contacts':[dict(region='a',start=1,end=3)]}

    def run_scene(self,plan,trace=None,fail=False,substeps=1,clearance_mm=None):
        class BVHTree:
            @classmethod
            def FromPolygons(cls,points,faces,all_triangles=True):
                return cls()
            def overlap(self,other):
                if fail:raise RuntimeError('simulated query failure')
                return [(0,0),(0,1)]
        modules={'bpy':NS(context=NS(evaluated_depsgraph_get=lambda:None)),
                 'mathutils':NS(),'mathutils.bvhtree':NS(BVHTree=BVHTree)}
        with patch.dict(sys.modules,modules):
            return inspect(self.sc,self.obj,plan,1,3,samples=trace,substeps=substeps,clearance_mm=clearance_mm)

    def test_union_group_weight_and_intersection(self):
        i,faces=selection(self.obj,dict(groups=['s','t'],min_weight=.9,materials=['a']))
        self.assertEqual(i.tolist(),[0,1,2])
        self.assertEqual(faces,[[0,1,2]])
        with self.assertRaises(ValueError):selection(self.obj,dict(groups=['s'],min_weight=.7))

    def test_point_set_and_box_do_not_invent_faces(self):
        i,faces=selection(self.obj,dict(indices=[0,1,2],box=[[0,0,0],[1,0,0]]))
        self.assertEqual(i.tolist(),[0,1])
        self.assertEqual(faces,[])

    def test_local_indices_of_second_region(self):
        i,f=selection(self.obj,dict(materials=['b']))
        self.assertEqual(i.tolist(),[3,4,5])
        self.assertEqual(f,[[0,1,2]])

    def test_bad_regions(self):
        for rule in [{},{'tags':['x']},{'indices':[-1]},{'indices':[6]},{'indices':[True]},
                    {'indices':[0],'min_weight':.1},{'materials':'a'},{'groups':['none']},
                    {'materials':['none']},{'box':[[0,1,0],[1,0,0]]},{'box':[[0,0,0],[1,1,float('nan')]]},
                    {'groups':['s'],'min_weight':0},{'groups':['s'],'min_weight':True}]:
            with self.subTest(rule=rule),self.assertRaises(ValueError):selection(self.obj,rule)

    def test_plan_validation(self):
        for extra in [{'ground_z':float('nan')},{'metres_per_unit':0},{'mesh':'bad'},{'other':3},
                    {'pairs':[['z','b']]},{'pairs':[['a','a']]},{'pairs':[['a','b'],['b','a']]},
                    {'contacts':[dict(region='a',start=1,end=1)]},{'contacts':[dict(region='b',start=1,end=4)]},
                    {'contacts':{}},{'pairs':['ab']},{'regions':{}}]:
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                self.run_scene({**self.plan,**extra})

    def test_invalid_pairs(self):
        for indices in ([0,1],[0,3,4,5]):
            self.plan['regions']['b']['indices']=indices
            with self.assertRaises(ValueError):self.run_scene(self.plan)

    def test_report_with_trace_and_contact_units(self):
        rows=[]
        d=self.run_scene(self.plan,rows)
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[-1],(3,{'a':-2.5,'b':47.5},[2]))
        self.assertEqual(d['pairs'][0]['hit_frames'],[1,2,3])
        self.assertEqual(d['pairs'][0]['peak'],(1,2))
        self.assertAlmostEqual(d['contacts'][0]['worst_point_drift_cm']['max'],1.)
        self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))

    def test_multiple_slots_for_same_material(self):
        self.obj.data.materials[1].name='a'
        indices,faces=selection(self.obj,{'materials':['a']})
        self.assertEqual(indices.tolist(),list(range(6)))
        self.assertEqual(len(faces),2)

    def test_quarter_frame_includes_endpoints_only_once(self):
        rows=[]
        d=self.run_scene(self.plan,rows,substeps=4)
        self.assertEqual(d['substeps'],4)
        self.assertEqual([r[0] for r in rows],[t/4 for t in range(4,13)])
        self.assertEqual(d['pairs'][0]['hit_frames'],[r[0] for r in rows])
        self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))
        self.assertNotIn('substeps',self.run_scene(self.plan))

    def test_foreign_object_and_wrong_type(self):
        self.sc.objects["Empty"]=NS(type='EMPTY')
        for name in ("Missing", "Empty", None, False, " "):
            self.plan["regions"]["b"]["mesh"]=name
            with self.assertRaises(ValueError):
                self.run_scene(self.plan)

    def test_changed_triangulation_with_same_counts(self):
        src=self.obj.evaluated_get
        def changed(graph):
            ev=src(graph)
            ev.data=NS(**vars(ev.data))
            ev.data.loop_triangles=Collection([NS(vertices=(0,2,1)), NS(vertices=(3,4,5))])
            return ev
        self.obj.evaluated_get=changed
        with self.assertRaisesRegex(ValueError,"拓扑"):
            self.run_scene(self.plan)
        self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))

    def test_separate_mesh_and_millimetres(self):
        second=NS(**vars(self.obj))
        second.name='sleeve'
        second.type='MESH'
        self.sc.objects[second.name]=second
        def other(_):
            ev=self.obj.evaluated_get(_)
            ev.matrix_world[2,3]+=.002
            return ev
        second.evaluated_get=other
        self.plan['regions']['b']={'mesh':'sleeve','indices':[0,1,2]}
        rows=[]
        result=self.run_scene(self.plan,rows,clearance_mm=2)
        self.assertEqual(result['regions']['b']['mesh'],'sleeve')
        self.assertEqual(result['pairs'][0]['clearance']['closest']['mm'],1.)
        self.assertEqual(rows[1][-1],[1.])
        result=self.run_scene(self.plan,clearance_mm=.9)
        self.assertEqual(result['pairs'][0]['clearance']['frames'],[])
        self.assertIsNone(result['pairs'][0]['clearance']['closest'])

    def test_moving_reference_cancels_translation_and_reports_peak_vertex(self):
        def ev(_):
            world = np.diag([2.,3.,4.,1.])
            world[0,3] = .01*self.sc.frame_current
            return NS(matrix_world=world)
        self.sc.objects['plate'] = NS(type="EMPTY",evaluated_get=ev)
        rule = dict(region='a',reference='plate',start=1,end=3,normal=[0,0,2])
        plan = {**self.plan,'relative_contacts':[rule]}
        result = self.run_scene(plan,[],substeps=4)
        record = result['relative_contacts'][0]
        self.assertEqual(record['samples'],9)
        # Rigid translation gives the same displacement at every vertex, up to roundoff.
        peak = record['peaks']['world_mm']
        self.assertEqual((peak['mm'],peak['frame']),(10.,3))
        self.assertIn(peak['vertex'],(0,1,2))
        self.assertEqual(record['peaks']['relative_mm']['mm'],0.)
        self.assertEqual(record['peaks']['normal_change_mm']['mm'],0.)
        self.assertEqual(record['peaks']['tangent_mm']['mm'],0.)
        self.assertEqual(len(record['series']),9)
        self.assertNotIn("series",self.run_scene(plan)['relative_contacts'][0])
        self.assertNotIn("relative_contacts",self.run_scene(self.plan))

    def test_moving_reference_detects_only_relative_rotations(self):
        def ev(_):
            a = np.pi/2 if self.sc.frame_current==2 else 0.
            world = np.eye(4)
            world[0,3] = .01*self.sc.frame_current
            world[:2,:2] = [[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]]
            return NS(matrix_world=world)
        self.sc.objects['spin'] = NS(type="EMPTY",evaluated_get=ev)
        rule = dict(region='a',reference='spin',start=1,end=3,normal=[1,0,0])
        d = self.run_scene({**self.plan,'relative_contacts':[rule]},[])
        vals = d['relative_contacts'][0]['peaks']
        self.assertAlmostEqual(vals['relative_mm']['mm'],500*2**.5,places=5)
        self.assertEqual(vals['relative_mm']['frame'],2)
        self.assertIn(vals['relative_mm']['vertex'],(1,2))
        self.assertEqual(vals['normal_change_mm']['mm'],500.)
        self.assertEqual(vals['tangent_mm']['mm'],500.)

    def test_moving_bone_offset_and_no_implied_plane(self):
        def ev(_):
            rig = np.diag([2.,2.,2.,1.])
            rig[0,3] = .01*self.sc.frame_current
            pose = np.eye(4)
            pose[1,3] = .008*(self.sc.frame_current-2)
            return NS(matrix_world=rig,pose=NS(bones={"wrist":NS(matrix=pose)}))
        rig = NS(type="ARMATURE",pose=ev(None).pose,evaluated_get=ev)
        self.sc.objects["rig"] = rig
        rule = dict(region="b",reference="rig",bone="wrist",start=2,end=3)
        plan = {**self.plan,"relative_contacts":[rule]}
        result = self.run_scene(plan,[],substeps=2)['relative_contacts'][0]
        self.assertEqual(result['samples'],3)
        self.assertEqual([r['frame'] for r in result['series']],[2,2.5,3])
        self.assertEqual(result['peaks']['relative_mm']['mm'],8.)
        self.assertNotIn("normal_change_mm",result['peaks'])
        self.assertNotIn("tangent_mm",result['peaks'])

    def test_bad_references_do_not_change_current_frame(self):
        self.sc.objects["plate"] = NS(type="EMPTY")
        base = dict(region="a",reference="plate",start=1,end=3)
        for obj in ({},[1],[{}],None,[{**base,'start':True}],[{**base,'end':4}],
                    [{**base,'reference':'unknown'}],[{**base,'region':'missing'}],
                    [{**base,'bone':'palm'}],[{**base,'typo':0}],
                    *[[{**base,'normal':n}] for n in ([],[0,0,0],[1,2],[True,0,1],[0,float("nan"),2],"Z")]):
            with self.subTest(case=obj), self.assertRaises(ValueError):
                self.run_scene({**self.plan,'relative_contacts':obj})
        self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))

    def test_reject_degenerate_mirrored_sheared_and_changing_scale(self):
        for bad in (np.diag([0.,1.,1.,1.]),np.diag([-1.,1.,1.,1.]),np.diag([1.,1.,1.05,1.]),
                    np.diag([1.,float("nan"),1.,1.]),np.eye(4)+np.eye(4,k=1)*.2):
            def ev(_):
                return NS(matrix_world=bad if self.sc.frame_current==2 else np.eye(4))
            self.sc.objects["plate"] = NS(type="EMPTY",evaluated_get=ev)
            rule = dict(region="a",reference="plate",start=1,end=3)
            with self.subTest(matrix=bad),self.assertRaisesRegex(ValueError,"参照"):
                self.run_scene({**self.plan,'relative_contacts':[rule]})
            self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))

    def test_invalid_clearance(self):
        for value in (True,0,-1,float('nan'),float('inf'),'1'):
            with self.assertRaises(ValueError):
                self.run_scene(self.plan,clearance_mm=value)
        with self.assertRaises(ValueError):
            self.run_scene({**self.plan,'pairs':[]},clearance_mm=1)

    def test_bad_substeps(self):
        for bad in (0,True,3,'4',-1,1.5,16):
            with self.assertRaises(ValueError):self.run_scene(self.plan,substeps=bad)

    def test_restore_frame_on_error(self):
        with self.assertRaises(RuntimeError):self.run_scene(self.plan,fail=True)
        self.assertEqual((self.sc.frame_current,self.sc.frame_subframe),(6,.25))

    def test_first_peak_and_rounding(self):
        q=stats([(1,2.0000001),(2,2.0000001),(3,1.)])
        self.assertEqual(q,dict(min=1.,min_frame=3,max=2.,max_frame=1))
