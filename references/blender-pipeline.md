# Blender、重定向、程序化与动捕路线

这一份回答：**不想只在原生 MMD 里拼素材，还有哪些生产办法，哪些能落地，哪些只是看起来能落地。**

## 1. 路线地图

| 路线 | 输入 → 输出 | 成熟度 / 边界 |
|---|---|---|
| Blender + MMD Tools | PMX/PMD、VMD、VPD ↔ Blender；网格/骨架/权重/形态键可导出 PMX、动作导出 VMD | 维护中，核心导入导出可用；不是 PMXEditor 全功能替代；IK/物理与原版不同 |
| MMD 烘焙 → MMDBridge → Blender/其他 DCC | 原生 MMD 工程 → ABC/VMD/贴图等 → DCC 渲染 | 最稳的“原生动作/物理 + 外部高质量渲染”组合；与 MME 不兼容，材质需重建 |
| mmdance | Mixamo 风格 `.blend` + VMD 动作/相机/表情 + 歌曲 → 重定向、布料/头发物理、舞台、EEVEE 成片 | 面向非 MMD 角色直接跳 VMD；不把 PMX 当输入，产物是 Blender 场景/视频，不等于导出可回 MMD 的 VMD |
| RGB MoCap | 真人视频 → 3D 人体/手/表情 → 重定向到 PMX/Mixamo/VRM/UE → 导出 VMD/FBX | 本地 AI 管线，环境重、模型权重/驱动要配；VMD 面向同一 PMX；物理不模拟，接触估计需修 |
| audio2vmd | 人声/歌曲 → 分离 + 元音识别 → 口型 VMD | 适合口型初稿；不是全身/自然表演；旧项目依赖需实机验证 |
| nanoem / SekaiBlender / 其他兼容编辑器 | MMD 资产在非原生或增强环境预览/编辑 | 特定用途；不等价于原生 MMD，发布前回原生验证 |
| 自写 Blender Python / mmdance 源码扩展 | 按 BPM/曲线/姿态库批量生成关键帧、场景、镜头 | 可复现、可批量；需要自己承担绑定映射、物理、渲染 QA |

## 2. Blender + MMD Tools：日常操作与自动化入口

### 2.1 安装与版本

上游：`MMD-Blender/blender_mmd_tools`（GPLv3）。2026-12-22 读取的 README：

| Blender | MMD Tools |
|---|---|
| 4.2–5.2（推荐） | v4.x，`main` 分支 / Blender Get Extensions 里安装 |
| 3.6（旧版，不维护） | v2.x / `blender-v3` 分支 |

Blender 4.2+：`Edit → Preferences → System → Network → Allow Online Access` 开启；`Get Extensions` 搜 “MMD Tools” 安装。离线装时从匹配 tag 的 release 取得 zip，核对版本。不要拿旧教程的 2.8/2.9 按钮位置套现代版。

### 2.2 导入 PMX 到 Blender

1. `.blend` 新工程，`File → Import → MMD Model`（具体菜单汉化可能不同），选 PMX/PMD。
2. 类型可勾 Mesh、Armature、Physics、Display、Morphs；默认 import scale 源码是 0.08，导出默认 12.5，保持往返一致，不要两边都手动乘。
3. 先只导入 Mesh+Armature，把动作/材质跑通；要物理/形态再加对应选项，避免定位问题被物理干扰。
4. 渲染前切换合适 Eevee/Cycles 方案；PMX 的 Toon/Sph/材质与 Blender 材质映射不是一一对应，需要重建节点。MMD Tools 导入的节点为近似，不等于原生 MME。

### 2.3 VMD 导入与导出对象语义

当前主线导入 PMX/PMD、VMD、VPD，导出 **PMX**、VMD、VPD；PMD 可导入但不能直接再导出成 PMD。版本示例：上游最新稳定 release 在调研时为 v4.5.14（2026-09-02），重建环境时锁同一版本。

MMD Tools 的导入/导出 VMD 不只由文件决定，还看当前选谁：

| 当前选中的对象 | 导入 VMD | 导出 VMD |
|---|---|---|
| 模型 root（脚下十字） | 骨架 + 形态都导入 | 骨架 + 形态都导出 |
| 模型 mesh | 只导入 morph | 只导出 morph |
| Armature | 只导入骨骼动画 | 只导出骨骼动画 |

导入 VMD 默认 Bone Mapper 可用 PMX 日文名映射到 Blender 名；若改过骨名，要相应设置/or rename bones。VMD 导出有 Use Frame Range（只导场景区间）、Preserve Animation Curves（加烘焙关键帧近似 Blender 贝塞尔曲线）等选项；需要保持节奏勾选并抽验；先备份，不在唯一动作上盲试。

命令行验证扩展是否加载、列 operator 是否存在（不需要交互界面）：

```powershell
blender -b --python-expr "import bpy; print('mmd_tools.import_model' in dir(bpy.ops.mmd_tools)); print(bpy.context.scene.render.fps)"
```

脚本化时先查询当前安装版本的 RNA，而不是背参数：

```powershell
blender -b --python-expr "import bpy; print(list(bpy.ops.mmd_tools.import_model.get_rna_type().properties.keys())); print(list(bpy.ops.mmd_tools.export_pmx.get_rna_type().properties.keys()))"
```

### 2.4 什么时候不直接用 MMD Tools 做最终动作

上游 README 已列明：MMD Tools 用 Blender 自己的 IK 与较新 Bullet 硬约束，在 Blender 中导入在 MMD 里做好的 VMD 时姿势会不同，尤其腿/手 IK；MMD Tools 内部刚体求解也不能精确复现 PMX 刚体，可能崩/慢。官方建议需要精确 MMD 物理时走 MMDBridge 并关闭 Blender Rigid Body World。**所以：**

- 仅编辑/预览/渲静态图：直接导入 PMX/VMD 可。
- 动画精度要求高：原生 MMD 验动作/烘焙 → MMDBridge → Blender。
- 从 Blender 原生制作要回 MMD：必须导出后在 MMD 中重新验每一段，不凭 Blender 视口过关。
- 若要在 Blender 里把约束/物理模拟做成可移植 VMD：先把最终姿态烘焙为普通骨骼 Action（`visual_keying=True` 的 pose bake，先在副本试），再导出；只点 `mmd_tools.ptcache_rigid_body_bake` 只是缓存，不等于 VMD 键帧，详见 `modeling.md`。

## 3. mmdance：让 Mixamo/AI 角色跳 MMD

上游：`starryark/mmdance`（MIT；代码许可不等于素材授权）。它不是“VMD 转 PMX”，而是“让非 MMD rig 直接消化 VMD”，产物在 Blender 中完成。

### 3.1 适用与不适用

- **适用：**已有 Mixamo 命名 rig 的 `.blend`（或自定义 rig 通过 role→bone 映射）、Tripo/Meshy 等生成并修好 rig 的类人角色，给 VMD 身体/表情/相机 + 歌曲，出舞蹈成片。
- **不适用：**直接导入 PMX 作为目标（README FAQ 明确说 no，用 MMD Tools 或 SekaiBlender）；Rigify 控制 rig 不直接驱动；两角色同时在画面（当前只支持分次渲染切换）；保证任何生成模型不需修就可用。
- 它做了：VMD→代理 MMD 骨架→世界空间旋转重定向到目标骨；腿用解析双骨 IK 对齐足 IK/脚尖 IK；裙/外裙/长发/尾自动布链与 PBD 风格物理（numpy 求解、烘焙到骨）；表情由 VMD morph→shape keys 或绘脸 atlas；舞台、灯光、EEVEE 渲染、编码与 QA 缓存。自写项目代码可加翅膀/袖子等。
- 它**没有**替你做：所有角色拓扑/手/脸修复、每个新服装物理调参、所有动作/相机适配。README 明说新 mesh 仍常需修手指、重做脸几何/手、调链高度与步态。别信“一键全自动”。

### 3.2 环境与最小流程

README 当前要求：Blender **5.2+**、MMD Tools 扩展、系统 Python 3.11+ 及 numpy/scipy/opencv-python/scikit-image/pillow/matplotlib、PATH 里的 ffmpeg；Windows 11 为主要开发/实测环境，Linux 云 GPU 有打包渲染流程。

```powershell
git clone https://github.com/starryark/mmdance.git
cd mmdance
python -m pip install -r requirements.txt

# 在 mmdance 仓库下；把项目放独立工作目录更稳
python -m mmdance new "[PROJECT_DIR]"
# character/ 放角色 .blend；source/ 放 motion.vmd camera.vmd facial.vmd song.wav
python -m mmdance inspect "[PROJECT_DIR]\character\character.blend"
# 编辑 project.toml：骨骼 map、服装/头发链、表情 map、物理、渲染
python -m mmdance build "[PROJECT_DIR]\project.toml"
python -m mmdance stills "[PROJECT_DIR]\project.toml" 100,600,1200 cam,front
python -m mmdance render "[PROJECT_DIR]\project.toml" --jobs 2
python -m mmdance encode "[PROJECT_DIR]\project.toml"
```

先做 5–10 秒段和 stills 检查脸/手/腿/裙，再全曲。项目配置键很丰富，**以仓库 `mmdance/defaults.toml` 和 `projects/template/project.toml` 对应版本为准**；不要在 skill 里固化未查的键名。已知性能示例：94 秒舞蹈首次构建约 25–28 分钟（其作者机器，含物理 15–20 分钟），1080p 渲染约 2–2.5 小时；只是案例，不是你的机器承诺。

### 3.3 其他重定向路线

- `Blender-Vmd-Retargeting`：社区 add-on，针对 Daz/Character Creator 类 rig；不是 PMX 建模器。
- Blender 扩展商店的 `Retarget`（调研时 6.0.3，Blender 5.0+）自述带 Mixamo/UE/VRoid/MMD/Rigify 等预设并能烘焙约束；是候选工具，不是任何 rig 都免调的一键。无论用哪个，都按“rest pose→root→腿/脚→上身→扭转骨→手指→烘 Action→导 VMD→原生验”的次序。
- 自写重定向时先校准参考姿态、单位和骨轴，再分配根运动、脚底接触和表情。旧例中的 arm_angle 37 仅是特定预设值。先量两套角色上臂、手掌和拇指朝向，改名后继续检查骨长与变形。
- VRM/VRoid：先保原始 VRM；若要进原生 MMD，使用可靠的 VRM→PMX 工具/Unity 导出器并补准标准骨、物理、表情；nanoem FAQ 指出转换常不自动带准标准骨。直接让 mmdance 驱动也可以，但先看该工具是否支持你的 rig/面捕结构。

## 4. 视频/硬件动捕到 MMD

### 4.1 RGB MoCap（toyxyz）

上游：`toyxyz/toyxyz_RGBMocap`，README/用户指南描述为本地 Windows 原生应用：视频重建人体、校正手脚接触、重定向、输出 Blender FBX 或 PMX 的 VMD。2026-12-22 能读到的文档很新，安装重（会下载固定版本 Python、Blender 4.5 LTS、FFmpeg、GPU 推理运行与模型权重；部分模型需另行下载/同意条款）。测试机为 RTX 5090，不是最低配置；其他 GPU/驱动未验证，不能承诺普通显卡可用。

可执行流程（以仓库当前 `docs/USER_GUIDE.md` 为准）：

1. 按指南克隆/运行 `install.cmd`，准备兼容 NVIDIA GPU、足够磁盘；`Help > Check System` 自检；在 Model Manager 配好所选追踪模型权重。
2. 导入视频 → 找 person/track → 3D 重建。有多方法 ExMR/GVHMR/FlowHMR/MAMMA/PromptHMR；固定单机视频、多人、多机位、手部/面部细节支持不同，别默认每个都行。长/遮挡素材截测试段。
3. Motion Correction：默认 Enable Correction + Foot 开；检查脚底高度、滑步、手接触。需要时开 Hand/Body/HandFlow 手指优化；校正也有残差，自动估计不保证全对。
4. Import Character 选 PMX/Mixamo/VRM/UE 类人角色（≤8 角色，项目内不同来源）→ Retarget → 在 3D 视口检查根骨、脚、手指、脸；若改脸/校正要重新 Retarget。
5. Export Character：**VMD（仅 PMX characters）输出同一 PMX 的身体/手指 30fps 动作，面/眼可选 PMX Face and Eye Motion**。VMD 用原模型骨/morph 名，跳过歧义或超过 15 字节的 morph 名；自动表情映射只处理 vertex morph，不处理 group/UV/material 等。材质/贴图显示简化，不等同最终渲染。
6. Root Motion：默认 Keep original position；可 Place at origin/In Place。可把运动转到 Center（センター）根，让 master root free；实验性 Export Foot IK 默认关，开后在匹配 PMX 上必须原生 MMD 回放检查脚锁/膝。已有 VMD 不能指望无脑精确覆盖。
7. 回原生 MMD 导入生成的 VMD 逐段改。头发/衣服物理、手部精细表演、脚穿地/滑步、面部夸张误差都要手动收尾。不要将预览视口当最终材质。

替代：Sony mocopi 等硬件可导出运动数据；常见是 BVH/FBX，需要重定向/转换才能进 MMD，不能直接拖 BVH 给 MMD。摄像头开源工具如 reze-mipo 也可能导出 VMD，但更新快、素材和实测范围各不相同；选它时按仓库发行说明现查，不在生产关键路径未验证就替换。

### 4.2 语音口型 audio2vmd

上游：`EliseWindbloom/audio2vmd`，README 当前 v16.1（Windows 10+，开发/测试按 Python 3.10.6 写安装脚本，CPU PyTorch/OpenUnmix 等旧依赖）；旧 VMD-Semi-Automatic-LipSync 已标 outdated。

功能：输入音频/视频音频轨；自动转 WAV、自动检测/分离人声（也支持 always/never）、长音频分段、压缩冗余帧、批处理、输出口型 VMD（v16.1 生成代码默认使用 `あ/い/う/お` 四组频段，合并/替换既有口型列表时可涵盖 `え` 等，具体以导出后的实际表情轨为准），或把口型合并进已有 VMD；提供 bat/GUI。README 也警告可能依赖当前环境，安装脚本会装一堆包——用独立虚拟环境，别污染全局。

使用原则：

- 输入优先干声，有伴奏先分离；导出后必须回 MMD 对波形/唱词检查偏移、静音、拖尾和夸张度。它能减轻手工但不会理解语义，长音/情绪/气声仍人工修。
- 先用 5–10 秒干声试装，跑通再整曲；保留其产生的中间 WAV 与配置。若现版本依赖无法在 Python 3.12 等环境安装，选支持版本建 venv，不改系统 Python。
- MMD 侧还要确保模型有对应 morph 名称；README 并不保证任意中文/英文命名自定义模型自动映射。

## 5. 替代/兼容编辑器与实验项目

### 5.1 nanoem

上游/文档：`hkrn/nanoem`（macOS/Windows/Linux/ARM64 等方向），当前 docs v34.3.0。官方 FAQ 说明：DirectX 11，能读多数 MMD 文件，有独立 MME 兼容层但不保证所有 FX；IK/物理/特效不对原生 MMD 完全复现，不能简单当“更好用的 MMD 替代品”。模型编辑 33.0 起集成（顶点权重、刚体/关节等），但没有 PMXEditor 插件、也不适合从零建复杂角色。可导入/操作 MMD 项目但有 PMM 保存限制，先看当前文档。

用途：macOS 上编辑/预览、或原生之外做特定整理；重要镜头、最终物理/MME 成片仍建议 Windows 原生 MMD 验证。UI 支持部分英语，手册以日语为主。

### 5.2 SekaiBlender

上游：`ShiJieWorld/SekaiBlender`，不是 add-on，是基于 Blender 5.3 的独立分支（GPL）；README 声称支持 PMX 2.0 原生读写、VMD 骨骼/形态/相机、PMX IK/实时 Bullet/可重复 Action Bake，并列出实测 round-trip/170 tests。它很新，2026-12-22 仅为项目文档，本技能未独立运行其二进制或复现测试。

已知限制（项目自列）：VMD 灯光/自阴影暂不导入导出；部分非顶点/组 morph 只保留数据未激活全部效果；QDEF/SDEF 当 LBS 近似；只能导出由 SekaiBlender 导入并保留来源信息的模型，不导出任意 Blender 网格；实时物理可能 ringing 需 Action Bake。适合想留 Blender 生态又需要更强原生 MMD 行为的实验路线；默认生产仍选 MMD Tools/MMDBridge 或在原生里完成关键部分。

### 5.3 直接驱动原生 MMD 与离线物理烘焙：可尝试的实验工具

- **mmd-mcp（BeamManP）**：README 当前 v0.3.0，是 Windows stdio MCP 服务，提供 50 个工具，覆盖 MMD 窗口查找/截图、模型与骨选择、表情/相机/灯光读写、帧移动、载入/保存、批量骨骼/表情/相机/附件键、MME 分配、播放控制、标准 VMD/VPD/图像/AVI 导出等；面向希望用代理批量制作原生 MMD 动作/场景的路线。它通过自写 DLL 临时挂入 MMD UI 线程选择骨骼，只支持校验过 SHA-256 的日文 MMD 9.32 x64 原版（也支持其内置 English Mode），**不支持中文改版/未验证 EXE**，需要 Python x64 + VS 2022 C++ 构建环境/或自建 wheel；README 明说操作是 UI 数值、非自动回滚、调用中不得手动改输入、物理/IK 仍由 MMD 自己算，`mmd_preview_motion` 不是物理烘焙。未安装、未在本机验证；若采用，先固定 MMD 可执行文件版本/哈希、备份 PMM、以 3–5 秒小段验证每个工具的结果再批处理。
- **VMDPhysicsBake（yyc-git）**：MIT 项目，自述输入 PMX + VMD，用 three.js MMDLoader/MMDPhysics + Ammo.js/Bullet 离线模拟，把裙/发/胸等物理骨逐帧姿态写入新 VMD，保留非物理骨/morph，支持 CLI/浏览器；更适合“输出不依赖客户端实时物理的逐帧动作”。其确定性/测试是作者自报，物理求解与原生 MMD 不等价（README 也仅把 MMM 对比当参考）。要 MMD 原版手感仍用原生烘焙；该工具作为跨播放器/CI 实验候选，先用测试段并核对穿模、长度、固定骨是否被改动。命令形如 `node src/tool/bake-physics.mjs --pmx "[MODEL]" --vmd "[MOTION]" --output "[OUT_BAKED_VMD]"`，执行前按其当前 README/配置适配。

两者都属快速演进项目，默认生产主线不依赖它们；纳入环境时记录 commit/release 和产出 hash。

### 5.4 程序化动画怎么写才不返工

- 先输出普通关键帧/曲线再烘焙，保留原 VMD 只读。坐标系/单位交给 MMD Tools；不要自写二进制 VMD 拼接而绕过回读验收。
- 节拍表可驱动姿势切换，再按表演决定呼吸、摆动、眼神和眨眼。标出真正需要稳定的支撑点，提跟和转轴分别处理。去抖后复查[接触与原轨偏差](theory-filter.md)。
- 写回 VMD 后跑本技能 `mmd_audit.py` 查轨道数/帧范围，再原生 MMD 播放。Blender 的 24/30/60fps 场景设置会改变时间；交付前设 30fps 并逐段对照。
- 可复现：固定软件/addon 版本、输入 hash、随机种子、渲染缓存和输出帧号；别把缓存当源资产。

**来源要点：**MMD Tools README 和 fileio.py 源码；mmdance README/llms.txt；RGB MoCap USER_GUIDE；audio2vmd README；nanoem FAQ；SekaiBlender README。见 `sources.md`。
