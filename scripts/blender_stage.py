"""Create an editable, single-actor staging project in Blender. Never opens an existing .blend."""
import argparse
import json
import math
from pathlib import Path
import sys
import wave
import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_common import cli, enable_mmd, operator, fcurves, set_png, media
from mmd_probe import model, motion, match_names


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--motion", type=Path, help="One body and/or face VMD")
    p.add_argument("--camera", type=Path, help="Separate camera and/or light VMD")
    p.add_argument("--stage", type=Path, help="Optional static PMX/PMD")
    p.add_argument("--audio", type=Path, help="PCM WAV, starts with motion")
    p.add_argument("--scale", type=float, default=0.08)
    p.add_argument("--stage-scale", type=float, default=None)
    p.add_argument("--physics", choices=["skip","defer","build"], default="defer",
                   help="Actor only. Defer loads bodies but leaves the simulation unbuilt. Build does not bake.")
    p.add_argument("--fps", type=int, choices=(30,60), default=30)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--preroll", type=int, default=0, help="Lead-in in native 30 Hz frames, excluded from shot")
    p.add_argument("--frames", type=int, help="Override visible length in output frames")
    p.add_argument("--pack", action="store_true", help="Pack local images/audio into a private project")
    p.add_argument("--asset-root", type=Path, help="Authorized parent for shared textures outside model folder")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(cli())
    a.output = a.output.resolve()
    if a.output.exists() or a.output.suffix.lower() != ".blend":
        p.error("Specify a new .blend path")
    if a.stage_scale is None:
        a.stage_scale = a.scale
    if not all(math.isfinite(v) and v > 0 for v in (a.scale,a.stage_scale)):
        p.error("Scale must be positive")
    if not (0 <= a.preroll <= 1000 and min(a.width,a.height) >= 16 and max(a.width,a.height) <= 65536):
        p.error("Check preroll and output dimensions")
    if a.frames is not None and a.frames < 1:
        p.error("Frame count must be positive")
    return a


def tracks(path, actor=None):
    if path is None:
        return {}, 0
    info = motion(path,include_lights=actor is None)
    present = {k:v for k,v in info["sections"].items() if v["keys"]}
    allowed = {"bones","morphs","display_ik"} if actor else {"camera","lights"}
    if not set(present) & allowed or set(present) - allowed - {"shadow"}:
        raise ValueError(f"Expected {allowed}, got {list(present)}. Split actor and camera VMDs.")
    if "shadow" in present:
        print("MMD_NOTE shadow keys need manual conversion")
    if info.get("invalid_samples") or info["unread_bytes"]:
        raise ValueError("Invalid VMD values or trailing data. Inspect with mmd_probe first.")
    if actor:
        if not ({"bones","morphs"} & present.keys()) and not present["display_ik"].get("names"):
            raise ValueError("Display-only VMD is unsupported by this staging script. Combine display_ik "
                             "and matching body or face keys in one actor plan with vmd_keys.py, "
                             "then verify visibility in the target host.")
        report = match_names(info,actor)
        ambiguous = {s:v["ambiguous"] for s,v in report.items() if v["ambiguous"]}
        if ambiguous:
            raise ValueError(f"Ambiguous actor targets: {ambiguous}. Resolve duplicate model names first.")
        problems = {s:v["missing_active"] for s,v in report.items() if v["missing_active"]}
        if problems:
            print("MMD_UNMATCHED", json.dumps(problems, ensure_ascii=False))
        if not any(v["unique"] for v in report.values()):
            raise ValueError("No matching actor tracks")
    return present, max(v["last"] for k,v in present.items() if k in allowed)


def select(*objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def load_model(scene, path, scale, physics, actor=True):
    old = set(scene.objects)
    types = {"MESH","ARMATURE"}
    if actor:
        types |= {"MORPHS","DISPLAY"}
        if physics != "skip":
            types.add("PHYSICS")
    operator(bpy.ops.mmd_tools.import_model,
             dict(filepath=str(path.resolve()), scale=scale, types=types, rename_bones=False),
             fix_ik_links=False, clean_model=actor, remove_doubles=False, log_level="WARNING", save_log=False)
    objs = [o for o in scene.objects if o not in old]
    roots = [o for o in objs if getattr(o,"mmd_type",None) == "ROOT"]
    meshes = [o for o in objs if o.type=="MESH" and not o.hide_render and len(o.data.vertices)
              and getattr(o,"mmd_type","") not in {"RIGID_BODY","JOINT"}]
    if len(roots)!=1 or not meshes:
        raise RuntimeError(f"Verify MMD model root and mesh for {path}")
    for obj in meshes:
        obj["mmd_review_role"] = "actor" if actor else "stage"
    return roots[0], meshes


def import_keys(scene, path, a, objects):
    scene.frame_set(1)
    select(*objects)
    old = {action.as_pointer() for action in bpy.data.actions}
    operator(bpy.ops.mmd_tools.import_vmd,
             dict(filepath=str(path.resolve()),scale=a.scale,margin=a.preroll,
                  bone_mapper="PMX",update_scene_settings=False),
             use_nla=False, use_pose_mode=False, log_level="WARNING",save_log=False,
             detect_camera_changes=True,detect_light_changes=True)
    if not any(any(len(f.keyframe_points) for f in fcurves(act)) for act in bpy.data.actions
               if act.as_pointer() not in old):
        raise RuntimeError(f"VMD produced no keyed Action: {path}")


def retime(rate):
    # Work only on this new scene. Preserve left/right handles and constant cuts.
    counts = {}
    for act in bpy.data.actions:
        n = 0
        for fc in fcurves(act):
            kp = fc.keyframe_points
            if not len(kp):
                continue
            n += len(kp)
            if rate == 1:
                continue
            data = {}
            for prop in ("co","handle_left","handle_right"):
                a = np.empty((len(kp),2),dtype=np.float32)
                kp.foreach_get(prop,a.ravel())
                a[:,0] = 1 + (a[:,0]-1)*rate
                data[prop] = a
            for prop,array in data.items():
                kp.foreach_set(prop,array.ravel())
            fc.update()
        counts[act.name] = n
    return counts


def box(scene, actors, begin, end):
    corners = []
    for f in sorted(set(round(begin+(end-begin)*i/12) for i in range(13))):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        for ob in actors:
            obj = ob.evaluated_get(deps)
            corners.extend(obj.matrix_world @ Vector(v) for v in obj.bound_box)
    lo = Vector([min(v[i] for v in corners) for i in range(3)])
    hi = Vector([max(v[i] for v in corners) for i in range(3)])
    if (hi-lo).length < 1e-6 or not all(map(math.isfinite, [*lo,*hi])):
        raise ValueError("Actor has invalid bounds")
    return lo,hi


def point(ob, at):
    ob.rotation_euler = (Vector(at)-ob.location).to_track_quat("-Z","Y").to_euler()


def setup(scene, lo, hi, need_floor, studio):
    center, dim = (lo+hi)/2, hi-lo
    h = max(dim.z,0.1)
    aspect = scene.render.resolution_x/scene.render.resolution_y
    cam = bpy.data.objects.new("Full shot",bpy.data.cameras.new("Review lens"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.lens = 52
    cam.data.sensor_fit = "HORIZONTAL"
    d = 1.17*max(dim.x,dim.z*aspect)*cam.data.lens/cam.data.sensor_width+dim.y/2
    cam.location = center + Vector((0,-d,0))
    cam.data.clip_start = min(0.02,h/100)
    cam.data.clip_end = max(100, d*25)
    point(cam,center)
    world = bpy.data.worlds.new("Studio")
    scene.world = world
    if bpy.app.version < (5,0,0):
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type=="BACKGROUND")
    bg.inputs[0].default_value = (0.28,0.32,0.45,1)
    bg.inputs[1].default_value = 0.4
    if studio:
        for name,offset,color,power,size in (
            ("Key",(-0.85,-1.15,1.05),(1,0.87,0.77),52,0.8),
            ("Fill",(0.95,-0.85,0.34),(0.63,0.76,1),22,1),
            ("Edge",(0.4,0.7,0.87),(1,0.74,0.63),60,0.45)):
            ld = bpy.data.lights.new(name,"AREA")
            ld.energy,ld.color,ld.shape,ld.size = power*h*h,color,"DISK",size*h
            light = bpy.data.objects.new(name,ld)
            scene.collection.objects.link(light)
            light.location = center + Vector(offset)*h
            point(light,center+Vector((0,0,0.16*h)))
    if need_floor:
        bpy.ops.mesh.primitive_plane_add(size=15*max(h,dim.x),location=(center.x,center.y,0))
        floor = bpy.context.object
        floor.name = "Ground at Z=0 (check feet)"
        mat = bpy.data.materials.new("Matte floor")
        mat.diffuse_color = (0.26,0.29,0.38,1)
        floor.data.materials.append(mat)
    return cam


def import_sun(sc,keys,a):
    # Separate Object and Light actions. Some mmd_tools builds assign the wrong slot type.
    sun = bpy.data.objects.new("VMD sun",bpy.data.lights.new("VMD sun","SUN"))
    sun.data.energy = 2.0
    target = bpy.data.objects.new("VMD light target",None)
    sc.collection.objects.link(sun)
    sc.collection.objects.link(target)
    target.location = (0,0,11*a.scale)
    sun.parent = target
    constraint = sun.constraints.new("TRACK_TO")
    constraint.target = target
    constraint.track_axis, constraint.up_axis = "TRACK_NEGATIVE_Z","UP_Y"
    for f,rgb,(x,y,z) in sorted(keys["rows"]):
        if not (x or y or z):
            raise ValueError(f"Zero light direction at {f}")
        sun.location = (-x,-z,-y)
        sun.data.color = rgb
        sun.keyframe_insert("location",frame=f+a.preroll+1)
        sun.data.keyframe_insert("color",frame=f+a.preroll+1)
    for data in (sun,sun.data):
        for fc in fcurves(data.animation_data.action):
            points = fc.keyframe_points
            for i,kp in enumerate(points):
                cut = i+1<len(points) and points[i+1].co.x-kp.co.x <= 1
                kp.interpolation = "CONSTANT" if cut else "LINEAR"


def main():
    a = options()
    actor_info = model(a.model,a.asset_root)
    assets = [actor_info] + ([model(a.stage,a.asset_root)] if a.stage else [])
    for info in assets:
        if info["textures"]["outside_or_invalid"]:
            raise ValueError("Fix external texture references or use an authorized --asset-root")
        if info["textures"]["missing"]:
            print("MMD_MISSING",info["textures"]["missing"])
    body, body_last = tracks(a.motion, actor_info)
    cam_keys, cam_last = tracks(a.camera)
    wav_frames = 0
    if a.audio:
        with wave.open(str(a.audio),"rb") as w:
            wav_frames = (w.getnframes()*a.fps+w.getframerate()-1)//w.getframerate()
    factor = a.fps//30
    begin = a.preroll*factor+1
    total = a.frames or max(max(cam_last,body_last)*factor+1,wav_frames)
    end = begin+total-1
    if end > 1048574:
        raise ValueError("Unexpected frame range. Check outlying keys and set --frames.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    enable_mmd()
    sc = bpy.context.scene
    sc.name = "MMD"
    sc.frame_start,sc.frame_end = 1,end
    sc.frame_set(1)
    r = sc.render
    r.fps,r.fps_base = 30,1.0
    r.resolution_x,r.resolution_y,r.resolution_percentage = a.width,a.height,100
    r.engine = "CYCLES"
    sc.cycles.samples = 24
    sc.cycles.use_denoising = True
    r.use_sequencer = False
    set_png(r)
    r.filepath = "//frames/"
    root,actors = load_model(sc,a.model,a.scale,a.physics)
    if body:
        import_keys(sc,a.motion,a,[root])
    if a.stage:
        load_model(sc,a.stage,a.stage_scale,"skip",False)
    # Sample in native time before rescaling actions, with physics still disabled.
    lo,hi = box(sc,actors,a.preroll+1,a.preroll+1+(total-1)//factor)
    sc.frame_set(1)
    cam = setup(sc,lo,hi,not a.stage,"lights" not in cam_keys)
    if "camera" in cam_keys:
        import_keys(sc,a.camera,a,[cam])
    if "lights" in cam_keys:
        import_sun(sc,cam_keys["lights"],a)
    counts = retime(factor)
    r.fps = a.fps
    if a.audio:
        ed = sc.sequence_editor_create()
        pool = getattr(ed,"strips",None)
        if pool is None:
            pool = ed.sequences
        pool.new_sound("MMD music",str(a.audio.resolve()),1,begin)
    sc.timeline_markers.new("SHOT IN",frame=begin)
    sc.timeline_markers.new("SHOT LAST",frame=end)
    sc["mmd_shot_in"],sc["mmd_shot_last"] = begin,end
    sc["mmd_physics_mode"] = a.physics
    sc.frame_set(1)
    select(root)
    if a.physics=="build":
        operator(bpy.ops.mmd_tools.build_rig,{})
        if sc.rigidbody_world:
            sc.rigidbody_world.point_cache.frame_start = 1
            sc.rigidbody_world.point_cache.frame_end = end
    a.output.parent.mkdir(parents=True,exist_ok=True)
    if a.pack:
        operator(bpy.ops.file.pack_all,{})
    if a.output.exists():
        raise FileExistsError(a.output)
    operator(bpy.ops.wm.save_as_mainfile,dict(filepath=str(a.output)),compress=False,relative_remap=False)
    print("MMD_STAGE",json.dumps(dict(file=str(a.output),actor=[o.name for o in actors],
          fps=a.fps,in_out=[begin,end],actions=counts,media=media(),physics=a.physics,
          sampled_bounds=[list(lo),list(hi)]),ensure_ascii=False),flush=True)


if __name__ == "__main__":
    main()
