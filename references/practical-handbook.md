# MMD 制作实用手册

只想知道原理与依据时，从[理论路线](theory-map.md)选择问题。手调衣物看[实际选区与四组对照](theory-evidence.md)。

本手册整理自《MMD制作实用手册.md》，包括 Blender、原生 MMD 的出片步骤和 24 秒分镜布光示例。[素材查找与对齐公式](assets.md)和[借物表](../templates/credits-and-licenses.md)可按需单独查阅。版本和比例示例按实际工程核对。

**快速路线**　已有 PMX 和 VMD 就从第一章开始。想用原生 MMD 看第二章。需要修穿模、脚滑或口型看第三、四章。第六章提供一套约 24 秒的分镜和灯光方案。


## 1　Blender 制作

**推荐起步**　用一名角色、一段动作、一首对得上的音源，先拍固定全身。让角色完整跳完，再加运镜、物理和后期。第一次只试片头、最快转身、结尾各一小段。

1. 从 [MMD Tools 维护仓库](https://github.com/MMD-Blender/blender_mmd_tools) 查对应的 Blender 版本，按项目说明安装并启用扩展。在新工程确认导入菜单能看到 PMX、PMD 和 VMD。保留一份原始工程，避免直接改下载包。
2. 新项目可先用 30 fps 与第 1 帧试导入。保留日文骨名、表情和所需物理数据。缩放可从 0.08 试起，统一检查模型、动作和摄影机的尺度。舞台另行校准。已有工程先观察第 0、30、60 个 VMD 帧落在何处。
3. 选中角色的 MMD 根对象，导入身体 VMD。检查名字、首帧与 Margin。没有预滚时可试 Margin 为 0。有预滚时，以实际可见首帧同步拍点。另有表情文件时先在副本导入，核对原骨骼曲线。相机与角色分开。
4. 在视频序列编辑器加 WAV，声音起点与动作首帧对齐。关掉遮挡视图的控制器显示，固定机位看一遍首拍、落脚、举手和收尾。只导声音时，确认最终输出取自目标三维场景。
5. 检查贴图色彩空间。底色通常用 sRGB，法线、粗糙度和遮罩用 Non-Color。眼睛高光、睫毛、头发透明片分别试渲。EEVEE 可用 Shader to RGB 接色阶做分区阴影，Cycles 需改为兼容节点。原生 MME 效果要在 Blender 重建外观。[Shader to RGB 说明](https://docs.blender.org/manual/en/4.5/render/shader_nodes/converter/shader_to_rgb.html) · [色彩空间](https://docs.blender.org/manual/en/5.1/render/color_management/color_spaces.html)
6. 若沿用 30 fps 的帧号、目标改为 60 fps 且插件未换算，以可见首帧为轴把动作、形态键、相机、灯光和曲线手柄横向放大两倍。同样换算标记和声音起点，音频保持原速。核对 NLA 是否重复缩放，重新计算受影响的物理。脚本读写时见 [Blender 分槽动作说明](https://developer.blender.org/docs/release_notes/4.4/upgrading/slotted_actions/)。
7. 保存可编辑工程，在全新会话重开核对音频、贴图、相机及缓存。打包资源后仍要检查外链、插件和模拟缓存。

## 2　原生 MMD、MME 与 Ray-MMD

1. 在 [VPVP](https://sites.google.com/view/vpvp/) 选择合适版本。载入模型后先保存 PMM。切到模型操作，选对角色，再加载该角色的 VMD。模型格式的舞台作为独立模型加载，X 道具从配件面板添加。
2. 载入 WAV。切到相机、照明、配件模式，再载入镜头 VMD。手动改变姿势、表情、相机或照明时，在对应面板登记关键帧。离开此帧再返回，确认变化确实写入。手持物选择角色和手腕或持物骨作父级，然后调局部位移、旋转和大小。
3. 先关闭物理排查骨架。稳定后打开物理，从起点顺播，检查发尾、袖口、裙摆。PMM 分版本保存，另存角色与相机 VMD，便于后续替换和移交。
4. MME 需与宿主位数匹配。先试一项基础效果，再在效果映射中检查模型、材质子集和各渲染目标。出现白屏时逐个关闭最近加载的效果，排查贴图路径和重复后处理。[MME 使用说明](https://w.atwiki.jp/vpvpwiki/pages/272.html)
5. Ray-MMD 按所用版本的示例载入控制器、天空与主效果，分别检查主着色、环境光和材质分配。只拿一个材质做测试球。若输入是粗糙度而目标要求光滑度，核对通道含义再决定是否反相。最后加景深和辉光。[基础流程](https://github.com/ray-cast/ray-mmd/wiki/basic-tutorial) · [材质说明](https://github.com/ray-cast/ray-mmd/wiki/Materials)
6. 指定帧区间、画面尺寸和输出帧率，先输出几秒 AVI 检查编码器和声音。长片分段，留意每段起始的物理状态与首尾重复帧。[原生制作实例](https://learnmmd.com/http%3A/learnmmd.com/make-music-video-with-mmd/) · [相机载入示例](https://learnmmd.com/http%3A/learnmmd.com/load-camera-motion-data-vmd-files-using-the-file-menu-in-mmd-7-39/?noamp=mobile)

## 3　模型、骨骼与物理

- **从零建模**　先定比例和静止姿势，肩、肘、膝、嘴角和眼睑保留服务于变形的布线。展开 UV、划分材质，再建骨、刷权重、做表情、设物理。每一步单独存档。[建模实例](https://note.com/housankari/n/n4a2430237ca6) · [PMXEditor 资料](https://w.atwiki.jp/vpvpwiki/pages/340.html)
- **权重**　刚性配件可用单骨 BDEF1，关节用 BDEF2 或 BDEF4 平滑过渡。SDEF 和 QDEF 在不同软件的表现要实测。先做深蹲、抬臂、拧腕和大幅转头四个极限姿势，用这些姿势找塌肩、断层和错绑。
- **缺骨**　对照动作查 全ての親、センター、グルーブ、上半身2、腕捩、手捩、足ＩＫ 等。按需在副本补半标准骨，检查父子链、附加旋转、变形顺序和权重。名字相近也可能用途不同。[半标准骨实例](https://apr-mmd.hatenablog.jp/entry/ar630929)
- **衣发**　从身体碰撞体到发根再到发梢逐段启用。骨跟随刚体可作头和躯干的碰撞代理，动态刚体负责摆动，关节限制活动范围。查初始重叠、碰撞组、排除组、质量差和关节轴。发根先稳住，再逐段放开自由度。[刚体与关节](https://pingpongfrog.com/archives/1785)
- **穿模**　关物理仍穿，先修权重、动作及衣服间距。只有运动中穿，查看高速段的碰撞厚度、子步和约束。衣物同时被布料和刚体骨链驱动时先隔离一个系统。调过帧率、缩放、模型或动作后清除该工作副本的旧缓存，从预滚起点连续计算并烘焙。[刚体世界](https://docs.blender.org/manual/en/latest/physics/rigid_body/world.html) · [布料碰撞](https://docs.blender.org/manual/en/5.3/physics/cloth/settings/collisions.html)

## 4　动作、口型与表演

| 路线 | 操作顺序 | 先检查什么 |
|---|---|---|
| 直接套动作 | 对曲目版本和首拍，匹配骨名，按角色比例调动作 | 脚滑、双手接触、手臂初始夹角 |
| 手打关键帧 | 先画重心与支撑脚，再摆胸胯和头，最后手腕、手指与发梢 | 剪影、重拍前预备、重拍后缓冲 |
| 视频描帧 | 选有权使用的固定机位参考，先标落脚和极值姿势，补转折与过渡 | 侧视深度，遮挡处左右肢体是否互换 |
| 动捕或自动提取 | 校准轴、单位、参考姿态与骨骼映射。按需要去抖并对比原片段 | 根位移、手脚方向、快速转身和接触 |
| 双人或道具 | 锁共同坐标和拍点，再做个人偏移及共同接触点 | 对视、握手、物品交接时是否跳变 |

**接触与 IK**　全掌稳定段量同一组鞋底点，提跟后改查前掌。脚尖旋转、滑行与腾空段另标。平台在动时先换回平台坐标。依照实际支点调整足 IK 与骨盆，切换 IK/FK 时核对前后位置、脚底速度和膝向。手碰脸时先调肩和肘，再修腕指。体型差异可在副本试 [VMD Sizing](https://github.com/miu200521358/vmd_sizing/wiki)。见[动作细节](motion-direction.md)。

**表情**　按目标和停留时间分配眼、头与躯干。回头可保持睁眼。检查单眼与双眼闭合是否重复驱动。以录音标出停顿、闭唇、释放和元音，按实际唇缝调权重。无声片无法验证口型同步。近景看眼睑、牙齿和眉毛。详见[眼神与口型](theory-face.md)。

进一步参考 [描帧实例](https://angelia-sakuraryuusui.blogspot.com/2019/02/mmd-motion.html) · [手臂角度修正](https://angelia-sakuraryuusui.blogspot.com/2020/05/mmd-explaining-arm-angle.html) · [自动追踪项目](https://github.com/miu200521358/mmd-auto-trace-4/) · [BVH 重定向示例](https://github.com/BacteriaJun/BVH-Motion-Retargeter/blob/main/docs/user-guide.md) · [Face and Lips 手册](https://sites.google.com/site/moggproject/home/face-and-lips-%E3%83%9E%E3%83%8B%E3%83%A5%E3%82%A2%E3%83%AB)。

## 5　VMD 编排速查

VMD 的时间单位按每秒 30 帧处理。骨骼键记录相对位移和旋转四元数，表情键记录权重。相机有目标点、带符号距离、欧拉旋转、视角和透视开关。相机 VMD 的目标点不同于 Blender 相机的世界位置。转换时先用正面、侧面、俯视三组姿势查轴向和方向。

举例做一个一秒的点头动作。第 0 帧保持中立，第 6 帧略抬头，第 12 帧下压，第 18 帧小幅回弹，第 30 帧回中。给头部旋转设置缓入缓出，胸部变化略小，眼神先落定。用侧视确认旋转轴，再换正面看表情。若需硬切镜头，在相邻两帧放置切前和切后姿势，转到高帧率后检查中间帧是否仍保持前一个姿势。

编程写入时校验 CP932 字节长度，常见骨骼和表情名字段为 15 字节。避免直接截断重名。四元数按 x、y、z、w 保存并归一化。骨骼与相机曲线的字节顺序不同。写出后用另一种读取器核对关键帧，再在宿主实际播放。[VMD 结构参考](https://github.com/dskjal/OpenMMD/blob/main/docs/specification/vmd-specification.md) · [读写实现](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/core/vmd/__init__.py) · [Blender 导入实现](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/core/vmd/importer.py)

## 6　原创运镜、舞台与灯光

用角色身高 H 做尺度。先做一台看完整支舞的保底机位。标出双手最高点、左右最远点和脚底位置，按实际画幅留边。再加中近景、侧面和运动镜头。全身机位看动作，近景看表情，切换要有动作或音乐依据。

| 约 24 秒舞段 | 镜头设计 | 灯光和检查点 |
|---|---|---|
| 0–4 秒 | 正面全身缓推，交代空间 | 轮廓光拉开头发与背景，检查脚底接触 |
| 4–9 秒 | 斜前方中景，沿挥手方向横移 | 主光照清眼睛，避免手掌挡脸 |
| 9–14 秒 | 转身前切回全身，短弧线跟拍 | 看发尾、衣摆和重心，避开柱子 |
| 14–19 秒 | 重拍切近景，镜头运动放慢 | 高光留在眼睛，景深别虚掉嘴 |
| 19 秒至结束 | 拉回全身，末姿停稳 | 灯光随尾音收束，保留完整尾音 |

**布光起点**　主光置于侧前约 45°、高于眼睛，面积灯宽度先试 0.5–1H。对侧柔光从主光约三分之一强度试起。后上方用窄轮廓光勾发丝。逐盏开关看影响，白发保留纹理，黑衣保留层次，脸部最重要。舞台按前景框景、中景表演区、后景纵深分层，地面反射以不抢脚部动作为准。

**镜头微调**　同构图下相机靠近并用广角会强化前后关系，后退并用长焦会压缩空间。先试中等焦距，让目标点跟随平滑后的胸口或双眼，过滤每步颠簸。竖屏逐镜调整，不直接裁掉双手。剧情片先明确视线、动作方向和空间关系，再安排反打。[镜头制作实例](https://torinakukoroni.blog.fc2.com/blog-entry-89.html) · [Blender 相机手册](https://docs.blender.org/manual/en/latest/render/cameras.html?highlight=lens+type)

## 7　输出与验收

- **先试渲**　选静态、转身和近景三类镜头。小图确认构图，目标尺寸测单帧耗时。首帧编译单列，余下按各镜头帧数乘稳定帧耗时估算。普通横屏可从 1080p 开始，无需默认上 4K。
- **可续渲**　烘焙物理后分镜输出连续编号 PNG。需要高动态范围或后期分层用 OpenEXR。工程、缓存或色彩有变更就用新目录。恢复时核对旧帧完整性、尺寸和版本，只补缺失或损坏的帧。[Blender 动画输出指南](https://docs.blender.org/manual/en/latest/render/output/animation.html)
- **合成**　先校正曝光与肤色，再处理阴影、辉光、景深、运动模糊和颗粒。检查相邻帧闪烁、发丝锯齿、透明边缘和切镜拖影。透明母版单独保留 alpha。
- **编码示例**　假设首帧为 1，图像是连续六位编号、已完成显示变换的 RGB PNG，速度为 60 fps，音乐从画面起点开始。先对齐时长，以下命令不自动裁掉尾音。

~~~powershell
ffmpeg -n -framerate 60 -start_number 1 -i "frames/%06d.png" -i "mix.wav" -map 0:v:0 -map 1:a:0 -c:v libx264 -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k -movflags +faststart "final.mp4"
ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,avg_frame_rate,nb_read_frames,duration -of json "final.mp4"
ffmpeg -v error -xerror -i "final.mp4" -f null -
~~~

核对帧数等于末帧减首帧加一。听开头、段中、收尾三个拍点。全片解码通过后仍要看动作和表情。交付成片、可编辑工程、借物表与外部依赖说明。[FFmpeg 参数](https://ffmpeg.org/ffmpeg.html) · [ffprobe 手册](https://ffmpeg.org/ffprobe.html)

## 8　其他工具与移交

| 需求 | 可选路线 | 移交时注意 |
|---|---|---|
| 继续编辑已有工程 | [MikuMikuMoving](https://sites.google.com/site/mikumikumovingeng/manual/02-file)、[nanoem](https://github.com/hkrn/nanoem) | 先试工程格式、相机、效果和插件支持 |
| 保留已算好的衣发变形 | [MMDBridge 与 Alembic 示例](https://github.com/uimac/mmdbridge/blob/master/Release/x64/mmdbridge_alembic_for_blender.py) | 缓存保留几何动画，骨骼和材质要另留源工程 |
| 跨软件改骨架 | FBX 或 BVH | 核对轴向、比例、静止姿势和形态键，物理需烘焙或重建 |
| 虚拟形象及实时应用 | VRM、[Unity 相关工具](https://stereoarts.jp/) | 重新映射人形骨、表情、弹簧骨和材质 |
| Unreal Engine 镜头 | [UE MMD Camera Importer](https://github.com/noname0310/UE-MMD-Camera-Importer) | 先核对相机视角、坐标、切点和 Sequencer 时间基准 |
| 浏览器播放 | [babylon-mmd](https://github.com/noname0310/babylon-mmd/blob/main/README.md) | 测资源访问、日文路径、物理和移动端性能，确认可在线配布 |

跨软件时留下同一时刻的正面全身、侧面、面部静帧供比较。依次检查比例、动作、镜头、物理、材质，能定位到哪一层发生了变化。

## 附录　素材查找、借物表与对齐公式

为避免多处维护漂移，以下三节已统一收口为单一权威页：
- **素材检索（模之屋 / NicoNico / BowlRoll）、安全解压与 7 类文件配对表**：见 [素材查找、借物与预检](assets.md)。
- **8 列借物表与授权核对模板**：见 [借物表模板](../templates/credits-and-licenses.md)。
- **30↔60 fps 帧率换算、音频覆盖、预滚实算范例与三拍诊断法**：见 [对齐公式](assets.md#对齐公式)。
