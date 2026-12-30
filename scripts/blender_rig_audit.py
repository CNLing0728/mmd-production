"""Read-only humanoid motion and weight review for a background Blender process."""
import argparse
import json
import math
from pathlib import Path
import sys
import unicodedata


# Positions are pose-bone heads. Avoid substring matches against IK and helper bones.
ALIASES = {
    "thigh": ("thigh.{s}", "thigh_{s}", "{side}UpLeg", "{jp}足", "{zh}大腿"),
    "shin": ("shin.{s}", "calf_{s}", "{side}Leg", "{jp}ひざ", "{jp}膝", "{zh}小腿"),
    "foot": ("foot.{s}", "foot_{s}", "{side}Foot", "{jp}足首", "{zh}脚踝"),
    "clavicle": ("shoulder.{s}", "clavicle.{s}", "clavicle_{s}", "{side}Shoulder", "{jp}肩", "{zh}锁骨"),
    "arm": ("upper_arm.{s}", "upperarm_{s}", "{side}Arm", "{jp}腕", "{zh}上臂"),
    "elbow": ("forearm.{s}", "lowerarm_{s}", "{side}ForeArm", "{jp}ひじ", "{jp}肘", "{zh}前臂"),
}


def normalized(name):
    return unicodedata.normalize("NFKC", name).strip().casefold().removeprefix("mixamorig:")


def map_bones(names, overrides):
    if not isinstance(overrides, dict):
        raise ValueError("bones 需要角色槽名与实际骨名的映射")
    names = set(names)
    mapped, ambiguous, missing = {}, {}, []
    for s, side, jp in (("L", "Left", "左"), ("R", "Right", "右")):
        for part, formats in ALIASES.items():
            role = f"{part}.{s}"
            if role in overrides:
                name = overrides[role]
                if name is None:
                    missing.append(role)
                    continue
                if not isinstance(name, str) or name not in names:
                    raise ValueError(f"{role} 没有对应骨 {name!r}")
                mapped[role] = name
                continue
            options = {normalized(t.format(s=s, side=side, jp=jp, zh=jp)) for t in formats}
            matches = sorted(n for n in names if normalized(n) in options)
            if len(matches) == 1:
                mapped[role] = matches[0]
            elif matches:
                ambiguous[role] = matches
            else:
                missing.append(role)
    unknown = set(overrides) - set(mapped) - set(missing)
    if unknown:
        raise ValueError(f"未知槽名 {sorted(unknown)}")
    if len(set(mapped.values())) != len(mapped):
        raise ValueError("同一骨不能重复映射到多个关节")
    return dict(mapped=mapped, missing=missing, ambiguous=ambiguous)


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def contact_specs(rows, names, start, end):
    if not isinstance(rows, list):
        raise ValueError("contacts 应为列表")
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"bone", "start", "end", "offset", "ground_z"}:
            raise ValueError("接触项仅支持 bone、start、end、offset、ground_z")
        if not isinstance(row.get("bone"), str) or row["bone"] not in names:
            raise ValueError(f"没有接触骨 {row.get('bone')!r}")
        a, b = row.get("start"), row.get("end")
        if type(a) is not int or type(b) is not int or not start <= a < b <= end:
            raise ValueError("接触至少两帧，起止帧含在采样区间内")
        offset = row.get("offset", [0, 0, 0])
        if not isinstance(offset, list) or len(offset) != 3 or not all(map(finite, offset)):
            raise ValueError("offset 需要三个有限数，使用骨骼局部坐标")
        if "ground_z" in row and not finite(row["ground_z"]):
            raise ValueError("ground_z 需要有限的世界坐标")
        yield dict(row, offset=offset)


def angle(a, b):
    lengths = math.hypot(*a) * math.hypot(*b)
    if lengths < 1e-12:
        return None
    cosine = sum(x*y for x, y in zip(a, b))/lengths
    return math.degrees(math.acos(max(-1., min(1., cosine))))


def extrema(samples):
    low = min(samples, key=lambda x: x[1])
    high = max(samples, key=lambda x: x[1])
    return dict(min=round(low[1], 5), min_frame=low[0], max=round(high[1], 5), max_frame=high[0])


def motion_metrics(frames, fps):
    """Return world-space angles and sampled speed. Never bridge a collapsed joint."""
    measures = {}
    for side in ("L", "R"):
        bend, reach, lift, clav = [], [], [], []
        for frame, xyz in frames:
            def vector(a, b):
                u, v = xyz.get(a+"."+side), xyz.get(b+"."+side)
                return tuple(y-x for x, y in zip(u, v)) if u is not None and v is not None else None
            thigh, shin = vector("thigh", "shin"), vector("shin", "foot")
            if thigh and shin:
                value = angle(thigh, shin)
                if value is not None:
                    bend.append((frame, value))
                    span = math.hypot(*vector("thigh", "foot"))
                    reach.append((frame, span/(math.hypot(*thigh)+math.hypot(*shin))))
            arm, shoulder = vector("arm", "elbow"), vector("clavicle", "arm")
            if arm and (v := angle(arm, (0, 0, -1))) is not None:
                lift.append((frame, v))
            if shoulder and (v := angle(shoulder, (0, 0, -1))) is not None:
                clav.append((frame, v-90))
        speed = [(j, abs(y-x)*fps) for (i, x), (j, y) in zip(bend, bend[1:]) if j == i+1]
        for key, values in (("knee_flex_deg", bend), ("leg_reach", reach),
                            ("knee_speed_deg_s", speed), ("arm_lift_deg", lift),
                            ("clavicle_slope_deg", clav)):
            if values:
                measures[key+"."+side] = dict(samples=len(values), **extrema(values))
        if lift and clav:
            frame = max(lift, key=lambda x: x[1])[0]
            slope = dict(clav).get(frame)
            if slope is not None:
                measures["arm_lift_deg."+side]["clavicle_at_peak_deg"] = round(slope, 5)
    return measures


def contact_metrics(spec, samples, metres):
    origin = samples[0][1]
    cm = 100*metres
    drift = [(f, math.dist(p[:2], origin[:2])*cm) for f, p in samples]
    z = [(f, p[2]*cm) for f, p in samples]
    worst = max(drift, key=lambda pair: pair[1])
    result = dict(spec, max_drift_cm=round(worst[1], 5), drift_frame=worst[0],
                  vertical_range_cm=round(max(v for _, v in z)-min(v for _, v in z), 5))
    if "ground_z" in spec:
        result["clearance_cm"] = extrema([(f, h-spec["ground_z"]*cm) for f, h in z])
    return result


def weight_stats(vertices, deform_ids, budget):
    counts = {key: 0 for key in ("unweighted", "over_budget", "non_unit_sum")}
    examples = {key: [] for key in counts}
    peak = 0
    for v in vertices:
        ws = [g.weight for g in v.groups if g.group in deform_ids and g.weight > 1e-6]
        peak = max(peak, len(ws))
        for key, issue in (("unweighted", not ws), ("over_budget", len(ws) > budget),
                           ("non_unit_sum", bool(ws) and abs(sum(ws)-1) > .001)):
            if issue:
                counts[key] += 1
                if len(examples[key]) < 8:
                    examples[key].append(v.index)
    return dict(vertices=len(vertices), peak_influences=peak, **counts, example_indices=examples)


def inspect_meshes(scene, rig, budget):
    deform = {b.name for b in rig.data.bones if b.use_deform}
    meshes = {}
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        mods = [m for m in obj.modifiers if m.type == "ARMATURE" and m.object == rig]
        if not mods:
            continue
        ids = {g.index for g in obj.vertex_groups if g.name in deform}
        meshes[obj.name] = dict(
            vertex_groups=any(m.use_vertex_groups for m in mods),
            envelopes=any(m.use_bone_envelopes for m in mods),
            preserve_volume=any(m.use_deform_preserve_volume for m in mods),
            **weight_stats(obj.data.vertices, ids, budget))
    return meshes


def sample_scene(bpy, rig, args, config):
    from mathutils import Vector
    scene = bpy.context.scene
    action = rig.animation_data.action if rig.animation_data else None
    span = list(action.frame_range) if action else None
    default_start, default_end = scene.frame_start, scene.frame_end
    if args.fbx:
        if span:
            default_start, default_end = math.floor(span[0]), math.ceil(span[1])
        else:
            default_end = default_start
    start = default_start if args.start is None else args.start
    end = default_end if args.end is None else args.end
    if not -1048574 <= start <= end <= 1048574 or end-start >= 100000:
        raise ValueError("核对起止帧，每次至多采样 100000 帧，长片请分段")
    if args.max_influences < 1:
        raise ValueError("权重预算须为正整数")
    if not isinstance(config, dict) or set(config)-{"bones", "contacts"}:
        raise ValueError("配置只接受 bones 和 contacts")
    names = list(rig.pose.bones.keys())
    mapping = map_bones(names, config.get("bones", {}))
    contacts = list(contact_specs(config.get("contacts", []), names, start, end))
    metres = scene.unit_settings.scale_length if args.metres_per_unit is None else args.metres_per_unit
    if not finite(metres) or metres <= 0:
        raise ValueError("每场景单位对应的米数必须为正数")
    fps = scene.render.fps/scene.render.fps_base
    frames = []
    paths = [[] for _ in contacts]
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    try:
        for f in range(start, end+1):
            scene.frame_set(f)
            ob = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
            world, bones = ob.matrix_world, ob.pose.bones
            points = {k: tuple(world @ bones[n].head) for k, n in mapping["mapped"].items()}
            if not all(math.isfinite(x) for pt in points.values() for x in pt):
                raise ValueError(f"第 {f} 帧有无效坐标")
            frames.append((f, points))
            for spec, path in zip(contacts, paths):
                if spec["start"] <= f <= spec["end"]:
                    point = world @ bones[spec["bone"]].matrix @ Vector(spec["offset"])
                    if not all(math.isfinite(x) for x in point):
                        raise ValueError(f"第 {f} 帧接触点无效")
                    path.append((f, tuple(point)))
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    measures = motion_metrics(frames, fps)
    warnings = []
    if not action:
        warnings.append("骨架无活动 Action，检查 NLA、约束、父对象及导入结果")
    if args.fbx and span and (end < span[0] or start > span[1]):
        warnings.append("采样区间在活动 Action 键区间外，核对帧号")
    if len(frames) > 1 and measures and all(
            m["min"] == m["max"] for k, m in measures.items() if "speed" not in k):
        warnings.append("测得关节角度未变化，请确认动作、采样区间及骨名")
    if mapping["ambiguous"]:
        warnings.append("多个骨名匹配同一槽，已跳过。用 --map 指定实际骨名")
    if not measures:
        warnings.append("没有能计算的关节角度，请检查映射及重合骨头")
    if not contacts:
        warnings.append("未指定接触段，未测脚滑")
    if contacts and scene.unit_settings.system == "NONE" and args.metres_per_unit is None:
        warnings.append("工程未指定单位制，请核对 metres_per_unit 后再解释厘米数")
    if start == end:
        warnings.append("仅有静态姿势，未测速度")
    for key, metric in measures.items():
        if metric["samples"] < len(frames) - int(key.startswith("knee_speed")):
            warnings.append(f"{key} 跳过重合关节帧，核对 samples")
    return dict(armature=rig.name, active_action=action.name if action else None, action_range=span,
                fps=fps, start=start, end=end, metres_per_unit=metres,
                mapping=mapping, metrics=measures, warnings=warnings,
                contacts=[contact_metrics(c, rows, metres) for c, rows in zip(contacts, paths)],
                influence_budget=args.max_influences, meshes=inspect_meshes(scene, rig, args.max_influences))


def main():
    import bpy
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from mmd_probe import unique_fields
    from blender_common import cli, operator
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="列出场景骨架和骨名")
    parser.add_argument("--armature", help="骨架对象原名")
    parser.add_argument("--fbx", type=Path, help="在无工程的后台进程内导入一份 FBX")
    parser.add_argument("--map", type=Path, help="骨名映射及接触区间 JSON")
    parser.add_argument("--start", type=int)
    parser.add_argument("--end", type=int)
    parser.add_argument("--metres-per-unit", type=float)
    parser.add_argument("--max-influences", type=int, default=4)
    parser.add_argument("-o", "--output", type=Path, help="新建 JSON，省略则打印")
    args = parser.parse_args(cli())
    if args.output and (args.output.suffix.lower() != ".json" or args.output.exists()):
        raise ValueError("请选择新的 .json 文件")
    if args.fbx:
        if bpy.data.filepath or args.fbx.suffix.lower() != ".fbx" or not args.fbx.is_file():
            raise ValueError("--fbx 仅适用于未载入 blend 的后台进程和已有 FBX")
        operator(bpy.ops.import_scene.fbx, {"filepath": str(args.fbx.resolve())},
                 use_anim=True, anim_offset=0., use_image_search=False)
    rigs = {o.name: o for o in bpy.context.view_layer.objects if o.type == "ARMATURE"}
    if args.list:
        result = {"armatures": {name: list(r.pose.bones.keys()) for name, r in rigs.items()},
                  "actions": {a.name: list(a.frame_range) for a in bpy.data.actions}}
    else:
        rig = rigs.get(args.armature) if args.armature else next(iter(rigs.values())) if len(rigs) == 1 else None
        if rig is None:
            raise ValueError(f"请用 --armature 指定唯一可用骨架，当前 {list(rigs)}")
        config = json.loads(args.map.read_text("utf-8-sig"), object_pairs_hook=unique_fields) if args.map else {}
        result = sample_scene(bpy, rig, args, config)
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            out.write(payload+"\n")
        print("RIG_AUDIT", args.output)
    else:
        print(payload)


if __name__ == "__main__":
    main()
