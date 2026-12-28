#!/usr/bin/env python3
"""
EXPERIMENTAL headless Blender + mmd_tools automation starter
(`blender --background --python blender_mmd_pipeline.py -- ...`).

Status: syntax-checked against Python 3.12 only; NOT run end-to-end in Blender here.
mmd_tools v4.x operator names/parameters and Blender's render API change between releases.
Test on a COPY, expect to adjust enum/operator names, and do not claim native-equivalent
physics/IK. For native fidelity use MMDBridge from a clean MMD project.

Automates:
  1. Clean scene initialization & 30 FPS timeline alignment (crucial before VMD import!).
  2. Importing PMX/PMD character model (& optional stage PMX) via `mmd_tools` with consistent scale (default 0.08 = meters).
  3. Applying character motion .vmd, lip/facial .vmd, camera .vmd, and syncing .wav audio into Blender VSE.
  4. Optional NPR Cel-Shading upgrade: automated Head-bound Sphere Normal Transfer (`Normal Edit`) + Solidify Inverted-Hull Outline.
  5. Attempting to update the experimental Blender rigid-body world (best-effort; not native MMD equivalent).
  6. Exporting Alembic (.abc) for Marvelous Designer / C4D Octane / UE5 Geometry Cache, FBX (.fbx), or rendering MP4 video!

Usage example:
  blender --background --python blender_mmd_pipeline.py -- \
      --model "character.pmx" \
      --motion "dance.vmd" \
      --lips "lips.vmd" \
      --camera "camera.vmd" \
      --audio "song.wav" \
      --face-normal-sphere \
      --outline 0.0025 \
      --export-abc "out/character_baked.abc" \
      --render-mp4 "out/preview.mp4" \
      --frame-end 900
"""

from __future__ import annotations

import argparse
import os
import sys


def parse_cli_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description="Blender Headless MMD Pipeline")
    p.add_argument("--model", required=True, help="Path to character .pmx/.pmd")
    p.add_argument("--stage", help="Optional path to stage .pmx/.pmd")
    p.add_argument("--motion", help="Path to character body motion .vmd")
    p.add_argument("--lips", help="Optional path to facial/lip-sync .vmd")
    p.add_argument("--camera", help="Optional path to camera .vmd")
    p.add_argument("--audio", help="Optional path to .wav/.mp3 audio track")
    p.add_argument("--scale", type=float, default=0.08, help="Unified MMD import scale (0.08 = real-world meters)")
    p.add_argument("--margin", type=int, default=10, help="Warm-up margin frames before frame 0 for physics")
    p.add_argument("--fps", type=int, default=30, help="Timeline FPS (must be 30 for standard MMD VMDs)")
    p.add_argument("--frame-start", type=int, default=1)
    p.add_argument("--frame-end", type=int, default=300)
    p.add_argument("--no-physics", action="store_true", help="Skip rigid-body physics build")
    p.add_argument("--face-normal-sphere", action="store_true", help="Attach UV sphere normal transfer to Head bone")
    p.add_argument("--outline", type=float, default=0.0, help="Add Inverted-Hull Solidify outline thickness (e.g. 0.002)")
    p.add_argument("--engine", choices=["EEVEE", "CYCLES"], default="EEVEE")
    p.add_argument("--res-x", type=int, default=1920)
    p.add_argument("--res-y", type=int, default=1080)
    p.add_argument("--export-abc", help="Export baked Alembic (.abc) to path")
    p.add_argument("--export-fbx", help="Export baked FBX (.fbx) to path")
    p.add_argument("--render-mp4", help="Render H.264 MP4 animation to path")
    return p.parse_args(argv)


def ensure_mmd_tools_enabled(bpy) -> None:
    for addon_name in ("mmd_tools", "bl_ext.blender_org.mmd_tools", "bl_ext.user_default.mmd_tools"):
        try:
            bpy.ops.preferences.addon_enable(module=addon_name)
            if hasattr(bpy.ops, "mmd_tools"):
                print(f"[MMD Pipeline] Enabled addon module: {addon_name}")
                return
        except Exception:
            continue
    if not hasattr(bpy.ops, "mmd_tools"):
        raise RuntimeError(
            "mmd_tools addon is not installed in Blender! Install 'MMD Tools' from Blender 4.2+ Extensions "
            "or https://github.com/MMD-Blender/blender_mmd_tools"
        )


def find_mmd_hierarchy(root_obj):
    armature = None
    meshes = []
    stack = [root_obj]
    while stack:
        cur = stack.pop()
        if cur.type == "ARMATURE":
            armature = cur
        elif cur.type == "MESH":
            meshes.append(cur)
        stack.extend(list(cur.children))
    return armature, meshes


def attach_face_normal_sphere(bpy, armature, meshes) -> None:
    if not armature or "頭" not in armature.pose.bones:
        print("[MMD Pipeline] Skipping face normal sphere: '頭' (Head) bone not found.")
        return
    head_bone = armature.data.bones["頭"]
    head_world_pos = armature.matrix_world @ head_bone.head_local

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.14, location=head_world_pos)
    sphere = bpy.context.active_object
    sphere.name = "MMD_FaceNormalProxySphere"
    sphere.hide_render = True
    sphere.display_type = "WIRE"

    con = sphere.constraints.new(type="CHILD_OF")
    con.target = armature
    con.subtarget = "頭"

    for mesh_obj in meshes:
        # Look for facial material slots ('顔', 'face', 'skin') to narrow down if vertex group exists
        mod = mesh_obj.modifiers.new(name="MMD_FaceNormalTransfer", type="NORMAL_EDIT")
        mod.mode = "RADIAL"
        mod.target = sphere
        if "Face_Normal" in mesh_obj.vertex_groups:
            mod.vertex_group = "Face_Normal"
    print("[MMD Pipeline] Attached Head-bound Face Normal Transfer Sphere.")


def add_inverted_hull_outline(bpy, meshes, thickness: float) -> None:
    outline_mat = bpy.data.materials.new(name="MMD_NPR_Outline")
    outline_mat.use_nodes = True
    outline_mat.use_backface_culling = True
    nodes = outline_mat.node_tree.nodes
    nodes.clear()
    out_node = nodes.new(type="ShaderNodeOutputMaterial")
    emi_node = nodes.new(type="ShaderNodeEmission")
    emi_node.inputs["Color"].default_value = (0.04, 0.025, 0.03, 1.0)
    emi_node.inputs["Strength"].default_value = 1.0
    outline_mat.node_tree.links.new(emi_node.outputs["Emission"], out_node.inputs["Surface"])

    for mesh_obj in meshes:
        mesh_obj.data.materials.append(outline_mat)
        mat_offset = len(mesh_obj.data.materials) - 1
        solid = mesh_obj.modifiers.new(name="MMD_InvertedHullOutline", type="SOLIDIFY")
        solid.thickness = thickness
        solid.offset = 1.0
        solid.use_flip_normals = True
        solid.material_offset = mat_offset
    print(f"[MMD Pipeline] Applied Inverted-Hull NPR Outline (thickness={thickness}).")


def run_pipeline() -> None:
    import bpy

    args = parse_cli_args()
    if not bpy.app.background:
        raise RuntimeError("Use Blender --background in a separate process")
    outputs = [os.path.normcase(os.path.abspath(v)) for v in
               (args.export_abc, args.export_fbx, args.render_mp4) if v]
    if any(os.path.exists(p) for p in outputs) or len(outputs) != len(set(outputs)):
        raise ValueError("Choose distinct, new output paths")

    # 1. Reset scene & lock FPS BEFORE VMD import
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_mmd_tools_enabled(bpy)
    scene = bpy.context.scene
    scene.render.fps = args.fps
    scene.frame_start = args.frame_start
    scene.frame_end = args.frame_end
    scene.render.resolution_x = args.res_x
    scene.render.resolution_y = args.res_y
    scene.render.resolution_percentage = 100

    # Configure render engine (Blender 3.6 vs 4.2+ EEVEE Next compatibility)
    if args.engine == "CYCLES":
        scene.render.engine = "CYCLES"
    else:
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except TypeError:
            scene.render.engine = "BLENDER_EEVEE"

    # Basic studio 3-point sunlight + world ambient
    world = bpy.data.worlds.new("MMD_World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.18, 0.19, 0.24, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN", location=(3.0, -4.0, 5.0))
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.rotation_euler = (0.85, 0.15, 0.55)

    # 2. Import Optional Stage
    if args.stage:
        bpy.ops.mmd_tools.import_model(
            "EXEC_DEFAULT",
            filepath=os.path.abspath(args.stage),
            scale=args.scale,
            clean_model=False,
        )

    # 3. Import Character Model
    print(f"[MMD Pipeline] Importing character PMX: {args.model}")
    bpy.ops.mmd_tools.import_model(
        "EXEC_DEFAULT",
        filepath=os.path.abspath(args.model),
        scale=args.scale,
        clean_model=False,
    )
    char_root = bpy.context.active_object
    armature, meshes = find_mmd_hierarchy(char_root)

    # 4. Import Body Motion & Lip-Sync VMDs
    for vmd_path in (args.motion, args.lips):
        if not vmd_path:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        char_root.select_set(True)
        if armature:
            armature.select_set(True)
            bpy.context.view_layer.objects.active = armature
        for m in meshes:
            m.select_set(True)
        print(f"[MMD Pipeline] Importing motion VMD: {vmd_path}")
        bpy.ops.mmd_tools.import_vmd(
            "EXEC_DEFAULT",
            filepath=os.path.abspath(vmd_path),
            scale=args.scale,
            margin=args.margin,
        )

    # 5. Optional NPR Upgrades
    if args.face_normal_sphere:
        attach_face_normal_sphere(bpy, armature, meshes)
    if args.outline > 0.0:
        add_inverted_hull_outline(bpy, meshes, args.outline)

    # 6. Build Physics
    if not args.no_physics and hasattr(bpy.ops.mmd_tools, "rigid_body_world_update"):
        bpy.ops.object.select_all(action="DESELECT")
        char_root.select_set(True)
        bpy.context.view_layer.objects.active = char_root
        try:
            # mmd_tools v4 main renamed/replaced the old build_rig operator.
            bpy.ops.mmd_tools.rigid_body_world_update("EXEC_DEFAULT")
            if scene.rigidbody_world and scene.rigidbody_world.point_cache:
                scene.rigidbody_world.point_cache.frame_start = min(1, args.frame_start - args.margin)
                scene.rigidbody_world.point_cache.frame_end = args.frame_end
            print("[MMD Pipeline] Requested experimental rigid-body world update (verify; not MMD-equivalent).")
        except Exception as exc:
            print(f"[MMD Pipeline] Warning building physics rig: {exc}")

    # 7. Import or Create Camera
    if args.camera:
        bpy.ops.object.camera_add(location=(0.0, -3.5, 1.3), rotation=(1.5708, 0.0, 0.0))
        cam = bpy.context.active_object
        scene.camera = cam
        bpy.ops.object.select_all(action="DESELECT")
        cam.select_set(True)
        bpy.context.view_layer.objects.active = cam
        bpy.ops.mmd_tools.import_vmd(
            "EXEC_DEFAULT",
            filepath=os.path.abspath(args.camera),
            scale=args.scale,
            margin=args.margin,
        )
        # mmd_tools parents camera under an MMD_Camera empty; ensure scene.camera points to actual CAMERA object
        for obj in scene.objects:
            if obj.type == "CAMERA":
                scene.camera = obj
                break
    else:
        bpy.ops.object.camera_add(location=(0.0, -3.2, 1.25), rotation=(1.52, 0.0, 0.0))
        scene.camera = bpy.context.active_object

    # 8. Attach Audio in VSE
    if args.audio:
        if not scene.sequence_editor:
            scene.sequence_editor_create()
        seqs = getattr(scene.sequence_editor, "strips", None) or getattr(scene.sequence_editor, "sequences", None)
        if seqs is not None:
            seqs.new_sound(name="MMD_Audio", filepath=os.path.abspath(args.audio), channel=1, frame_start=1)

    # 9. Exports & Rendering
    if args.export_abc:
        abc_out = os.path.abspath(args.export_abc)
        os.makedirs(os.path.dirname(abc_out), exist_ok=True)
        bpy.ops.object.select_all(action="DESELECT")
        for m in meshes:
            m.select_set(True)
        bpy.ops.wm.alembic_export(
            filepath=abc_out,
            start=args.frame_start,
            end=args.frame_end,
            selected=True,
            uvs=True,
            normals=True,
            packuv=False,
        )
        print(f"[MMD Pipeline] Exported baked Alembic cache: {abc_out}")

    if args.export_fbx:
        fbx_out = os.path.abspath(args.export_fbx)
        os.makedirs(os.path.dirname(fbx_out), exist_ok=True)
        bpy.ops.object.select_all(action="DESELECT")
        if armature:
            armature.select_set(True)
        for m in meshes:
            m.select_set(True)
        bpy.ops.export_scene.fbx(
            filepath=fbx_out,
            use_selection=True,
            bake_anim=True,
            add_leaf_bones=False,
            mesh_smooth_type="FACE",
        )
        print(f"[MMD Pipeline] Exported baked FBX: {fbx_out}")

    if args.render_mp4:
        mp4_out = os.path.abspath(args.render_mp4)
        os.makedirs(os.path.dirname(mp4_out), exist_ok=True)
        scene.render.filepath = mp4_out
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "HIGH"
        scene.render.ffmpeg.audio_codec = "AAC" if args.audio else "NONE"
        print(f"[MMD Pipeline] Rendering MP4 animation ({args.frame_start}..{args.frame_end}) -> {mp4_out}")
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    run_pipeline()
