"""Rotation-only VMD garment layers and local additive corrections."""
import copy
import json
import math
from pathlib import Path
import struct
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from vmd_cloth import generate, split, unique
from vmd_keys import compile_plan
from hair_motion import mul, quat, normalize
from mmd_probe import sjis

def key(f,x=0,y=0,z=0):
    return dict(frame=f,deg=[x,y,z])


class ClothTests(unittest.TestCase):
    def setUp(self):
        self.names=['root','袖','裾']
        self.m=dict(name='model',bones=self.names,rig=[dict(name=n,parent=0 if i else -1,
                 flags=26,vertices=70,rigid=[]) for i,n in enumerate(self.names)])
        self.base=bytes(compile_plan(dict(target='model',bones=[
            dict(name='袖',frame=f,pos=[.75,0,0],quat=[0,.6,0,.8],curve=[11,21,96,115]) for f in range(7)
        ]+[dict(name='root',frame=2,pos=[2,1,0])],morphs=[dict(name='表情',frame=2,weight=.7)],
            display_ik=[dict(frame=5,visible=False,ik={'足ＩＫ':True})])))
        self.offset=dict(offsets={'袖':[key(1),key(3,10),key(5)]})
        self.new=dict(bones={'裾':[key(0),key(2,3,4),key(9)]})

    def test_new_layer_and_append(self):
        layer,r=generate(self.m,self.new)
        self.assertEqual(r['bone_keys_out'],3)
        self.assertEqual(r['target'],'model')
        merged,summary=generate(self.m,self.new,self.base)
        a,h,rows,t=split(merged)
        self.assertEqual((h,t),(split(self.base)[1],split(self.base)[3]))
        self.assertEqual(rows,split(self.base)[2]+split(layer)[2])
        self.assertEqual(a['last_key'],9)
        q=struct.unpack_from('<4f',split(layer)[2][1],31)
        for x,y in zip(q,quat((math.radians(3),math.radians(4),0))):
            self.assertAlmostEqual(x,y,6)

    def test_offset_only_changes_rotation_and_is_postmultiplied(self):
        data,r=generate(self.m,self.offset,self.base)
        self.assertEqual(r['tracks'][0]['edited'],3)
        self.assertEqual(len(data),len(self.base))
        before=split(self.base)
        after=split(data)
        self.assertEqual((before[1],before[3]),(after[1],after[3]))
        for orig,changed in zip(before[2],after[2]):
            frame=struct.unpack_from('<I',orig,15)[0]
            if frame not in [2,3,4] or sjis(orig[:15])!='袖':
                self.assertEqual(orig,changed)
                continue
            self.assertEqual(orig[:31]+orig[47:],changed[:31]+changed[47:])
            x=math.radians(10 if frame==3 else 5)
            expected=normalize(mul(struct.unpack_from('<4f',orig,31),quat((x,0,0))))
            for a,b in zip(expected,struct.unpack_from('<4f',changed,31)):
                self.assertAlmostEqual(a,b,6)

    def test_new_and_offset_in_one_pass(self):
        result,r=generate(self.m,{**self.new,**self.offset},self.base)
        self.assertEqual(result,generate(self.m,self.new,generate(self.m,self.offset,self.base)[0])[0])
        self.assertEqual(len(r['tracks']),2)

    def test_legacy_header_is_preserved(self):
        legacy=b'Vocaloid Motion Data file'.ljust(30,b'\0')+b'model'.ljust(10,b'\0')+self.base[50:]
        result,r=generate(self.m,self.offset,legacy)
        self.assertEqual(r['format'],'legacy')
        self.assertEqual(legacy[:40],result[:40])
        self.assertEqual(legacy[-100:],result[-100:])

    def test_sparse_or_missing_offsets_rejected(self):
        bad=copy.deepcopy(self.offset)
        bad['offsets']['袖'][-1]['frame']=7
        with self.assertRaisesRegex(ValueError,'逐帧'):generate(self.m,bad,self.base)
        with self.assertRaises(ValueError):generate(self.m,self.offset)
        with self.assertRaisesRegex(ValueError,'逐帧'):
            generate(self.m,dict(offsets={'裾':self.offset['offsets']['袖']}),self.base)

    def test_replace_is_explicit_and_rotation_only(self):
        prior,_=generate(self.m,self.new,self.base)
        change={'bones':{'裾':[key(2,2),key(10)]}}
        with self.assertRaisesRegex(ValueError,'replace'):generate(self.m,change,prior)
        data,r=generate(self.m,change,prior,replace=True)
        self.assertEqual(data,generate(self.m,change,self.base)[0])
        self.assertEqual(r['tracks'][0]['removed'],3)
        with self.assertRaisesRegex(ValueError,'位移'):
            generate(self.m,dict(bones={'袖':[key(0),key(1,1)]}),prior,replace=True)

    def test_missing_duplicate_and_root(self):
        for n in ('未知','root','', 'a'*16):
            with self.subTest(n=n),self.assertRaises(ValueError):
                generate(self.m,dict(bones={n:[key(0)]}))
        self.m['rig'].append(self.m['rig'][-1].copy())
        with self.assertRaisesRegex(ValueError,'唯一'):generate(self.m,self.new)

    def test_truncation_collision(self):
        n='a'*15
        self.m['rig'].extend([{**self.m['rig'][1],'name':v} for v in (n,n+'long')])
        self.m['bones'].extend((n,n+'long'))
        with self.assertRaisesRegex(ValueError,'截断'):generate(self.m,dict(bones={n:[key(0)]}))

    def test_flags_and_dynamic(self):
        for mask in (0,0x22,0x102,0x202,0x402):
            self.m['rig'][2]['flags']=mask
            with self.assertRaisesRegex(ValueError,'旋转'):generate(self.m,self.new)
        self.m['rig'][2].update(flags=2,rigid=[(1,0),(2,1)],vertices=0)
        with self.assertRaisesRegex(ValueError,'动态刚体'):generate(self.m,self.new)
        self.assertEqual(len(generate(self.m,self.new,physics_off=True)[1]['warnings']),2)

    def test_plan_conflicts_and_wrong_types(self):
        for plan in ({},{'bones':[]},{'version':True,**self.new},{'morphs':{'x':[]},**self.new},
                     {'bones':{'袖':[key(0)]},**self.offset},{'extra':{},**self.new},
                     {'bones':{'袖':[key(0,181)]}},{'bones':{'袖':[key(0),key(0)]}},
                     {'bones':{'袖':[key(True)]}},{'bones':{'袖':[key(0,float('nan'))]}},
                     {'offsets':{'袖':[key(0),key(1,1)]}},{'offsets':{'袖':[key(0),key(1),key(5)]}},
                     {'offsets':{'袖':[key(0,1),key(1),key(5)]}}):
            with self.subTest(plan=plan),self.assertRaises(ValueError):generate(self.m,plan,self.base)

    def test_json_with_duplicate_name_rejected(self):
        with self.assertRaises(ValueError):json.loads('{"袖":0,"袖":1}',object_pairs_hook=unique)

    def test_camera_and_unknown_tail(self):
        camera=bytes(compile_plan(dict(camera=[dict(frame=0,distance=-20,target=[0,1,2],fov=36)])))
        for b in (camera,self.base+b'bad'):
            with self.assertRaises(ValueError):generate(self.m,self.new,b)

    def test_long_model_name_fallback(self):
        self.m['name']='m'*21
        _,report=generate(self.m,self.new)
        self.assertEqual(report['target'],'Model')
        self.assertEqual(len(report['warnings']),1)
        _,r2=generate(self.m,self.new,self.base)
        self.assertEqual(r2['target'],'model')
        self.assertEqual(len(r2['warnings']),1)

    def test_large_missing_segment_fails_before_iteration(self):
        p={'offsets':{'袖':[key(0),key(2,1),key(0xffffffff)]}}
        with self.assertRaisesRegex(ValueError,'逐帧'):generate(self.m,p,self.base)


if __name__=='__main__':
    unittest.main()
