"""可离线运行的发骨关键帧调节台。需要带 Tk 的 Python 3.10+。"""
import argparse
import copy
import json
import math
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from hair_motion import (ZERO, actor, add, drivers, editable_rotations, fk, log_rotation,
                         manual, quat, rotate, sample, scale, sub)
from hair_rig import (CONTROLS, NATURAL_CONTROLS, NATURAL_PROFILES, NATURAL_RANGES, PROFILES, RANGES,
                      auto_plan, dynamic, follow_copy, head_for, keys, natural_on, read_pmx, resolve, switch_natural)
from mmd_probe import unique_fields
from vmd_hair import bake, new_file

PROFILES_CN = {"long": "后发", "side": "侧发", "bang": "刘海", "tuft": "呆毛"}
FIELDS = ("频率 Hz", "阻尼", "跟随强度", "延迟帧", "角度上限")
NATURAL_FIELDS = ("重力垂坠", "链式耦合", "离心扬起", "空气阻力", "软防穿模")
BG, CARD, INK, MUTED, VIOLET = "#f3f3fa", "#ffffff", "#26233d", "#696781", "#6342c1"
TINT, LILAC = "#f0ecff", "#dcd5f6"
CHANNELS = ("#dd5271", "#208b7a", "#5c60da")
FONT = "Microsoft YaHei UI"


def confirm_loss(parent, loss):
    from tkinter.scrolledtext import ScrolledText
    win = tk.Toplevel(parent)
    win.title("整轨替换确认")
    tk.Label(win,text="以下非零位移键会在合并副本中被清除。只想修改旋转时请取消。").pack(pady=8)
    box = ScrolledText(win,width=68,height=14,wrap="word")
    box.pack(fill="both",expand=True)
    for row in loss:
        box.insert("end",f"{row['bone']}  共 {row['count']} 个键  帧号 {row['frames']}\n")
    box.configure(state="disabled")
    accepted = False
    def accept():
        nonlocal accepted
        accepted = True
        win.destroy()
    tk.Button(win,text="取消",command=win.destroy).pack(side="left",padx=8,pady=8)
    tk.Button(win,text="确认清除并另存",command=accept).pack(side="right",padx=8,pady=8)
    win.transient(parent)
    win.grab_set()
    parent.wait_window(win)
    return accepted


def label(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                    bg=parent["background"], fg=color, **kw)


def button(parent, text, action, primary=False):
    return tk.Button(parent, text=text, command=action, font=(FONT, 10, "bold" if primary else "normal"),
                     bg=VIOLET if primary else TINT, fg="white" if primary else VIOLET,
                     activebackground="#5433ae" if primary else LILAC,
                     activeforeground="white" if primary else VIOLET,
                     relief="flat", bd=0, padx=12, pady=5, cursor="hand2")


def card(parent, bg=CARD, **options):
    return tk.Frame(parent, bg=bg, **options)


def check(parent, text, variable):
    return tk.Checkbutton(parent, text=text, variable=variable, bg=parent["background"],
                          selectcolor=CARD, activebackground=parent["background"],
                          font=(FONT, 9), fg=INK, bd=0, cursor="hand2")


def table(parent, columns, height=5):
    frame = card(parent)
    view = ttk.Treeview(frame, columns=[x[0] for x in columns], show="headings",
                        height=height, selectmode="browse")
    bar = ttk.Scrollbar(frame, orient="vertical", command=view.yview)
    view.configure(yscrollcommand=bar.set)
    for name, width in columns:
        view.heading(name, text=name)
        view.column(name, width=width, minwidth=35, anchor="center")
    view.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return frame, view


def save_path(parent, kind, name, initialdir=None):
    kw = {"initialdir": initialdir} if initialdir else {}
    value = filedialog.asksaveasfilename(parent=parent, title="另存为新文件", initialfile=name,
                defaultextension=kind, confirmoverwrite=False, filetypes=[(kind[1:].upper(), "*"+kind)], **kw)
    if not value:
        return None
    path = Path(value)
    if path.exists() or path.suffix.lower() != kind:
        raise ValueError(f"请使用尚不存在的 {kind} 文件名，原文件始终保留。")
    return path


def subset(plan, index=None, bone=None):
    """Work on a snapshot. Only include overrides belonging to the requested chain."""
    out = copy.deepcopy(plan)
    if index is not None:
        row = out["chains"][index]
        if bone is not None:
            if bone not in row["bones"] or not out.get("overrides", {}).get(bone):
                raise ValueError("当前单骨需要一条手工轨，请先选单骨，再取跟随键、取原动作键或登记。")
            row["bones"] = [bone]
            row["keys"] = []
            out["keys"] = []
        out["chains"] = [row]
        out["overrides"] = {n: v for n, v in out.get("overrides", {}).items() if n in row["bones"]}
    return out


def projected_paths(rig, chains, tracks, frame, yaw):
    order = drivers(rig, chains) + [i for c in chains for i in c["ids"]]
    poses = fk(rig, order, tracks, frame)
    first = chains[0]["ids"][0]
    head = head_for(rig, first)
    center = poses[rig[first]["parent"] if head is None else head][0]
    co, si = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    def project(point):
        x, y, z = sub(point, center)
        return x*co+z*si, -y+.11*(z*co-x*si)
    paths = []
    for c in chains:
        line = [project(poses[i][0]) for i in c["ids"]]
        last = c["ids"][-1]
        bone = rig[last]
        tail = bone.get("tail")
        if isinstance(tail, int):
            tail = sub(rig[tail]["pos"], bone["pos"]) if 0 <= tail < len(rig) else None
        if not tail or math.hypot(*tail) < 1e-6:
            tail = scale(sub(bone["pos"], rig[bone["parent"]]["pos"]), .7)
            if math.hypot(*tail) < 1e-6:
                tail = (0., -.25, 0.)
        p, q = poses[last]
        line.append(project(add(p, rotate(q, tail))))
        paths.append(line)
    return paths


class Preview:
    """Compare the source motion to the selected edits, retaining nearby strands for context."""
    def __init__(self, app, plan, vmd, focus):
        self.win = tk.Toplevel(app.win, bg=BG)
        self.win.title("发丝试播  ·  同帧对照")
        self.data = app.data
        self.mesh = self.surface = self.skin = None
        self.mark = tk.BooleanVar(value=True)
        self.dqs = tk.BooleanVar(value=False)
        self.rig = app.info["rig"]
        selected = resolve(self.rig, plan)[0]
        self.focus_ids = set(selected[focus]["ids"])
        self.all_chains = resolve(self.rig, app.plan)[0]
        self.focus_chain = next(c for c in self.all_chains if self.focus_ids.issubset(c["ids"]))
        self.solo = tk.BooleanVar(value=False)
        info, _, _, self.tracks = actor(vmd)
        self.base = actor(app.body)[3] if app.body else {}
        compare = any(self.rig[i]["name"] in self.base for c in selected for i in c["ids"])
        self.labels = ("原发轨", "调整后") if compare else ("发骨固定", "发丝跟随")
        self.last = info["last_key"]
        self.win.geometry("860x574")
        self.win.minsize(690, 430)
        self.frame, self.yaw = tk.IntVar(value=0), tk.IntVar(value=0)
        try:
            self.frame.set(max(0, min(self.last, int(app.numbers[0].get()))))
        except ValueError:
            pass
        self.loop = tk.BooleanVar(value=False)
        self.playing = False
        self.timer = None
        top = card(self.win, BG)
        top.pack(fill="x", padx=18, pady=12)
        self.mode = button(top, "切到网格", self.switch)
        self.mode.pack(side="left")
        self.hint = label(top, "骨架示意  ·  不含碰撞", 9, MUTED)
        self.hint.pack(side="left", padx=12)
        for title, angle in (("背面", 180), ("侧面", 90), ("正面", 0)):
            button(top, title, lambda a=angle: self.view(a)).pack(side="right", padx=3)
        self.canvas = tk.Canvas(self.win, bg=CARD, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=18)
        bottom = card(self.win, BG)
        bottom.pack(fill="x", padx=18, pady=13)
        self.toggle = button(bottom, "播放", self.play, True)
        self.toggle.pack(side="left")
        check(bottom, "循环", self.loop).pack(side="left", padx=(7,0))
        solo = check(bottom, "只看当前束", self.solo)
        self.solo_btn = solo
        solo.configure(command=lambda: self.view(self.yaw.get()))
        solo.pack(side="left", padx=(5,0))
        self.dqs_btn = check(bottom, "DQS", self.dqs)
        self.dqs_btn.configure(command=self.draw, state="disabled")
        self.dqs_btn.pack(side="left", padx=(5, 0))
        self.readout = label(bottom, "", 10, VIOLET, width=15)
        self.readout.pack(side="right")
        slider = ttk.Scale(bottom, from_=0, to=max(1, self.last), variable=self.frame,
                           command=lambda value: self.draw())
        slider.pack(side="left", fill="x", expand=True, padx=14)
        slider.bind("<ButtonPress-1>", lambda _: self.stop())
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.view(0)
        self.win.bind("<Left>", lambda _: self.step(-1))
        self.win.bind("<Right>", lambda _: self.step(1))
        self.win.bind("<Escape>", lambda _: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.on_destroy, add="+")

    def on_destroy(self, event):
        if event.widget is self.surface and self.mesh:
            self.mesh.close()
            self.mesh = None

    def skeleton(self):
        if self.mesh:
            self.mesh.close()
            self.mesh = None
        if self.surface:
            self.surface.destroy()
            self.surface = None
        self.solo_btn.configure(text="只看当前束", variable=self.solo,
                                command=lambda: self.view(self.yaw.get()))
        self.dqs_btn.configure(state="disabled")
        self.mode.configure(text="切到网格")
        self.hint.configure(text="骨架示意  ·  不含碰撞")
        self.view(self.yaw.get())

    def switch(self):
        self.stop()
        if self.surface:
            self.skeleton()
            return
        try:
            from hair_mesh import Mesh, Skin
            if self.skin is None:
                self.skin = Skin(self.data, self.all_chains, self.focus_ids)
            self.surface = tk.Frame(self.canvas, bg="#faf8ff", bd=0)
            self.surface.place(x=0, y=45, relwidth=1, relheight=1, height=-84)
            self.win.update_idletasks()
            self.mesh = Mesh(self.surface, self.skin)
            self.mode.configure(text="切到骨架")
            self.hint.configure(text="简化蒙皮  ·  无贴图、表情、IK 和碰撞")
            self.solo_btn.configure(text="标出当前束", variable=self.mark, command=self.draw)
            self.dqs_btn.configure(state="normal")
            self.surface.bind("<Configure>", lambda _: self.draw())
            self.surface.bind("<Expose>", lambda _: self.draw())
            self.draw()
        except Exception as exc:
            self.mesh_error(exc)

    def mesh_error(self, exc):
        self.stop()
        self.skeleton()
        messagebox.showwarning("已切回骨架", "网格试播需要 Windows、NumPy 和 OpenGL。\n" + str(exc),
                               parent=self.win)

    def step(self, delta):
        self.stop()
        self.frame.set(max(0, min(self.last, self.frame.get()+delta)))
        self.draw()
        return "break"

    def view(self, angle):
        self.yaw.set(angle)
        self.chains = [self.focus_chain] if self.solo.get() else self.all_chains
        self.focus = self.chains.index(self.focus_chain)
        points = [p for row in projected_paths(self.rig, self.chains, {}, 0, angle) for p in row]
        # Keep a single lock in view even when its root moves across the head.
        if len(self.chains) == 1 and not self.mesh:
            for f in sorted({*range(0, self.last+1, max(1, self.last//60)), self.last}):
                for motion in (self.base, self.tracks):
                    points.extend(projected_paths(self.rig, self.chains, motion, f, angle)[0])
        x, y = zip(*points)
        self.box = ((max(x)+min(x))/2, (max(y)+min(y))/2,
                    max(max(x)-min(x), .01), max(max(y)-min(y), .01))
        self.draw()

    def draw(self):
        area = self.canvas
        w, h = area.winfo_width(), area.winfo_height()
        if w < 5 or h < 5:
            return
        area.delete("all")
        f = min(self.last, self.frame.get())
        self.readout.configure(text=f"{f} / {self.last} 帧")
        cx, cy, dx, dy = self.box
        zoom = min(w*.32/dx, (h-86)*.75/dy)
        area.create_line(w/2, 14, w/2, h-14, fill=LILAC)
        for side, tracks in enumerate((self.base, self.tracks)):
            x0 = w*(.25+side*.5)
            area.create_text(x0, 26, text=self.labels[side], font=(FONT, 12, "bold"),
                             fill=VIOLET if side else MUTED)
            if self.mesh:
                continue
            paths = projected_paths(self.rig, self.chains, tracks, f, self.yaw.get())
            for i in sorted(range(len(paths)), key=lambda j: j == self.focus):
                line = [(x0+(x-cx)*zoom, h*.52+(y-cy)*zoom) for x, y in paths[i]]
                color = "#eda86e" if i == self.focus else (VIOLET if side else "#87859f")
                area.create_line(*line, fill=color, width=2)
                if i == self.focus:
                    for j, bone_id in enumerate(self.chains[i]["ids"]):
                        if bone_id in self.focus_ids:
                            area.create_line(*line[j:j+2], fill="#e4803a", width=5)
                for k, (x, y) in enumerate(line):
                    if k == len(line)-1:
                        area.create_oval(x-3, y-3, x+3, y+3, fill=CARD, outline=color, width=2)
                        continue
                    r = 4 if not k else 2.5
                    area.create_oval(x-r, y-r, x+r, y+r, fill=color, outline="white")
        index = next(i for i in self.focus_chain["ids"] if i in self.focus_ids)
        name = self.rig[index]["name"]
        caption = "发骨" if len(self.focus_ids)==1 else "发束"
        hint = f"橙色为当前{caption}  {name}"
        if self.mesh:
            try:
                mode_str = "dqs" if self.dqs.get() else "lbs"
                self.mesh.draw((self.base, self.tracks), f, self.yaw.get(), self.mark.get(), skin_mode=mode_str)
            except Exception as exc:
                self.mesh_error(exc)
                return
            skin_lbl = "DQS保体积" if self.dqs.get() else "LBS线性"
            if not self.mark.get():
                hint = f"当前{caption}  {name}  ·  材质色预览 ({skin_lbl})"
            else:
                hint = f"橙色为当前{caption}  {name}  ·  {skin_lbl}"
        area.create_text(w/2, h-20, text=hint, font=(FONT, 10), fill="#ac561e")

    def stop(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.playing = False
        self.toggle.configure(text="播放")

    def play(self):
        if self.playing:
            self.stop()
            return
        f = self.frame.get()
        self.start = time.monotonic() - (0 if f >= self.last else f)/30
        self.playing = True
        self.toggle.configure(text="暂停")
        self.tick()

    def tick(self):
        self.timer = None
        if not self.playing:
            return
        elapsed = int((time.monotonic()-self.start)*30)
        f = elapsed % (self.last+1) if self.loop.get() else min(self.last, elapsed)
        self.frame.set(f)
        self.draw()
        if f == self.last and (not self.loop.get() or not self.last):
            self.stop()
        else:
            self.timer = self.win.after(16, self.tick)

    def close(self):
        self.stop()
        if self.mesh:
            self.mesh.close()
            self.mesh = None
        self.win.destroy()

class Editor:
    def __init__(self, win):
        self.win = win
        self.info = self.data = self.model = self.motion = self.body = self.plan = None
        self.motion_end = 0
        self.source_names = set()
        self.undo_stack, self.redo_stack = [], []
        self.current, self.dirty, self.busy = None, False, False
        self.track = tk.StringVar(value="本束叠加")
        self.style = tk.StringVar()
        self.params = [tk.StringVar() for _ in CONTROLS]
        self.nat_params = [tk.StringVar(value="0") for _ in NATURAL_CONTROLS]
        self.numbers = [tk.StringVar(value="0") for _ in range(4)]
        self.scope = tk.StringVar(value="全部发束")
        self.off, self.replace = [tk.BooleanVar(value=False) for _ in range(2)]
        self.scope.trace_add("write", lambda *_: self.replace.set(False))
        self.merge = tk.BooleanVar(value=True)
        self.settle = tk.StringVar(value="0")
        self.win.configure(bg=BG)
        self.win.title("发丝调节台  ·  MMD")
        self.win.geometry("1060x718")
        self.win.minsize(945, 642)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        ui = ttk.Style(win)
        ui.theme_use("clam")
        ui.configure(".", font=(FONT, 10))
        ui.configure("Treeview", font=(FONT, 10), background=CARD, fieldbackground=CARD,
                     borderwidth=0, rowheight=26, foreground=INK)
        ui.configure("Treeview.Heading", background=BG, relief="flat", padding=4, foreground=MUTED)
        ui.map("Treeview", background=[("selected", LILAC)], foreground=[("selected", "#402a87")])
        ui.configure("TCombobox", arrowsize=14, padding=4)
        self.build()
        win.bind("<Control-z>", lambda _: self.history(False))
        win.bind("<Control-y>", lambda _: self.history(True))

    def build(self):
        top = card(self.win, "#322653")
        top.pack(fill="x")
        label(top, "发丝调节台", 16, "white", True).pack(side="left", padx=(19, 12), pady=11)
        label(top, "MMD    /    30 帧每秒", 10, "#d2c8fb").pack(side="left")
        for title, cmd in (("另存方案", self.save_plan), ("打开方案", self.open_plan),
                           ("选择动作", self.open_motion), ("选择模型", self.open_model)):
            button(top, title, cmd).pack(side="right", padx=(0, 12))
        bar = card(self.win, BG)
        bar.pack(fill="x", padx=18, pady=(8, 7))
        self.asset = label(bar, "先打开 PMX 模型。已有身体动作时，再选角色 VMD。", 10, MUTED)
        self.redo_btn = button(bar, "重做", lambda: self.history(True))
        self.undo_btn = button(bar, "撤销打键", lambda: self.history(False))
        self.redo_btn.pack(side="right", padx=(5,0))
        self.undo_btn.pack(side="right", padx=(10,0))
        self.history_buttons()
        self.clear_motion = label(bar, "移除动作", 9, VIOLET, cursor="hand2")
        self.clear_motion.bind("<Button-1>", lambda _: self.set_motion(None))
        self.clear_motion.pack(side="right")
        self.asset.pack(side="left", fill="x")
        footer = card(self.win)
        footer.pack(side="bottom", fill="x")
        self.status = label(footer, "按发束分开调节。原模型与原动作将保留。", 9, MUTED, anchor="w")
        self.status.pack(side="bottom", fill="x", padx=18, pady=(1, 8))
        actions = card(footer)
        actions.pack(fill="x", padx=15, pady=(10, 7))
        ttk.Combobox(actions, values=["全部发束", "当前发束", "当前单骨"], width=8,
                     textvariable=self.scope, state="readonly").pack(side="left", padx=(0,5))
        check(actions, "合并身体", self.merge).pack(side="left")
        check(actions, "允许替换原发轨", self.replace).pack(side="left")
        check(actions, "播放时已关闭发骨物理", self.off).pack(side="left")
        label(actions, "留尾帧", 9, MUTED).pack(side="left", padx=(8, 3))
        ttk.Spinbox(actions, textvariable=self.settle, from_=0, to=300, width=4).pack(side="left")
        button(actions, "导出 VMD", self.export, True).pack(side="right")
        button(actions, "试播对比", self.preview).pack(side="right", padx=(4, 8))
        main = card(self.win, BG)
        main.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        left = card(main, width=274)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        left_head = card(left)
        left_head.pack(fill="x", padx=12, pady=(10, 8))
        self.title = label(left_head, "发束", 12, bold=True, anchor="w")
        self.title.pack(side="left")
        self.all_nat_btn = button(left_head, "全束自然", self.toggle_all_natural)
        self.all_nat_btn.configure(padx=8, pady=2, font=(FONT, 9))
        self.all_nat_btn.pack(side="right")
        panel, self.groups = table(left, [("发根", 110), ("分区", 48), ("骨数", 39), ("物理", 39)], 7)
        panel.pack(fill="both", expand=True, padx=7)
        self.groups.bind("<<TreeviewSelect>>", self.pick_chain)
        button(left, "另存发骨跟随版 PMX", self.copy_model).pack(side="bottom", fill="x", padx=12, pady=(2, 10))
        label(left, "这份副本只切换所选发束的刚体。", 9, MUTED).pack(side="bottom", pady=(7, 1))
        right = card(main, BG)
        right.pack(side="left", fill="both", expand=True)
        follow = card(right)
        follow.pack(fill="x", pady=(0, 8))
        for j, name in enumerate(("预设", *FIELDS)):
            follow.grid_columnconfigure(j, weight=1)
            label(follow, name, 9, MUTED).grid(row=0, column=j, padx=8, pady=(7, 2), sticky="w")
            if not j:
                self.profile = ttk.Combobox(follow, values=list(PROFILES_CN.values()), state="readonly",
                                            textvariable=self.style, width=6)
                self.profile.grid(row=1, column=j, sticky="ew", padx=8, pady=(0, 5))
                self.profile.bind("<<ComboboxSelected>>", self.preset)
            else:
                low, high = RANGES[j-1]
                box = ttk.Spinbox(follow, textvariable=self.params[j-1], from_=low, to=high, width=6,
                                  increment=(.05, .05, .05, .5, 1)[j-1])
                box.grid(row=1, column=j, sticky="ew", padx=8, pady=(0, 5))
                self.params[j-1].trace_add("write", self.mark)
        label(follow, "物理引擎", 9, VIOLET, True).grid(row=2, column=0, padx=8, pady=(2, 2), sticky="w")
        self.natural_btn = button(follow, "启用自然物理", self.toggle_natural)
        self.natural_btn.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 8))
        for j, name in enumerate(NATURAL_FIELDS, start=1):
            low, high = NATURAL_RANGES[j-1]
            label(follow, name, 9, MUTED).grid(row=2, column=j, padx=8, pady=(2, 2), sticky="w")
            box = ttk.Spinbox(follow, textvariable=self.nat_params[j-1], from_=low, to=high, width=6,
                              increment=.05)
            box.grid(row=3, column=j, sticky="ew", padx=8, pady=(0, 8))
            self.nat_params[j-1].trace_add("write", self.mark)
        body = card(right)
        body.pack(fill="both", expand=True)
        line = card(body)
        line.pack(fill="x", padx=14, pady=(10, 4))
        label(line, "关键帧", 12, bold=True).pack(side="left")
        self.tracks = ttk.Combobox(line, textvariable=self.track, state="readonly", width=20)
        self.tracks.pack(side="left", padx=13)
        self.tracks.bind("<<ComboboxSelected>>", lambda _: self.refresh_keys())
        self.capture_btn = button(line, "取跟随键", self.capture)
        self.original_btn = button(line, "取原动作键", self.import_keys)
        self.mode_help = label(line, "", 9, MUTED)
        self.mode_help.pack(side="left", fill="x")
        lower = card(body)
        lower.pack(side="bottom", fill="x", padx=12, pady=(6, 11))
        panel, self.listing = table(lower, [("帧号", 54), ("X°", 57), ("Y°", 57), ("Z°", 57)], 4)
        panel.pack(side="left", expand=True, fill="both")
        self.listing.bind("<<TreeviewSelect>>", self.pick_key)
        controls = card(lower)
        controls.pack(side="left", padx=(12, 0))
        for i, caption in enumerate(("帧号", "X°", "Y°", "Z°")):
            label(controls, caption, 10, MUTED if not i else CHANNELS[i-1], True).grid(row=0, column=i)
            ttk.Spinbox(controls, textvariable=self.numbers[i], from_=-180 if i else 0,
                        to=180 if i else 300000, increment=1, width=6).grid(row=1, column=i, padx=3, pady=3)
        commands = card(controls)
        commands.grid(row=2, column=0, columnspan=4, pady=(9, 2), sticky="ew")
        button(commands, "登记 / 更新", self.register, True).pack(side="left", padx=3)
        button(commands, "回零", self.zero).pack(side="left", padx=3)
        button(commands, "删除", self.remove).pack(side="right", padx=3)
        self.graph = tk.Canvas(body, height=110, highlightthickness=0, bg="#faf9ff", cursor="crosshair")
        self.graph.pack(fill="both", expand=True, padx=13, pady=5)
        self.graph.bind("<Configure>", lambda _: self.plot())
        self.graph.bind("<Button-1>", self.seek)
        self.graph.bind("<B1-Motion>", self.seek)
        self.numbers[0].trace_add("write", lambda *_: self.cursor())

    def mark(self, *_):
        if self.current is not None:
            self.dirty = True

    def note(self, message, error=False):
        self.status.configure(text=message, fg="#a93550" if error else MUTED)

    def error(self, exc):
        message = str(exc) or type(exc).__name__
        self.note(message.splitlines()[0][:108], True)
        messagebox.showerror("暂时无法完成", message, parent=self.win)

    def discard(self):
        return not self.dirty or messagebox.askyesno("方案尚未保存", "确认放弃尚未另存的方案改动？", parent=self.win)

    def close(self):
        if not self.busy and self.discard():
            self.win.destroy()

    def need(self):
        if self.current is None:
            raise ValueError("请先选择有可用发骨的 PMX，或加载匹配的发束方案。")

    def open_model(self):
        if not self.discard():
            return
        value = filedialog.askopenfilename(parent=self.win, filetypes=[("MMD 模型", "*.pmx")])
        if value:
            try:
                self.set_model(Path(value))
            except Exception as e:
                self.error(e)

    def set_model(self, path):
        data = path.read_bytes()
        info = read_pmx(data)
        plan, skipped = auto_plan(info["rig"])
        if plan["chains"]:
            resolve(info["rig"], plan)
        self.model, self.data, self.info = path, data, info
        self.set_motion(None)
        self.settle.set("0")
        self.set_plan(plan)
        self.note(f"已跳过 {len(skipped)} 组，请用 inspect 核对原因。" if skipped else
                  "可以先试播对比。角度属于旋转向量，右侧字段输入后点击登记。")
        if not plan["chains"]:
            self.note("没有自动识别出可用发束。请检查骨名和权重，或打开手选发束的方案。", True)

    def open_motion(self):
        if not self.info:
            return self.error(ValueError("请先选择模型。"))
        value = filedialog.askopenfilename(parent=self.win, filetypes=[("角色动作", "*.vmd")])
        if value:
            try:
                self.set_motion(Path(value))
            except Exception as e:
                self.error(e)

    def set_motion(self, path):
        if not self.info:
            return
        data = path.read_bytes() if path else None
        meta = actor(data)[0] if path else None
        self.motion_end = meta["last_key"] if meta else 0
        self.source_names = set(meta["sections"]["bones"]["names"]) if meta else set()
        self.body, self.motion = data, path
        self.merge.set(bool(path))
        self.replace.set(False)
        self.asset_label()
        self.track_buttons()
        self.plot()

    def asset_label(self):
        track = f"{self.motion.name}   ·   末帧 {self.motion_end}" if self.motion else "仅手工关键帧"
        self.asset.configure(text=f"模型   {self.model.name[:38]}     /     动作   {track[:60]}")

    def open_plan(self):
        if not self.info:
            return self.error(ValueError("请先选择模型。"))
        if not self.discard():
            return
        value = filedialog.askopenfilename(parent=self.win, filetypes=[("发束方案", "*.json")])
        if value:
            try:
                plan = json.loads(Path(value).read_text("utf-8-sig"), object_pairs_hook=unique_fields)
                resolve(self.info["rig"], plan)
                self.set_plan(plan)
            except Exception as e:
                self.error(e)

    def set_plan(self, plan, focus=0):
        self.plan = plan
        self.natural_cache = {}
        self.current = None
        self.numbers[0].set("0")
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.history_buttons()
        self.off.set(False)
        self.scope.set("全部发束")
        self.replace.set(False)
        self.groups.delete(*self.groups.get_children())
        for i, c in enumerate(plan["chains"]):
            self.groups.insert("", "end", str(i), values=self.summary(c))
        self.title.configure(text=f"发束   {len(plan['chains'])} 组")
        if plan["chains"]:
            self.groups.selection_set(str(focus))
            self.groups.see(str(focus))
            self.load_chain(focus)
        else:
            self.listing.delete(*self.listing.get_children())
            self.tracks.configure(values=())
            self.track.set("本束叠加")
            self.track_buttons()
            self.plot()
        self.dirty = False

    def summary(self, chain):
        rig = {b["name"]: b for b in self.info["rig"]}
        names = chain["bones"]
        count = sum(bool(dynamic(rig[n])) for n in names)
        return names[0], PROFILES_CN[chain.get("profile", "long")], len(names), count or "–"

    def load_chain(self, i):
        self.current = None
        row = self.plan["chains"][i]
        profile = row.get("profile", "long")
        self.style.set(PROFILES_CN[profile])
        for variable, name, default in zip(self.params, CONTROLS, PROFILES[profile]):
            variable.set(str(row.get(name, default)))
        for variable, name in zip(self.nat_params, NATURAL_CONTROLS):
            variable.set(str(row.get(name, 0.)))
        self.current = i
        self.natural_labels()
        self.tracks.configure(values=["本束叠加", "全局叠加", *["单骨  "+n for n in row["bones"]]])
        self.track.set("本束叠加")
        self.refresh_keys()

    def natural_labels(self):
        active = natural_on(self.plan["chains"][self.current])
        self.natural_btn.configure(text="切回经典 v1" if active else "启用自然物理")
        all_on = all(natural_on(row) for row in self.plan["chains"])
        self.all_nat_btn.configure(text="全束经典" if all_on else "全束自然")

    def toggle_all_natural(self):
        self.toggle_natural(all_chains=True)

    def toggle_natural(self, all_chains=False):
        if self.current is None:
            return
        try:
            self.commit()
        except ValueError as e:
            self.error(e)
            return
        current = self.plan["chains"][self.current]
        rows = self.plan["chains"] if all_chains else [current]
        enable = not all(natural_on(row) for row in rows)
        for row in rows:
            switch_natural(row, enable, self.natural_cache)
        for var, name in zip(self.nat_params, NATURAL_CONTROLS):
            var.set(str(current.get(name, 0.)))
        self.natural_labels()
        self.dirty = True
        self.note(("全部发束" if all_chains else "本束") +
                  ("已启用自然物理，保留已调参数。" if enable else "已切回经典模式，本次编辑中可切回。"))

    def preset(self, _=None):
        if self.current is None:
            return
        style = next(k for k, v in PROFILES_CN.items() if v == self.style.get())
        for var, v in zip(self.params, PROFILES[style]):
            var.set(str(v))
        try:
            active = any(float(v.get() or 0) > 0 for v in self.nat_params)
        except ValueError:
            active = natural_on(self.plan["chains"][self.current])
        if active:
            for var, v in zip(self.nat_params, NATURAL_PROFILES[style]):
                var.set(str(v))
        else:
            for var in self.nat_params:
                var.set("0")
        self.commit()
        self.note("已使用分区预设，保留原有手工键。")

    def commit(self):
        self.need()
        values = {}
        for name, title, var, (low, high) in zip(CONTROLS, FIELDS, self.params, RANGES):
            try:
                x = float(var.get())
                if not low <= x <= high:
                    raise ValueError()
            except ValueError:
                raise ValueError(f"{title} 需在 {low} 到 {high} 之间") from None
            values[name] = x
        row = self.plan["chains"][self.current]
        for name, title, var, (low, high) in zip(NATURAL_CONTROLS, NATURAL_FIELDS, self.nat_params, NATURAL_RANGES):
            try:
                x = float(var.get())
                if not low <= x <= high:
                    raise ValueError()
            except ValueError:
                raise ValueError(f"{title} 需在 {low} 到 {high} 之间") from None
            if x > 0.0 or name in row:
                values[name] = x
        row.update(**values, profile=next(k for k, v in PROFILES_CN.items() if v == self.style.get()))
        self.natural_labels()
        self.groups.item(str(self.current), values=self.summary(row))

    def pick_chain(self, _=None):
        selected = self.groups.selection()
        if not selected or self.current is None or int(selected[0]) == self.current:
            return
        try:
            self.commit()
            self.load_chain(int(selected[0]))
        except ValueError as e:
            self.groups.selection_set(str(self.current))
            self.error(e)

    def rows(self, edit=False):
        if self.current is None:
            return []
        target = self.track.get()
        if target.startswith("单骨  "):
            name = target[4:]
            if edit:
                return self.plan.setdefault("overrides", {}).setdefault(name, [])
            return self.plan.get("overrides", {}).get(name, [])
        group = self.plan if target == "全局叠加" else self.plan["chains"][self.current]
        return group.setdefault("keys", []) if edit else group.get("keys", [])

    def track_buttons(self):
        self.capture_btn.pack_forget()
        self.original_btn.pack_forget()
        if self.track.get().startswith("单骨  ") and self.current is not None:
            active = bool(self.rows())
            self.mode_help.configure(text="手工接管整轨" if active else "当前由跟随计算")
            self.capture_btn.configure(text="恢复跟随" if active else "取跟随键")
            self.capture_btn.pack(side="right", before=self.mode_help)
            if not active and self.track.get()[4:] in self.source_names:
                self.original_btn.pack(side="right", before=self.mode_help, padx=(0,5))
        else:
            self.mode_help.configure(text="点击曲线选帧，角度与自动跟随相加")

    def refresh_keys(self, reset=True):
        self.listing.delete(*self.listing.get_children())
        for row in self.rows():
            self.listing.insert("", "end", str(row["frame"]), values=[row["frame"], *row["deg"]])
        self.track_buttons()
        if reset:
            try:
                frame = int(self.numbers[0].get())
            except ValueError:
                frame = 0
            self.show_values(min(300000, max(0, frame)))
        self.plot()

    def interpolator(self):
        rows = keys(self.rows())
        if rows and self.track.get().startswith("单骨"):
            track = [(f, ZERO, quat(v), ((20, 20, 107, 107),)*4) for f, v in rows]
            return lambda f: log_rotation(sample(track, f)[1])
        return lambda f: manual(rows, f)

    def show_values(self, frame):
        xyz = self.interpolator()(frame)
        values = next((row["deg"] for row in self.rows() if row["frame"] == frame),
                      [round(math.degrees(a), 2) for a in xyz])
        for var, v in zip(self.numbers, [frame, *values]):
            var.set(str(v))

    def pick_key(self, _=None):
        selected = self.listing.selection()
        if selected:
            self.show_values(int(selected[0]))

    def history_buttons(self):
        for widget, stack in ((self.undo_btn, self.undo_stack), (self.redo_btn, self.redo_stack)):
            widget.configure(state="normal" if stack else "disabled")

    def remember(self):
        # A row is immutable after insertion. Keep only the order and references for undo.
        try:
            frame = max(0, min(300000, int(self.numbers[0].get())))
        except ValueError:
            frame = 0
        self.undo_stack.append((self.current, self.track.get(), frame, list(self.rows())))
        del self.undo_stack[:-40]
        self.redo_stack.clear()
        self.history_buttons()
        self.dirty = True

    def set_rows(self, rows, frame):
        if not rows and self.track.get().startswith("单骨  "):
            self.plan.get("overrides", {}).pop(self.track.get()[4:], None)
        else:
            self.rows(True)[:] = rows
        self.refresh_keys(False)
        self.show_values(frame)
        if self.listing.exists(str(frame)):
            self.listing.selection_set(str(frame))
            self.listing.see(str(frame))

    def history(self, redo):
        source, other = (self.redo_stack, self.undo_stack) if redo else (self.undo_stack, self.redo_stack)
        if self.busy or not source:
            return "break"
        try:
            self.commit()
            group, track, frame, rows = source[-1]
            self.load_chain(group)
            self.groups.selection_set(str(group))
            self.groups.see(str(group))
            self.track.set(track)
            other.append((group, track, frame, list(self.rows())))
            source.pop()
            self.set_rows(rows, frame)
            self.history_buttons()
            self.dirty = True
            self.note(("已重做" if redo else "已撤销")+"这次关键帧编辑。")
        except ValueError as e:
            self.error(e)
        return "break"

    def capture(self):
        if self.rows():
            self.remember()
            self.set_rows([], self.undo_stack[-1][2])
            self.note("这根发骨已恢复自动跟随。可点撤销打键找回手工键。")
        else:
            self.generate(True, capture=True)

    def import_keys(self):
        try:
            self.need()
            name = self.track.get()[4:]
            rows, dense = editable_rotations(actor(self.body)[3].get(name))
            keys(rows)
            self.remember()
            self.set_rows(rows, self.undo_stack[-1][2])
            self.scope.set("当前单骨")
            hint = "曲线已按每帧采样。" if dense else ""
            self.note(f"已取出 {len(rows)} 个原动作键。{hint}已选当前单骨，导出前请核对原轨替换选项。")
        except Exception as e:
            self.error(e)

    def register(self):
        try:
            self.need()
            frame = int(self.numbers[0].get())
            row = dict(frame=frame, deg=[float(v.get()) for v in self.numbers[1:]])
            keys([row])
            if frame > 300000:
                raise ValueError("帧号不能超过 300000，长动作请先分段。")
            self.remember()
            values = self.rows(True)
            values[:] = sorted([x for x in values if x["frame"] != frame]+[row], key=lambda x: x["frame"])
            self.dirty = True
            self.refresh_keys(False)
            self.listing.selection_set(str(frame))
            self.listing.see(str(frame))
            self.note(f"已登记第 {frame} 帧。希望动作回落时，在结束处再登记一个回零键。")
        except ValueError as e:
            self.error(e)

    def zero(self):
        for v in self.numbers[1:]:
            v.set("0")
        self.register()

    def remove(self):
        try:
            self.need()
            frame = int(self.numbers[0].get())
            rows = self.rows()
            if not any(row["frame"] == frame for row in rows):
                raise ValueError("当前帧没有登记键。")
            self.remember()
            rows[:] = [row for row in rows if row["frame"] != frame]
            if not rows and self.track.get().startswith("单骨  "):
                del self.plan["overrides"][self.track.get()[4:]]
            self.dirty = True
            self.refresh_keys(False)
            self.show_values(frame)
            self.note(f"已移除第 {frame} 帧。")
        except ValueError as e:
            self.error(e)

    def plot(self):
        graph = self.graph
        width, height = graph.winfo_width(), graph.winfo_height()
        if width < 10 or height < 34:
            return
        graph.delete("all")
        rows = self.rows()
        last = max(self.motion_end, max((row["frame"] for row in rows), default=0), 60)
        self.graph_scale = (width-48)/last
        middle = (height-18)/2
        gain = max(1., middle-14)/max([5]+[abs(v) for row in rows for v in row["deg"]])
        for i in range(7):
            x = 24+(width-48)*i/6
            graph.create_line(x, 10, x, height-23, fill="#eae5fa")
            graph.create_text(x, height-12, text=str(round(last*i/6)), font=(FONT, 8), fill=MUTED)
        graph.create_line(24, middle, width-24, middle, fill=LILAC)
        if not rows:
            graph.create_text(width/2, middle-10, text="尚未登记手工键", fill=MUTED, font=(FONT, 10))
        curve = []
        dots = rows
        if rows:
            interpolate = self.interpolator()
            steps = max(10, (width-48)//3)
            dots = rows[::max(1, len(rows)//width)]
            ticks = sorted({last*j/steps for j in range(steps+1)} | {r["frame"] for r in dots})
            curve = [(24+f*self.graph_scale, [math.degrees(a) for a in interpolate(f)]) for f in ticks]
            gain = min(gain, max(1., middle-14)/max(5., max(abs(a) for _,xyz in curve for a in xyz)))
        for i, color in enumerate(CHANNELS):
            if curve:
                graph.create_line(*[(x, middle-gain*v[i]) for x,v in curve], fill=color, width=2)
            for row in dots:
                x, y = 24+self.graph_scale*row["frame"], middle-gain*row["deg"][i]
                graph.create_oval(x-3, y-3, x+3, y+3, fill=color, outline="white")
        self.cursor()

    def cursor(self):
        if not hasattr(self, "graph_scale"):
            return
        self.graph.delete("cursor")
        try:
            x = 24+int(self.numbers[0].get())*self.graph_scale
        except (ValueError, OverflowError):
            return
        if 0 <= x < self.graph.winfo_width():
            self.graph.create_line(x, 5, x, self.graph.winfo_height()-20,
                                   dash=(4, 3), tags="cursor", fill=VIOLET)

    def seek(self, event):
        if self.current is None or not hasattr(self, "graph_scale"):
            return
        self.show_values(max(0, round((min(event.x, self.graph.winfo_width()-24)-24)/self.graph_scale)))

    def save_plan(self):
        try:
            self.commit()
            resolve(self.info["rig"], self.plan)
            path = save_path(self.win, ".json", "发束方案.json")
            if path:
                new_file(path, (json.dumps(self.plan, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
                self.dirty = False
                self.note(f"已保存所有发束的设置和手工键   {path}")
        except Exception as e:
            self.error(e)

    def snapshot(self):
        self.commit()
        if self.scope.get() == "当前单骨":
            if not self.track.get().startswith("单骨  "):
                raise ValueError("当前范围为单骨。请选一根发骨，或把左下角范围改为当前发束或全部发束。")
            return subset(self.plan, self.current, self.track.get()[4:])
        return subset(self.plan, self.current if self.scope.get() == "当前发束" else None)

    def copy_model(self):
        try:
            plan = self.snapshot()
            output, stats = follow_copy(self.data, self.info, resolve(self.info["rig"], plan)[0])
            path = save_path(self.win, ".pmx", self.model.stem+"-发骨跟随.pmx", self.model.parent)
            if not path:
                return
            if path.resolve().parent != self.model.resolve().parent:
                raise ValueError("请与原模型同目录另存，以保留相对贴图路径。")
            new_file(path, output)
            self.data, self.model, self.info = output, path, read_pmx(output)
            self.asset_label()
            self.off.set(False)
            for i, row in enumerate(self.plan["chains"]):
                self.groups.item(str(i), values=self.summary(row))
            self.note(f"已切换到新模型。{stats['changed_bodies']} 个刚体改为骨骼跟随，其他设置保留。")
        except Exception as e:
            self.error(e)

    def generate(self, preview, capture=False):
        if self.busy:
            return
        try:
            if capture:
                self.commit()
                plan = subset(self.plan, self.current)
                capture_name = self.track.get()[4:]
            else:
                plan = self.snapshot()
            focus = self.current if self.scope.get() == "全部发束" else 0
            if not preview and self.merge.get() and not self.body:
                raise ValueError("合并身体需要选择角色动作。纯手工时请取消合并身体。")
            options = dict(merge=False if capture else (bool(self.body) if preview else self.merge.get()),
                           replace=capture or self.replace.get(), physics_off=preview or self.off.get(),
                           settle=int(self.settle.get()), tolerance=.035)
            info, body = self.info, self.body
            resolve(info["rig"], plan)
        except Exception as e:
            self.error(e)
            return
        # Keep the UI responsive for a long dance without changing the edit snapshot mid-bake.
        self.busy = True
        self.note("正在计算发骨关键帧并回读校验…")
        pending = Queue()
        overlay = card(self.win, TINT, padx=30, pady=20)
        label(overlay, "正在计算发骨动作…", 12, VIOLET, True).pack()
        overlay.place(relx=.5, rely=.5, anchor="center")
        overlay.grab_set()
        overlay.focus_set()

        def run():
            try:
                pending.put(bake(info, plan, body, **options))
            except Exception as error:
                pending.put(error)

        def done():
            try:
                result = pending.get_nowait()
            except Empty:
                self.win.after(50, done)
                return
            self.busy = False
            overlay.grab_release()
            overlay.destroy()
            try:
                if isinstance(result, Exception):
                    raise result
                data, report = result
                if capture:
                    rows, _ = editable_rotations(actor(data)[3][capture_name])
                    keys(rows)
                    self.remember()
                    self.set_rows(rows, self.undo_stack[-1][2])
                    self.note(f"已取出 {len(rows)} 个跟随键。现在可以修改局部动作，其他发骨照常跟随。")
                elif preview:
                    Preview(self, plan, data, focus)
                    self.note("试播可切换骨架和简化网格，无碰撞检测。导出后请在三维宿主复看。")
                else:
                    if report["translation_loss"] and not confirm_loss(self.win, report["translation_loss"]):
                        self.note("已取消保存，原动作未改动。")
                        return
                    path = save_path(self.win, ".vmd", "含发丝动作.vmd" if options["merge"] else "仅发丝.vmd")
                    if path:
                        new_file(path, data)
                        self.note(f"已导出 {report['bones']} 根发骨、{report['hair_keys']} 个发键   {path}")
                        if report["warnings"]:
                            messagebox.showinfo("导出后请核对", "\n".join(report["warnings"]), parent=self.win)
                    else:
                        self.note("已取消保存。")
            except Exception as e:
                self.error(e)
                self.note(str(e)[:106], True)

        Thread(target=run, daemon=True).start()
        self.win.after(50, done)

    def preview(self):
        self.generate(True)

    def export(self):
        self.generate(False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, help="PMX 模型")
    p.add_argument("--motion", type=Path, help="角色动作 VMD")
    p.add_argument("--plan", type=Path, help="可编辑的 JSON 方案")
    p.add_argument("--check", action="store_true", help="仅检查界面和启动参数，不进入主循环")
    args = p.parse_args()
    if not args.model and (args.motion or args.plan):
        p.error("请同时传入 --model")
    root = tk.Tk()
    if args.check:
        root.withdraw()
    app = Editor(root)
    try:
        if args.model:
            app.set_model(args.model.resolve())
        if args.motion:
            app.set_motion(args.motion.resolve())
        if args.plan:
            plan = json.loads(args.plan.read_text("utf-8-sig"), object_pairs_hook=unique_fields)
            resolve(app.info["rig"], plan)
            app.set_plan(plan)
        if args.check:
            root.update_idletasks()
            if args.model:
                plan = app.snapshot()
                resolve(app.info["rig"], plan)
                if args.motion:
                    _, report = bake(app.info, plan, app.body, merge=True, physics_off=True, tolerance=.035)
                    print("Preview OK", report["chains"], report["bones"], report["hair_keys"])
            root.destroy()
            return
    except Exception as e:
        if args.check:
            root.destroy()
            raise
        app.error(e)
    root.mainloop()


if __name__ == "__main__":
    main()
