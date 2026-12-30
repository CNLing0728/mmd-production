#!/usr/bin/env python3
"""mmd-production 的 AI 执行前哨：探测工具、初始化项目状态、记录阶段产物。

所有子命令向 stdout 输出 UTF-8 JSON，方便 agent 解析。
只检测/记录，不自动安装软件，不伪造渲染结果。
"""
from __future__ import annotations

import argparse
import hashlib
import tempfile
import importlib.util
import json
import os
import platform
import fnmatch
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mmd_audit import run as audit_run
from mmd_probe import texture_status

STAGES = [
    "intake", "probed", "assets_audited", "blocking_ready",
    "animation_ready", "physics_ready", "lookdev_ready",
    "preview_passed", "final_ready", "verified",
]
RESULTS = {"in_progress", "passed", "failed", "blocked"}
DIRS = [
    "00_source", "10_work", "20_render/stills", "20_render/preview",
    "20_render/final_frames", "30_audio", "40_delivery", "90_logs",
]


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def emit(obj: Any) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _walk_limited(root: Path, wanted: set[str], excluded: set[str],
                  max_depth: int = 2, limit: int = 40) -> list[Path]:
    found: list[Path] = []
    if not root.is_dir():
        return found
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        try:
            depth = len(here.relative_to(root).parts)
        except ValueError:
            continue
        if depth >= max_depth:
            dirnames[:] = []
        dirnames[:] = [
            d for d in dirnames
            if d.lower() not in excluded and not d.startswith(".")
        ]
        for name in filenames:
            low = name.lower()
            if any(fnmatch.fnmatchcase(low, pat) for pat in wanted):
                found.append(here / name)
                if len(found) >= limit:
                    return found
    return found


def _candidate_roots(project: Path | None) -> list[Path]:
    roots = [Path.cwd()]
    if project is not None:
        roots.append(project.resolve())
    home = Path.home()
    roots += [home / "Desktop", home / "Downloads", home / "Documents"]
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        v = os.environ.get(key)
        if v:
            roots.append(Path(v))
    # Only direct, predictable Windows locations; no whole-drive recursion.
    roots += [Path("C:/MMD"), Path("D:/MMD"), Path("C:/Tools"), Path("D:/Tools")]
    seen: set[str] = set()
    out: list[Path] = []
    for p in roots:
        try:
            k = str(p.resolve()).lower()
        except OSError:
            k = str(p).lower()
        if k not in seen and p.is_dir():
            seen.add(k)
            out.append(p)
    return out


def steam_blenders(steam: Path) -> list[Path]:
    """List installed Blender candidates. A discovery result never authorizes execution."""
    roots = [steam]
    config = steam / "steamapps" / "libraryfolders.vdf"
    try:
        if config.is_file() and config.stat().st_size < 1_048_576:
            text = config.read_text(encoding="utf-8-sig", errors="replace")
            for raw in re.findall(r'(?im)^\s*"path"\s+"([^"]+)"', text):
                library = Path(raw.replace("\\\\", "\\"))
                if library.is_absolute() and not str(library).startswith(("\\\\", "//")):
                    roots.append(library)
    except OSError:
        pass
    candidates = [root / "steamapps" / "common" / "Blender" / "blender.exe"
                  for root in dict.fromkeys(roots)]
    return [p for p in candidates if p.is_file()]


def registered_blender(label, location):
    """Read only a local installation directory, never a command line or an icon."""
    if not isinstance(label,str) or not re.fullmatch(r"Blender(?:\s+\d[\d.]*(?:\s+LTS)?)?",label.strip(),re.I):
        return None
    if not isinstance(location,str) or not re.fullmatch(r'[a-zA-Z]:[\\/][^:*?"<>|\x00-\x1f]*',location):
        return None
    if any(part.endswith((".", " ")) for part in re.split(r"[\\/]",location)):
        return None
    file = Path(location) / "blender.exe"
    return file if file.is_file() else None


def uninstall_blenders(reg):
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (reg.HKEY_LOCAL_MACHINE, reg.HKEY_CURRENT_USER):
        for view in (reg.KEY_WOW64_64KEY, reg.KEY_WOW64_32KEY):
            try:
                with reg.OpenKey(hive, path, 0, reg.KEY_READ | view) as root:
                    for i in range(reg.QueryInfoKey(root)[0]):
                        try:
                            with reg.OpenKey(root, reg.EnumKey(root,i)) as key:
                                label = reg.QueryValueEx(key,"DisplayName")[0]
                                location = reg.QueryValueEx(key,"InstallLocation")[0]
                            file = registered_blender(label,location)
                            if file:
                                yield file
                        except OSError:
                            continue
            except OSError:
                continue


def windows_blender_candidates() -> list[Path]:
    if os.name != "nt":
        return []
    import winreg
    found = list(uninstall_blenders(winreg))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
        if isinstance(steam_path, str) and re.match(r"^[a-zA-Z]:[\\/]", steam_path):
            found.extend(steam_blenders(Path(steam_path)))
    except OSError:
        pass
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(var):
            found.extend(steam_blenders(Path(os.environ[var]) / "Steam"))
    return found


def find_tools(project: Path | None = None) -> dict[str, list[str]]:
    excluded = {
        "node_modules", ".git", ".venv", "venv", "site-packages", "appdata",
        "windows", "program files", "program files (x86)", "programdata",
        "dsh-runtimes", "dsh-recall-snapshots", "dsh-workbuddy", "llm-deepseek",
    }
    specs = {
        "mmd": {"mikumikudance.exe", "mikumikudance*.exe"},
        "pmxeditor": {"pmxeditor.exe", "pmxeditor_*.exe"},
        "blender": {"blender.exe"},
        "nanoem": {"nanoem.exe"},
        "ffmpeg": {"ffmpeg.exe"},
        "ffprobe": {"ffprobe.exe"},
    }
    result: dict[str, list[str]] = {}
    for key, names in specs.items():
        candidates = [str(p) for p in windows_blender_candidates()] if key == "blender" else []
        for n in sorted(names):
            if "*" not in n:
                hit = shutil.which(n)
                if hit:
                    candidates.append(hit)
        for root in _candidate_roots(project):
            for p in _walk_limited(root, names, excluded, max_depth=2):
                candidates.append(str(p))
        unique: list[str] = []
        for c in candidates:
            try:
                k = str(Path(c).resolve()).lower()
            except OSError:
                k = c.lower()
            if k not in {str(Path(u).resolve()).lower() for u in unique}:
                unique.append(c)
        result[key] = unique
    return result


def _run(cmd: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        out = (p.stdout or b"") + b"\n" + (p.stderr or b"")
        return p.returncode, out.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, f"{type(exc).__name__}: {exc}"


def executable(name: str) -> str | None:
    """Discovery is advisory. Do not launch candidates found next to downloads."""
    override = os.environ.get("MMD_" + name.upper())
    if override:
        path = Path(override)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("Invalid MMD_" + name.upper() + " executable")
        return str(path.resolve())
    # Only consult explicit PATH entries. Never search the working folder implicitly.
    for folder in os.get_exec_path():
        folder = folder.strip('"')
        if not folder or not Path(folder).is_absolute():
            continue
        if Path(folder).resolve() == Path.cwd().resolve():
            continue
        file = Path(folder) / (name + ".exe" if os.name == "nt" else name)
        if file.is_file() and os.access(file, os.X_OK):
            return str(file.absolute())
    return None


def probe(project: Path | None = None, deep: bool = False) -> dict[str, Any]:
    tools = find_tools(project)
    ffmpeg, blender = executable("ffmpeg"), executable("blender")
    for name, hit in (("ffmpeg", ffmpeg), ("blender", blender), ("ffprobe", executable("ffprobe"))):
        if hit:
            tools[name] = list(dict.fromkeys([hit, *tools[name]]))
    encoders: list[str] = []
    ffmpeg_probe = ""
    if ffmpeg:
        code, txt = _run([ffmpeg, "-hide_banner", "-encoders"], 15)
        if code == 0:
            for line in txt.splitlines():
                m = re.match(r"^\s*[VAS][\w.]{5}\s+(\S+)\s", line)
                if m:
                    encoders.append(m.group(1))
        else:
            ffmpeg_probe = txt[-800:]
    enc_tokens = set(encoders)
    modules = {}
    for mod in ("numpy", "scipy", "cv2", "skimage", "PIL", "matplotlib",
                "torch", "yaml", "mmdance"):
        modules[mod] = importlib.util.find_spec(mod) is not None

    blender_version = None
    blender_error = None
    blender_ok = None
    mmd_tools_loaded: bool | None = None
    if blender and deep:
        code, txt = _run([blender, "-b", "--disable-autoexec", "--python-exit-code", "1", "--python-expr",
                          "import bpy; print('MMD_TOOLS_LOADED=' + str('mmd_tools' in dir(bpy.ops)))"],
                         40)
        blender_version = next((ln.strip() for ln in txt.splitlines() if ln.startswith("Blender ")), None)
        marker = re.search(r"(?m)^MMD_TOOLS_LOADED=(True|False)\s*$", txt)
        blender_ok = bool(code == 0 and marker)
        if blender_ok:
            mmd_tools_loaded = marker.group(1) == "True"
        else:
            blender_error = (txt.strip() or f"Blender returned {code} without the expected probe result")[-800:]

    project_audit = None
    if project is not None and project.is_dir():
        project_audit = audit_run([str(project)], require_assets=False)["summary"]

    result: dict[str, Any] = {
        "probed_at": utcnow(),
        "os": platform.system(),
        "python": sys.version.split()[0],
        "tools": {k: v[:5] for k, v in tools.items()},
        "ffmpeg": {
            "path": ffmpeg,
            "encoders_present": {
                k: k in enc_tokens for k in (
                    "libx264", "libx265", "libkvazaar", "h264_mf", "hevc_mf",
                    "libvpx-vp9", "libaom-av1", "aac",
                )
            },
            "probe_error": ffmpeg_probe or None,
        },
        "python_modules": modules,
        "blender_path": blender,
        "blender_version": blender_version,
        "blender_probe_ok": blender_ok,
        "blender_probe_error": blender_error,
        "mmd_tools_loaded": mmd_tools_loaded,
        "project_audit": project_audit,
        "capabilities": {
            "native_mmd_editor_present": bool(tools["mmd"]),
            "pmxeditor_present": bool(tools["pmxeditor"]),
            "blender_present": bool(blender),
            "blender_candidates_found": bool(tools["blender"]),
            "mmdance_package_present": modules["mmdance"],
            "offline_asset_audit": True,
            "ffmpeg_present": bool(ffmpeg and encoders),
        },
        "policy": [
            "候选路径只供核对。FFmpeg 探测会列出编码器，实际能否编码仍需短样验证。",
            "blender_present 只表示路径已配置。blender_candidates_found 仅表示有候选。核实路径后，可在当前进程设置 MMD_BLENDER 并用 --deep 测试启动。",
            "doctor 不安装任何软件；需要 --deep 才会启动 Blender 无人值守查 mmd_tools 是否加载。",
        ],
    }
    return result


def init_project(root: Path, title: str, force: bool = False) -> dict[str, Any]:
    root = root.resolve()
    state_file = root / "mmd_state.json"
    if state_file.is_symlink() or getattr(state_file, "is_junction", lambda: False)():
        raise ValueError("状态文件不能是链接")
    if state_file.exists() and not force:
        raise FileExistsError(f"{state_file} 已存在；用 status 读取，或 --force 只重置状态不删文件")
    root.mkdir(parents=True, exist_ok=True)
    for d in DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    state = {
        "schema_version": 1,
        "title": title,
        "created_at": utcnow(),
        "updated_at": utcnow(),
        "current_stage": "intake",
        "last_result": "in_progress",
        "plan": {},
        "artifacts": [],
        "history": [],
    }
    _save_state(root, state, create=not force)
    return {"project": str(root), "state_file": str(state_file), "dirs": DIRS, "stage": "intake"}


def _save_state(root: Path, state: dict[str, Any], create: bool = False) -> None:
    target = root.resolve() / "mmd_state.json"
    data = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    if create:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(data)
        return
    # A cancelled write leaves the previous valid state intact.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, prefix=".mmd-state-",
                                     suffix=".tmp", delete=False) as stream:
        stream.write(data)
    os.replace(stream.name, target)


def artifact_evidence(root: Path, paths: list[str], with_digest: bool) -> list[dict[str, Any]]:
    evidence = []
    for item in dict.fromkeys(paths):
        if not isinstance(item, str) or not item.strip():
            raise ValueError("请填写有效的产物路径")
        path = root.resolve() / item
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"产物不存在、不是文件或内容为空: {item}")
        row = {"path": item, "bytes": path.stat().st_size}
        if with_digest:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            row["sha256"] = digest.hexdigest()
        evidence.append(row)
    return evidence


def check_latest(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Verify current bytes, not artistic quality. Never upgrade a recorded status."""
    recent = state["history"][-1] if state["history"] else {}
    if recent.get("stage") != "verified" or recent.get("result") != "passed":
        return {"files_match": None, "reason": "最近一次记录并非最终验收通过"}
    if not recent.get("file_evidence") or not recent.get("artifacts"):
        return {"files_match": None, "reason": "旧记录无校验值，需要重新检查"}
    # These paths may have come from a project supplied by somebody else.
    if not isinstance(recent["artifacts"], list):
        return {"files_match": None, "reason": "验收记录中的路径格式无效"}
    base = root.resolve()
    try:
        for item in recent["artifacts"]:
            if not isinstance(item, str) or ".." in Path(item).parts:
                return {"files_match": None, "reason": "请手动核对无效或跨目录的产物路径"}
            named = Path(item)
            if named.is_absolute():
                if not named.is_relative_to(base):
                    return {"files_match": None, "reason": "请手动核对项目外的产物"}
                named = named.relative_to(base)
            if texture_status(base, str(named)) == "outside_or_invalid":
                return {"files_match": None, "reason": "请手动核对项目外或通过链接引用的产物"}
        current = artifact_evidence(root, recent["artifacts"], with_digest=True)
    except (ValueError, OSError) as exc:
        return {"files_match": False, "reason": str(exc)}
    ok = current == recent["file_evidence"]
    return {"files_match": ok, "reason": "产物与验收时字节一致" if ok else "产物内容已变，需重新验收"}


def load_state(root: Path) -> dict[str, Any]:
    p = root.resolve() / "mmd_state.json"
    if not p.is_file():
        raise FileNotFoundError(f"找不到 {p}；先运行 init")
    if p.is_symlink():
        raise ValueError("状态文件不能是链接")
    return json.loads(p.read_text(encoding="utf-8-sig"))


def record(root: Path, stage: str, result: str, artifacts: list[str],
           note: str = "") -> dict[str, Any]:
    if stage not in STAGES:
        raise ValueError(f"未知阶段 {stage}; 可用: {STAGES}")
    if result not in RESULTS:
        raise ValueError(f"未知结果 {result}; 可用: {sorted(RESULTS)}")
    state = load_state(root)
    now = utcnow()
    entry = {
        "time": now, "stage": stage, "result": result,
        "artifacts": artifacts, "note": note,
    }
    if result == "passed":
        if stage in {"preview_passed", "final_ready", "verified"} and not artifacts:
            raise ValueError("预览、成片或最终验收通过需关联实际文件，请用 --artifact 指定")
        if stage == "verified" and not note.strip():
            raise ValueError("请用 --note 简述实际做过的验收")
        if artifacts:
            entry["file_evidence"] = artifact_evidence(root, artifacts, with_digest=stage == "verified")
    state["history"].append(entry)
    state["updated_at"] = now
    state["last_result"] = result
    if result == "passed":
        state["current_stage"] = stage
        for a in artifacts:
            if a not in state["artifacts"]:
                state["artifacts"].append(a)
    _save_state(root, state)
    return {"recorded": entry, "current_stage": state["current_stage"]}


def main() -> int:
    parser = argparse.ArgumentParser(description="mmd-production AI 执行前哨")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_doctor = sub.add_parser("doctor", help="探测可用软件/编码器与项目资产")
    p_doctor.add_argument("--project", type=Path, default=None)
    p_doctor.add_argument("--deep", action="store_true")
    p_init = sub.add_parser("init", help="创建 MMD 项目目录与 mmd_state.json")
    p_init.add_argument("project", type=Path)
    p_init.add_argument("--title", default="Untitled MMD Project")
    p_init.add_argument("--force", action="store_true")
    p_rec = sub.add_parser("record", help="记录阶段结果与产物路径")
    p_rec.add_argument("project", type=Path)
    p_rec.add_argument("--stage", required=True, choices=STAGES)
    p_rec.add_argument("--result", required=True, choices=sorted(RESULTS))
    p_rec.add_argument("--artifact", action="append", default=[])
    p_rec.add_argument("--note", default="")
    p_stat = sub.add_parser("status", help="读取项目状态")
    p_stat.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "doctor":
            emit(probe(args.project, args.deep))
        elif args.cmd == "init":
            emit(init_project(args.project, args.title, args.force))
        elif args.cmd == "record":
            emit(record(args.project, args.stage, args.result, args.artifact, args.note))
        else:
            root = args.project.resolve()
            state = load_state(root)
            emit({"project": str(root), "state": state, "verification": check_latest(root, state),
                  "audit": audit_run([str(root)], require_assets=False)["summary"]})
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        emit({"error": f"{type(exc).__name__}: {exc}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
