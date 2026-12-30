"""只读检查 Blender 变形网格。按材质、权重和绑定坐标选区，量鞋底高度、接触漂移及三角面相交。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import numpy as np


def selection_id(ids, triangles):
    """Detect changed masks or topology even when both region sizes stay constant."""
    digest = hashlib.sha256()
    for values in (ids, triangles):
        data = np.asarray(values, dtype="<i8")
        digest.update(data.size.to_bytes(8, "little"))
        digest.update(data.tobytes())
    return digest.hexdigest()


def topology(data):
    data.calc_loop_triangles()
    tris = np.empty((len(data.loop_triangles), 3), np.int32)
    data.loop_triangles.foreach_get("vertices", tris.ravel())
    return tris


def inventory(scene):
    return dict(start=scene.frame_start, end=scene.frame_end,
                metres_per_unit=scene.unit_settings.scale_length,
                meshes=[dict(mesh=o.name, data=o.data.name,
                    vertices=len(o.data.vertices), triangles=len(topology(o.data)),
                    materials=[m.name if m else None for m in o.data.materials],
                    groups=[g.name for g in o.vertex_groups],
                    modifiers=[m.type for m in o.modifiers if m.show_viewport])
                    for o in scene.objects if o.type=='MESH'])


def selection(mesh, spec):
    if not isinstance(spec, dict) or set(spec) - {"materials","groups","min_weight","box","indices"}:
        raise ValueError("选区仅接受 materials、groups、min_weight、box、indices")
    if not any(spec.get(key) for key in ("materials","groups","box","indices")):
        raise ValueError("禁止空选区")
    for key in ("materials","groups","indices"):
        if key in spec:
            values = spec[key]
            if not isinstance(values, list) or not values:
                raise ValueError(f"{key} 需要非空列表")
            if key != "indices" and any(not isinstance(v,str) or not v for v in values):
                raise ValueError(f"{key} 需要名称列表")
    if "min_weight" in spec and "groups" not in spec:
        raise ValueError("min_weight 需要 groups")
    data = mesh.data
    count = len(data.vertices)
    accepted = np.ones(count, bool)
    tris = topology(data)
    if "materials" in spec:
        materials = {m.name for m in data.materials if m}
        if set(spec["materials"]) - set(materials):
            raise ValueError(f"找不到材质 {set(spec['materials']) - set(materials)}")
        wanted = {i for i,m in enumerate(data.materials) if m and m.name in spec["materials"]}
        tris = tris[[t.material_index in wanted for t in data.loop_triangles]]
        accepted[:] = False
        accepted[tris.ravel()] = True
    if "groups" in spec:
        missing = [n for n in spec["groups"] if mesh.vertex_groups.get(n) is None]
        if missing:
            raise ValueError(f"找不到顶点组 {missing}")
        ids = {mesh.vertex_groups[n].index for n in spec["groups"]}
        minimum = spec.get("min_weight", .001)
        if type(minimum) not in (float,int) or not 0 < minimum <= 1:
            raise ValueError("min_weight 在 (0,1] 内")
        accepted &= np.array([sum(g.weight for g in v.groups if g.group in ids) >= minimum
                              for v in data.vertices])
    if "box" in spec:
        box = np.array(spec["box"], dtype=float)
        if box.shape != (2,3) or not np.isfinite(box).all() or np.any(box[0] > box[1]):
            raise ValueError("box 填写网格局部绑定坐标 [最小点,最大点]")
        coords = np.empty((count,3),np.float32)
        data.vertices.foreach_get("co",coords.ravel())
        accepted &= ((coords >= box[0]) & (coords <= box[1])).all(axis=1)
    if "indices" in spec:
        if not all(type(i) is int and 0 <= i < count for i in spec["indices"]):
            raise ValueError("顶点索引越界")
        accepted &= np.isin(np.arange(count),spec["indices"])
    indices = np.flatnonzero(accepted)
    if not len(indices):
        raise ValueError(f"选区为空，请核对网格空间、材质和权重 {spec}")
    faces = tris[accepted[tris].all(axis=1)]
    return indices, np.searchsorted(indices, faces).tolist()


def stats(series):
    low, high = min(series,key=lambda x:x[1]), max(series,key=lambda x:x[1])
    return dict(min=round(low[1],6), min_frame=low[0], max=round(high[1],6), max_frame=high[0])


def reference_plan(scene, rules, regions, first, last):
    """Bind each target to an object or a pose bone. Keep it separate from world contacts."""
    if not isinstance(rules, list):
        raise ValueError("relative_contacts 需要区间列表")
    items = []
    for rule in rules:
        required = {"region","reference","start","end"}
        if (not isinstance(rule,dict) or not required <= rule.keys()
                or set(rule)-required-{"bone","normal"}):
            raise ValueError("相对运动需要 region、reference、start、end，可选 bone 和 normal")
        if (any(not isinstance(rule[key],str) or not rule[key].strip()
                for key in ("region","reference","bone") if key in rule) or
                rule["region"] not in regions or
                type(rule["start"]) is not int or type(rule["end"]) is not int or
                not first <= rule["start"] < rule["end"] <= last):
            raise ValueError(f"相对运动选区、参照或采样区间无效 {rule}")
        ref = scene.objects.get(rule["reference"])
        if ref is None:
            raise ValueError(f"场景找不到参照对象 {rule['reference']}")
        if "bone" in rule and (ref.type != 'ARMATURE' or ref.pose.bones.get(rule["bone"]) is None):
            raise ValueError(f"请指定骨架对象和已有的姿态骨 {rule['bone']}")
        normal = None
        if "normal" in rule:
            n = rule["normal"]
            if (not isinstance(n,list) or len(n)!=3 or
                    any(type(x) not in (float,int) or not math.isfinite(x) for x in n)):
                raise ValueError("normal 应为参照局部坐标下的有限三维方向")
            length = math.hypot(*n)
            if not math.isfinite(length) or length <= 1.e-12:
                raise ValueError("normal 需要非零有效方向")
            normal = np.asarray(n,dtype=float)/length
        items.append(dict(spec=rule, obj=ref, normal=normal, rows=[], count=0, peaks={}))
    return items


def reference_pose(item, graph, frame):
    """Return world origin and an orthonormal basis, preserving physical distances."""
    ref = item["obj"].evaluated_get(graph)
    mat = np.asarray(ref.matrix_world,dtype=float)
    spec = item["spec"]
    if "bone" in spec:
        mat = mat @ np.asarray(ref.pose.bones[spec["bone"]].matrix,dtype=float)
    if mat.shape != (4,4) or not np.isfinite(mat).all():
        raise ValueError(f"第 {frame} 帧参照矩阵无效")
    scale = np.linalg.norm(mat[:3,:3],axis=0)
    if np.any(scale <= 1.e-10) or not np.isfinite(scale).all():
        raise ValueError(f"第 {frame} 帧参照轴退化")
    basis = mat[:3,:3]/scale
    if (not np.allclose(basis.T @ basis,np.eye(3),atol=1.e-5,rtol=0)
            or np.linalg.det(basis) <= 0):
        raise ValueError(f"第 {frame} 帧参照含剪切或镜像，请改用刚性参照")
    if "scale" in item and not np.allclose(scale,item["scale"],rtol=1.e-5,atol=1.e-12):
        raise ValueError(f"第 {frame} 帧参照缩放变化，请改用刚性参照")
    item.setdefault("scale",scale)
    return mat[:3,3], basis


def relative_sample(item, graph, frame, pts, ids, mm, series):
    origin,basis = reference_pose(item,graph,frame)
    local = (pts-origin) @ basis
    if "start_local" not in item:
        item["start_local"] = local
        item["start_world"] = pts.copy()
    change = local-item["start_local"]
    lengths = {"world_mm":np.linalg.norm(pts-item["start_world"],axis=1),
               "relative_mm":np.linalg.norm(change,axis=1)}
    n = item["normal"]
    if n is not None:
        along = change @ n
        lengths["tangent_mm"] = np.linalg.norm(change-along[:,None]*n,axis=1)
        lengths["normal_change_mm"] = np.abs(along)
    row = dict(frame=frame)
    for key,values in lengths.items():
        index = int(np.argmax(values))
        val = float(values[index]*mm)
        if not math.isfinite(val):
            raise ValueError(f"第 {frame} 帧相对位移无效")
        row[key] = round(val,6)
        if key not in item["peaks"] or item["peaks"][key][0] < val:
            item["peaks"][key] = (val,frame,int(ids[index]))
    item["count"] += 1
    if series:
        item["rows"].append(row)


def relative_result(item, series):
    return {**item["spec"],
            "samples":item["count"],
            "peaks":{key:{"mm":round(val,6),"frame":frame,"vertex":idx}
                     for key,(val,frame,idx) in item["peaks"].items()},
            **({"series":item["rows"]} if series else {})}


def record_hits(table, hits, frame):
    """Count a triangle once per sample even when it intersects multiple opposing faces."""
    for side, counts in enumerate(table):
        for k in {hit[side] for hit in hits}:
            row = counts.setdefault(k, [0, frame, frame])
            row[0] += 1
            row[2] = frame


def top_hits(table, regions, pair, limit):
    out = {}
    for name, counts in zip(pair, table):
        ids, tri = regions[name]
        order = sorted(counts, key=lambda k: (-counts[k][0], counts[k][1], k))
        out[name] = [dict(vertex_indices=[int(ids[i]) for i in tri[k]], hit_samples=counts[k][0],
                          first_frame=counts[k][1], last_frame=counts[k][2]) for k in order[:limit]]
    return out


def inspect(scene, obj, plan, first, last, *, samples=None, substeps=1, clearance_mm=None, hotspots=0):
    """Optional rows contain frame, min heights in cm, pair counts, and requested gaps in mm."""
    import bpy
    from mathutils.bvhtree import BVHTree
    if not isinstance(plan,dict) or not isinstance(plan.get("regions"),dict) or plan.get("mesh") != obj.name:
        raise ValueError("检查配置需要正确的 mesh 名称与 regions 字典")
    if type(substeps) is not int or substeps not in (1,2,4,8):
        raise ValueError("substeps 仅接受 1、2、4 或 8")
    if type(hotspots) is not int or not 0 <= hotspots <= 100:
        raise ValueError("hotspots 需要 0 到 100 之间的整数")
    if type(first) is not int or type(last) is not int:
        raise ValueError("帧号必须为整数")
    if any(type(plan.get(k,1)) not in (float,int) for k in ("metres_per_unit","ground_z")):
        raise ValueError("地面和单位需要数值")
    if set(plan)-{"mesh","regions","pairs","contacts","ground_z","metres_per_unit","relative_contacts"}:
        raise ValueError("未知检查字段，请核对配置")
    cm = 100*plan.get("metres_per_unit",scene.unit_settings.scale_length)
    ground = plan.get("ground_z",0)
    if not cm > 0 or not all(map(math.isfinite,(cm,ground))) or not first <= last < first+100000:
        raise ValueError("单位、地面或检查区间无效")
    if not plan["regions"] or any(not isinstance(n,str) or not n.strip() for n in plan["regions"]):
        raise ValueError("请指定一个或多个选区")
    meshes, owners, regions = {}, {}, {}
    for n, spec in plan["regions"].items():
        if not isinstance(spec,dict):
            raise ValueError(f"选区 {n} 需要字典")
        local = dict(spec)
        owner = local.pop("mesh", obj.name)
        if not isinstance(owner,str) or not owner.strip():
            raise ValueError(f"选区 {n} 需要有效的网格对象名")
        mesh = obj if owner == obj.name else scene.objects.get(owner)
        if mesh is None or (owner != obj.name and mesh.type != "MESH"):
            raise ValueError(f"选区 {n} 找不到网格对象 {owner}")
        meshes[owner] = mesh
        owners[n] = owner
        regions[n] = selection(mesh,local)
    explicit = any("mesh" in r for r in plan["regions"].values())
    contacts = plan.get("contacts",[])
    if not isinstance(contacts,list) or any(not isinstance(c,dict) or not isinstance(c.get("region"),str) for c in contacts):
        raise ValueError("contacts 应为包含 region、start、end 的列表")
    for c in contacts:
        if set(c) != {"region","start","end"} or c["region"] not in regions or not (
                type(c["start"]) is type(c["end"]) is int and first <= c["start"] < c["end"] <= last):
            raise ValueError(f"接触区间应含至少两帧且在采样范围内 {c}")
    moving = reference_plan(scene,plan.get("relative_contacts",[]),regions,first,last)
    pairs = plan.get("pairs",[])
    if not isinstance(pairs,list) or any(not isinstance(p,list) or len(p)!=2 or
            any(not isinstance(n,str) or n not in regions for n in p) or p[0]==p[1] for p in pairs):
        raise ValueError("pairs 需逐项列出两个不同且已定义的选区")
    if len(set(frozenset(pair) for pair in pairs)) != len(pairs):
        raise ValueError("pairs 中存在重复选区对")
    if clearance_mm is not None:
        if type(clearance_mm) not in (int, float) or not math.isfinite(clearance_mm) or clearance_mm <= 0:
            raise ValueError("clearance-mm 需要有限正数")
        if not pairs:
            raise ValueError("量表面间距需要至少一对选区")
        from surface_gap import nearest
        scan_units = clearance_mm / (10 * cm)
        warnings = [dict(limit_mm=clearance_mm, frames=[], closest=None) for _ in pairs]
    required = {n for p in pairs for n in p}
    for n in required:
        if not regions[n][1]:
            raise ValueError(f"{n} 没有完整三角面，不能做相交检查")
    for a,b in pairs:
        if owners[a] == owners[b] and np.intersect1d(regions[a][0],regions[b][0]).size:
            raise ValueError(f"选区 {a} 与 {b} 共享顶点，请拆开接缝再测")
    if clearance_mm is not None:
        face_ids = {n:regions[n][0][np.asarray(regions[n][1])] for n in required}
        lowest = [math.inf for _ in pairs]
    heights = {n:[] for n in regions}
    if hotspots and not pairs:
        raise ValueError("定位相交频繁的三角面需要 pairs")
    hit_tables = [({}, {}) for _ in pairs] if hotspots else None
    # Hash consecutive world-space samples in topology order. This lets the caller
    # deliberately verify an unchanged body while the garment is being edited.
    motion = {n:hashlib.sha256() for n in regions} if samples is not None else None
    overlaps = [[] for _ in pairs]
    drifts = [[] for _ in contacts]
    origins = {}
    buffers = {k:np.empty((len(mesh.data.vertices),3),np.float32) for k,mesh in meshes.items()}
    faces = {k:topology(mesh.data) for k,mesh in meshes.items()}
    original_frame, sub = scene.frame_current, scene.frame_subframe
    try:
        for tick in range(first*substeps,last*substeps+1):
            base,frac = divmod(tick,substeps)
            f = base if not frac else base+frac/substeps
            scene.frame_set(base,subframe=frac/substeps)
            graph = bpy.context.evaluated_depsgraph_get()
            world = {}
            for k,mesh in meshes.items():
                ev = mesh.evaluated_get(graph)
                co = buffers[k]
                if (len(ev.data.vertices) != len(co) or len(ev.data.polygons) != len(mesh.data.polygons)
                        or not np.array_equal(topology(ev.data), faces[k])):
                    raise ValueError(f"第 {f} 帧 {k} 拓扑改变。请检查顶点顺序和三角化")
                ev.data.vertices.foreach_get("co",co.ravel())
                mat = np.asarray(ev.matrix_world,dtype=float)
                world[k] = np.einsum("ij,kj->ki",mat[:3,:3],co) + mat[:3,3]
                if not np.isfinite(world[k]).all():
                    raise ValueError(f"第 {f} 帧 {k} 含无效顶点")
            trees, parts = {}, {}
            for n,(ids,tri) in regions.items():
                pts = parts[n] = world[owners[n]][ids]
                if motion is not None:
                    motion[n].update(np.ascontiguousarray(pts, dtype="<f8"))
                heights[n].append((f,float((pts[:,2].min()-ground)*cm)))
                if n in required:
                    trees[n] = BVHTree.FromPolygons(pts.tolist(),tri,all_triangles=True)
            counts = []
            for index, (result,(a,b)) in enumerate(zip(overlaps,pairs)):
                hits = trees[a].overlap(trees[b])
                counts.append(len(hits))
                if hits:
                    result.append((f,len(hits)))
                    if hit_tables is not None:
                        record_hits(hit_tables[index], hits, f)
            distances = []
            if clearance_mm is not None:
                for i, (a,b) in enumerate(pairs):
                    near = nearest(world[owners[a]][face_ids[a]], world[owners[b]][face_ids[b]], scan_units)
                    if near is None:
                        distances.append(None)
                        continue
                    mm = near["distance"] * (10 * cm)
                    distances.append(round(mm, 6))
                    warnings[i]["frames"].append(f)
                    if mm < lowest[i]:
                        lowest[i] = mm
                        vertices = [face_ids[n][j].tolist() for n,j in zip((a,b),near["faces"])]
                        warnings[i]["closest"] = dict(
                            frame=f, mm=round(mm, 6), feature=near["feature"],
                            vertex_indices=vertices, points_world=near["points"])
            if samples is not None:
                row = (f,{n:round(h[-1][1],6) for n,h in heights.items()}, counts)
                samples.append(row if clearance_mm is None else (*row, distances))
            for item in moving:
                rule = item["spec"]
                if rule["start"] <= f <= rule["end"]:
                    region = rule["region"]
                    relative_sample(item,graph,f,parts[region],regions[region][0],10*cm,samples is not None)
            for i,c in enumerate(contacts):
                if c["start"] <= f <= c["end"]:
                    pts = parts[c["region"]]
                    origin = origins.setdefault(i,pts.copy())
                    drift = np.linalg.norm(pts[:,:2]-origin[:,:2],axis=1)
                    drifts[i].append((f,float(drift.max()*cm)))
    finally:
        scene.frame_set(original_frame,subframe=sub)
    return dict(**({"substeps":substeps} if substeps>1 else {}),
                mesh=obj.name, start=first, end=last, metres_per_unit=cm/100, ground_z=ground,
                regions={n:dict(**({"mesh":owners[n]} if explicit else {}),
                                **({"selection_sha256":selection_id(ids, tri), "motion_sha256":motion[n].hexdigest()}
                                   if motion is not None else {}),
                                vertices=len(ids),triangles=len(tri),lowest_cm=stats(heights[n]))
                         for n,(ids,tri) in regions.items()},
                pairs=[dict(regions=pair,hit_frames=[k for k,_ in rows],
                        peak=max(rows,key=lambda x:x[1]) if rows else None,
                        **({"hotspots":top_hits(hit_tables[i],regions,pair,hotspots)} if hotspots else {}),
                        **({"clearance":warnings[i]} if clearance_mm is not None else {}))
                   for i,(pair,rows) in enumerate(zip(pairs,overlaps))],
                **({"relative_contacts":[relative_result(it,samples is not None) for it in moving]}
                   if moving else {}),
                contacts=[dict(**c,worst_point_drift_cm=stats(rows),lowest_cm=stats(
                    [(f,h) for f,h in heights[c["region"]] if c["start"]<=f<=c["end"]]))
                          for c,rows in zip(contacts,drifts)])


def main():
    import bpy
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from mmd_probe import unique_fields
    from blender_common import cli
    ap=argparse.ArgumentParser(description=__doc__)
    choice=ap.add_mutually_exclusive_group(required=True)
    choice.add_argument("--list",action="store_true",help="只列网格、材质、顶点组与修改器")
    choice.add_argument("--map",type=Path,help="选区与接触计划 JSON")
    ap.add_argument("--start",type=int)
    ap.add_argument("--end",type=int)
    ap.add_argument("-o","--output",type=Path)
    ap.add_argument("--substeps",type=int,choices=(1,2,4,8),default=1,help="相邻整数帧间等分数，包括首尾，默认 1")
    ap.add_argument("--clearance-mm",type=float,help="可选三角面距离搜索半径，单位毫米。超出范围记为 null")
    ap.add_argument("--series",action="store_true",help="报告附带每帧各区最低高度、每对命中数和已配置的相对位移")
    ap.add_argument("--hotspots",type=int,default=0,help="按相交采样次数列出每对选区各侧最多 N 个三角面，0 到 100")
    a=ap.parse_args(cli())
    sc=bpy.context.scene
    if a.output and (a.output.suffix.lower()!=".json" or a.output.exists()):
        ap.error("请指定新的 JSON 路径")
    if a.list:
        if a.start is not None or a.end is not None or a.clearance_mm is not None or a.series or a.hotspots or a.substeps!=1:
            ap.error("--list 只列出对象，不接受采样选项")
        result=inventory(sc)
    else:
        plan=json.loads(a.map.read_text("utf-8-sig"), object_pairs_hook=unique_fields)
        if not isinstance(plan,dict) or not isinstance(plan.get('mesh'),str):
            ap.error("JSON 必须含有默认 mesh 名称")
        obj=sc.objects.get(plan["mesh"])
        if not obj or obj.type!="MESH":
            ap.error("请指定场景内的默认网格对象名")
        rows=[] if a.series else None
        result=inspect(sc,obj,plan,sc.frame_start if a.start is None else a.start,
                       sc.frame_end if a.end is None else a.end,samples=rows,substeps=a.substeps,clearance_mm=a.clearance_mm,hotspots=a.hotspots)
        if a.series:
            result['series']=[dict(frame=f,lowest_cm=h,pair_counts=q,
                                   **({"clearance_mm":extra[0]} if extra else {})) for f,h,q,*extra in rows]
    text=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
    if a.output:
        with a.output.open("x",encoding="utf8") as fp:
            fp.write(text+"\n")
    else:
        print(text)


if __name__=="__main__":
    main()
