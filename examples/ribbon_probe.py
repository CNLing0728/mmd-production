"""Minimal synthetic PMX ribbon for driver-isolation tests. No external data."""
import argparse
import csv
import json
import hashlib
import tempfile
import math
from types import SimpleNamespace
import struct
import sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'scripts'))
from vmd_keys import compile_plan

def ribbon(mode,anchor_y=8,anchor_mask=65535,strip_mask=65535):
    if mode not in (0,1,2):
        raise ValueError('PMX rigid-body mode must be 0, 1, or 2')
    def b(fmt,*args):
        return struct.pack('<'+fmt,*args)
    def s(name):
        raw=name.encode('utf-8')
        return b('i',len(raw))+raw
    buf=bytearray(b'PMX '+b('f',2.0)+bytes([8,1,0,1,1,1,1,1,1]))
    buf+=s('試験片')+s('Ribbon')+s('1 unit = 0.1 m')+s('Synthetic hinged strip')
    buf+=b('i',4)
    for x,y in [(-.4,7),(.4,7),(.4,3),(-.4,3)]:
        buf+=b('3f3f2fBbf',x,y,0,0,0,-1,(x+.4)/.8,(7-y)/4,0,2,1.)
    buf+=b('i6B',6,0,1,2,0,2,3)+b('i',0)
    buf+=b('i',1)+s('布')+s('Swatch')
    buf+=b('4f3ff3fB',.1,.5,.6,1,.2,.2,.2,5,.05,.05,.05,1)
    buf+=b('4ffbbBBb',0,0,0,1,1,-1,-1,0,0,-1)+s('')+b('i',6)
    buf+=b('i',3)
    for name,en,y,parent,dy in [('全ての親','Root',0,-1,1),('支点','Anchor',7,0,1),('袖帯','Strip',7,1,-4)]:
        buf+=s(name)+s(en)+b('3fbiH3f',0,y,0,parent,0,0x1e,0,dy,0)
    buf+=b('i',0)+b('i',3)
    for name,en,special,bones in [('Root','Root',1,[0]),('表情','Expression',1,[]),('帯','Strip',0,[1,2])]:
        buf+=s(name)+s(en)+b('Bi',special,len(bones))
        for idx in bones:
            buf+=b('Bb',0,idx)
    buf+=b('i',2)
    for name,en,bone,shape,dims,y,m in [('固定','Anchor',1,0,(.2,.2,.2),anchor_y,0),('帯本体','Strip',2,1,(.4,2,.08),5,mode)]:
        buf+=s(name)+s(en)+b('bBHB',bone,0,anchor_mask if bone==1 else strip_mask,shape)
        buf+=b('3f3f3f5fB',*dims,0,y,0,0,0,0,1,.25,.3,0,.5,m)
    buf+=b('i',1)+s('吊り')+s('Hinge')+b('Bbb',0,0,1)
    buf+=b('3f',0,7,0)+bytes(36)+b('6f',0,0,-1.2,0,0,1.2)+bytes(24)
    return bytes(buf)


def clip(case):
    if case not in ('idle','rotate','translate','swing'):
        raise ValueError(case)
    if case=='rotate':
        return build_key_test()[0]
    keys=[]
    for frame,w in ((0,0),(14,0),(20,1),(32,1),(38,0),(89,0)):
        dx=.8*w if case=='translate' else 0.
        keys.append(dict(name='袖帯',frame=frame,pos=[dx,0,0]))
        keys.append(dict(name='支点',frame=frame,pos=[1.2*w if case=='swing' else 0.,0,0]))
    return bytes(compile_plan(dict(target='試験片',bones=keys)))

def build_key_test():
    from hair_rig import read_pmx
    from vmd_cloth import generate
    # A rotation-only layer, built by the actual skill. The physics switch is not a VMD setting.
    plan={'version':3,'bones':{'袖帯':[{'frame':f,'deg':[0.,0.,z]} for f,z in
          ((0,0),(14,0),(20,30),(32,30),(38,0),(89,0))]}}
    baseline,base_report=generate(read_pmx(ribbon(0)),plan)
    if base_report['warnings']:
        raise ValueError(base_report['warnings'])
    checks=[]
    for mode in (1,2):
        model=read_pmx(ribbon(mode))
        try:
            generate(model,plan)
        except ValueError as e:
            if '--physics-off' not in str(e):
                raise
        else:
            raise AssertionError('Missing dynamic-body warning')
        take,report=generate(model,plan,physics_off=True)
        if take!=baseline or not report['warnings']:
            raise ValueError('Expected identical motion and an explicit warning')
        checks.append({'mode':mode,'refused_default':True,'same_bytes':True,'warnings':report['warnings']})
    return baseline,plan,checks


def inputs():
    data={'mode'+str(m)+'.pmx':ribbon(m) for m in (0,1,2)}
    for code,y,a,b in [('near',7,65535,65535),('near_off',7,65534,65534),
                       ('far_off',8,65534,65534),('off_a',7,65534,65535),('off_b',7,65535,65534)]:
        data[code+'.pmx']=ribbon(1,y,a,b)
    for case in ('idle','rotate','translate','swing'):
        data[case+'.vmd']=clip(case)
    _,plan,checks=build_key_test()
    data['rotate.json']=(json.dumps(plan,ensure_ascii=False,indent=1)+'\n').encode('utf-8')
    return data,checks


def design():
    for mode in (0,1,2):
        for build in (False,True):
            for case in ('idle','rotate','translate','swing'):
                yield 'mode'+str(mode),mode,build,case,False
    for tag in ('near','near_off','far_off','off_a','off_b'):
        yield tag,1,True,'idle',False
    for mode in (1,2):
        yield 'mode'+str(mode),mode,True,'swing',True
    # Vary substeps and iterations separately on a clean mode-1 swing.
    for sub,iterations in [(1,10),(2,10),(5,10),(20,10),(40,10),(10,1),(10,5),(10,20),(10,40)]:
        yield 'mode1',1,True,'swing',False,sub,iterations


COLUMNS=['试次','PMX','模式','建物理','动作','重开','帧','原通道转角度','原通道平移mm',
         '支点Xmm','骨头Xmm','骨头Zmm','骨尾Xmm','骨尾Zmm','下缘Xmm','下缘Zmm',
         '刚体Xmm','刚体Zmm','相对竖直角度','骨头到支点mm','刚体到骨中点mm','下缘到骨尾mm','每帧子步','每步迭代']


def trial(folder,index,tag,mode,build,case,reopen,substeps=10,iterations=10):
    import bpy
    from blender_stage import enable_mmd,select,operator,load_model,import_keys
    bpy.ops.wm.read_factory_settings(use_empty=True)
    enable_mmd()
    sc=bpy.context.scene
    sc.render.fps=30
    sc.frame_start=1
    sc.frame_end=90
    root,meshes=load_model(sc,folder/(tag+'.pmx'),.1,'import')
    import_keys(sc,folder/(case+'.vmd'),SimpleNamespace(scale=.1,preroll=0),[root])
    mesh_name=meshes[0].name
    strip_name=next(o.name for o in sc.objects if getattr(o,'mmd_type',None)=='RIGID_BODY' and o.mmd_rigid.bone=='袖帯')
    if build:
        select(root)
        operator(bpy.ops.mmd_tools.build_rig,{})
    sc.gravity=(0,0,-9.81)
    world=sc.rigidbody_world
    if world:
        world.point_cache.frame_start=1
        world.point_cache.frame_end=90
        world.substeps_per_frame=substeps
        world.solver_iterations=iterations
    if build and (not world or not world.enabled):
        raise RuntimeError('No active rigid-body world')
    if reopen:
        path=folder/('check-'+str(index)+'.blend')
        if path.exists():
            raise FileExistsError(path)
        operator(bpy.ops.wm.save_as_mainfile,dict(filepath=str(path),compress=False))
        operator(bpy.ops.wm.open_mainfile,dict(filepath=str(path),load_ui=False,use_scripts=False))
        sc=bpy.context.scene
    if build and (sc.rigidbody_world.substeps_per_frame!=substeps or
                  sc.rigidbody_world.solver_iterations!=iterations):
        raise ValueError('Solver settings changed')
    rig=next(o for o in sc.objects if o.type=='ARMATURE')
    mesh=sc.objects[mesh_name]
    body=sc.objects[strip_name]
    joints=[o for o in sc.objects if getattr(o,'mmd_type',None)=='JOINT']
    bodies=[o for o in sc.objects if getattr(o,'mmd_type',None)=='RIGID_BODY']
    if len(joints)!=1 or len(bodies)!=2 or int(body.mmd_rigid.type)!=mode:
        raise ValueError('Unexpected rigid-body model')
    lower=[v.index for v in mesh.data.vertices if abs(v.co.z-.3)<1e-4]
    if len(lower)!=2:
        raise ValueError('Lower edge not found')
    flags={o.mmd_rigid.bone:bool(o.mmd_rigid.collision_group_mask[0]) for o in bodies}
    tracker=[c.type for c in rig.pose.bones['袖帯'].constraints
             if not c.mute and c.name=='mmd_tools_rigid_track']
    joint=joints[0].rigid_body_constraint
    info=dict(index=index,pmx=tag,mode=mode,build=build,action=case,reopen=reopen,
              substeps=substeps,iterations=iterations,ignore_group0=flags,disable_collisions=bool(joint.disable_collisions) if joint and build else None,
              track=tracker,kinematic=bool(body.rigid_body.kinematic) if build else None)
    rows=[]
    for frame in range(1,91):
        sc.frame_set(frame)
        graph=bpy.context.evaluated_depsgraph_get()
        arm=rig.evaluated_get(graph)
        bone=arm.pose.bones['袖帯']
        anchor=arm.matrix_world@arm.pose.bones['支点'].head
        a=arm.matrix_world@bone.head
        z=arm.matrix_world@bone.tail
        center=body.evaluated_get(graph).matrix_world.translation.copy()
        deform=mesh.evaluated_get(graph)
        v,w=[deform.matrix_world@deform.data.vertices[i].co for i in lower]
        edge=(v+w)/2
        axis=z-a
        values=[math.degrees(bone.matrix_basis.to_quaternion().angle),1000*bone.location.length,
                1000*anchor.x,1000*a.x,1000*a.z,1000*z.x,1000*z.z,1000*edge.x,1000*edge.z,
                1000*center.x,1000*center.z,math.degrees(math.atan2(axis.x,-axis.z)),
                1000*(a-anchor).length,1000*(center-(a+z)/2).length,1000*(edge-z).length]
        if any(not math.isfinite(v) for v in values):
            raise ValueError('Invalid evaluation')
        rows.append([index,tag,mode,int(build),case,int(reopen),frame,*[round(x,5) for x in values],substeps,iterations])
    print('RIBBON',index,tag,mode,build,case,reopen,tracker,substeps,iterations,rows[20][18:21],flush=True)
    return info,rows


def run(out,only=False):
    data,checks=inputs()
    if not only:
        import bpy
        if not bpy.app.background or bpy.data.filepath:
            raise RuntimeError('Use a separate empty Blender background process, with no project loaded')
    out.mkdir(exist_ok=False,parents=True)
    if only:
        for k,raw in data.items():
            (out/k).write_bytes(raw)
        return
    temp=tempfile.TemporaryDirectory(dir=out)
    with temp as root, (out/'刚体与衣骨.csv').open('x',encoding='utf-8-sig',newline='') as stream:
        folder=Path(root)
        for k,raw in data.items():
            (folder/k).write_bytes(raw)
        writer=csv.writer(stream)
        writer.writerow(COLUMNS)
        settings=[]
        for i,params in enumerate(design(),1):
            info,rows=trial(folder,i,*params)
            settings.append(info)
            writer.writerows(rows)
            stream.flush()
        bpy.ops.wm.read_factory_settings(use_empty=True)
    doc=dict(host=bpy.app.version_string,frames=90,fps=30,checks=checks,
             sha256={k:hashlib.sha256(raw).hexdigest() for k,raw in data.items()},trials=settings)
    (out/'刚体与衣骨.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1,allow_nan=False)+'\n',
                                      encoding='utf-8',newline='\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--inputs-only',action='store_true',help='Write only PMX, VMD and JSON examples. Uses standard Python.')
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    run(args.output.resolve(),args.inputs_only)
