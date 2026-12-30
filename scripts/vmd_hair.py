"""检查 PMX 发束，生成跟随转头的可编辑发骨 VMD，或制作仅发骨切换为跟随的模型副本。"""
import argparse
import json
import math
from pathlib import Path
import struct
import sys

from hair_motion import Strand, actor, collider_groups, drivers, fk, log_rotation, manual, quat, reduce_keys
from hair_rig import apply_natural_preset, auto_plan, dynamic, follow_copy, head_for, inspect, read_pmx, resolve
from mmd_probe import editable_motion, sjis, unique_fields
from vmd_keys import finite, fixed, integer
from vmd_toolkit import pack_bone_interp


def bake(info, plan, body=None, *, merge=False, replace=False, physics_off=False,
         strength=1., settle=0, tolerance=.06, natural=False):
    rig = info["rig"]
    effective_plan = apply_natural_preset(plan) if natural else plan
    chains, common, exact = resolve(rig, effective_plan)
    if not 0 <= finite(strength) <= 4 or not 0 <= finite(tolerance) <= 1:
        raise ValueError("strength 须在 0..4 内，tolerance 须在 0..1 度内")
    integer(settle, 0, 300)
    if merge and body is None:
        raise ValueError("--merge 需要提供角色动作")
    ids = [i for c in chains for i in c["ids"]]
    selected = {rig[i]["name"] for i in ids}
    physics = [rig[i]["name"] for i in ids if dynamic(rig[i])]
    if physics and not physics_off:
        raise ValueError(f"有 {len(physics)} 根所选骨受刚体驱动。请先用 follow 生成副本，"
                         "或确认播放时跳过物理再传 --physics-off。该参数不会修改模型。")
    base, tracks, start, stop = None, {}, 0, 0
    if body is not None:
        base, start, stop, tracks = actor(body)
    overlap = set(tracks).intersection(selected)
    if overlap and not replace:
        raise ValueError(f"已有发骨轨 {sorted(overlap)}。确认以新轨整条替换后才用 --replace。")
    order = drivers(rig, chains)
    inputs = {rig[i]["name"] for i in order}.intersection(tracks)
    timelines = [common, *[c["keys"] for c in chains], *exact.values()]
    hand_end = max((row[-1][0] for row in timelines if row), default=-1)
    if not inputs and hand_end < 0:
        raise ValueError("没有匹配的父级驱动轨或手工发键，请核对 PMX、VMD 和计划")
    last = max(base["last_key"] if base else 0, hand_end)+settle
    if (last+1)*len(ids) > 8_000_000 or last > 300_000:
        raise ValueError("逐帧采样量过大，请分段处理或减少发束")
    use_colliders = any(c.get("collide", 0.0) > 0.0 for c in chains)
    groups = collider_groups(rig, chains) if use_colliders else {}
    strands = [Strand(rig, c, strength, colliders=groups.get(head_for(rig, c["ids"][0])))
               for c in chains]
    for frame in range(last+1):
        poses = fk(rig, order, tracks, frame)
        hand = manual(common, frame)
        for strand in strands:
            strand.step(poses, frame, hand)

    rows = bytearray()
    curve = pack_bone_interp()
    peaks, final_peak, peak = [], 0., 0.
    for strand in strands:
        ids_here = strand.chain["ids"]
        magnitudes = [math.degrees(math.hypot(*v)) for v in strand.history]
        peaks.append(dict(root=rig[ids_here[0]]["name"], profile=strand.chain["profile"],
                          signal_peak_deg=round(max(magnitudes), 3),
                          peak_frame=magnitudes.index(max(magnitudes)),
                          collision_bones={c["kind"]: rig[c["bone"]]["name"] for c in strand.colliders}
                                          if strand.collide else {},
                          collision_pushes=strand.collision_pushes))
        emitted_peak = -1.
        for k, i in enumerate(ids_here):
            name = rig[i]["name"]
            field = fixed(name, 15)
            if name in exact:
                frames = [(f, quat(v)) for f, v in exact[name]]
            else:
                frames = reduce_keys(strand.rotations(k), tolerance)
            previous = (0., 0., 0., 1.)
            for frame, rotation in frames:
                angle = math.degrees(math.hypot(*log_rotation(rotation)))
                if angle > emitted_peak:
                    emitted_peak = angle
                    peaks[-1].update(output_peak_deg=round(angle, 4), output_bone=name, output_frame=frame)
                peak = max(peak, angle)
                if sum(x*y for x, y in zip(previous, rotation)) < 0:
                    rotation = tuple(-v for v in rotation)
                rows += field + struct.pack("<I7f", frame, 0., 0., 0., *rotation) + curve
                previous = rotation
            final_peak = max(final_peak, angle)
    if peak < 1e-6 and not exact:
        raise ValueError("没有产生可见的发骨旋转。请检查驱动、强度、手工键或改用更低的 --tolerance。")
    count = len(rows)//111
    if merge:
        retained = b"".join(body[p:p+111] for p in range(start+4, stop, 111)
                            if sjis(body[p:p+15]) not in selected)
        output = (body[:start] + struct.pack("<I", len(retained)//111+count) +
                  retained + rows + body[stop:])
    else:
        try:
            target = fixed(info["name"], 20)
        except ValueError:
            target = fixed("Hair", 20)
        output = (b"Vocaloid Motion Data 0002".ljust(30, b"\0") + target +
                  struct.pack("<I", count) + rows + bytes(20))
    checked = editable_motion(output)
    warnings = []
    loss = []
    if merge:
        for name in sorted(overlap):
            frames = [f for f,pos,_,_ in tracks[name] if any(pos)]
            if frames:
                loss.append(dict(bone=name, count=len(frames), frames=frames))
    if loss:
        warnings.append(f"整轨替换将清除 {len(loss)} 根发骨的 {sum(t['count'] for t in loss)} 个非零位移键。"
                        "请核对 translation_loss 中的骨名与帧号。")
    incomplete = [p["root"] for p, st in zip(peaks, strands)
                  if st.collide and len(p["collision_bones"]) < 3]
    if incomplete:
        warnings.append(f"{len(incomplete)} 束未识别完整头颈胸，已跳过未识别的碰撞体。请核对 signals 内的 collision_bones")
    if use_colliders and (exact or common or any(c["keys"] for c in chains)):
        warnings.append("手工叠加和单骨覆盖在碰撞求解后生效，请在宿主复查最终轨道")
    if peak < 1e-6:
        warnings.append("所选发轨均为零旋转，已保留显式登记的回零键")
    if physics:
        warnings.append("发骨存在动态刚体，播放时确保这些刚体不再驱动发骨")
    if any(dynamic(rig[i]) or rig[i]["flags"] & 0x0320 for i in order):
        warnings.append("父级含物理、IK 或追加变换，普通 FK 估算可能与宿主不同")
    if final_peak > .15:
        warnings.append("结束时仍有明显局部角度，请检查末帧，按需加回零键或 --settle 30")
    natural_chains = sum(1 for st in strands if st.natural)
    total_pushes = sum(st.collision_pushes for st in strands)
    report = dict(translation_loss=loss, mode="merged" if merge else "hair-only",
                  solver="coupled-chain" if natural_chains == len(strands) else ("hybrid" if natural_chains else "classic"),
                  chains=len(chains), bones=len(ids),
                  drivers=sorted(inputs), manual_tracks=sorted(exact), dynamic_bones=len(physics),
                  overlap=sorted(overlap), replaced=sorted(overlap) if merge else [],
                  hair_keys=count, last_key=checked["last_key"], tolerance_deg=tolerance,
                  max_joint_deg=round(peak, 4), final_joint_deg=round(final_peak, 4),
                  collision_pushes=total_pushes,
                  signals=peaks, warnings=warnings)
    return output, report


def new_file(path, data):
    with path.open("xb") as out:
        out.write(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("inspect", help="检查发束、权重和物理，导出可调计划")
    gen = sub.add_parser("bake", help="从身体动作或手工发键生成 VMD")
    copy = sub.add_parser("follow", help="只改所选发骨的动态刚体为骨骼跟随，在模型同目录另存 PMX")
    for opt in (scan, gen, copy):
        opt.add_argument("model", type=Path)
        opt.add_argument("--plan", type=Path, help="UTF-8 JSON。inspect 新建计划，其他命令读取计划")
        if opt != scan:
            opt.add_argument("--output", "-o", type=Path, help="新文件路径")
            opt.add_argument("--dry-run", action="store_true", help="仅在内存试算并回读")
    scan.add_argument("--natural", action="store_true", help="在导出计划中写入自然多段耦合物理默认参数")
    gen.add_argument("motion", type=Path, nargs="?", help="角色动作 VMD，纯手工时可省略")
    gen.add_argument("--merge", action="store_true", help="包含原动作其余轨道，默认只写发骨")
    gen.add_argument("--replace", action="store_true", help="允许已有同名发骨整轨被新结果取代")
    gen.add_argument("--physics-off", action="store_true", help="确认播放时所选发骨不会再由物理驱动")
    gen.add_argument("--natural", action="store_true", help="启用多段耦合自然物理（重力垂坠、离心扬起、空气阻力、防穿模）")
    gen.add_argument("--strength", type=float, default=1., help="跟随幅度倍率 0..4，独立于手工键")
    gen.add_argument("--settle", type=int, default=0, help="末尾另留多少帧回落，默认保持原长度")
    gen.add_argument("--tolerance", type=float, default=.06, help="每骨减键允许角度误差 0..1 度，0 逐帧")
    args = parser.parse_args(argv)
    try:
        if args.model.suffix.lower() != ".pmx":
            raise ValueError("发骨工具需要 PMX 2.0 或 2.1")
        data = args.model.read_bytes()
        info = read_pmx(data)
        if args.cmd == "inspect":
            report, plan = inspect(info, natural=args.natural)
            if args.plan:
                if args.plan.suffix.lower() != ".json":
                    raise ValueError("计划请使用新的 .json 路径")
                new_file(args.plan, (json.dumps(plan, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
                report["plan"] = str(args.plan)
        else:
            suffix = ".pmx" if args.cmd == "follow" else ".vmd"
            if not args.dry_run and (not args.output or args.output.suffix.lower() != suffix):
                raise ValueError(f"请提供新的 {suffix} 输出路径，或使用 --dry-run")
            if args.plan:
                plan = json.loads(args.plan.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
                skipped = []
            else:
                plan, skipped = auto_plan(info["rig"])
            if args.cmd == "follow":
                if not args.dry_run and args.output.resolve().parent != args.model.resolve().parent:
                    raise ValueError("为保留相对贴图路径，PMX 副本应与原件同目录")
                output, report = follow_copy(data, info, resolve(info["rig"], plan)[0])
            else:
                body = args.motion.read_bytes() if args.motion else None
                output, report = bake(info, plan, body, merge=args.merge, replace=args.replace,
                                      physics_off=args.physics_off, strength=args.strength,
                                      settle=args.settle, tolerance=args.tolerance,
                                      natural=args.natural)
            report.update(skipped=skipped, dry_run=args.dry_run)
            if not args.dry_run:
                new_file(args.output, output)
                report["output"] = str(args.output)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, OverflowError, struct.error) as exc:
        sys.stderr.write(f"发骨处理失败，{exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
