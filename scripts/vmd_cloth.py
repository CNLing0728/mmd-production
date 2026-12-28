"""给指定的 PMX 衣骨写 VMD 旋转键，或在原键上叠加一段可撤回的局部转角。"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from hair_rig import read_pmx, dynamic
from hair_motion import mul, normalize, quat
from mmd_probe import editable_motion, sjis
from vmd_keys import compile_plan, fixed, integer, known, vec


def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError(f"JSON 字段重复 {key!r}")
        result[key]=value
    return result


def split(source):
    info=editable_motion(source)
    if (info["target"]=="カメラ・照明" or
            any(info["sections"].get(k,{}).get("keys") for k in ("camera","lights"))):
        raise ValueError("请传入角色 VMD，镜头与灯光另存")
    start=50 if info["format"]=="0002" else 40
    end=start+4+111*info["sections"]["bones"]["keys"]
    return info, source[:start], [source[i:i+111] for i in range(start+4,end,111)], source[end:]


def parse_keys(keys, name, delta):
    if not isinstance(keys,list) or not keys:
        raise ValueError(f"{name} 需要非空关键帧列表")
    parsed=[]
    for row in keys:
        known(row, "frame deg" if delta else "frame deg curve")
        f=integer(row["frame"])
        angles=vec(row["deg"])
        if parsed and f<=parsed[-1][0]:
            raise ValueError(f"{name} 的帧号需要严格递增")
        if not math.isfinite(math.hypot(*angles)) or math.hypot(*angles)>180:
            raise ValueError(f"{name} 第 {f} 帧旋转向量的模长须在 180° 内，大幅旋转请分段")
        parsed.append((f,angles))
    if delta and (len(parsed)<3 or any(parsed[0][1]) or any(parsed[-1][1])):
        raise ValueError(f"{name} 的增量段至少三个点，两端应为零")
    return parsed


def dense_offsets(rows, locations, control, name):
    start,end=control[0][0],control[-1][0]
    by_frame={f:i for f,i in locations if start<=f<=end}
    if len(by_frame)!=end-start+1:
        raise ValueError(f"{name} 第 {start}–{end} 帧需逐帧有原键。稀疏轨请先在目标软件烘焙副本，或用 bones 设计整条轨道")
    changes=0
    for (a,u),(b,v) in zip(control,control[1:]):
        for f in range(a,b):
            t=(f-a)/(b-a)
            w=t*t*(3-2*t)
            d=[math.radians(x+(y-x)*w) for x,y in zip(u,v)]
            if not any(d):
                continue
            i=by_frame[f]
            key=rows[i]
            old=struct.unpack_from("<4f",key,31)
            q=normalize(mul(old,quat(d)))
            new=key[:31]+struct.pack("<4f",*q)+key[47:]
            changes+=new!=key
            rows[i]=new
    if not changes:
        raise ValueError(f"{name} 的增量未产生可写的改动")
    return changes


def generate(model,plan,source=None,*,replace=False,physics_off=False):
    """Merge declared tracks only. All names are exact PMX names, not inferred categories."""
    known(plan,"version bones morphs offsets")
    if type(plan.get('version',3)) is not int or plan.get('version',3)!=3:
        raise ValueError("衣物计划使用 version 3")
    if plan.get('morphs',{})!={}:
        raise ValueError("请用表情工具处理 morphs")
    absolute=plan.get("bones",{})
    offsets=plan.get("offsets",{})
    if not isinstance(absolute,dict) or not isinstance(offsets,dict) or not (absolute or offsets):
        raise ValueError("请填写 bones 或 offsets，按实际骨名分组")
    if set(absolute)&set(offsets):
        raise ValueError("同一轨道不能同时重写和叠加")
    if source is None and offsets:
        raise ValueError("offsets 必须带角色 VMD 原轨")
    if source is None and replace:
        raise ValueError("没有原轨，无需 --replace")
    notes=[]
    rig=model["rig"]
    by_name={b['name']:b for b in rig}
    counts=Counter(b["name"] for b in rig)
    selected={**absolute,**offsets}
    tracks=[]
    for n in selected:
        fixed(n,15)
        if counts[n]!=1:
            raise ValueError(f"请核对唯一的 PMX 原名 {n!r}")
        b=by_name[n]
        if b["parent"]<0 or not b["flags"]&2 or b["flags"]&0x0720:
            raise ValueError(f"{n} 是根骨、不可旋转、定轴、含追加变换或 IK，请在宿主手动处理")
        if dynamic(b):
            if not physics_off:
                raise ValueError(f"{n} 存在动态刚体。先确认回放时会隔离目标物理，再使用 --physics-off")
            notes.append(f"{n} 含动态刚体。此命令不会关闭宿主物理")
        if not b['vertices']:
            notes.append(f"{n} 没有直接蒙皮，请核对下游骨与顶点")
    # Long PMX names may collide with a different VMD name after truncation.
    for b in rig:
        n=b['name']
        try:
            short=sjis(n.encode("cp932")[:15])
        except UnicodeError:
            continue
        if n!=short and short in selected:
            raise ValueError(f"模型中另有截断后同名的骨 {short!r}")
    target=model['name']
    if source is not None:
        old,head,rows,tail=split(source)
        if old['target']!=target:
            notes.append(f"原轨标称模型 {old['target']!r} 与 PMX 名 {target!r} 不同。请确认骨轴、比例和控制关系")
    else:
        try:
            fixed(target,20)
        except ValueError:
            target='Model'
            notes.append("模型名无法写入 20 字节目标栏，独立层使用 Model。骨名仍按原名核对")
        rows=[]
    locations=defaultdict(list)
    for i,r in enumerate(rows):
        n=sjis(r[:15])
        if n in selected:
            if r[:15].split(b"\0",1)[0]!=fixed(n,15).split(b"\0",1)[0]:
                raise ValueError(f"{n} 的原轨编码有歧义")
            locations[n].append((struct.unpack_from("<I",r,15)[0],i))
    for n,keys in offsets.items():
        parsed=parse_keys(keys,n,True)
        changed=dense_offsets(rows,locations[n],parsed,n)
        tracks.append(dict(name=n,mode='offset',start=parsed[0][0],end=parsed[-1][0],edited=changed))
    added=[]
    removed=set()
    for n,keys in absolute.items():
        parsed=parse_keys(keys,n,False)
        if locations[n] and not replace:
            raise ValueError(f"已有 {n} 的键。要整轨替换需显式 --replace，局部修正请用 offsets")
        for _,i in locations[n]:
            if any(struct.unpack_from("<3f",rows[i],19)):
                raise ValueError(f"{n} 的原轨含非零位移。请保留位移，使用 offsets 或回宿主编辑")
            removed.add(i)
        for (f,deg),k in zip(parsed,keys):
            added.append(dict(frame=f,name=n,quat=list(quat(tuple(map(math.radians,deg)))),curve=k.get("curve",{})))
        tracks.append(dict(name=n,mode='replace' if locations[n] else 'new',start=parsed[0][0],
                           end=parsed[-1][0],removed=len(locations[n]),written=len(keys)))
    if added:
        layer=bytes(compile_plan(dict(target=target if source is None else "Model",bones=added),model))
        _,new_head,patch,new_tail=split(layer)
        if source is None:
            head,tail=new_head,new_tail
    else:
        patch=[]
    kept=[r for i,r in enumerate(rows) if i not in removed]
    output=head+struct.pack("<I",len(kept)+len(patch))+b"".join(kept+patch)+tail
    result=editable_motion(output)
    return output,dict(model=model['name'],target=result['target'],format=result['format'],
                       bone_keys_out=result['sections']['bones']['keys'],last_key=result['last_key'],
                       tracks=tracks,warnings=notes,sha256=hashlib.sha256(output).hexdigest())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pmx",type=Path)
    p.add_argument("plan",type=Path)
    p.add_argument("--base",type=Path,help="原角色 VMD，省略时输出独立旋转层")
    p.add_argument("--replace",action='store_true',help="允许 bones 整轨替换同名旋转轨")
    p.add_argument("--physics-off",action="store_true",help="确认目标骨动态物理在回放时已另行关闭")
    choice=p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--dry-run",action="store_true",help="只报告，不写文件")
    choice.add_argument("-o","--output",type=Path,help="只接受新 .vmd 路径")
    a=p.parse_args()
    if a.output and (a.output.suffix.lower()!='.vmd' or a.output.exists()):
        p.error("请指定新的 .vmd 文件名")
    try:
        plan=json.loads(a.plan.read_text(encoding='utf-8-sig'),object_pairs_hook=unique)
        info=read_pmx(a.pmx.read_bytes())
        out,report=generate(info,plan,a.base.read_bytes() if a.base else None,
                            replace=a.replace,physics_off=a.physics_off)
        if a.output:
            with a.output.open("xb") as stream:
                stream.write(out)
        print(json.dumps(dict(dry_run=a.dry_run,**report),indent=2,ensure_ascii=False))
    except (ValueError,KeyError,OSError,TypeError,IndexError,OverflowError,struct.error) as e:
        p.error(str(e))


if __name__=='__main__':
    main()
