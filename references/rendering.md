# 渲染与出片：MME、Ray-MMD、ReForge、MMDBridge

从[材质、灯光和时序检验](theory-render.md)及[第 7 组色板实测](reading-guide.md)确定要区分的因素，再按本文设置具体渲染器。

先选一个主风格（卡通/半写实/写实/插画）和一条主管线。**效果越多不等于越好；每加一层都要有静帧对照。**

## 1. 路线选择

| 需求 | 选 | 主要代价 |
|---|---|---|
| 快速、二次元、保留 MMD 原生材质 | 原生 MMD + 少量 MME（阴影/描边/发光/调色） | 受 DX9 架构限制，特效顺序要手工维护 |
| MMD 内做 PBR、皮肤/布料/金属、体积雾、后处理 | 经典 Ray-MMD **或** ReForge，二选一整套 | 学习材质映射、显存/帧时间成本、透明材质坑 |
| 需要真实 GI、复杂折射、高精度运动模糊/合成、Cycles | MMDBridge 导出到 Blender/其他 DCC | 脱离 MME；重建材质/灯光；流程更重 |
| 已有成熟 Blender/Mixamo/AI 角色要跳 VMD | Blender + MMD Tools/mmdance + EEVEE/Cycles | 重定向、手/脸、物理要修；不是原生 PMX 渲染 |

没有“MME 一定比 Blender 好”或反之。原生思路是实时风格化；Ray 系是 DX9 Shader Model 3.0 上的屏幕空间实时近似；外部 DCC 是真离线渲染但材质/物理要迁移。

## 2. MME 的通用规则

### 2.1 安装与加载

- 按 ReadMe 放对目录：MME 本体通常要在 MMD 根目录（与 exe 同层），各效果又是自带文件夹/贴图/包含文件。直接拖 `.fx` 而不带依赖必失败。
- 先看 ReadMe 的版本/位数（x64）/加载槽。需要另配 `_pmx.fx` 的模型级效果，要给具体模型指定，不是给 MME 全局指定。
- MME 面板里可选择模型再给整模型或子集（材质）指定 FX；`.x` 附件常承载后处理，例如只有少数顶点但产生全屏效果的 `.x`。给附件加载同名 `.fx` 的自动行为有时依赖文件名/路径；未自动加载就手动指定或检查路径编码。
- 在 MME 菜单保存项目/模型级配置；否则重新打开 PMM 特效映射可能丢。有些 PMX 自带同名 EMD 会覆盖外部 EMM，遇到“改了不生效”把 EMD 与 PMX 分目录管理并查相对路径。

### 2.2 加载与绘制顺序

同一效果的不同阶段顺序变，画面会变。按 ReadMe + 阶段理解：

1. 主着色器（替换原生材质）：NPR/Toon 如 PAToon、A-Toon；PBR 如 Ray-MMD。**只保留一套主着色方案**，别同时叠多层替换。
2. 屏幕/场景辅助：地面影、反射、雾、粒子、发光体、额外光源。
3. 后处理：抗锯齿、泛光、景深、调色、色调映射、暗角、颗粒、色散。典型顺序是先拿干净高分辨率画面抗锯齿，再做需要发光/景深的处理，最后统一调色；但具体依赖见 ReadMe。若先调色后 Bloom，Bloom 会受调色影响；反过来则不会。MME 0.20 已放宽“后处理必须比普通对象早”的旧限制，外层后处理通过 `ScriptExternal=Color` 读取前面绘制结果；M4Layer 只是合成不同输出，不是任意效果任意串联。**不要死背“面板越靠上越晚生效”**：在“背景→模型绘制顺序/附件编辑”调序，用 A→B、B→A 短片对照后记录。
4. 模型绘制顺序常见：天空盒最前，其次场景，再人物；玻璃/透明物体后绘。外亲绑定道具要让被绑物体的计算顺序在持有者后，避免滞后。

### 2.3 常见基础特效

- **ExcellentShadow2 / ES：**改善自阴影；阴影贴图尺度/深浅/模糊常通过附件 Si/Tr/Rx 调；给模型加对应 `full_ES_pmx.fx`。先读 ReadMe。
- **Toon/PAToon：**用分块/分级阴影塑二次元脸；模型里自带的半透明发影材质可能与 Toon 重影，需要按效果关掉其中一个。
- **描边/Dippen/msEdgeBlending：**可只给需要的外轮廓子集；全材质统一粗描边会像贴纸。
- **泛光/AutoLuminous/LightBloom：**亮部阈值与半径决定质感；皮肤高光/眼白过曝会显塑料。PBR 的 tone mapping 与额外 Bloom 叠加时尤其要压阈值。
- **景深/ikBokeh/Ray Camera：**焦点在眼睛/主体；小光圈太强会看不清动作，运动镜头焦点乱跳更明显。
- **粒子/雪/雾/地面反射：**最吃性能也最容易挡主体；先不加，构图通过后小强度加入。某些地面反射只反射 MME 之前的原始画面，别指望它完美反射整套 PBR。

社区长教程里常见成熟组合（只作选型参考，不是必须全上）：PAToon + Dippen + msEdgeBlending + 分层后处理；Ray + 天空盒 + LightBloom/FXAA。每种特效的名称/再配布规则各不同，下载前读授权。

## 3. 经典 Ray-MMD

仓库：`ray-cast/ray-mmd`。README 徽章仍突出 1.3.1v2/1.5.0，Releases 最新为 1.5.2（主要是编码兼容修复）；版权到 2018，属事实上的冻结稳定版。**一切以你下载包内的 README、ray.conf、文件夹为准**，别把 ReForge 的参数表套进经典版。

上游要求（旧版读者注意）：MMD x64（README 以 926ver 为例）关闭原生抗锯齿、MME x64 0.37、Direct3D 9 + Shader Model 3.0。不是现代 Vulkan/DX12 光追引擎，是经典 DX9 上的实时 PBR 近似。

### 3.1 初始场景顺序

1. 新开 MMD，关闭原生抗锯齿与各向异性过滤，避免与 Ray 抗锯齿/过滤冲突。加载干净模型、动作，保存一个不带 Ray 的基线版。
2. 加载 `ray.x`（附件）和对应 `ray_controller.pmx`（经典版）；确认 `ray.x` Main 自动加载 `ray.fx`，MME 新增材质/灯光/后处理等标签。
3. 加载一个匹配版本的 Skybox PMX，按它的 ReadMe 在 Main、EnvLightMap、Materials/MaterialMap 等槽位赋对应 FX；天空盒绘制顺序靠前。
4. 给角色/场景模型：Main 槽加 `main.fx` 或按透明类型选变体；MaterialMap 给每个子集加合适材质 FX（皮肤/头发/眼睛/布料/金属/玻璃等）。只给 Main 会看到涂黑/未着色的占位，只给 Material 也可能怪，这是分层设计，不是模型损坏。
5. 调 `ray.conf` 开关（如描边/Toon/Bloom/Bokeh/阴影质量等因版本而异，先读注释）；用控制器 morph 调灯光、曝光、对比、泛光、相机散景。不要从网上抄一个改过的 conf 覆盖整个版本。
6. 先只留 Main + 基础 Material + 天空盒，确认角色完整；再一种一种加 Outline、SSAO、SSS、Bloom、DOF、Fog，每步留静帧。

### 3.2 透明与材质陷阱

- Main 阶段先以阈值涂黑几何再让 Material 上色；**Main 与 Material 的透明阈值不一致**会在叶片、发尖、蕾丝边产生黑圈或白边。经典教程给出 `main.fx` alpha 阈值与 `material_common_*.fxsub` 对齐方法；跨版本先找对应文件，不要盲改行号。
- 贴图 alpha 是头发/眼睛透明关键。修改 common fxsub 会全局影响，优先在目标材质 FX 内定义阈值或用同版本已有预设。备份原始 Shader 目录。
- 自发光材质不是越亮越好；在 HDR/后期 Bloom 下会溢色。
- 透明玻璃/半透明衣料没有完美排序；能看到地面影、背景反射或其它透射异常时，先简化重叠层。

### 3.3 性能与画质

- 先 720p 或半分辨率预览，最后 1080p/4K。阴影级联、SSAO、SSS、SSR、Bloom、体积雾、高分辨率阴影都是成本；按静帧决定是否值得。
- 发丝闪烁/锯齿常需要更合适的抗锯齿/更高分辨率输出后下采样，而非一味加锐化。
- 采样/法线不一致会让模型发黑/眼白变灰；先回到未挂 Ray 的原生材质确认贴图正确。

## 4. Ray-MMD ReForge（不同分支）

仓库：`ReForge-MMD/ray-mmd-reforge`。它是原 Ray-MMD 的修改分支；README 自述加入模块化控制器、TAA/SMAA Ultra+、SSGI/SSPT、AgX、PCSS、体积雾等。**这些是项目文档声明，本技能编写时未在实机 GPU 上验证其帧率/稳定性/每个预设。**

与经典 Ray 教程的硬区别：

- 经典单体 `ray_controller.pmx` 被拆成多个模块控制器。不同 ReForge 版本文档对旧控制器兼容回退的表述不完全一致；新场景统一按它的随包 README 加载模块控制器，不要拿经典教程的滑条绑定/默认值去套 ReForge。
- ReForge README 的起步四件套：`LightingController.pmx`（太阳/遮蔽/GI 强度等）、`CameraController.pmx`（曝光外景深/色散等）、`ColorGradingController.pmx`（调色）、`FogController.pmx`（雾/体积光）。Bloom、SkyVisibility、Caustics、Shadow、Debug 等按需加，Debug 文件只做排错，别留成片。
- 4 步流程（README）：拖 `ray.x` → 载入 Skybox PMX 并在 EnvLightMap 指定 lighting → 载入四个基础控制器 → 角色 Main/MaterialMap 赋 `Main/main.fx` 与 `Materials/...` 材质。
- 配置在 `ray.conf`/`ray_advanced.conf`；README 说明 GI/SSR/Fog 有质量档，从低档预览逐级加。ReForge 自述需要较强 GPU。
- 它是屏幕空间方法：屏幕外几何不可见，反射/GI 会退化；降噪可能抹细节或漏光；透明表面遮挡雾/深度类效果是近似。验收时看角色边缘、薄发、透明帘幕、快速运动是否闪烁/涂抹。
- 若要用社区教程，优先明确写 ReForge 的配套文档/视频；经典 Ray 的材质/conf 项不保证同名同义。跨分支先备份，必要时直接选经典版按经典教程。

### 4.1 一功能一主人：不要叠两套同类效果

| 只留一个主人 | 重复叠加的后果 |
|---|---|
| AA：经典 Ray 自带 AA 或 MME 外部 AA 或原生 AA | 边缘反复处理、成本翻倍，细发丝/半透明可能闪烁；SSSS 与 MMD 内置 AA 不兼容。经典 Ray 下关 MMD 内置 AA，选中一套 AA |
| Bloom/自发光：Ray 内置 emissive+Bloom，或外部 AutoLuminous/LightBloom | 高光过曝泛白；外部 AutoLuminous 依赖它自己的发光 RT，Ray 重写材质后不保证选到目标，别默认两个都上 |
| 景深/Skin SSS：Ray 内置 vs 外部 SvDOF/Diffusion | 双模糊/皮肤光晕糊发丝；一套功能选一套实现 |
| 地面反射：Ray SSR 或独立镜面地板 RT | 两个反射系统画同一地面会叠亮/错位；独立地板 RT 不继承完整 Ray 光照，让地面退出重复反射 RT |
| 色调映射：只选一个 LDR 输出映射 | HDR/ACES 在 MME、Blender、NLE 各套一次 = 二次 tone mapping；统一在最终输出调色。原版 Ray 与 ReForge 的 `HDR_TONEMAP_OPERATOR` 编号也不同 |
| 运动模糊：MME 独立重后处理或 ReForge 内置 | MotionBlur3 类重且对半透明/粒子/部分被效果改写物体不保证正确，和重后处理组合吃顺序；有内置就不要再叠 |

两套 Ray 分支独立解压目录、记录版本。ReForge 1.25.0 的“屏幕空间路径追踪”仍是实时屏幕空间近似，不是 Cycles；不要据此承诺 GPU 耗时或 4K 全片稳定性。

## 5. MMDBridge：从 MMD 到外部渲染器

仓库：`rintrint/mmdbridge`。README 说明它能在 MMD 里烘焙/导出到 VMD、Alembic（ABC）等格式，输出一般在 out 目录；发布包自带 MMD，需 VC++ Redistributable 和 DirectX June 2010 runtime。调研时 Releases 最新为 **v1.3.0（2026-03-30）**。详细导出开关要看它的 `docs/how_to_use.md` 与插件内脚本注释（部分高级设置由 Python 脚本控制）。

**硬约束：MMDBridge 与 MME 不兼容，不能同时加载。** 这是上游 Known Issues。

### 5.1 适用场景

- Blender 里 MMD Tools 的动作/刚体/IK 与原生有差异，而你要原生 IK 姿势、原生物理烘焙、保留 morph/相机进入 Blender 做高级渲染。
- 多模型复杂场景、写实材质重做、网渲/云 GPU、合成/粒子等需要外部 DCC。

### 5.2 工序

1. 另开一个**干净 MMD 工程**：无 MME；PMXEditor 检查 PMX，MMD Tools 也检查 PMX（上游指南要求两边查，能发现不同类型问题）。
2. 在原生 MMD 调好动作、相机、物理；物理需要时先烘焙为关键帧；保存干净 PMM。MMDBridge 在“渲染到 AVI”时执行导出脚本，不是普通导出菜单的普通保存。
3. 按当前 release 的脚本选导出物：**VMD 烘焙**（mode1 保留 FK/付与亲/骨骼表情等运行时重算语义，仍导出组表情；mode2 把付与亲/骨骼表情烘进骨骼轨，更自包含，适合复杂附加变换/无 MMD 运行时的 DCC）适合还想在 Blender 改骨架动作；**Alembic** 适合锁死物理/IK 后的逐点形变、只重做材质和渲染，当前 Blender 辅助脚本默认导出比例 0.08。VMD/ABC 脚本不等价，别把旧教程里的单一 `mmdbridge_vmd.py` 当现状。脚本在渲染 AVI 时触发，等完成提示并检查 `out/`，短段先试。
4. Blender 导入 ABC 或 MMD Tools 导入 PMX+VMD（先试 mode1；付与亲/骨骼表情/物理骨错位换 mode2 对照，最看重物理形变则 ABC）；比例/坐标轴/帧区间按指南校正，先对一帧构图。MMDBridge 可按目标帧率映射插值帧导出，但 MMD 时间基仍 30fps，实际帧数要核对，不能用它声称物理更准。
5. 在 Blender 重做材质、灯光、环境、渲染器；EEVEE 快，Cycles 真实但更慢。ABC 辅助导入器只建基础 Principled/主贴图近似，不等于迁移 Toon、PBR 或 MME 特效。关闭 Blender 刚体 World 避免与已烘焙物理打架；检查相机、动作起始帧与音频对齐。Blender 5.x 上旧 MMDBridge 导入辅助脚本未必兼容，可原生 Alembic 导入后重连材质。
6. 输出 EXR/PNG 序列或高质量中间片，合成调色后按主文件封装。把 `out` 的导出中间和 `.blend` 纳入工程追溯。当前主干主推 ABC/VMD；OBJ/RIB/PMX 等属历史样例，不把“导出原生 FBX 到 UE/Unity”当通用主干能力。

注意：ABC 主要携带几何缓存/动画，不等于原 PMX 的完整材质系统；外部写实渲染必须预期重做材质。长片导出前先导 3–5 秒试段，核对磁盘占用与导入完整性。

## 6. 色彩、中间格式与交付编码

### 6.1 中间母版

- **原生 MMD + UtVideo：**安装 UtVideo VFW codec 后，MMD 的 AVI 编码列表出现 UtVideo 项。要后期调色/合成用 RGB（有 alpha 用 RGBA）；直接投稿可 YUV 4:2:0。选 BT.709 而非 BT.601，自动分割、非隔行。UtVideo 无损但比未压缩小很多，仍可能很大，准备足够磁盘。长片关“导出 WAVE”，避免 MMD 导出失败；用源 WAV/混音在 NLE/FFmpeg 合。
- **Blender 序列：**需要合成/调色建议 EXR（线性，按需 16/32-bit）或 PNG 无损；最终输出才 tone map 到 Rec.709 SDR。固定帧号位数/起始号/帧率，渲染中断可续。交付母版可用高码率 H.264/H.265 或 ProRes/DNxHR（按平台可用性）。
- **一致性：**保持一个 SDR Rec.709 监看流程最简单。不要在 MME/Blender/剪辑软件里重复做多次 ACES/高对比胶片感调色；对比度/饱和度在最终输出看整体，不只看局部静帧。

### 6.2 FFmpeg 交付

先解码自检：

```powershell
ffprobe -v error -show_entries stream=index,codec_name,width,height,r_frame_rate,pix_fmt,sample_rate,channels,color_space,color_transfer,color_primaries:format=duration,size -of json "[FINAL_MP4]"
ffmpeg -v error -i "[FINAL_MP4]" -f null -
```

PNG 序列 + 音频直接做兼容性好的 H.264 交付（示例为 30fps、起始 0、BT.709 SDR；竖屏自行改滤镜/输入分辨率）：

```powershell
ffmpeg -n -framerate 30 -start_number 0 -i "[FRAMES]\frame_%06d.png" -i "[FINAL_AUDIO]" `
  -filter_complex "[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v];[1:a]aresample=48000,apad[a]" `
  -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 16 `
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv `
  -c:a aac -b:a 320k -movflags +faststart -shortest "[FINAL_MP4]"
```

- 从有损中间片只做混流时 `-c:v copy`，避免反复压；要缩放/加字幕/二次调色才重编码。
- 示例用 `libx264`/`libx265`，需要带这些编码器的完整构建。先跑 `ffmpeg -hide_banner -encoders`；某些精简/无 GPL 构建只有 `h264_mf`、`hevc_mf`、`libkvazaar` 等，缺就换构建或换可用编码器（参数如 `-preset/-crf` 也随编码器不同）。本机调研时内置 FFmpeg 无 libx264，故用 `libkvazaar` 代替视频编码器、保留相同滤镜/封装做 12 帧+0.3s 音频冒烟：输出 HEVC yuv420p 320×180/30fps、AAC 48k、0.4s，滤镜/色彩标签链通过；这不等同于 libx264 CRF 实跑。
- H.264/AAC/yuv420p 兼容面最大，适合作为默认交付。H.265 可更小但平台转码/旧设备兼容性要确认；AV1 同样看目标端。
- `-shortest` 配合 `apad` 可防音轨先结束导致画面截短，但请用 `ffprobe` 核对成片时长与片尾最后一帧，不以命令无报错代替验片。
- 每版命名 `project_vNNN_YYYYMMDD.mp4`，母版与站内投稿压缩版分开保存。

### 6.3 自动抽检

```powershell
# 黑场/冻帧只作定位提示，阈值需结合画面，不直接把报告当结论
ffmpeg -hide_banner -i "[FINAL_MP4]" -vf "blackdetect=d=0.08:pic_th=0.98:pix_th=0.08" -an -f null -
ffmpeg -hide_banner -i "[FINAL_MP4]" -vf "freezedetect=n=0.003:d=2" -an -f null -

# 指定时间抽静帧（秒）
ffmpeg -n -ss 12.5 -i "[FINAL_MP4]" -frames:v 1 "[CHECK]\frame_12s.png"
```

最终仍要肉眼看抽帧：开场/换镜头/最快动作/发丝边缘/字幕/片尾；并在目标手机或播放器上全片播放一次。

**来源要点：**Ray-MMD README；ReForge README 与 known-limitations/engineering；MMDBridge README 与 how_to_use；Fre2C 手册 2.2/2.3/3/4 章；MMD Tools README。见 `sources.md`。
