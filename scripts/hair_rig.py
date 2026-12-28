"""Read PMX hair bindings and validate an editable secondary-motion plan."""
from collections import Counter, defaultdict
from io import BytesIO
import math
import re
import unicodedata

from mmd_probe import Reader, pmx
from vmd_keys import finite, fixed, integer, known, vec

# Frequency in Hz, damping ratio, motion gain, root-to-tip delay in frames, total bend limit.
PROFILES = {
    "long": (1.42, .46, 1.0, 4.5, 31),
    "side": (1.88, .55, .78, 2.8, 19),
    "bang": (2.75, .64, .36, 1.2, 9),
    "tuft": (2.25, .42, .67, 2.2, 21),
}
CONTROLS = ("frequency", "damping", "strength", "delay", "limit_deg")
RANGES = ((.35, 5), (.15, 1.5), (0, 4), (0, 24), (0, 80))
# Natural coupled-chain physics parameters (default 0 preserves classic v1 exact behavior).
# gravity: world-down hang during head tilt/nod; coupling: multi-segment traveling wave & S-whip;
# flare: centrifugal radial fan-out on fast turns; drag: quadratic air drag; collide: head/neck/torso push-out.
NATURAL_PROFILES = {
    "long": (.78, .74, .65, .55, .85),
    "side": (.56, .60, .52, .45, .85),
    "bang": (.24, .38, .22, .35, .70),
    "tuft": (.14, .70, .42, .48, .00),
}
NATURAL_CONTROLS = ("gravity", "coupling", "flare", "drag", "collide")
NATURAL_RANGES = ((0, 1.5), (0, 1.0), (0, 1.5), (0, 2.0), (0, 1.0))
HAIR = re.compile(r"髪|髮|头发|頭發|前发|后发|侧发|鬓|辫|辮|刘海|瀏海|毛束|ヘア|おさげ|ツインテ|ポニテ|アホ毛|呆毛|もみあげ|hair|braid|ponytail|bangs?|fringe|ahoge")
EXCLUDE = re.compile(r"飾|饰|リボン|ピン|ゴム|バンド|ホーン|ケモ耳|耳|獣|角|夹|髷飾|尻尾|尾巴|羽|帽|髪留|ribbon|accessor|horn|hair[ ._-]?(?:band|pin|clip|tie)|^chair|earring|wing|skirt|eye")
HEAD = {"頭", "头", "head", "j_bip_c_head", "bip01 head", "mixamorig:head"}


def read_pmx(data):
    info = pmx(Reader(BytesIO(data)), rig=True)[0]
    rig = info["rig"]
    for i in range(len(rig)):
        ancestry(rig, i)
    return info


def ancestry(rig, i):
    """Inclusive root-to-i path in parent order, even if the PMX is not topologically sorted."""
    path, seen = [], set()
    while i != -1:
        if i in seen or not 0 <= i < len(rig):
            raise ValueError(f"PMX 父骨索引越界或存在循环，涉及索引 {i}")
        seen.add(i)
        path.append(i)
        i = rig[i]["parent"]
    return path[::-1]


def aliases(b):
    return [unicodedata.normalize("NFKC", name.strip()).casefold() for name in (b["name"], b["english"])]


def dynamic(b):
    return [offset for mode, offset in b["rigid"] if mode in (1, 2)]


def head_for(rig, root):
    """Find the nearest real head even when the strand sits under a helper."""
    return next((i for i in reversed(ancestry(rig, root)[:-1])
                 if HEAD.intersection(aliases(rig[i]))), None)


def profile(rig, ids, head):
    labels = " ".join(aliases(rig[ids[0]]))
    root, tip = (rig[i]["pos"] for i in (ids[0], ids[-1]))
    if re.search("前髪|前髮|刘海|瀏海|前发|bang|fringe", labels):
        return "bang"
    if re.search("呆毛|アホ毛|ahoge", labels) or tip[1] > root[1]:
        return "tuft"
    if re.search("横髪|もみあげ|鬓|侧发|side", labels):
        return "side"
    if tip[1] < rig[head]["pos"][1] and len(ids) >= 5:
        return "long"
    return "side" if tip[1] < rig[head]["pos"][1] else "bang"


def auto_plan(rig, *, natural=False):
    """Only select unambiguous, weighted, linear hair chains below the head."""
    children = defaultdict(list)
    counts = Counter(b["name"] for b in rig)
    candidates, skipped, chains = {}, [], []
    for i, b in enumerate(rig):
        names = aliases(b)
        if not any(HAIR.search(n) for n in names) or any(EXCLUDE.search(n) for n in names):
            continue
        head = head_for(rig, i)
        if head is None or HEAD.intersection(names):
            continue
        candidates[i] = head
        children[b["parent"]].append(i)
    for i in candidates:
        if rig[i]["parent"] in candidates:
            continue
        parents = ancestry(rig, i)[:-1]
        if any(p in candidates for p in parents):
            skipped.append([rig[i]["name"], "上游发骨之间夹有其他控制骨，请手选连续链"])
            continue
        if any(counts[rig[p]["name"]] != 1 for p in parents):
            skipped.append([rig[i]["name"], "驱动骨名称不唯一，请核对父链"])
            continue
        ids = [i]
        while len(children[ids[-1]]) == 1:
            ids.append(children[ids[-1]][0])
        if children[ids[-1]]:
            skipped.append([rig[i]["name"], "分叉发束，请手选互不重叠的线性段"])
            continue
        while ids and not rig[ids[-1]]["vertices"] and not dynamic(rig[ids[-1]]):
            ids.pop()
        if not ids or not any(rig[j]["vertices"] for j in ids):
            skipped.append([rig[i]["name"], "未找到直接蒙皮顶点"])
            continue
        names = [rig[j]["name"] for j in ids]
        try:
            for j in ids:
                check_bone(rig[j], counts)
        except ValueError as e:
            skipped.append([names[0], str(e)])
            continue
        prof = profile(rig, ids, candidates[i])
        row = dict(bones=names, profile=prof, keys=[])
        if natural:
            for field, val in zip(NATURAL_CONTROLS, NATURAL_PROFILES[prof]):
                row[field] = val
        chains.append(row)
    return dict(chains=chains, keys=[], overrides={}), skipped


def apply_natural_preset(plan):
    """Return a copy of plan with profile-calibrated natural physics filled on chains."""
    known(plan, "chains keys overrides")
    if not isinstance(plan.get("chains"), list):
        raise ValueError("chains 应为发束列表")
    out = dict(plan)
    updated = []
    for row in plan["chains"]:
        if not isinstance(row, dict):
            raise ValueError("每束发骨须为 JSON 对象")
        copy_row = dict(row)
        prof = copy_row.get("profile", "long")
        if not isinstance(prof, str) or prof not in NATURAL_PROFILES:
            raise ValueError(f"未知 profile {prof!r}")
        defaults = NATURAL_PROFILES[prof]
        for field, val in zip(NATURAL_CONTROLS, defaults):
            copy_row.setdefault(field, val)
        updated.append(copy_row)
    out["chains"] = updated
    return out


def natural_on(row):
    return any(row.get(name, 0.) > 0. for name in NATURAL_CONTROLS)


def switch_natural(row, enabled, cache):
    """Preserve custom controls across temporary A/B switches, within the current plan."""
    if natural_on(row) == enabled:
        return
    key = (tuple(row["bones"]), row.get("profile", "long"))
    if enabled:
        row.update(cache.pop(key, dict(zip(NATURAL_CONTROLS, NATURAL_PROFILES[key[1]]))))
    else:
        cache[key] = {name: row.pop(name, 0.) for name in NATURAL_CONTROLS}


def check_bone(b, counts):
    name = b["name"]
    if counts[name] != 1:
        raise ValueError(f"骨名不唯一 {name!r}")
    if not b["flags"] & 2 or b["flags"] & 0x0720:
        raise ValueError(f"{name!r} 旋转受限、启用追加变换或 IK，请手动复核骨架")
    if b["parent"] == -1 or HEAD.intersection(aliases(b)):
        raise ValueError(f"不把头骨或模型根骨 {name!r} 当作发骨")
    try:
        fixed(name, 15)
    except ValueError as e:
        raise ValueError(f"VMD 骨名无法用 15 字节 CP932 表示 {name!r}") from e


def keys(rows):
    if not isinstance(rows, list):
        raise ValueError("keys 应为关键帧列表")
    result = []
    for row in rows:
        known(row, "frame deg")
        xyz = vec(row.get("deg"))
        if any(abs(v) > 180 for v in xyz):
            raise ValueError("角度须在 -180..180 之间")
        frame = integer(row.get("frame"))
        if result and frame <= result[-1][0]:
            raise ValueError("同组关键帧必须按帧号严格递增")
        result.append((frame, tuple(map(math.radians, xyz))))
    return result


def resolve(rig, plan):
    known(plan, "chains keys overrides")
    if not isinstance(plan.get("chains"), list) or not plan["chains"]:
        raise ValueError("没有可用发束。核对头骨、名称和权重，或在 --plan 指定发骨链。")
    index = {b["name"]: i for i, b in enumerate(rig)}
    counts = Counter(b["name"] for b in rig)
    chains, selected = [], set()
    for row in plan["chains"]:
        known(row, "bones profile keys " + " ".join(CONTROLS + NATURAL_CONTROLS))
        names = row.get("bones")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise ValueError("bones 应按发根到发梢填写原名列表")
        ids = []
        for n in names:
            if n not in index or n in selected:
                raise ValueError(f"骨名不存在或被重复选择 {n!r}")
            i = index[n]
            check_bone(rig[i], counts)
            if ids and rig[i]["parent"] != ids[-1]:
                raise ValueError(f"发骨须直接相连，请检查 {n!r} 的父骨")
            ids.append(i)
            selected.add(n)
        if not any(rig[i]["vertices"] for i in ids):
            raise ValueError(f"{names[0]!r} 这束发骨没有直接蒙皮顶点")
        style = row.get("profile", "long")
        if not isinstance(style, str) or style not in PROFILES:
            raise ValueError(f"未知 profile {style!r}，可用 {list(PROFILES)}")
        settings = {}
        for field, default, (low, high) in zip(CONTROLS, PROFILES[style], RANGES):
            value = finite(row.get(field, default))
            if not low <= value <= high:
                raise ValueError(f"{field} 超出 {low}..{high}")
            settings[field] = value
        for field, (low, high) in zip(NATURAL_CONTROLS, NATURAL_RANGES):
            value = finite(row.get(field, 0.0))
            if not low <= value <= high:
                raise ValueError(f"{field} 超出 {low}..{high}")
            settings[field] = value
        chains.append(dict(ids=ids, profile=style, keys=keys(row.get("keys", [])), **settings))
    for chain in chains:
        for i in ancestry(rig, chain["ids"][0])[:-1]:
            if rig[i]["name"] in selected:
                raise ValueError("发束不能互为祖先，请将同一条父子链合在一组")
            if counts[rig[i]["name"]] != 1:
                raise ValueError(f"驱动骨名称不唯一 {rig[i]['name']!r}")
    overrides = plan.get("overrides", {})
    if not isinstance(overrides, dict) or not set(overrides).issubset(selected):
        raise ValueError("overrides 只能包含所选发骨")
    exact = {name: keys(rows) for name, rows in overrides.items()}
    if any(not rows for rows in exact.values()):
        raise ValueError("手动覆盖轨不能为空")
    return chains, keys(plan.get("keys", [])), exact


def inspect(info, *, natural=False):
    rig = info["rig"]
    plan, skipped = auto_plan(rig, natural=natural)
    groups = []
    if plan["chains"]:
        for chain in resolve(rig, plan)[0]:
            bones = [rig[i] for i in chain["ids"]]
            groups.append(dict(profile=chain["profile"], names=[b["name"] for b in bones],
                               weighted_counts=[b["vertices"] for b in bones],
                               dynamic=[b["name"] for b in bones if dynamic(b)]))
    report = dict(model=info["name"], chains=len(groups), bones=sum(len(g["names"]) for g in groups),
                  dynamic_bones=sum(len(g["dynamic"]) for g in groups), groups=groups, skipped=skipped)
    return report, plan


def follow_copy(data, info, chains):
    """Change only mode bytes of the selected PMX rigid bodies. Keep all joint data."""
    if info["warnings"] or info["unread_bytes"] or info["soft_bodies_count_only"]:
        raise ValueError("PMX 有未解析区段、软体或结构警告，不能自动生成副本")
    offsets = [p for chain in chains for i in chain["ids"] for p in dynamic(info["rig"][i])]
    if not offsets:
        raise ValueError("所选发骨已无动态刚体，无需切换")
    output = bytearray(data)
    for p in offsets:
        output[p] = 0
    after = read_pmx(output)
    if any(dynamic(after["rig"][i]) for c in chains for i in c["ids"]):
        raise ValueError("发骨刚体回读不一致")
    return output, dict(changed_bodies=len(offsets), before=info["rigid_modes"], after=after["rigid_modes"])
