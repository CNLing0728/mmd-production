"""Optional PMX silhouette preview. NumPy + Windows' built-in compatibility OpenGL.

Only positions, normals, diffuse material colours and weights are read. Never open
a texture or execute a shader from a model. This FK preview offers LBS and DQS, without PMX-specific deformation modes.
"""
import ctypes as c
from io import BytesIO
import struct
import sys

import numpy as np

from hair_motion import fk
from hair_rig import ancestry, head_for
from mmd_probe import Reader, pmx


class Skin:
    def __init__(self, data, chains, focus):
        buf = {}
        info = pmx(Reader(BytesIO(data)), rig=True, geometry=buf)[0]
        self.rig = rig = info["rig"]
        self.order = list(dict.fromkeys(j for i in range(len(rig)) for j in ancestry(rig, i)))
        first = chains[0]["ids"][0]
        self.root = head_for(rig, first)
        if self.root is None:
            self.root = rig[first]["parent"]
        self.rest = np.array([b["pos"] for b in rig], dtype=np.float32)
        pn = np.frombuffer(buf["pn"], "<f4").reshape(-1, 6)
        binding = np.frombuffer(buf["skin"], dtype=[("id", "<i4", (4,)), ("w", "<f4", (4,))])
        ids, w = binding["id"].copy(), binding["w"].copy()
        count = len(pn)
        ids[w == 0] = 0
        sums = w.sum(axis=1)
        if (not count or not np.isfinite(pn).all() or np.any(w < 0) or
                np.any(ids < 0) or np.any(ids >= len(rig)) or
                not np.isfinite(sums).all() or np.any(sums < 1.e-6)):
            raise ValueError("网格存在空权重、越界骨骼或无效坐标")
        w /= sums[:, None]
        faces = np.frombuffer(buf["indices"], "<u"+str(buf["index_bytes"])).astype(np.uint32)
        if (not len(faces) or len(faces) % 3 or faces.max() >= count or
                sum(n for _, n, _ in buf["parts"]) != len(faces)):
            raise ValueError("三角面索引或材质范围不正确")
        self.colour = np.full((count, 3), .8, np.float32)
        visible = []
        for start, size, rgba in buf["parts"]:
            if rgba[3] > .02 and size:
                group = faces[start:start+size]
                visible.append(group)
                self.colour[group] = np.clip(rgba[:3], 0., 1.)
        if not visible:
            raise ValueError("未找到可见材质")
        self.faces = np.concatenate(visible)
        hair = [i for chain in chains for i in chain["ids"]]
        mask = (np.isin(ids, hair)*w).sum(axis=1) > .03
        amount = (np.isin(ids, list(focus))*w).sum(axis=1, keepdims=True)
        if not np.any(mask):
            raise ValueError("所选发骨没有直接权重，请用骨架试播")
        # Neutral materials often carry all colour in a texture, omitted here.
        grey = mask & (np.ptp(self.colour, axis=1) < .08)
        self.colour[grey] = [.55, .45, .82]
        self.marked = self.colour*(1-.82*amount) + np.array([1., .51, .18], np.float32)*(.82*amount)
        self.bind = np.ascontiguousarray(pn[:, :3])
        self.normals = np.ascontiguousarray(pn[:, 3:])
        # The first PMX slot may have zero weight. Use a participating bone for
        # quaternion hemisphere alignment or an unrelated root can flip a blend.
        self.reference_ids = ids[np.arange(count), np.argmax(w, axis=1)]
        self.influences = []
        for k in range(4):
            pick = np.flatnonzero(w[:, k] > 0)
            if len(pick):
                self.influences.append((pick, ids[pick, k], w[pick, k:k+1],
                                        self.bind[pick], self.normals[pick]))
        center = self.rest[self.root] if self.root >= 0 else np.zeros(3)
        region = self.bind[mask]-center
        self.offset = np.array([0., (region[:, 1].min()+region[:, 1].max())/2, 0.], np.float32)
        self.height = max(.01, float(np.ptp(region[:, 1]))) * 1.36
        self.width = max(.01, float(np.linalg.norm(region[:, (0, 2)], axis=1).max())) * 2.42

    def sample(self, tracks, frame, skin_mode="lbs"):
        poses = fk(self.rig, self.order, tracks, frame)
        positions = np.asarray([poses[i][0] for i in range(len(self.rig))], np.float32)
        quats = np.asarray([poses[i][1] for i in range(len(self.rig))], np.float32)
        x, y, z, w = quats.T
        rot = np.stack((1-2*(y*y+z*z), 2*(x*y-w*z), 2*(x*z+w*y),
                        2*(x*y+w*z), 1-2*(x*x+z*z), 2*(y*z-w*x),
                        2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y)), axis=1).reshape(-1, 3, 3)
        shift = positions - np.einsum("ijk,ik->ij", rot, self.rest)
        if skin_mode == "dqs":
            # Unit Dual Quaternion Skinning (Kavan et al. 2007) to prevent ribbon/joint volume collapse.
            # Convert each bone transform (q, shift) to dual quaternion (qr, qd): qd = 0.5 * (t_quat * qr).
            tx, ty, tz = shift.T
            qd = np.stack((
                .5 * (tx * w + ty * z - tz * y),
                .5 * (ty * w + tz * x - tx * z),
                .5 * (tz * w + tx * y - ty * x),
                -.5 * (tx * x + ty * y + tz * z),
            ), axis=1).astype(np.float32)
            qr = quats
            b0 = qr[self.reference_ids]
            br = np.zeros((len(self.bind), 4), np.float32)
            bd = np.zeros((len(self.bind), 4), np.float32)
            for pick, ids, weights, _, _ in self.influences:
                q_i = qr[ids]
                # Shortest-arc antipodal alignment relative to primary bone.
                sign = np.where((q_i * b0[pick]).sum(axis=1, keepdims=True) < 0, -1.0, 1.0).astype(np.float32)
                sw = weights * sign
                br[pick] += sw * q_i
                bd[pick] += sw * qd[ids]
            norm_r = np.maximum(np.linalg.norm(br, axis=1, keepdims=True), 1e-8)
            br /= norm_r
            bd /= norm_r
            # Re-orthogonalize dual part so translation stays strictly rigid.
            bd -= (br * bd).sum(axis=1, keepdims=True) * br
            rx, ry, rz, rw = br.T
            dx, dy, dz, dw = bd.T
            # Recover translation t = 2 * (qd * conj(qr)).
            t_x = 2.0 * (dx * rw - dw * rx - dy * rz + dz * ry)
            t_y = 2.0 * (dy * rw - dw * ry - dz * rx + dx * rz)
            t_z = 2.0 * (dz * rw - dw * rz - dx * ry + dy * rx)
            # Rotate bind positions & normals by blended unit quaternion br.
            q_xyz = br[:, :3]
            q_w = br[:, 3:4]
            t1 = 2.0 * np.cross(q_xyz, self.bind)
            pos = self.bind + q_w * t1 + np.cross(q_xyz, t1) + np.stack((t_x, t_y, t_z), axis=1)
            t2 = 2.0 * np.cross(q_xyz, self.normals)
            norm = self.normals + q_w * t2 + np.cross(q_xyz, t2)
            center = np.asarray(poses[self.root][0], np.float32) + self.offset
            return np.ascontiguousarray(pos, np.float32), np.ascontiguousarray(norm, np.float32), center
        pos, norm = np.zeros_like(self.bind), np.zeros_like(self.normals)
        for pick, ids, weights, p, n in self.influences:
            r = rot[ids]
            pos[pick] += weights*(np.einsum("ijk,ik->ij", r, p) + shift[ids])
            norm[pick] += weights*np.einsum("ijk,ik->ij", r, n)
        center = np.asarray(poses[self.root][0], np.float32) + self.offset
        return pos, norm, center


def _bind(dll, name, result, *args):
    proc = getattr(dll, name)
    proc.restype, proc.argtypes = result, args
    return proc


class Mesh:
    """One private child window and one context, both owned by the Tk main thread."""
    def __init__(self, surface, skin):
        if sys.platform != "win32":
            raise RuntimeError("网格需要 Windows OpenGL，当前平台支持骨架试播")
        self.skin, self.surface = skin, surface
        self.hwnd = surface.winfo_id()
        self.dc = self.rc = None
        user, gdi, gl = (c.WinDLL(name, winmode=0x800) for name in
                         ("user32.dll", "gdi32.dll", "opengl32.dll"))
        p, i, f, d = c.c_void_p, c.c_int, c.c_float, c.c_double
        self.release = _bind(user, "ReleaseDC", i, p, p)
        self.swap = _bind(gdi, "SwapBuffers", i, p)
        self.current = _bind(gl, "wglMakeCurrent", i, p, p)
        self.delete = _bind(gl, "wglDeleteContext", i, p)
        self.gl = gl
        for name, args in {
            "Viewport": (i,i,i,i), "ClearColor": (f,f,f,f), "Clear": (i,),
            "Enable": (i,), "EnableClientState": (i,), "Lightfv": (i,i,p),
            "MatrixMode": (i,), "LoadIdentity": (), "Ortho": (d,)*6,
            "Translatef": (f,f,f), "Scalef": (f,f,f), "Rotatef": (f,f,f,f),
            "VertexPointer": (i,i,i,p), "NormalPointer": (i,i,p), "ColorPointer": (i,i,i,p),
            "DrawElements": (i,i,i,p), "Scissor": (i,i,i,i), "Disable": (i,),
            "ReadPixels": (i,i,i,i,i,i,p),
        }.items():
            _bind(gl, "gl"+name, None, *args)
        self.error = _bind(gl, "glGetError", i)
        self.dc = _bind(user, "GetDC", p, p)(self.hwnd)
        try:
            if not self.dc:
                raise RuntimeError("无法连接预览窗口")
            pfd = (c.c_ubyte*40)()
            struct.pack_into("<HHI", pfd, 0, 40, 1, 0x25)  # draw-to-window | GL | double buffer
            pfd[9], pfd[23] = 24, 24
            if not _bind(gdi, "GetPixelFormat", i, p)(self.dc):
                fmt = _bind(gdi, "ChoosePixelFormat", i, p, p)(self.dc, pfd)
                if not fmt or not _bind(gdi, "SetPixelFormat", i, p, i, p)(self.dc, fmt, pfd):
                    raise RuntimeError("显卡不支持所需的像素格式")
            self.rc = _bind(gl, "wglCreateContext", p, p)(self.dc)
            if not self.rc or not self.current(self.dc, self.rc):
                raise RuntimeError("无法建立 OpenGL 上下文")
            for opt in [0x0B71, 0x0B50, 0x4000, 0x0B57, 0x0BA1]:
                gl.glEnable(opt)
            for opt in [0x8074, 0x8075, 0x8076]:
                gl.glEnableClientState(opt)
            for key, values in [(0x1200,(.40,.40,.44,1.)), (0x1201,(.50,.49,.48,1.)),
                                (0x1203,(-.36,.56,1.,0.))]:
                gl.glLightfv(0x4000, key, (f*4)(*values))
            self.current(None, None)
        except Exception:
            self.close()
            raise

    def draw(self, motions, frame, yaw, highlight=True, *, capture=False, skin_mode="lbs"):
        gl, skin = self.gl, self.skin
        w, h = self.surface.winfo_width(), self.surface.winfo_height()
        if w < 8 or h < 8:
            return
        if not self.rc or not self.current(self.dc, self.rc):
            raise RuntimeError("无法激活网格窗口")
        try:
            gl.glClearColor(.973, .969, .996, 1.)
            gl.glClear(0x4100)
            gl.glEnable(0x0C11)
            gl.glScissor(w//2-1, 0, 2, h)
            gl.glClearColor(.88, .85, .97, 1.)
            gl.glClear(0x4000)
            gl.glDisable(0x0C11)
            for j, tracks in enumerate(motions):
                pos, norm, center = skin.sample(tracks, frame, skin_mode=skin_mode)
                aspect = (w//2)/h
                dy = max(skin.height, skin.width/aspect)*.5
                dx = dy*aspect
                gl.glViewport(j*(w//2), 0, w//2, h)
                gl.glMatrixMode(0x1701)
                gl.glLoadIdentity()
                gl.glOrtho(-dx, dx, -dy, dy, -10*dy, 10*dy)
                gl.glMatrixMode(0x1700)
                gl.glLoadIdentity()
                gl.glScalef(1., 1., -1.)
                gl.glRotatef(yaw, 0., 1., 0.)
                gl.glTranslatef(*(-center))
                gl.glVertexPointer(3, 0x1406, 0, pos.ctypes.data)
                gl.glNormalPointer(0x1406, 0, norm.ctypes.data)
                gl.glColorPointer(3, 0x1406, 0, (skin.marked if highlight else skin.colour).ctypes.data)
                gl.glDrawElements(0x0004, skin.faces.size, 0x1405, skin.faces.ctypes.data)
            if capture:
                pixels = np.empty((h,w,4), np.uint8)
                gl.glReadPixels(0,0,w,h,0x1908,0x1401,pixels.ctypes.data)
            if self.error() or not self.swap(self.dc):
                raise RuntimeError("网格绘制失败")
            if capture:
                return pixels[::-1]
        finally:
            self.current(None, None)

    def close(self):
        if self.rc:
            self.current(None, None)
            self.delete(self.rc)
            self.rc = None
        if self.dc:
            self.release(self.hwnd, self.dc)
            self.dc = None
