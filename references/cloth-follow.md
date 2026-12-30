# PMX 衣服跟随与穿模复查

想让衣服在换舞蹈后仍随身体弯曲，先用同一动作找到第一次穿模的位置。检查静止姿势、单关节动作、关物理和开物理的差别。穿模只发生在手臂扫过躯干、两腿交叉或快速甩动时，优先检查运动轨迹、碰撞体和[衣骨关键帧](cloth-keys.md)。不要把路过的手绑到上衣上。

## 选方案

| 现象 | 先做的事 | 复查重点 |
|---|---|---|
| 袖管滞留，手臂弯曲后穿出 | 分左右选贴身袖管，用附近手臂的蒙皮权重 | 肘内侧、捩骨、袖口边缘 |
| 腰头滑离，裙摆本身有摆动 | 只调腰头，用高度渐变和保护骨留住自由边 | 下蹲、踢腿、转身及内外层 |
| 静止时已经露出身体 | 核对身体表面和法线，单独试少量外推 | 接缝、贴花、邻层和表情变形 |
| 肢体已经穿入远处衣摆，或开物理才穿 | 看[控制权与碰撞](rigid-cloth.md)，修刚体、限位或局部衣骨键 | 预滚后顺播，检查相邻层和回弹 |

本工具处理同一 PMX 里的身体与衣物。它在绑定姿势调整顶点，写出新 PMX，已有 VMD 可以复用。它不创建衣骨、刚体、碰撞模拟或新动作。PMD、分离的两套骨架及只剩 Blender 工程的项目，先在工程副本核对绑定关系。没有对应身体网格时，改为手工刷权重或用衣骨控制。

## 从预览到另存

从技能根目录执行，Python 3.10+，只用标准库。示例路径、材质和数值须按当前模型替换。所有输出使用新文件名。素材留在本地项目中。

~~~powershell
$P = "D:/project"
$M = "$P/actor/avatar.pmx"
python -X utf8 -B scripts/cloth_follow.py $M --list --report "$P/parts.json"
Copy-Item -LiteralPath templates/cloth-follow.json -Destination "$P/fit.json"
~~~

1. 查看 `parts.json` 的材质、包围盒、骨骼影响和动态控制顶点数。在模型编辑器确认衣物与身体。名称有重复时使用从 0 开始的编号。可把原件的 `sha256` 填进配置锁定版本。
2. 编辑 `fit.json`。先用[贴身衣物模板](../templates/cloth-follow.json)只测试权重。腰头、披风固定边参考[局部固定模板](../templates/cloth-anchor.json)。若上衣和左右袖需要不同设置，改用[多区模板](../templates/cloth-zones.json)在同一原件上计算。三份模板中的材质与骨名都要按实际模型替换。
3. 对肩、腋下、腿根、领口、双层布与手指附近，优先给出 `source_bones`。预览时确认新增影响来源，遗漏或串绑就先缩小范围。输出始终放在原 PMX 旁边以复用相对贴图路径。

~~~powershell
python -X utf8 -B scripts/cloth_follow.py $M --map "$P/fit.json" --dry-run --report "$P/preview.json"
python -X utf8 -B scripts/cloth_follow.py $M --map "$P/fit.json" -o "$P/actor/avatar-follow.pmx" --report "$P/applied.json"
python -X utf8 -B scripts/pmx_inspector.py "$P/actor/avatar-follow.pmx" --json
~~~

省略 `-o` 默认预览。没有可写变化时拒绝生成重复 PMX。正式写入会重新解析并核对顶点数、面索引和骨名，再读回落盘字节。核对两份报告的 `output_sha256` 一致，保留原件以便回滚。

## 怎么控制范围

配置是 UTF-8 JSON，坐标与距离都用原始 PMX 单位，Y 轴向上。先按包围盒和实测间距换算，避免直接套用 Blender 的米或毫米值。

| 字段 | 用法 |
|---|---|
| `body`、`cloth` | 必填，身体源材质数组、衣物目标材质数组。多区时把 `cloth` 写进各区。用精确名称或编号。只选有对应关系的部位 |
| `radius` | 必填，最大匹配距离。半径一半以内全量，后半段平滑减弱至零。过大可能跨到别的肢体 |
| `strength` | 0 到 1，默认 0.85。1 为全强度，0 只做已启用的外推 |
| `source_bones` | 身体允许提供权重的骨名或编号数组。默认遇到名单外的骨就跳过，不绕到更远的面 |
| `dominant_bones` | 按衣物原权重最大的骨选目标。并列取编号较小者。与 `vertices` 同时给出时取交集。`source_bones` 单独限制身体来源 |
| `max_excluded_weight` | 默认 0。只有设置了 `source_bones` 才能放宽至最多 0.01。按最近面插值后，把名单外静态骨的权重相加。总和在限值内才剔除并重新归一化。涉及动态骨或保护骨仍整点跳过 |
| `keep_bones` | 保护指定骨直接带动的顶点。手 K 链要列出相关各节。受动态刚体影响的骨及其子孙自动保护 |
| `vertices`、`body_vertices` | 细分目标和来源的原始 PMX 顶点编号数组。仅使用三个顶点都在来源中的面。同材质必须明确给出两个互不相交的选区。不要直接套用 Blender 重排后的编号 |
| `y_range`、`y_fade` | 高度范围 [下界,上界] 与两端向内渐变的距离。渐变最多占区间的一半。适合腰头，斜袖建议用顶点选区 |
| `min_dot` | 衣物与身体插值法线的最小点积，默认 0，范围 −1 到 1。方向相反时先查翻面和内衬 |
| `gap`、`max_push` | 默认同时为 0。都设为正数后，沿最近身体表面插值法线补足绑定姿势的局部间隙，受单点推移上限与渐变限制。各值不能超过半径 |
| `spread_steps` | 默认 0。已启用 `gap` 和 `max_push` 时可设 1–8 轮，沿同区入选网格边向相邻位置逐步减弱外推。要求两点身体法线点积至少 0.5，各点仍受自身渐变与位移上限约束 |
| `shape_guard` | 只放顶层。默认 `max_angle_deg` 为 50°，允许 1–85°。`max_edge_ratio` 默认 1.6，允许 1–4，约束边长变大和缩小两个方向。面积比例下限 `min_area_ratio` 默认 0.25，允许 0 < 值 ≤ 1 |
| `sha256` | 可选，原件摘要。对顶点编号选区尤其有用 |

需要外推时，先从原件单独测试，例如把 `strength` 设为 0、`gap` 设为 0.01、`max_push` 设为 0.015，确保模型尺度合适。最近面法线只给出局部方向。深穿、开口边缘、反向法线、同点内外层与褶皱需要人工判断。工具不重算法线和形态键偏移，不保证变形后的净空。

## 一次处理上衣与两只袖子

1. 复制[多区模板](../templates/cloth-zones.json)到项目。`body`、可选的 `body_vertices`、`sha256` 和 `shape_guard` 由所有分区共用。每个区填写独立的 `name` 和 `cloth`。`radius`、`strength`、高度、外推等参数可在顶层设默认值，再在分区单独覆盖。全局与局部 `keep_bones` 取并集，局部 `source_bones` 只能缩小全局名单。
2. 左右袖同材质时，用左右臂的 `dominant_bones` 分开。原权重已经绑错时，改用明确的 `vertices`。同材质的目标编号重复会终止，单靠 `y_range` 无法切分重叠选区。不同材质共用的接缝会保留，汇总时用 `repeated_seam_entries` 标出重复计数。
3. 每区都从原始模型取样，统一检查后写一次。先跑默认的权重预览，检查 `zones` 里的 `matched`、`skipped` 和 `new_influences`。若静止仍贴得太紧，只在需要的分区试小间隙。若局部凸起，再从 `spread_steps` 为 1 开始逐步检查，注意相邻衣层。
4. 只改权重的旧配置可继续使用。外推现在默认检查所有受影响三角面的边长、法线与面积保留比例，使用 PMX 实际写入的单精度坐标。工具会一起减小同位置顶点的外推，复查邻面。持续超限时取消相连区域的外推，保留独立衣片和已通过的权重修改。相同参数的外推结果可能比旧版小。

## 读懂结果

- `selected`、`matched`、`changed` 分别是目标顶点、通过筛选和实际改变的数量。`rebound` 和 `moved` 可能重叠。`skipped` 逐类解释跳过原因。
- `shape_guard.proposed` 和 `shape_guard.applied` 分别显示限制前后超限、翻面与坍缩的面数。`limited_vertices` 含被减小或取消外推的顶点，`cancelled_vertices` 是完全取消数。只检查绑定姿势受影响的面。原本退化的面没有可比的法线。
- 顶层 `shape_guard.min_area_ratio` 是相对原面积的下限，默认值用于防止近乎压平。整片平移、未变形的窄长面比例应接近 1。它不代表衣料厚度或通用物理标准。按模型试调，检查是否因限幅留下穿插。
- `proposed` 与 `applied` 内的 `min_area_ratio` 是各阶段实测最小值。`min_area_face` 给出材质编号、材质内面编号、顶点编号（均从 0 开始）和涉及的修改分区，单区未命名时分区数组为空。`area_violations` 计低于下限的面，原本零面积的面计入 `original_degenerate_faces` 并排除在比例计算外。无可比面时最小值和对应面均为 `null`。
- 如启用了微量权重过滤，核对 `filtered_sources`、`excluded_bones` 和报告中实际剔除的最大合计权重 `max_excluded_weight`。只为解决已确认的微小杂权重启用。
- `new_influences` 是某顶点新获得的骨，`affected_bones` 包含保留的旧骨。上衣出现手指、腿或头骨时，检查是否误绑。不要只根据匹配数选方案。
- 脚本在最近非退化三角面上按重心坐标插值，混合原权重后取最强的四项并归一化。查看 `reduced_to_four`、`max_dropped_weight` 和 `max_weight_delta`，骨影响变化大时重点检查交界与折角。
- 支持 PMX 2.0/2.1 中的 BDEF1、BDEF2、BDEF4。SDEF、QDEF 的目标或有效来源跳过。选区外同点接缝、共享顶点、动态骨影响的顶点会保留。没有自动识别全部追加变换或独立手 K 链。含软体、未知尾部、异常权重或超出读取上限时停止。
- 读入和回读 PMX 时验证父链。根为 −1，允许父骨排在子骨后，自指、互指、循环或越界须先修复。2.1 需要明确的软体计数。文件通过回读后仍须导入目标端。本机 Blender 4.5.12 LTS 与 MMD Tools 4.5.13 可导入合成 2.0，在合成 2.1 的文件头报版本不支持，修前修后相同。不要只改文件头版本。
- 不改 UV、面索引、骨架、刚体、关节、贴图和动作。修改权重或基础坐标后，仍要复查表情、衣褶和原有修正形态。

## 按相同动作逐帧对比

用相同的 MMD Tools 导入设置、比例、动作、帧率、物理预滚和缓存条件准备两份工程。在[网格采样](surface-audit.md)中用材质或固定顶点编号设定身体、衣物、邻层及配对。不要依赖修前修后可能改变的权重阈值。两次都用新版采样脚本并加 `--series`。示例假设 `regions.json` 中参与配对的身体选区名为“身体”。

~~~powershell
$B = "C:/Tools/Blender/blender.exe"
$S = (Resolve-Path scripts/blender_surface_audit.py).Path
foreach ($v in "before","after") {
    & $B -b --factory-startup --disable-autoexec "$P/$v.blend" --python-exit-code 1 --python $S -- --map "$P/regions.json" --start 1 --end 90 --series --hotspots 10 -o "$P/$v.json"
}
python -X utf8 -B scripts/cloth_compare.py "$P/before.json" "$P/after.json" --reference "身体" -o "$P/comparison.json"
~~~

对比器按名称配对，允许对象名或配对次序不同。它核对帧区间、步长、场景单位、配对名称、选区编号和三角面连接关系。`--reference` 还要求指定选区在所有采样时刻的世界坐标摘要完全一致。请选应保持不变的身体部位。若有差异，先在相同软件与设置下重新导入两份模型再测试。微小数值漂移也会触发拒绝。省略此项可比较旧版含选区摘要的报告，此时 `verified_reference` 为 `null`。物理、动作轨和缓存仍需另行核对。

先找 `new_hit_frames` 中从零变为有相交的时刻，再看 `increased_frames` 中数量增加的时刻。`worst_increases` 给出增幅最大的五段连续采样，列出区间、增幅峰值帧和前后计数。配合采样报告里的 `hotspots` 追查高频相交三角面。它们的编号属于 Blender 选区所在网格，不能直接填入 PMX 的 `vertices`。

`total_delta` 是修后总数减修前总数。`reduction_percent` 正值表示减少，原总数为 0 时输出 `null`。`improved_samples` 统计减少的采样时刻数。若某个配对任一时刻增加，`any_increase` 为真。修后只要仍有相交，`review` 就为真。总数下降时也要复查峰值和局部变差的帧。

**单独验收净空。** 若要求最少 2 mm，在上面两次网格采样的 `--series` 后都加 `--clearance-mm 5`，再运行以下命令。

~~~powershell
python -X utf8 -B scripts/cloth_compare.py "$P/before.json" "$P/after.json" --reference "身体" --min-clearance-mm 2 -o "$P/gap-check.json"
~~~

- 省略阈值时沿用旧报告。给出正数阈值时，顶层 `clearance.status` 汇总修后所有配对。`insufficient` 代表至少一次低于目标，等于目标合格。无已知不足且仍有无法判断的样本则为 `unknown`，全有依据才是 `pass`。`has_unknown` 单列是否还需补测。命令返回 0 表示比较已完成，验收要读取报告。
- 每个配对的 `clearance.before/after` 列出搜索半径 `limit_mm`、已测最小值 `minimum_mm`、对应首帧 `minimum_frame`、首次不足 `first_below`、连续不足的采样段 `runs` 和 `unknown_frames`。缺失的距离列或半径不能证明合格。超出搜索半径的 `null` 仅在半径足够时能证明达标，不能给出精确距离。按实际采样顺序连段，未知样本会断开区间。
- 例如 5 mm 搜索范围内由 3 mm 降到 1 mm，两次都没有交线。`review` 和 `any_increase` 均为假，但 2 mm 要求未达到。配对和区域可调换顺序，选择范围与身体运动仍需可比。

相交面对数不能换算为观众看到的穿模面积，完全包在另一层内部的衣片也可能没有交线。回放原速和慢速，检查轮廓、露肤、拉伸和缝隙。快速动作可用相同的 `--substeps 4` 复测。把只在特殊姿势发生的残留问题交给[局部衣骨修正](cloth-keys.md)。交付时注明测试软件和帧段，区分 Blender 与原生 MMD。
