"""Inspect a .blend, measure actor framing and optionally render a resumable RGB PNG sequence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time
import uuid
import bpy
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_common import cli, enable_mmd, operator, media, set_png


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blend",type=Path,required=True)
    p.add_argument("--scene",help="Exact name. Default is the saved active scene")
    p.add_argument("--actor",action="append",help="Exact mesh/parent name, repeat to include multiple parts")
    p.add_argument("--frames",help="1,31,92-132:4 or all. Default five shot samples. Required for rendering.")
    p.add_argument("--json",type=Path,help="New report path")
    p.add_argument("--mmd",action="store_true",help="Enable installed mmd_tools before opening file")
    p.add_argument("--render-dir",type=Path,help="Explicit opt-in to RGB PNG renders from 3D camera, bypassing VSE")
    p.add_argument("--percent",type=int,default=25,help="Resolution percentage, default 25")
    p.add_argument("--samples",type=int,help="Cycles only. Omit to use saved samples")
    p.add_argument("--device",choices=("CPU","OPTIX","CUDA","HIP","ONEAPI","METAL"))
    p.add_argument("--revision",default="",help="External media/cache version for render identity")
    a = p.parse_args(cli())
    if a.render_dir and not a.frames:
        p.error("Specify --frames for rendering")
    if not a.blend.is_file() or a.blend.suffix.lower()!=".blend":
        p.error("Supply a readable .blend")
    if a.json and a.json.exists():
        p.error("Choose a new report path")
    if not 1 <= a.percent <= 100 or (a.samples is not None and a.samples<1):
        p.error("Check percent and samples")
    return a


def parse_frames(spec,first,last,lo,hi):
    if spec is None:
        return sorted(set(round(first+(last-first)*i/4) for i in range(5)))
    if spec=="all":
        return range(first,last+1)
    out = set()
    for term in spec.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+)(?::(\d+))?)?",term.strip())
        if not m:
            raise ValueError(f"Bad frame selection: {term}")
        x,y,s = m.groups()
        n,b,step = int(x),int(y or x),int(s or "1")
        if not lo<=n<=b<=hi or not step:
            raise ValueError(f"Specify frames within [{lo},{hi}] in ascending order")
        out.update(range(n,b+1,step))
    return sorted(out)


def meshes(sc,names):
    if not names:
        return [o for o in sc.objects if o.type=="MESH" and o.get("mmd_review_role")=="actor"]
    out = set()
    for name in names:
        obj = sc.objects.get(name)
        if not obj:
            raise ValueError(f"Actor object not in {sc.name}: {name}")
        out.update(o for o in [obj,*obj.children_recursive] if o.type=="MESH" and o.name in sc.objects
                   and not o.hide_render and getattr(o,"mmd_type","") not in {"RIGID_BODY","JOINT"})
    if not out:
        raise ValueError("No render-enabled mesh at selected objects")
    return sorted(out,key=lambda o:o.name)


def project(sc,actors):
    # Evaluated viewport geometry, perspective or orthographic only. Positive edge is in frame.
    deps = bpy.context.evaluated_depsgraph_get()
    cam = sc.camera.evaluated_get(deps)
    if cam.data.type not in {"PERSP","ORTHO"}:
        raise ValueError("The framing test requires a perspective or orthographic camera")
    r = sc.render
    pv = cam.calc_matrix_camera(deps,x=r.resolution_x,y=r.resolution_y,scale_x=r.pixel_aspect_x,
                                 scale_y=r.pixel_aspect_y) @ cam.matrix_world.normalized().inverted()
    low,high = np.ones(2)*np.inf,np.ones(2)*-np.inf
    count = clipped = depth = 0
    for ob in actors:
        ev = ob.evaluated_get(deps)
        if ev.hide_render:
            continue
        vertices = ev.data.vertices
        if not len(vertices):
            continue
        xyz = np.empty((len(vertices),3),np.float32)
        vertices.foreach_get("co",xyz.ravel())
        mat = np.asarray(pv @ ev.matrix_world,dtype=np.float32)
        # Explicit component operations avoid launching a BLAS thread team per small mesh.
        x,y,z = xyz.T
        u,v,t,w = (a*x+b*y+c*z+d for a,b,c,d in mat)
        valid = (w>1e-8) & (t>=-w) & (t<=w) & np.isfinite(u+v+t+w)
        count += len(vertices)
        depth += int((~valid).sum())
        clipped += int((~valid | (abs(u)>w) | (abs(v)>w)).sum())
        if not valid.any():
            continue
        a,b = u[valid]/w[valid],v[valid]/w[valid]
        low = np.minimum(low,[a.min(),b.min()])
        high = np.maximum(high,[a.max(),b.max()])
    margins = None
    if count>depth:
        margins = [round(float(v)*50,4) for v in (1+low[0],1-high[0],1+low[1],1-high[1])]
    return dict(vertices=count,clipped=clipped,depth_or_invalid=depth,edges_pct_LRBT=margins)


def unbaked(sc):
    issues = []
    rw = sc.rigidbody_world
    if rw and rw.enabled and rw.collection and len(rw.collection.all_objects) and not rw.point_cache.is_baked:
        issues.append("rigid body world")
    for o in sc.objects:
        for m in o.modifiers:
            if m.type in {"CLOTH","SOFT_BODY"} and m.show_render and not m.point_cache.is_baked:
                issues.append(o.name+"/"+m.name)
    return issues


def any_file_nodes(tree, visited):
    if not tree or tree.as_pointer() in visited:
        return False
    visited.add(tree.as_pointer())
    for n in tree.nodes:
        if n.type=="OUTPUT_FILE" or any_file_nodes(getattr(n,"node_tree",None),visited):
            return True
    return False


def config_render(sc,a):
    r = sc.render
    if not sc.camera or r.use_border or r.use_multiview:
        raise ValueError("Use a 3D camera with border and multiview off")
    if any(any_file_nodes(getattr(s,"compositing_node_group",None) or getattr(s,"node_tree",None),set())
           for s in bpy.data.scenes):
        raise ValueError("Disable File Output nodes in a working copy before CLI rendering")
    if (a.samples or a.device) and r.engine!="CYCLES":
        raise ValueError("Samples and device overrides require a Cycles scene")
    r.resolution_percentage = a.percent
    r.use_sequencer = False
    r.film_transparent = False
    r.use_file_extension = True
    set_png(r)
    if a.samples:
        sc.cycles.samples = a.samples
    if a.device=="CPU":
        sc.cycles.device = "CPU"
    elif a.device:
        pref = bpy.context.preferences.addons["cycles"].preferences
        pref.compute_device_type = a.device
        pref.refresh_devices()
        selected = []
        for device in pref.devices:
            device.use = device.type==a.device
            if device.use:
                selected.append(device.name)
        if not selected:
            raise RuntimeError(f"No {a.device} device found")
        print("DEVICES",selected,flush=True)
        sc.cycles.device = "GPU"
    if r.engine=="CYCLES":
        r.use_persistent_data = True


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as fp:
        for chunk in iter(lambda:fp.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()


def save_json(path,data):
    tmp = path.with_name("."+uuid.uuid4().hex+".tmp")
    with tmp.open("x",encoding="utf8") as fp:
        json.dump(data,fp,ensure_ascii=False,allow_nan=False)
    os.replace(tmp,path)


def start_batch(sc,a):
    key = dict(version=bpy.app.version_string,sha256=digest(a.blend),script=digest(Path(__file__)),
               helper=digest(Path(__file__).with_name("blender_common.py")),scene=sc.name,
               percent=a.percent,samples=a.samples,device=a.device,revision=a.revision,mmd=a.mmd)
    a.render_dir.mkdir(parents=True,exist_ok=True)
    manifest = a.render_dir/".mmd-render.json"
    if manifest.is_file():
        doc = json.loads(manifest.read_text(encoding="utf8"))
        if doc["settings"]!=key:
            raise ValueError("Scene, version or render settings changed. Use a fresh render folder.")
    else:
        if any(a.render_dir.iterdir()):
            raise ValueError("Use an empty directory or this tool's matching render directory")
        doc = {"settings":key,"frames":{}}
        with manifest.open("x",encoding="utf8") as f:
            json.dump(doc,f,ensure_ascii=False)
    return manifest,doc


def render_one(sc,frame,batch):
    manifest,doc = batch
    dst = manifest.parent/f"{frame:06d}.png"
    if dst.exists():
        if dst.name not in doc["frames"] or digest(dst)!=doc["frames"][dst.name]:
            raise ValueError(f"Unexpected or changed frame, move aside before re-rendering: {dst}")
        return None
    tmp = manifest.parent/("."+uuid.uuid4().hex+".png")
    sc.render.filepath = str(tmp.resolve())
    start = time.perf_counter()
    operator(bpy.ops.render.render,dict(write_still=True,scene=sc.name))
    with tmp.open("rb") as f:
        if f.read(8)!=b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("Expected rendered PNG")
        f.seek(-8,2)
        if f.read(8)!=b"IEND\xaeB\x60\x82":
            raise RuntimeError("Incomplete rendered PNG")
    doc["frames"][dst.name] = digest(tmp)
    save_json(manifest,doc)
    if dst.exists():
        raise FileExistsError(dst)
    tmp.rename(dst)
    return time.perf_counter()-start


def main():
    a = options()
    if a.mmd:
        enable_mmd()
    operator(bpy.ops.wm.open_mainfile,dict(filepath=str(a.blend.resolve()),load_ui=False,use_scripts=False))
    if a.scene:
        bpy.context.window.scene = bpy.data.scenes[a.scene]
    sc = bpy.context.scene
    lo,hi = sc.frame_start,sc.frame_end
    first = max(lo,int(sc.get("mmd_shot_in",lo)))
    last = min(hi,int(sc.get("mmd_shot_last",hi)))
    if last < first:
        raise ValueError("Stale mmd_shot_in/last custom properties on the scene")
    frames = parse_frames(a.frames,first,last,lo,hi)
    actors = meshes(sc,a.actor)
    risks = unbaked(sc)
    report = dict(blender=bpy.app.version_string,scene=sc.name,all_scenes=list(bpy.data.scenes.keys()),
                  project=dict(file=a.blend.name,sha256=digest(a.blend)),
                  fps=sc.render.fps/sc.render.fps_base,range=[lo,hi],shot=[first,last],
                  size=[sc.render.resolution_x,sc.render.resolution_y],engine=sc.render.engine,
                  actors=[o.name for o in actors],media=media(),unbaked=risks,
                  cameras=[o.name for o in sc.objects if o.type=="CAMERA"],
                  camera_markers=[[m.frame,m.camera.name] for m in sc.timeline_markers if m.camera])
    print("MMD_PROJECT",json.dumps(report,ensure_ascii=False),flush=True)
    if risks and (a.render_dir or actors):
        raise ValueError("Unbaked simulation. Bake and verify sequentially before non-linear review or resume.")
    batch = None
    if a.render_dir:
        config_render(sc,a)
        batch = start_batch(sc,a)
    rows,durations = [],[]
    skipped = 0
    for i,f in enumerate(frames):
        sc.frame_set(f)
        row = dict(frame=f,camera=sc.camera.name if sc.camera else None)
        if actors:
            if not sc.camera:
                raise ValueError("Missing active camera")
            row.update(project(sc,actors))
        if batch:
            seconds = render_one(sc,f,batch)
            if seconds is not None:
                durations.append(seconds)
                row["render_s"] = round(seconds,4)
            else:
                row["resumed"] = True
                skipped += 1
        rows.append(row)
        if batch or (i+1)%100==0:
            print(f"MMD_PROGRESS {i+1}/{len(frames)} frame {f} resumed {skipped}",flush=True)
    stats = dict(tested=len(rows),rendered=len(durations),resumed=skipped)
    if actors:
        stats["empty"] = sum(r["vertices"]==0 for r in rows)
        stats["clipped_frames"] = sum(r["clipped"]>0 for r in rows)
        valid = [r for r in rows if r["edges_pct_LRBT"]]
        if valid:
            worst = min(valid,key=lambda r:min(r["edges_pct_LRBT"]))
            stats["min_edge_pct"] = min(worst["edges_pct_LRBT"])
            stats["tightest_frame"] = worst["frame"]
    if durations:
        stats["first_s"] = round(durations[0],3)
        stats["percent"] = a.percent
        if len(durations)>1:
            steady = statistics.median(durations[1:])
            stats["warm_median_s"] = round(steady,3)
            stats["whole_shot_same_settings_s"] = round(durations[0]+steady*(last-first),2)
    report.update(summary=stats,frames=rows)
    if a.json:
        with a.json.open("x",encoding="utf8") as fp:
            json.dump(report,fp,indent=2,ensure_ascii=False,allow_nan=False)
    print("MMD_REVIEW",json.dumps(stats,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
