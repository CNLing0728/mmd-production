# 素材查找、借物与预检

## 从需求定位到可用素材

1. 优先查看用户给的目录。保留原压缩包、原始相对目录和说明，工作副本按角色、舞台、动作、镜头、音乐、效果分开。别把几个同名的 `tex` 文件夹合并。只解压选定包到独立目录，检查绝对路径、上级跳转、链接和异常膨胀，不执行包内程序。
2. 用户指定[模之屋](https://www.aplaybox.com/)时先站内检索动作和场景。核对类型、作者主页、作品详情、配布视频、更新说明和原作者链接。检索不到可用站点限定词 `site:aplaybox.com/details/ 曲名 动作`，同时试原文歌名、译名、罗马字。搜索结果只有展示视频时，回到作者说明找配布。不要用转载页替代原条款。
3. 日文检索按需组合 `曲名 MMDモーション配布あり`、`振付 トレース元`、`カメラ配布あり`、`表情 リップ`、`ステージ配布あり`、`MMDアクセサリ配布あり`。查作者在 NicoNico、静画和 [BowlRoll](https://bowlroll.net/) 的互链。英文试 `song MMD motion DL choreography`、`PMX stage download readme`。看标签区分预览、制作过程、配布结束和实际可取版本。
4. 按音乐剪辑版本、演员数、动作骨架、道具和场地选。例：大跨步、旋转需足够地面，窄走廊需试机位能否退到墙后，双人必须配套 A/B 动作和相对起点。找不到合适舞台可在 Blender 自建，用模块化地板、前中后景和灯阵控制纵深。记录来源变化。
5. 遇到口令、登录、积分、私密列表或限制下载时只用作者允许的获得方式。不要代付、代入群、绕过限制或把下载页 HTML 当素材。缺一件时可先处理其他轨道，明确还缺什么。分辨「能下载」「可用于此用途」「可上传衍生视频」「可分享改模或源文件」。
6. 借物表按项目保存到工作区。链接指向作者或配布页，不写密钥、临时签名链接和私人账号。工程内嵌贴图、动作、音频同样可能包含受限素材。仅在允许范围内交付。作者限制有冲突时换素材或改交付方式。

~~~text
用途 | 名称与版本 | 原作者与具体分工 | 原配布 URL / 作品 ID | 使用范围与署名原文 | 本次调整 | 交付范围 | 核对日期
角色设计 / 模型 / 服装与道具 / 舞台 / 动作 / 编舞与动作参考 / 表情与口型 / 镜头 / 特效 / 原曲 / 翻唱与录音
~~~

## 文件怎么配

| 文件 | 用在哪里 | 最先确认 |
|---|---|---|
| PMX、PMD | 角色、服饰、带骨道具或舞台 | 角色版本、相对贴图、比例、表情和物理 |
| VMD | 可同时有骨骼、表情、相机、灯、影、显示与 IK | 看实际各段计数，文件名和头内模型名仅作线索 |
| VPD | 单个姿势，常用作手形或姿势库 | 作用到哪些骨，是否需要补关键帧 |
| PMM、MPJ、BLEND | 分别由原生 MMD、MMM、Blender 保存工程 | 外部模型、贴图、音频、插件和缓存是否可重连 |
| X、VAC | DirectX 道具及其放置/挂接配置 | 对应 X 文件、相对路径、比例与父骨 |
| EMM、FX、FXSUB | MME 效果分配记录、效果文件与依赖 | 插件位数、主效果、子集、渲染目标和读我文件 |
| WAV、其他音频 | 配乐和节拍参照 | 是原曲、短版、翻唱还是变速剪辑，是否前置静音 |

原生格式入口见 [VPVP](https://sites.google.com/view/vpvp/)、[VMD 和 VPD 行为对比](https://noname0310.github.io/babylon-mmd/docs/reference/understanding-mmd-behaviour/introduction-to-vmd-and-vpd/)、[PMX 数据结构参考](https://github.com/dskjal/OpenMMD/blob/main/docs/specification/pmx2.1-specification.md)。中文学习可按章节检索[南信大天燃动漫社 MMD 组的入门资料](https://www.bilibili.com/video/BV1tGW4zYEye/)。

## 本机只读预检

批量检查用 `mmd_audit.py`。先看 `pmx_files`、`vmd_files` 和 `has_assets`，空目录会报错。刚建项目时 `doctor` 或 `status` 只返回资产数量和状态。`mmd_probe.py`、`mmd_audit.py` 和 `pmx_inspector.py` 共享贴图边界检查。不同目录共享贴图时明确传入 `--asset-root`。绝对路径、网络地址、链接与越界引用单独列出，不计为找到。

以下命令均在技能目录运行，也可直接用绝对脚本路径。示例路径换成真实路径。普通 CPython 即可，不需要先开 Blender。报告路径要求新文件，省略 `--json` 直接打印。只传已有文件，`--motion`、`--inventory` 可重复。

~~~powershell
python -X utf8 -B scripts/mmd_probe.py --inventory "D:/show/source"
python -X utf8 -B scripts/mmd_probe.py --model "D:/show/actor/actor.pmx" --stage "D:/show/stage/main.pmx" --motion "D:/show/dance.vmd" --motion "D:/show/cam.vmd" --audio "D:/show/mix.wav" --fps 60 --names --json "D:/show/check-01.json"
~~~

- 贴图的 `missing` 通常来自路径或编码。按 ZIP 编码标记、日文 CP932、中文 GBK 的候选检查文件名，与 PMX 中的 Unicode 引用逐个比对。不要对全部文件名盲目转码。查大小写、全半角、同名不同后缀、`.spa`/`.sph` 和外置 toon。共享目录在模型目录外时核实后传 `--asset-root "D:/show/source"`，仍相对于模型文件解释。`outside_or_invalid` 表示越界或异常路径，应先修副本。
- `missing_active` 表示至少一帧有非零位移、非单位旋转、非零表情或明确的 IK 状态。先排查这些，再看只含初始值的 `missing_count`。重置键也可能用于覆盖前段，混合动作时不要直接删。`candidates` 只提示规范化和截断线索，不能证明骨语义相同。`--names` 列完整原名、路径及每轨匹配情况。
- 看各段 `first/last`、`duplicate_keys`、`invalid_samples` 和 `unread_bytes`。同名同帧重复需核实最终取值。尾部孤键可能让渲染多出几分钟。PMD 只解析到表情，PMX 2.1 软体只读数量。检查器不执行物理、不鉴定授权，不替代宿主试载。PCM WAV 之外先在副本转为 PCM 或用 ffprobe 获取时长。
- 模型同名骨冲突、IK 字符宽度、半标准骨缺失、手臂初始夹角等问题分别处理。详见 [模型与物理](modeling.md) 和 [动作与表演](motion-direction.md)。

## 对齐公式

把 VMD 原点设在工程帧 `F0`。原生键 `k` 的时间为 `k/30` 秒，目标帧为 `F0 + k × fps / 30`。避免逐个向下取整累积误差。画面含首尾时长度为 `end-start+1` 帧，音频覆盖需 `ceil(采样数 × fps / 采样率)` 帧。保留非整数帧供宿主插值，交付时按目标时间采样。

例：最后一个键为 714，时间为 23.8 秒。在 60 fps、首帧为 1 的时间线落在第 1429 帧。若 WAV 为 1,051,710 个采样帧、44,100 Hz，完整覆盖需 1431 帧。保留末姿两帧可避免吞尾音。若有 15 个原生帧的预滚，60 fps 下可见首帧是 31，声音也从 31 开始，成片只取 31–1461。先对开头、段中、结尾三处重拍，固定偏差改整体起点，逐渐漂移查 fps、变速和曲目版本，中途突变查剪辑点。

## 看清预检覆盖范围

- `mmd_audit.py` 的 PMX 快扫到材质数量，`scan_depth=through_material_count`。零错误不能证明后续骨架、刚体、关节和软体段完整。
- `mmd_probe.py` 及 `pmx_inspector.py` 的 PMX 2.0 读至关节，2.1 至软体计数，核对 `scan_depth` 和 `unread_bytes`。2.0 的 `soft_bodies_count_only=null` 表示无此字段。2.1 的 0 是实际读数，缺计数则报错，非零计数不代表已解析软体内容。详查的 `hazards` 会列父链异常，普通轨道匹配时 `parents_checked=false`。衣物和发丝写回路径先验证父链。
- `mmd_probe.py --model ... --motion ... --names` 按骨、表情和 IK 分别报告匹配。`exact` 统计原名存在的轨道，包含重名。`unique` 统计唯一命中，`ambiguous` 列出有歧义的原名。缺失轨和可能的别名需逐一确认。
