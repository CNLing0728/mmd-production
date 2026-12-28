"""Synthetic rigid body and garment controls. No Blender dependency."""
import csv
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest

SKILL=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL/'examples'))
import ribbon_probe as rp
import ribbon_replay as rr
from hair_rig import read_pmx


class RibbonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html=(SKILL/'examples/rigid-cloth.html').read_text('utf-8')
        cls.data=json.loads(cls.html.split('<script type="application/json" id="measurements">')[1].split('</script>',1)[0])

    def test_fixture_is_intentionally_minimal(self):
        for mode in range(3):
            m=read_pmx(rp.ribbon(mode))
            self.assertEqual((m['vertices'],m['triangles'],m['rigids'],m['joints']),(4,2,2,1))
            self.assertEqual(m['bones'],['全ての親','支点','袖帯'])
            self.assertEqual(m['unread_bytes'],0)
            self.assertFalse(m['warnings'])
            self.assertEqual(m['rig'][2]['vertices'],4)
            self.assertEqual(m['rig'][2]['rigid'][0][0],mode)

    def test_unsupported_motion_and_mode(self):
        with self.assertRaises(ValueError):rp.ribbon(3)
        with self.assertRaises(ValueError):rp.clip('not-a-test')
        with self.assertRaises(ValueError):rr.plan([],'auto')

    def test_physics_acknowledgement_is_not_a_switch(self):
        raw,plan,checks=rp.build_key_test()
        self.assertEqual(raw,rp.clip('rotate'))
        self.assertEqual([t['mode'] for t in checks],[1,2])
        self.assertTrue(all(t['refused_default'] and t['same_bytes'] and
                            '不会关闭宿主物理' in t['warnings'][0] for t in checks))
        self.assertEqual(struct.unpack_from('<I',raw,50)[0],6)
        self.assertEqual([k['frame'] for k in plan['bones']['袖帯']],[0,14,20,32,38,89])

    def test_no_project_or_overwrite_needed(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'tmp'
            rp.run(dest,only=True)
            self.assertEqual(len(list(dest.glob('*.pmx'))),8)
            self.assertEqual(len(list(dest.glob('*.vmd'))),4)
            before={p.name:p.read_bytes() for p in dest.iterdir()}
            with self.assertRaises(FileExistsError):rp.run(dest,only=True)
            self.assertEqual({p.name:p.read_bytes() for p in dest.iterdir()},before)
            self.assertEqual(before,rp.inputs()[0])

    def test_collision_mask_controls_change_only_one_bit(self):
        data=rp.inputs()[0]
        for other,changes in [('off_a',1),('off_b',1),('near_off',2)]:
            delta=[v^w for v,w in zip(data['near.pmx'],data[other+'.pmx']) if v!=w]
            self.assertEqual(delta,[1]*changes)

    def test_page_is_self_contained(self):
        self.assertNotIn('<script src=',self.html)
        self.assertNotIn('@@DATA@@',self.html)
        self.assertEqual(len(self.data),52)
        for n,t in enumerate(self.data,1):
            self.assertEqual(t['index'],n)
            self.assertEqual(len(t['rows']),90)
            for v in t['rows']:
                self.assertEqual(len(v),15)
                self.assertTrue(all(map(math.isfinite,v)))
                self.assertLess(v[-1],.0001)

    def test_sweep_matches_measured_settings(self):
        self.assertEqual(len(list(rp.design())),40)
        for args,t in zip(rp.design(),self.data):
            self.assertEqual(args[:5],tuple(t[k] for k in ('pmx','mode','build','action','reopen')))
            self.assertEqual(args[5:] or (10,10),(t['substeps'],t['iterations']))
        self.assertEqual(list(rr.cases()),[(t['source'],t['variant'],t['build']) for t in self.data[40:]])

    def test_pose_channels_may_survive_while_angle_does_not(self):
        def at(i):return self.data[i-1]['rows'][20]
        self.assertAlmostEqual(at(14)[0],30,3)
        self.assertAlmostEqual(at(14)[11],0,3)
        self.assertAlmostEqual(at(6)[11],30,3)
        self.assertAlmostEqual(at(15)[3],0,3)
        self.assertAlmostEqual(at(23)[3],80,3)
        self.assertAlmostEqual(at(23)[13],80,3)

    def test_pivot_space_and_replay_variants(self):
        # A rotated strip whose base is offset 22 mm right and 6 mm below its moving pivot.
        row=[39,0,0,100,122,694,322,694-200*math.sqrt(3),0,0,0,0,30,0,0,0]
        pivot,pose=rr.plan([row],'full')['bones']
        self.assertEqual(pivot['pos'],[1,0,0])
        self.assertEqual(pose['pos'],[.22,-.06,0])
        self.assertEqual(pose['frame'],38)
        self.assertAlmostEqual(pose['quat'][2],math.sin(math.pi/12))
        self.assertEqual(rr.plan([row],'one_track')['bones'],[pose])
        self.assertEqual(rr.plan([row],'rotation')['bones'][1]['pos'],[0,0,0])
        self.assertAlmostEqual(rr.plan([row],'edit')['bones'][1]['quat'][2],math.sin(math.radians(19)))
        self.assertEqual([rr.correction(f) for f in [32,33,36,39,42,45,46]],[0,0,4,8,4,0,0])

    def test_fail_incomplete_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'traces.csv'
            for headers in [['wrong'],rp.COLUMNS]:
                with file.open('w',encoding='utf8',newline='') as out:
                    csv.writer(out).writerow(headers)
                with self.assertRaises(ValueError):rr.read_rows(file)
                self.assertFalse((Path(tmp)/'out').exists())

    def test_replay_angle_alone_is_ambiguous(self):
        def tr(n):return self.data[n-1]['rows']
        self.assertEqual(tr(16),tr(30))
        self.assertEqual(tr(24),tr(31))
        self.assertEqual([r[11] for r in tr(51)],[r[11] for r in tr(52)])
        self.assertAlmostEqual(max(abs(a[8]-b[8]) for a,b in zip(tr(51),tr(52))),20,3)
        self.assertAlmostEqual(tr(44)[38][11]-tr(45)[38][11],8,3)
        self.assertAlmostEqual(math.dist(tr(44)[38][7:9],tr(45)[38][7:9]),800*math.sin(math.radians(4)),3)

    def test_article_locates_limits(self):
        body=(SKILL/'references/rigid-cloth.md').read_text('utf-8')
        for word in ['COPY_TRANSFORMS','COPY_ROTATION','--physics-off','位移','0xfffe',
                     '子步','迭代','起点','支点','姿态','回放','52','宿主']:
            self.assertIn(word,body)

if __name__=='__main__':
    unittest.main()
