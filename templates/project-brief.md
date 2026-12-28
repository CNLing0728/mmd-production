# MMD 制作单

> 复制到项目根目录填写。路径用项目相对路径；未知项保留占位符，别因缺一件资产停工。

## 1. 成片目标

| 项目 | 锁定值 |
| :--- | :--- |
| 片名 / 版本 | `[PROJECT_NAME]` / v001 |
| 用途与观众 | `[用途]`，发布平台 `[PLATFORM]` |
| 画幅 / 分辨率 | 16:9 1920×1080（或 9:16 `[WIDTH]×[HEIGHT]`） |
| 动画时间基 / 输出帧率 | VMD 固定 **30fps**；输出帧率 `[30/60]`fps（高帧率对齐按 `F0 + k×fps/30`） |
| 成片时长与预滚 | `[DURATION_SEC]` 秒；预滚 `[0/15/30]` 原生帧；目标末帧 `[END_FRAME]` |
| 主基调 | `[明亮二次元 / 冷色夜景 / 舞台写实 / 番剧三渲二]`（只选一个主方向） |
| 交付物 | MP4 `[CODEC/PIXFMT]`、工程、素材清单、借物表；竖屏/封面/透明版：`[Y/N]` |

## 2. 资产与许可

| 类型 | 文件 / 标识 | 作者 / 来源 | 允许用途、改模/再配布/署名要求 | ReadMe 已读 |
| :--- | :--- | :--- | :--- | :--- |
| 模型 PMX/PMD | `[MODEL]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| 身体动作 VMD | `[MOTION]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| 表情 / 口型 / 相机 VMD | `[FACE/CAM]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| 舞台 / 配件 | `[STAGE/PROP]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| 音乐 / 人声 | `[BGM/VOCAL]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| MME / 渲染器 | `[FX_PACK]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |
| 字体 / 字幕 / 贴图 | `[FONT/TEX]` | `[AUTHOR]` | `[TERMS]` | `[ ]` |

## 3. 软件与路线

- 主管线：`[原生 MMD / PMXEditor / Blender MMD Tools / MMDBridge+MD+OC / UE5 / Unity / babylon-mmd / 动捕重定向]`
- 工具版本：MMD `[VER]`；PMXEditor `[VER]`；Blender `[VER]`；MMD Tools `[VER]`；FFmpeg `[VER]`；GPU/驱动 `[VER]`
- 不做/不用：`[例如：不用重 GI；不发布改模版]`
- 预期主要风险：`[脚滑 / 裙子物理 / 表情缺失 / 渲染时间 / 竖屏裁切]`

## 4. 音乐结构表

| 段落 | 起（秒） | 止（秒） | 起帧 (30fps) | 止帧 (30fps) | 拍点 / BPM 或重音 | 动作 / 镜头意图 |
| :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| 前奏 | `[0.0]` | `[X]` | 0 | `[X×30]` | `[BPM/标记]` | `[establishing]` |
| 主歌 | | | | | | |
| 副歌 | | | | | | |
| 收尾 | | | | | | |

音频实际探测：时长 `[T]` 秒、采样率 `[Hz]`、声道 `[N]`、原格式 `[CODEC]`；工作 WAV：48kHz / 16-bit PCM，路径 `30_audio/bgm_48k.wav`。

## 5. 分镜（复杂片配合 `shotlist.csv`）

| Shot | 起止帧 | 景别 / 机位 | 主体动作 | 表情 / 口型 | 背景 / 灯光特效 | 音乐标记 | 验收点 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| S01 | 0–`[90]` | 全身缓推 | `[动作]` | `[表情]` | `[舞台/灯光]` | `[intro]` | 脸清晰，脚底接地 |
| S02 | | | | | | | |

## 6. 阶段通过与版本记录

| 阶段 | 通过标准 | 输出文件 | 日期 / 版本 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| 预检 (`assets_audited`) | `mmd_audit` 0 缺失/解析错误；按需跑 `pmx_inspector` 并读 hazards；宿主单开成功 | `90_logs/audit.json`、`90_logs/pmx_inspect.json` | | `[ ]` |
| 粗剪 (`blocking_ready`) | 固定全身音画/时长/脚底/主体可读 | `20_render/preview/animatic.mp4` | | `[ ]` |
| 动作表情 (`animation_ready`) | 无飞肢，口型同步，镜头拍点成立 | `10_work/v002.pmm` | | `[ ]` |
| 物理 (`physics_ready`) | 从预滚起点连播稳定并烘焙复验 | `10_work/v003_baked.pmm` | | `[ ]` |
| 画面 (`lookdev_ready`) | 脸/全身/复杂背景 3 静帧 + 3~5 秒动态通过 | `20_render/stills/`、`preview.mp4` | | `[ ]` |
| 成片 (`verified`) | 十项 QA + 全片零错解码 + 实播 + 授权核对 | `40_delivery/final_vNNN.mp4` | | `[ ]` |
