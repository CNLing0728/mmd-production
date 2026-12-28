"""PMX forward kinematics, damped hair motion and error-bounded VMD key reduction.

Vectors use native MMD axes. Quaternions are (x, y, z, w). Time is in 30 Hz frames.
"""
from bisect import bisect_right
import math
import struct

from hair_rig import aliases, ancestry, head_for
from mmd_probe import editable_motion, sjis

ZERO = (0., 0., 0.)
IDENTITY = (0., 0., 0., 1.)


def add(a, b):
    return a[0]+b[0], a[1]+b[1], a[2]+b[2]


def sub(a, b):
    return a[0]-b[0], a[1]-b[1], a[2]-b[2]


def scale(a, s):
    return a[0]*s, a[1]*s, a[2]*s


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def limit(a, maximum):
    length = math.hypot(*a)
    return scale(a, maximum/length) if length > maximum else a


def normalize(q):
    norm = math.hypot(*q)
    if norm < 1e-12 or not math.isfinite(norm):
        raise ValueError("驱动骨的四元数无效")
    return tuple(x/norm for x in q)


def inv(q):
    return -q[0], -q[1], -q[2], q[3]


def mul(a, b):
    x, y, z, w = a
    i, j, k, s = b
    return (w*i+x*s+y*k-z*j, w*j+y*s+z*i-x*k, w*k+z*s+x*j-y*i, w*s-x*i-y*j-z*k)


def rotate(q, v):
    axis = q[:3]
    t = scale(cross(axis, v), 2)
    return add(v, add(scale(t, q[3]), cross(axis, t)))


def rot_between(a, b):
    """Shortest rotation vector in radians taking unit vector a to unit vector b."""
    c = cross(a, b)
    d = max(-1., min(1., dot(a, b)))
    s = math.hypot(*c)
    if s < 1e-10:
        if d >= 0.:
            return ZERO
        orth = (1., 0., 0.) if abs(a[0]) < .9 else (0., 0., 1.)
        axis = cross(a, orth)
        n = math.hypot(*axis)
        return scale(axis, math.pi / max(n, 1e-12))
    return scale(c, math.atan2(s, d) / s)


def log_rotation(q):
    length = math.hypot(*q[:3])
    if length < 1e-12:
        return ZERO
    angle = 2 * math.atan2(length, abs(q[3]))
    return scale(q, math.copysign(angle/length, q[3]))


def quat(v):
    """Rotation vector in radians, not sequential Euler angles."""
    a = math.hypot(*v)
    if a < 1e-12:
        return IDENTITY
    return (*scale(v, math.sin(a/2)/a), math.cos(a/2))


def slerp(a, b, t):
    d = dot(a, b) + a[3]*b[3]
    if d < 0:
        d, b = -d, tuple(-v for v in b)
    if d >= .999999:
        return normalize(tuple(x*(1-t) + y*t for x, y in zip(a, b)))
    theta = math.acos(d)
    sa, sb = math.sin(theta*(1-t))/math.sin(theta), math.sin(theta*t)/math.sin(theta)
    return tuple(x*sa + y*sb for x, y in zip(a, b))


def ease(t, curve):
    if max(curve) > 127:
        raise ValueError("驱动骨 VMD 贝塞尔控制点超出 0..127")
    x1, y1, x2, y2 = curve
    if (x1, x2) == (y1, y2):
        return t
    def cubic(u, a, b):
        v = 1-u
        return u*(3*v*(v*a + u*b)/127 + u*u)
    lo, hi = 0., 1.
    for _ in range(19):
        u = .5*(lo+hi)
        if cubic(u, x1, x2) < t:
            lo = u
        else:
            hi = u
    return cubic(.5*(lo+hi), y1, y2)


def actor(data):
    info = editable_motion(data)
    sections = info["sections"]
    if (not sections["bones"]["keys"] or info["target"] == "カメラ・照明" or
            any(sections.get(k, {}).get("keys") for k in ("camera", "lights"))):
        raise ValueError("需要含骨骼的角色 VMD，相机与灯光请分开")
    start = 50 if info["format"] == "0002" else 40
    stop = start + 4 + 111 * sections["bones"]["keys"]
    tracks = {}
    for p in range(start+4, stop, 111):
        name = sjis(data[p:p+15])
        if not name or "\ufffd" in name:
            raise ValueError("骨名为空或不能按 CP932 解码")
        frame, *values = struct.unpack_from("<I7f", data, p+15)
        # Each curve belongs to the destination key. X/Y/Z/R start at 0,16,32,48.
        curves = tuple(data[i:i+16:4] for i in range(p+47, p+111, 16))
        tracks.setdefault(name, []).append((frame, tuple(values[:3]), normalize(values[3:]), curves))
    tracks = {name: sorted(rows) for name, rows in tracks.items()}
    return info, start, stop, tracks


def sample(track, f):
    if not track:
        return ZERO, IDENTITY
    i = bisect_right(track, f, key=lambda key: key[0])
    if i == 0:
        return track[0][1:3]
    a = track[i-1]
    if a[0] == f or i == len(track):
        return a[1:3]
    b = track[i]
    u = (f-a[0])/(b[0]-a[0])
    xyz = tuple(x + (y-x)*ease(u, c) if x != y else x for x,y,c in zip(a[1], b[1], b[3]))
    return xyz, slerp(a[2], b[2], ease(u, b[3][3]))


def editable_rotations(track, *, limit_frame=300_000):
    """Translate a VMD rotation track into editable local rotation-vector keys.

    Keep source frame numbers. For non-linear rotation segments, sample the curve
    at every VMD frame. Position channels cannot be represented in a hair plan.
    """
    if not track or track[-1][0] > limit_frame:
        raise ValueError("未找到发骨轨，或动作过长，请先分段处理")
    if any(any(v != 0. for v in pos) for _, pos, _, _ in track):
        raise ValueError("这根发骨包含位移键。手调仅支持旋转，已保留原轨，请在三维宿主编辑。")

    def row(f, q):
        return {"frame": f, "deg": [round(math.degrees(v), 7) for v in log_rotation(q)]}

    result, dense = [], False
    for f, _, q, curves in track:
        a,b,c,d = curves[3]
        if result and (a,c) != (b,d) and f > result[-1]["frame"]+1:
            dense = True
            for j in range(result[-1]["frame"]+1, f):
                result.append(row(j, sample(track, j)[1]))
        result.append(row(f, q))
    return result, dense


def drivers(rig, chains):
    order = {}
    for c in chains:
        for i in ancestry(rig, c["ids"][0])[:-1]:
            order[i] = None
    return list(order)


def fk(rig, order, tracks, f):
    poses = {-1: (ZERO, IDENTITY)}
    for i in order:
        b = rig[i]
        j = b["parent"]
        pos, rot = poses[j]
        offset = sub(b["pos"], rig[j]["pos"]) if j >= 0 else b["pos"]
        loc, q = sample(tracks.get(b["name"]), f)
        poses[i] = add(pos, rotate(rot, add(offset, loc))), normalize(mul(rot, q))
    return poses


def manual(rows, f):
    if not rows:
        return ZERO
    i = bisect_right(rows, f, key=lambda row: row[0])
    if i == 0 or i == len(rows):
        return rows[0 if not i else -1][1]
    (start, a), (end, b) = rows[i-1:i+1]
    t = (f-start)/(end-start)
    return add(a, scale(sub(b, a), t*t*(3-2*t)))


NECK_NAMES = {"首", "颈", "頸", "脖子", "neck", "neck_01", "j_bip_c_neck", "bip01 neck", "mixamorig:neck"}
CHEST_NAMES = {"上半身2", "上半身3", "上半身", "胸", "chest", "upperchest", "upper chest",
               "spine2", "spine_03", "bip01 spine2", "j_bip_c_chest", "j_bip_c_upperchest",
               "mixamorig:spine2"}


def collider_groups(rig, chains):
    """Return one collider set per skull. Unidentified skeletons get no guessed body."""
    groups = {}
    for chain in chains:
        head = head_for(rig, chain["ids"][0])
        if head is not None:
            groups.setdefault(head, []).append(chain)
    return {head: build_colliders(rig, group) for head, group in groups.items()}


def build_colliders(rig, chains):
    """Derive conservative head, neck and upper-torso soft ellipsoid colliders from the PMX rig.

    Radii adapt to the skull/shoulder envelope formed by the hair chains, while per-bone
    rest-pose clearance capping ensures frame 0 bind poses never pop.
    """
    if not chains:
        return []
    head_id = head_for(rig, chains[0]["ids"][0])
    if head_id is None:
        return []
    if any(head_for(rig, c["ids"][0]) != head_id for c in chains):
        raise ValueError("每组碰撞体仅能对应一个头骨")
    head_pos = rig[head_id]["pos"]
    roots = [rig[c["ids"][0]]["pos"] for c in chains]
    above = [p[1] - head_pos[1] for p in roots if p[1] > head_pos[1]]
    span_y = (sum(above) / len(above)) if above else 1.5
    head_center_local = (0., max(.35, .49 * span_y), 0.)
    head_center = add(head_pos, head_center_local)
    # Estimate skull half-extents from non-tuft upper hair nodes surrounding the head.
    xs, zs = [], []
    for c in chains:
        if c.get("profile") == "tuft":
            continue
        for bid in c["ids"][:3]:
            p = rig[bid]["pos"]
            if abs(p[1] - head_center[1]) < .95 * span_y:
                xs.append(abs(p[0] - head_center[0]))
                zs.append(abs(p[2] - head_center[2]))
    if xs:
        xs.sort()
        zs.sort()
        p80_x = xs[int(len(xs) * .78)]
        p80_z = zs[int(len(zs) * .78)]
    else:
        p80_x = 1.0
        p80_z = 1.0
    rx = max(.35, p80_x * .96)
    ry = max(.35, .64 * span_y)
    rz = max(.35, p80_z * .94)
    # Guard against one-sided hairstyles (e.g. back ponytail only) collapsing a transverse radius.
    rx = max(rx, min(ry, rz) * .65)
    rz = max(rz, min(ry, rx) * .65)
    colliders = [{"bone": head_id, "center": head_center_local, "radii": (rx, ry, rz), "kind": "head"}]
    parents = ancestry(rig, head_id)[:-1]
    neck_id = next((i for i in reversed(parents) if NECK_NAMES.intersection(aliases(rig[i]))), None)
    if neck_id is not None:
        neck_pos = rig[neck_id]["pos"]
        h_neck = max(.2, head_pos[1] - neck_pos[1])
        colliders.append({
            "bone": neck_id,
            "center": (0., .5 * h_neck, 0.),
            "radii": (max(.18, rx * .38), max(.25, .68 * h_neck), max(.18, rz * .38)),
            "kind": "neck",
        })
    torso_path = ancestry(rig, neck_id)[:-1] if neck_id is not None else []
    chest_id = next((i for i in reversed(torso_path) if CHEST_NAMES.intersection(aliases(rig[i]))), None)
    if chest_id is not None:
        chest_pos = rig[chest_id]["pos"]
        neck_pos = rig[neck_id]["pos"]
        dy = max(.4, neck_pos[1] - chest_pos[1])
        colliders.append({
            "bone": chest_id,
            "center": (0., .20 * dy, 0.),
            "radii": (max(.50, rx * 1.24), max(.40, .82 * dy), max(.36, rz * .92)),
            "kind": "torso",
        })
    return colliders


def _bone_tip_offset(rig, ids, k):
    bid = ids[k]
    if k + 1 < len(ids):
        v = sub(rig[ids[k + 1]]["pos"], rig[bid]["pos"])
        if math.hypot(*v) > 1e-6:
            return v
    tail = rig[bid].get("tail")
    if isinstance(tail, int):
        if 0 <= tail < len(rig):
            v = sub(rig[tail]["pos"], rig[bid]["pos"])
            if math.hypot(*v) > 1e-6:
                return v
    elif isinstance(tail, (tuple, list)) and len(tail) == 3 and math.hypot(*tail) > 1e-6:
        return tuple(tail)
    parent = rig[bid]["parent"]
    if parent >= 0:
        v = scale(sub(rig[bid]["pos"], rig[parent]["pos"]), .7)
        if math.hypot(*v) > 1e-6:
            return v
    return (0., -.35, 0.)


class Strand:
    def __init__(self, rig, chain, gain, colliders=None):
        self.chain = chain
        self.rig = rig
        ids = chain["ids"]
        root = rig[ids[0]]
        self.parent = root["parent"]
        self.offset = sub(root["pos"], rig[self.parent]["pos"])
        direction = sub(rig[ids[-1]]["pos"], root["pos"])
        length = math.hypot(*direction)
        self.axis = scale(direction, 1/length) if length > 1e-6 else (0., -1., 0.)
        self.lever = max(length, math.hypot(*self.offset)*.67, 1e-4)
        self.omega = math.tau*chain["frequency"]/30
        self.damping = 2*chain["damping"]*self.omega
        self.amplitude = chain["strength"]*gain
        self.limit = math.radians(chain["limit_deg"])
        self.last = None
        self.velocity = self.deviation = self.previous_drive = ZERO
        self.history = []
        # Natural coupled-chain parameters (all 0 preserves exact classic v1 behavior).
        self.gravity = chain.get("gravity", 0.0)
        self.coupling = chain.get("coupling", 0.0)
        self.flare = chain.get("flare", 0.0)
        self.drag = chain.get("drag", 0.0)
        self.collide = chain.get("collide", 0.0)
        self.natural = any(v > 0.0 for v in (self.gravity, self.coupling, self.flare, self.drag, self.collide))
        self.collision_pushes = 0
        self.gravity_peak = 0.0
        # Small movement at the scalp. Distribute one bounded angle over the whole chain.
        n = len(ids)
        weights = [.08 + .92*math.sin(min(1., k/max(n-1,1)*1.65)*math.pi/2) for k in range(n)]
        self.weights = [w/sum(weights) for w in weights]
        self.delays = [chain["delay"] * k/max(1, n-1) for k in range(n)]

        if self.natural:
            # Per-segment coupled multi-segment chain state.
            self.n = n
            self.seg_offsets = [
                sub(rig[ids[k]]["pos"], rig[ids[k - 1] if k > 0 else self.parent]["pos"])
                for k in range(n)
            ]
            self.seg_vecs = [_bone_tip_offset(rig, ids, k) for k in range(n)]
            self.seg_lens = [max(1e-4, math.hypot(*v)) for v in self.seg_vecs]
            self.seg_dirs = [scale(v, 1.0 / l) for v, l in zip(self.seg_vecs, self.seg_lens)]
            self.seg_mids_rel = [
                sub(add(rig[ids[k]]["pos"], scale(self.seg_vecs[k], .5)), rig[self.parent]["pos"])
                for k in range(n)
            ]
            # Progressive flexural taper: root stays anchored, mid bends smoothly, tip flows.
            u_vals = [k / max(1, n - 1) for k in range(n)]
            raw_flex = [.14 + .86 * (u ** 1.15) for u in u_vals]
            flex_sum = sum(raw_flex)
            self.seg_flex = [w / flex_sum for w in raw_flex]
            # Keep natural frequency crisp enough to settle cleanly while slowing gently down the chain.
            delay_scale = 1.0 + .035 * chain["delay"]
            self.seg_omegas = [
                self.omega * (1.24 - .34 * u) / (1.0 + (delay_scale - 1.0) * u * .65)
                for u in u_vals
            ]
            self.seg_damps = [
                2.0 * max(.28, chain["damping"]) * (1.20 - .28 * u) * w
                for u, w in zip(u_vals, self.seg_omegas)
            ]
            # Per-segment bend ceiling scaled cleanly to flexural share.
            self.seg_limits = [
                max(min(math.radians(3.0), self.limit), self.limit * max(f * 1.75, .90 / n))
                for f in self.seg_flex
            ]
            self.seg_theta = [ZERO] * n
            self.seg_vel = [ZERO] * n
            self.seg_col_fb = [ZERO] * n
            self.seg_history = [[] for _ in range(n)]
            self.hand_history = []
            self.prev_w_head = ZERO
            self.prev_v_head = ZERO
            self.colliders = colliders or []
            # Calibrate per-segment collider thresholds from bind pose so rest pose never kicks.
            self.col_thresh = []
            for k in range(n):
                joint_rest = rig[ids[k]]["pos"]
                tip_rest = add(joint_rest, self.seg_vecs[k])
                row = []
                for col in self.colliders:
                    c_world = add(rig[col["bone"]]["pos"], col["center"])
                    rx, ry, rz = col["radii"]
                    d_j = sub(joint_rest, c_world)
                    d_t = sub(tip_rest, c_world)
                    ej = math.sqrt((d_j[0] / rx) ** 2 + (d_j[1] / ry) ** 2 + (d_j[2] / rz) ** 2)
                    et = math.sqrt((d_t[0] / rx) ** 2 + (d_t[1] / ry) ** 2 + (d_t[2] / rz) ** 2)
                    # Cap strictly below bind-pose clearance so frame 0 never pops.
                    row.append(min(1.08, min(ej, et) * .992))
                self.col_thresh.append(row)

    def _step_coupled(self, poses, f, common):
        p, q = poses[self.parent]
        inv_q = inv(q)
        w_head = ZERO
        v_head = ZERO
        delta_q = IDENTITY
        if self.last is not None:
            last_p, last_q = self.last
            delta_q = mul(inv_q, last_q)
            rot_back = log_rotation(delta_q)
            w_head = scale(rot_back, -1.0)
            v_head = rotate(inv_q, sub(p, last_p))
        else:
            self.prev_w_head = ZERO
            self.prev_v_head = ZERO

        alpha_head = sub(w_head, rotate(delta_q, self.prev_w_head))
        acc_head = sub(v_head, rotate(delta_q, self.prev_v_head))
        self.prev_w_head, self.prev_v_head = w_head, v_head
        self.last = (p, q)

        substeps = 6
        dt = 1.0 / substeps
        n = self.n
        w_mag = math.hypot(*w_head)
        w_hat = scale(w_head, 1.0 / w_mag) if w_mag > 1e-6 else ZERO
        # Wave lag coupling factor scaled cleanly by chain coupling and delay.
        lag_gain = self.coupling * (.36 + .055 * self.chain["delay"])
        shear_gain = self.coupling * .26

        for _ in range(substeps):
            p_acc, q_acc = p, q
            prev_parent_acc = ZERO
            prev_parent_vel = ZERO
            prev_parent_theta = ZERO
            for k in range(n):
                p_joint = add(p_acc, rotate(q_acc, self.seg_offsets[k]))
                q_rel = mul(inv(q_acc), q)  # head-local -> segment-k parent-local
                u_rest = self.seg_dirs[k]
                x = self.seg_theta[k]
                v = self.seg_vel[k]

                if k == 0 and w_mag > 1e-10:
                    sub_delta = quat(scale(log_rotation(delta_q), dt))
                    x = rotate(sub_delta, x)
                    v = rotate(sub_delta, v)

                # 1. Inertial drive from head rotation & lever translation, scaled cleanly by seg_flex[k].
                # Root receives direct head inertia; downstream segments receive progressive inertia + coupled wave!
                r_mid = self.seg_mids_rel[k]
                v_seg_head = add(v_head, cross(w_head, r_mid))
                a_seg_head = add(acc_head, cross(alpha_head, r_mid))
                v_local = rotate(q_rel, v_seg_head)
                a_local = rotate(q_rel, a_seg_head)
                w_local = rotate(q_rel, w_head)
                alpha_local = rotate(q_rel, alpha_head)

                rot_drive = add(scale(alpha_local, -1.0), scale(w_local, -.62 * self.seg_omegas[k]))
                rot_swing = sub(rot_drive, scale(u_rest, .74 * dot(rot_drive, u_rest)))
                lin_drive = scale(
                    cross(u_rest, add(scale(a_local, -1.0), scale(v_local, -.58 * self.seg_omegas[k]))),
                    1.55 / self.lever,
                )
                drive_k = limit(add(rot_swing, lin_drive), .46)
                # Direct drive share sums cleanly across chain with supple lower-half follow-through.
                u_pos = k / max(1, n - 1)
                direct_share = self.seg_flex[k] * (1.30 - .18 * self.coupling * u_pos)
                force = scale(drive_k, self.amplitude * direct_share)

                # 2. Centrifugal radial outward flare during rapid head turns.
                if self.flare > 0.0 and w_mag > 1e-4:
                    r_rad = sub(r_mid, scale(w_hat, dot(r_mid, w_hat)))
                    a_cf_head = scale(r_rad, min(w_mag * w_mag, .36))
                    a_cf_local = rotate(q_rel, a_cf_head)
                    tau_cf = cross(u_rest, a_cf_local)
                    cf_gain = self.flare * 2.8 * self.seg_flex[k] / max(.5, self.lever)
                    force = add(force, limit(scale(tau_cf, cf_gain), .14))

                # 3. Coupled multi-segment traveling wave & S-curve whip from parent segment.
                if k > 0 and self.coupling > 0.0:
                    ratio = min(1.55, self.seg_flex[k] / max(1e-6, self.seg_flex[k - 1]))
                    # Inertial whip: child lags behind parent acceleration and trails parent velocity.
                    whip_raw = add(scale(prev_parent_acc, -lag_gain * .68),
                                   scale(prev_parent_vel, lag_gain * self.seg_omegas[k] * .52))
                    whip_force = sub(whip_raw, scale(u_rest, .72 * dot(whip_raw, u_rest)))
                    # Smooth curvature coupling passes bend wave cleanly from root toward tip.
                    target_shear = scale(prev_parent_theta, ratio)
                    shear_force = scale(sub(target_shear, x), shear_gain * (self.seg_omegas[k] ** 2))
                    force = add(force, add(limit(whip_force, .18), shear_force))

                # Apply gentle upward shoulder/cheek drape feedback propagated from child collisions.
                if self.seg_col_fb[k] != ZERO:
                    force = add(force, self.seg_col_fb[k])
                    self.seg_col_fb[k] = ZERO

                # 4. World-down gravitational equilibrium toward world -Y:
                # Zero at upright bind pose (tilt == 0) and yaw-invariant; for every strand
                # orientation and tilt direction, rotates u_rest along the shortest arc toward
                # world -Y without overshooting, fading smoothly to zero at antipodal alignment.
                theta_eq = ZERO
                if self.gravity > 0.0:
                    d_down = rotate(inv(q_acc), (0.0, -1.0, 0.0))
                    tilt = math.acos(max(-1.0, min(1.0, -d_down[1])))
                    tau_down = cross(u_rest, d_down)
                    sin_a = math.hypot(*tau_down)
                    if tilt > 1e-6 and sin_a > 1e-6:
                        r_grav_swing = scale(tau_down, min(1.0, tilt / sin_a))
                        g_share = self.gravity * (.28 + .52 * u_pos) / max(1.0, .38 * n)
                        theta_eq = limit(scale(r_grav_swing, min(1.0, g_share)), self.seg_limits[k] * .88)

                # 5. Symplectic Euler integration with linear + quadratic aerodynamic drag.
                w_k = self.seg_omegas[k]
                c_k = self.seg_damps[k]
                speed = math.hypot(*v)
                spring = scale(sub(x, theta_eq), w_k * w_k)
                drag_term = scale(v, c_k + self.drag * 3.0 * speed)
                acc_k = sub(force, add(spring, drag_term))
                v = add(v, scale(acc_k, dt))
                x = add(x, scale(v, dt))

                # 6. Per-segment bend ceiling.
                lim_k = self.seg_limits[k]
                if math.hypot(*x) > lim_k:
                    x = limit(x, lim_k)
                    v = sub(v, scale(x, max(0.0, dot(x, v)) / max(1e-12, dot(x, x))))

                # 7. Head / Neck / Torso soft ellipsoid collision avoidance with upstream drape propagation.
                if self.collide > 0.0 and self.colliders:
                    for _pass in range(2):
                        q_seg_world = mul(q_acc, quat(x))
                        tip_world = add(p_joint, rotate(q_seg_world, self.seg_vecs[k]))
                        pushed = False
                        for ci, col in enumerate(self.colliders):
                            if col["bone"] not in poses:
                                continue
                            cp, cq = poses[col["bone"]]
                            c_world = add(cp, rotate(cq, col["center"]))
                            rel_c = rotate(inv(cq), sub(tip_world, c_world))
                            rx, ry, rz = col["radii"]
                            nx, ny, nz = rel_c[0] / rx, rel_c[1] / ry, rel_c[2] / rz
                            d_ell = math.sqrt(nx * nx + ny * ny + nz * nz)
                            thresh = self.col_thresh[k][ci]
                            if 1e-6 < d_ell < thresh:
                                grad_c = (nx / rx, ny / ry, nz / rz)
                                gn = math.hypot(*grad_c)
                                if gn > 1e-9:
                                    n_world = rotate(cq, scale(grad_c, 1.0 / gn))
                                    n_local = rotate(inv(q_acc), n_world)
                                    u_curr_local = rotate(quat(x), u_rest)
                                    push_axis = cross(u_curr_local, n_local)
                                    pa_len = math.hypot(*push_axis)
                                    if pa_len > 1e-6:
                                        pen = (thresh - d_ell) * min(rx, ry, rz)
                                        push_ang = min(.48, (pen / max(.15, self.seg_lens[k])) * 2.4 * self.collide)
                                        corr = scale(push_axis, push_ang / pa_len)
                                        x = limit(add(x, corr), lim_k * 1.45)
                                        inward = dot(v, corr)
                                        if inward < 0.0:
                                            v = sub(v, scale(corr, inward / max(1e-12, dot(corr, corr))))
                                        # Propagate drape feedback up 1-2 parent bones so long hair glides over shoulders!
                                        for up, decay in ((1, 1.8), (2, .95)):
                                            if k - up >= 0:
                                                fb = scale(corr, decay * (self.seg_omegas[k - up] ** 2 + .35))
                                                self.seg_col_fb[k - up] = limit(add(self.seg_col_fb[k - up], fb), .28)
                                        self.collision_pushes += 1
                                        pushed = True
                                        q_seg_world = mul(q_acc, quat(x))
                                        tip_world = add(p_joint, rotate(q_seg_world, self.seg_vecs[k]))
                        if not pushed:
                            break

                self.seg_theta[k] = x
                self.seg_vel[k] = v
                prev_parent_acc = acc_k
                prev_parent_vel = v
                prev_parent_theta = x
                p_acc = p_joint
                q_acc = normalize(mul(q_acc, quat(x)))

        # Record per-segment rotations and aggregate signal magnitude for reporting.
        hand = add(common, manual(self.chain["keys"], f))
        self.hand_history.append(hand)
        total_vec = ZERO
        for k in range(n):
            self.seg_history[k].append(self.seg_theta[k])
            total_vec = add(total_vec, self.seg_theta[k])
        self.gravity_peak = max(self.gravity_peak, math.degrees(math.hypot(*total_vec)))
        self.history.append(limit(add(hand, total_vec), self.limit * 1.35))

    def step(self, poses, f, common):
        if self.natural:
            self._step_coupled(poses, f, common)
            return
        p, q = poses[self.parent]
        root = add(p, rotate(q, self.offset))
        if self.last is not None:
            last_root, last_rot = self.last
            # A rigid turn rotates the tangent and also moves the strand's anchor.
            delta = mul(inv(q), last_rot)
            rotation = log_rotation(delta)
            swing = sub(rotation, scale(self.axis, .72*dot(rotation, self.axis)))
            translation = scale(rotate(inv(q), sub(last_root, root)), 1/self.lever)
            drive = limit(add(swing, scale(cross(self.axis, translation), 1.65)), .46)
            # Keep the previous state in the moving parent's new coordinate system.
            x, v = rotate(delta, self.deviation), rotate(delta, self.velocity)
            acceleration = sub(drive, rotate(delta, self.previous_drive))
            force = scale(add(acceleration, scale(drive, .64*self.omega)), self.amplitude)
            self.previous_drive = drive
            for _ in range(5):
                drag = add(scale(x, self.omega**2), scale(v, self.damping))
                v = add(v, scale(sub(force, drag), .2))
                x = add(x, scale(v, .2))
            if math.hypot(*x) > self.limit:
                x = limit(x, self.limit)
                # Remove only the outward component at the stop.
                v = sub(v, scale(x, max(0., dot(x, v))/max(1e-12, dot(x, x))))
            self.deviation, self.velocity = x, v
        self.last = root, q
        hand = add(common, manual(self.chain["keys"], f))
        self.history.append(limit(add(hand, self.deviation), self.limit))

    def rotations(self, k):
        delay, weight = self.delays[k], self.weights[k]
        if self.natural:
            seg_hist = self.seg_history[k]
            result = []
            for f in range(len(seg_hist)):
                time = max(0., f - delay)
                i = int(time)
                ha, hb = self.hand_history[i], self.hand_history[min(i + 1, len(self.hand_history) - 1)]
                hand_k = scale(add(ha, scale(sub(hb, ha), time - i)), weight)
                combined = limit(add(seg_hist[f], hand_k), self.seg_limits[k] * 1.25)
                result.append(quat(combined))
            return result
        result = []
        for f in range(len(self.history)):
            time = max(0., f-delay)
            i = int(time)
            a, b = self.history[i], self.history[min(i+1, len(self.history)-1)]
            result.append(quat(scale(add(a, scale(sub(b, a), time-i)), weight)))
        return result


def reduce_keys(samples, tolerance):
    """Bound the angular error of linear SLERP segments at every original frame."""
    last = len(samples)-1
    if not tolerance or last <= 1:
        return list(enumerate(samples))
    threshold = math.cos(math.radians(tolerance)*.5)
    selected = {0, last}
    # Start with short windows to keep long tracks and repeated oscillations inexpensive.
    windows = [(start, min(start+90, last)) for start in range(0, last, 90)]
    while windows:
        a, b = windows.pop()
        selected.add(b)
        worst, split = threshold, None
        for f in range(a+1, b):
            q = slerp(samples[a], samples[b], (f-a)/(b-a))
            d = abs(dot(q, samples[f]) + q[3]*samples[f][3])
            if d < worst:
                worst, split = d, f
        if split is not None:
            selected.add(split)
            windows += [(a, split), (split, b)]
    return [(f, samples[f]) for f in sorted(selected)]
