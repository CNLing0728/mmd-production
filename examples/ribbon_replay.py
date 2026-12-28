"""Reconstruct a planar VMD from the evaluated ribbon, never from a user's rig."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ribbon_probe import COLUMNS, inputs, trial, compile_plan

def read_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        data=csv.reader(stream)
        if next(data)!=COLUMNS:
            raise ValueError('Use the output of ribbon_probe.py')
        rows={i:[] for i in (16,24,25)}
        for row in data:
            n=int(row[0])
            if n in rows:
                if len(row)!=len(COLUMNS) or row[1:6]!=['near' if n==25 else 'mode'+str(2 if n==24 else 1),
                    str(2 if n==24 else 1),'1','idle' if n==25 else 'swing','0'] or row[-2:]!=['10','10']:
                    raise ValueError('Unexpected ribbon source')
                rows[n].append(list(map(float,row[6:22])))
    for n,s in rows.items():
        if [v[0] for v in s]!=list(range(1,91)) or any(not math.isfinite(x) for v in s for x in v):
            raise ValueError('Expected 90 ordered finite samples for trial '+str(n))
    return rows

def correction(f):
    # Blender frames, with a triangular 8 degree offset on top of the measured angle.
    return 8*max(0, 1-abs(f-39)/6)

def plan(rows,kind):
    if kind not in ('full','rotation','edit','one_track'):
        raise ValueError(kind)
    bones=[]
    for v in rows:
        f=int(v[0])
        anchor,x,z,deg=v[3],v[4],v[5],v[12]
        if kind!='one_track':
            bones.append(dict(name='支点',frame=f-1,pos=[anchor/100,0,0]))
        # This fixture alone: identity parent orientation, 0.1 m/unit, rotation around PMX Z.
        dx,dy=(x-anchor)/100,(z-700)/100
        if kind=='rotation':
            dx=dy=0.
        if kind=='edit':
            deg+=correction(f)
        a=math.radians(deg)/2
        bones.append(dict(name='袖帯',frame=f-1,pos=[dx,dy,0],quat=[0,0,math.sin(a),math.cos(a)]))
    return dict(target='試験片',bones=bones)

def cases():
    for n in (16,24):
        for what,active in [('full',False),('rotation',False),('one_track',False),('edit',False),('edit',True)]:
            yield n,what,active
    for what in ('full','rotation'):
        yield 25,what,False

def motions(source):
    rows=read_rows(source)
    return {str(n)+'-'+kind+'.vmd':bytes(compile_plan(plan(rows[n],kind)))
            for n,kind,_ in cases()}

def run(src,dst,only=False):
    data=motions(src)
    if not only:
        import bpy
        if not bpy.app.background or bpy.data.filepath:
            raise RuntimeError('Use a separate empty Blender background process')
    dst.mkdir(exist_ok=False,parents=True)
    if only:
        for name,raw in data.items():
            (dst/name).write_bytes(raw)
        return
    report={'host':bpy.app.version_string,'sha256':{name:hashlib.sha256(v).hexdigest() for name,v in data.items()},
            'source':hashlib.sha256(src.read_bytes()).hexdigest(),'trials':[]}
    with tempfile.TemporaryDirectory(dir=dst) as root, (dst/'衣骨回放.csv').open('x',encoding='utf-8-sig',newline='') as buf:
        folder=Path(root)
        for name,v in {**inputs()[0],**data}.items():
            (folder/name).write_bytes(v)
        writer=csv.writer(buf)
        writer.writerow(COLUMNS)
        for i,(n,kind,active) in enumerate(cases(),41):
            mode=2 if n==24 else 1
            tag='near' if n==25 else 'mode'+str(mode)
            info,series=trial(folder,i,tag,mode,active,str(n)+'-'+kind,False)
            report['trials'].append(dict(info,source=n,variant=kind))
            writer.writerows(series)
        bpy.ops.wm.read_factory_settings(use_empty=True)
    (dst/'衣骨回放.json').write_text(json.dumps(report,ensure_ascii=False,indent=1,allow_nan=False)+'\n',encoding='utf-8',newline='\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path,help='The CSV from ribbon_probe.py')
    p.add_argument('output',type=Path)
    p.add_argument('--inputs-only',action='store_true',help='Save the ten VMD variants without running Blender')
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    run(args.source.resolve(),args.output.resolve(),args.inputs_only)
