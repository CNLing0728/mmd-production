# 来源、核验日期与证据边界

想把原文应用到动作，先看[七组文献对读](reading-guide.md)。学术与格式书目见[55 条文献与技术资料导读](theory-sources.md)，每条附核对范围和相应主题；理论入口见[理论路线与分层排障](theory-map.md)。下方保留外部软件与社区资料入口，版本、支持范围和实测状态按对应说明理解。

[衣物试验](theory-evidence.md)使用单个原创样本、Blender 4.5.12 LTS 与 MMD Tools 4.5.13，没有动态刚体；实测和简化实验室的示意数值均不能代表其他模型或引擎。原生 MMD 及真实游戏回放仍需另验。

外部技术链接与版本号核对基准日期为 **2026-12-22**，使用前请核对目标版本的最新变更。证据按三类区分：

- **A 官方/项目自身文档或源码**：例 MMD Tools README/源码、Ray/ReForge README、MMDBridge 指南、VPVP wiki、nanoem FAQ。用于能力、限制、命令与字段；作者自述仍不等于独立实测。
- **B 长期维护的社区教程/规范镜像**：例 Fre2C《MMD学习手册》、LearnMMD、PMX/VMD 逆向规范。用于实作经验和补足官方缺页；具体按钮/默认值以目标版本为准。
- **C 项目实测**。只把实际运行过的命令、读回的文件和检查过的画面记作本项目证据。其他项目的结果仅供参考。

## 1. 原生 MMD、VMD、模型与界面

| 来源 | 类型 | 本技能用途 |
|---|---|---|
| [VPVP（樋口優）官方站](https://sites.google.com/view/vpvp/) | A | MMD 发布入口；页面有英文版链接 |
| [VPVP wiki：初心者向けアドバイス](https://w.atwiki.jp/vpvpwiki/pages/12.html) | B | 注册/补间、IK、表情、AVI 音频、坐标轴；部分快捷键随版本 |
| [VPVP wiki：MMDのはじめかた](https://w.atwiki.jp/vpvpwiki/pages/187.html) | B | MMD 是动画工具而非建模器、入门路径 |
| [VPVP wiki：カメラ操作について](https://w.atwiki.jp/vpvpwiki/pages/149.html) | B（旧页） | 轨道相机、注视中心◎、单相机、旋转；旧默认值只作参考 |
| [VPVP wiki：MikuMikuVoice](https://w.atwiki.jp/vpvpwiki/pages/39.html) | B | 原生 VSQ 自动口型与旧工具风险 |
| [MMD-Learning-Guide：README](https://github.com/Fre2C/MMD-Learning-Guide) · [认识界面](https://github.com/Fre2C/MMD-Learning-Guide/blob/main/2.1%E8%AE%A4%E8%AF%86MMD%E7%95%8C%E9%9D%A2.md) · [导出视频](https://github.com/Fre2C/MMD-Learning-Guide/blob/main/2.3%E5%AF%BC%E5%87%BA%E8%A7%86%E9%A2%91.md) | B（CC BY-SA 4.0） | 9.32 实作、PCM WAV、PMM/MME、UtVideo、FFmpeg；本技能为原创归纳 |
| [LearnMMD：Start Here Page 3](https://learnmmd.com/StartHere/Steps3.html) | B | VPD 单帧姿势、VMD 动作、注册、干净修穿模的思路 |
| [LearnMMD：PMXE weight painting](https://learnmmd.com/http:/learnmmd.com/pmxe-weight-painting/) | B（旧版术语） | 权重绘制、遮罩、归一化、漏绑 |
| [LearnMMD：No Diamonds Appear](https://learnmmd.com/http:/learnmmd.com/no-diamonds-appear-frame-chart-mmd/) | B | 显示枠缺少骨骼/IK/物理导致帧图无菱形 |
| [babylon-mmd：Introduction to VMD and VPD](https://github.com/noname0310/babylon-mmd/blob/main/docs/docs/reference/understanding-mmd-behaviour/introduction-to-vmd-and-vpd/index.mdx) | B（开源实现文档） | VMD 段顺序、15 字节名字、VPD 是 Shift-JIS 文本且原生只处理骨骼 |
| [OpenMMD：VMD specification](https://github.com/dskjal/OpenMMD/blob/main/docs/specification/vmd-specification.md) | B（逆向规范） | 本技能 `mmd_audit.py` 的 VMD 结构参考；README 的字段简表，旧文件尾段可缺 |

## 2. PMX/PMXEditor 与格式

| 来源 | 类型 | 本技能用途 |
|---|---|---|
| [PMX 2.1 规范镜像（極北 P / hirakuni45）](https://raw.githubusercontent.com/hirakuni45/glfw3_app/master/glfw3_app/docs/PMX_spec.txt) | A/B 镜像 | 头部、索引、权重 BDEF/SDEF/QDEF、形态、刚体、Joint、2.1 扩展 |
| [OpenMMD：PMX 2.1 英文整理](https://raw.githubusercontent.com/dskjal/OpenMMD/main/docs/specification/pmx2.1-specification.md) | B | 预检器解析顺序交叉参考；部分 2.1 字段带 WIP 注记 |
| [とある工房：PMXエディタ 0275 发布说明](https://kkhk22.seesaa.net/article/498439954.html) · [2025 状态说明](https://kkhk22.seesaa.net/article/509186489.html) | A（作者） | 0.2.7.5 的 Win10+/环境要求/不覆盖升级；正式下载与测试版差异 |
| [Amenrenet：PMX Editor Read Me Translation Part 2](https://www.deviantart.com/amenrenet/art/PMX-Editor-Read-Me-Translation-Part-2-928004684) · [Part 5](https://www.deviantart.com/amenrenet/art/PMX-Editor-Read-Me-Translation-Part-5-928050709) | B（基于较旧版 official readme） | 网格、材质、骨骼、IK、权重/UV、显示枠、刚体/Joint；按钮名以 0275 为准 |
| [nanoem 文档：モデル編集 v34.4.0](https://nanoem.readthedocs.io/ja/v34.4.0/model.html) | A | PMX 编辑语义、MMD 对 2.1 扩展的兼容限制、权重/IK/付与/物理类型 |
| [nanoem 官方 FAQ v34.3.0](https://nanoem.readthedocs.io/ja/v34.3.0/faq.html) | A | 兼容实现非等价、DX11、MME 部分兼容、模型编辑边界、VRM 不直接读、30fps、无视频编辑 |
| [MMDメモとか：PmxEditorの使い方の動画について](https://tsuki-gummd.hatenablog.com/entry/2025/04/10/201050) | B（从业者经验） | 自动备份、性能、权重工具、刚体/Joint 调参经验；明确非硬性配方 |

## 3. Blender、MMD Tools、重定向、程序化与动捕

| 来源 | 类型 | 本技能用途 |
|---|---|---|
| [MMD Tools README](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/README.md) · [fileio.py](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/operators/fileio.py) · [vmd exporter.py](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/core/vmd/exporter.py) · [rigid_body.py](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/operators/rigid_body.py) | A（源码已克隆到工作区核对） | Blender 版本匹配、支持格式、导出按活动对象、PMX/权重、刚体缓存≠VMD 关键帧、IK/物理差异 |
| [MMD Tools v4.5.14 Release](https://github.com/MMD-Blender/blender_mmd_tools/releases/tag/v4.5.14) | A | 调研时稳定版/日期；重建时锁版本 |
| [mmdance README](https://github.com/starryark/mmdance/blob/main/README.md) · [中文 README](https://github.com/starryark/mmdance/blob/main/README.zh-CN.md) · [llms.txt](https://github.com/starryark/mmdance/blob/main/docs/llms.txt) | A（作者自述；项目较新） | 非 MMD rig 反向消化 VMD、命令、物理/脸/手修复、限制、演示与性能来自作者 |
| [RGB MoCap USER_GUIDE](https://github.com/toyxyz/toyxyz_RGBMocap/blob/master/docs/USER_GUIDE.md) | A（作者自述） | 视频→人体/接触校正→PMX 重定向→30fps VMD/脸眼；仅 PMX 能导出 VMD、实验性足 IK、未模拟物理 |
| [audio2vmd README](https://github.com/EliseWindbloom/audio2vmd/blob/main/README.md) | A（作者自述） | 自动口型 VMD、旧版安装要求、功能与旧项目替代关系 |
| [mmd-mcp README](https://github.com/BeamManP/mmd-mcp/blob/main/README.md) | A（作者自述，未安装） | 直接驱动原生 MMD 的实验 MCP：版本限制、UI 线程 DLL/哈希约束、工具清单、批量写键/MME/导出的边界与风险 |
| [VMDPhysicsBake README](https://github.com/yyc-git/VMDPhysicsBake/blob/main/README.md) | A（作者自述，未运行） | PMX+VMD 离线烘焙逐帧物理骨 VMD、Ammo.js、CLI/预设、确定性声明及与原生不等价的边界 |
| [SekaiBlender README](https://github.com/ShiJieWorld/SekaiBlender/blob/main/README.md) | A（项目自述，未独立复测） | Blender MMD 原生增强分支、已验证声明与自列限制 |
| [Model-To-PMX README](https://github.com/SaraKale/Model-To-PMX/blob/main/README.md) | A（第三方自述，未实测） | FBX/VRM→PMX 的局限：英文骨名、morph/物理缺口，说明格式转换≠通用 VMD 兼容 |
| [Sony mocopi 更新公告（2025-06-26）](https://www.sony.jp/mocopi/info/20250626a.html) · [XYN Motion Studio 规格](https://xyn.sony.net/en/products/xyn_motion_studio/specification/) | A | 官方主路线为 BVH/FBX，并非直接 VMD；Receiver 支持非 mocopi 骨架；手形/表情非直接捕捉 |
| [Meshy Docs：Rigging](https://docs.meshy.ai/en/webapp/guides/3d-model/rigging) · [Tripo：Auto Rigging](https://developers.tripo3d.ai/en/docs/animations-rig) · [Model Conversion](https://developers.tripo3d.ai/en/docs/models-convert) | A（厂商文档） | AI 自动绑定面向 Mixamo/游戏/GLB/FBX 等，非 MMD 标准骨/物理/表情的直接交付 |
| [Blender Python API：NLA Operators](https://docs.blender.org/api/current/bpy.ops.nla.html) · [BVH Manual 5.2](https://docs.blender.org/manual/en/5.2/files/import_export/bvh.html) | A | pose bake / visual keying；BVH 是骨架运动且依赖 Scale FPS/重定向 |

## 4. 渲染、编码与工程验证

| 来源 | 类型 | 本技能用途 |
|---|---|---|
| [Fre2C：MMD学习手册 2.2 认识MME](https://github.com/Fre2C/MMD-Learning-Guide/blob/main/2.2%E8%AE%A4%E8%AF%86MME.md) · [4. Ray-MMD PBR流程](https://github.com/Fre2C/MMD-Learning-Guide/blob/main/4.MMD%E4%B8%AD%E4%BB%A5Ray-MMD%E4%B8%BA%E4%BE%8B%E7%9A%84PBR%E6%B8%B2%E6%9F%93%E6%B5%81%E7%A8%8B.md) | B | MME 安装、槽位、效果类型、顺序、经典 Ray 的 PMX 控制器/Main/Material/天空盒、透明阈值 |
| [Ray-MMD 原仓库](https://github.com/ray-cast/ray-mmd) · [README](https://github.com/ray-cast/ray-mmd/blob/master/README.md) · [中文 README](https://github.com/ray-cast/ray-mmd/blob/master/README_chs.md) | A（经典版基本冻结） | 版本、MIT、DX9/MME 需求、PBR/后处理特性、控制器 |
| [Ray-MMD wiki：Config](https://github.com/ray-cast/ray-mmd/wiki/Config) · [Materials](https://github.com/ray-cast/ray-mmd/wiki/Materials) | A | 有版本差异的 conf 项、sRGB/线性、smoothness/roughness、零法线白边、玻璃 alpha |
| [ReForge-MMD：README](https://github.com/ReForge-MMD/ray-mmd-reforge/blob/master/README.md) · [known-limitations](https://github.com/ReForge-MMD/ray-mmd-reforge/blob/master/docs/known-limitations.md) · [engineering](https://github.com/ReForge-MMD/ray-mmd-reforge/blob/master/docs/engineering.md) | A（作者自述，未实测） | 模块控制器、起步四件套、性能/屏幕空间限制、无 headless MMD 验证 |
| [MMDBridge README](https://github.com/rintrint/mmdbridge/blob/master/README.md) · [How to Use](https://github.com/rintrint/mmdbridge/blob/master/docs/how_to_use.md) | A | VMD/ABC 能力、与 MME 不兼容、依赖、PMXEditor + MMD Tools 双预检、AVI 触发、out |
| [MMDBridge VMD mode1](https://github.com/rintrint/mmdbridge/blob/master/package/MikuMikuDance_v932x64/mmdbridge_scripts/mmdbridge_vmd_mode1.py) · [mode2](https://github.com/rintrint/mmdbridge/blob/master/package/MikuMikuDance_v932x64/mmdbridge_scripts/mmdbridge_vmd_mode2.py) · [Alembic 脚本](https://github.com/rintrint/mmdbridge/blob/master/package/MikuMikuDance_v932x64/mmdbridge_scripts/other_scripts/mmdbridge_alembic_for_blender.py) | A（源码，由调研子任务读取） | 30fps 映射、FK/付与亲/骨骼表情差异、ABC 默认缩放 0.08、缓存非骨架；使用前对照当前 release |
| [LearnMMD：Understanding MME Render Targets](https://learnmmd.com/http:/learnmmd.com/understanding-mme-render-targets/) · [M4Layer](https://learnmmd.com/http:/learnmmd.com/apply-multiple-effects-to-an-mmd-model/) | B | RT 页面、应按阶段隐藏多余对象、M4Layer 不是任意串联 |
| [FFmpeg：H.264 Guide](https://trac.ffmpeg.org/wiki/Encode/H.264) · [Colorspace](https://trac.ffmpeg.org/wiki/colorspace) · [filters](https://ffmpeg.org/ffmpeg-filters.html) | A | 交付编码、CRF、pix_fmt、BT.709/范围/标签、字幕与混音；命令按目标 ffmpeg 构建自测 |
| [Blender Manual：Color Management](https://docs.blender.org/manual/en/4.5/render/color_management.html) | A | 场景线性、视图变换/显示、母版与输出色彩边界 |

## 5. 技能内置手册与证据范围

- 核心指南按主题分布：[执行细则](ai-execution.md)、[实用手册](practical-handbook.md)、[排障手册](troubleshooting.md)、[资产核对](assets.md)、[VMD 编辑](vmd.md)、[Blender 搭场](blender.md)、[预览与输出](output.md)与[命令速查](tools.md)。
- [离线动作实验室](../examples/rig-lab.html)内嵌 Three.js 及 MIT 许可，环面积和投影为示意人偶的计算结果；工程数据的口径见[骨架检查](rig-audit.md)。
- [自动测试](../tests/)覆盖文件结构与脚本行为（合成 VMD/PCM/PNG 及模拟 FFprobe/FFmpeg 返回值）。模型适配、物理、渲染效果、网页兼容性和插件版本仍需在各自宿主中实测，预设画质参数仅作试调起点。
