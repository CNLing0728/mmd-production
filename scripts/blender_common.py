"""Shared helpers. Run blender_stage.py / blender_review.py inside Blender."""
from pathlib import Path
import sys
import bpy


def cli():
    if not bpy.app.background:
        raise RuntimeError("Use a separate Blender --background process")
    return sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []


def enable_mmd():
    import addon_utils
    import importlib.util
    names = ["bl_ext.user_default.mmd_tools", "mmd_tools"]
    for repo in getattr(getattr(bpy.context.preferences, "extensions", None), "repos", []):
        names.append("bl_ext." + repo.module + ".mmd_tools")
    for name in dict.fromkeys(names):
        try:
            if importlib.util.find_spec(name) is None:
                continue
        except (ImportError, AttributeError, ValueError):
            continue
        if addon_utils.enable(name, default_set=True, persistent=False):
            print("MMD_ADDON", name, flush=True)
            return name
    raise RuntimeError("Install and enable MMD-Blender/mmd_tools for this Blender version first")


def operator(op, required, **optional):
    fields = set(op.get_rna_type().properties.keys())
    if not fields.issuperset(required):
        raise RuntimeError(f"{op} lacks required parameters: {set(required)-fields}")
    result = op(**required, **{k:v for k,v in optional.items() if k in fields})
    if "FINISHED" not in result:
        raise RuntimeError(f"{op} returned {result}")


def fcurves(action):
    if hasattr(action, "layers") and len(action.layers):
        for layer in action.layers:
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    yield from bag.fcurves
    else:
        yield from getattr(action, "fcurves", ())


def set_png(render):
    fmt = render.image_settings
    if hasattr(fmt, "media_type"):
        fmt.media_type = "IMAGE"
    fmt.file_format = "PNG"
    fmt.color_mode = "RGB"
    fmt.color_depth = "8"
    fmt.compression = 15


def media():
    result = {}
    for group, source in (("images", bpy.data.images), ("sounds", bpy.data.sounds)):
        stats = {"packed": 0, "external": 0, "missing": []}
        for item in source:
            if group == "images" and item.source in {"GENERATED", "VIEWER"}:
                continue
            if item.packed_file:
                stats["packed"] += 1
            elif item.filepath:
                stats["external"] += 1
                if not Path(bpy.path.abspath(item.filepath, library=item.library)).is_file():
                    stats["missing"].append(item.name)
        result[group] = stats
    return result
