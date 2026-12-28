# 文献与技术资料导读

2026 年 12 月 27 日整理。按题名打开来源。论文、公开摘要、课程笔记、格式资料和项目文档的证据用途不同。部分只核到公开摘要、索引或节选。下文是中文归纳，不随包分发论文全文。格式资料与文档应以实际使用的版本复查。

先看[理论路线与分层排障](theory-map.md)。编号 R01–R55 与研究手册一致。36 条 DOI 的书目信息经 Crossref 或 DataCite 核对。R02 标题沿用作者页面的 Retargeting，注册题名拼作 Retargetting。元数据核对与全文阅读是两种检查。

## 动势、步态与接触

**R01**　J. Lasseter · 1987 · SIGGRAPH　·　论文 PDF 节选　·　DOI `10.1145/37401.37407`  
[Principles of Traditional Animation Applied to 3D Computer Animation](https://users.cs.northwestern.edu/~animation/Lasseter_1987.pdf)  
把预备、弧线、跟随与重叠动作放进三维关键帧。它提供创作原则，未规定每件衣物应晚几帧。  
对应章节　[理论路线与分层排障](theory-map.md) · [手 K 衣物实操](theory-cloth.md)

**R02**　M. Gleicher · 1998 · SIGGRAPH　·　作者页面与摘要　·　DOI `10.1145/280814.280820`  
[Retargeting Motion to New Characters](https://graphics.cs.wisc.edu/Papers/1998/Gle98/)  
骨段比例改变后，原旋转未必保住足底和手掌约束。原文主要讨论相同结构、不同长度的骨架。  
对应章节　[理论路线与分层排障](theory-map.md) · [重心、腿脚、肩臂和手指](theory-motion.md)

**R03**　L. Kovar, J. Schreiner, M. Gleicher · 2002 · SCA　·　作者页面及论文节选　·　DOI `10.1145/545261.545277`  
[Footskate Cleanup for Motion Capture Editing](https://graphics.cs.wisc.edu/Papers/2002/KSG02/)  
保留指定的脚部支撑约束，并处理邻帧过渡。接触段若标错，修正也会出错。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md) · [补充实测 · 去抖、减键与支撑](theory-filter.md)

**R04**　I. J. Kim 等 · 2025 更新 · AAPM&R 教学综述　·　教学综述  
[Biomechanics of Normal Gait](https://now.aapmr.org/biomechanics-normal-gait/)  
解释步行支撑、摆动和足部滚动。常速步行的时间比例不能照搬到跳舞、高跟鞋或冲刺。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R05**　A. L. Hof, M. G. J. Gazendam, W. E. Sinke · 2005 · J. Biomechanics　·　PubMed 摘要　·　DOI `10.1016/j.jbiomech.2004.03.025`  
[The Condition for Dynamic Stability](https://pubmed.ncbi.nlm.nih.gov/15519333/)  
用简化倒立摆说明动态平衡还受质心速度影响。不能靠单帧投影判断一个动作一定会摔倒。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R06**　C. J. C. Lamoth, P. J. Beek, O. G. Meijer · 2002 · Gait & Posture　·　PubMed 摘要　·　DOI `10.1016/S0966-6362(01)00146-1`  
[Pelvis-thorax Coordination in the Transverse Plane During Gait](https://pubmed.ncbi.nlm.nih.gov/12297252/)  
十人跑台步行中，骨盆与胸廓的相对相位随速度变化。固定反相只是一个对照条件。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R07**　H. Pontzer 等 · 2009 · J. Experimental Biology　·　PubMed 摘要　·　DOI `10.1242/jeb.024927`  
[Control and Function of Arm Swing in Human Walking and Running](https://pubmed.ncbi.nlm.nih.gov/19181900/)  
限制摆臂和加重实验支持上肢惯性与躯干耦合。不能据此断言所有摆臂均由被动运动完成。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R08**　M. Goudriaan 等 · 2014 · Gait & Posture　·　PubMed 摘要　·　DOI `10.1016/j.gaitpost.2014.04.204`  
[Arm Swing in Human Walking: What Is Their Drive?](https://pubmed.ncbi.nlm.nih.gov/24865637/)  
结合记录与肌骨模拟讨论主动控制对幅度、相位的贡献。与 07 对读，适合解释不同表演下的摆臂。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

## 肩、手、注视与面部

**R09**　P. M. Ludewig 等 · 2009 · JBJS Am.　·　PubMed 摘要　·　DOI `10.2106/JBJS.G.01483`  
[Motion of the Shoulder Complex During Multiplanar Humeral Elevation](https://pubmed.ncbi.nlm.nih.gov/19181982/)  
不同平面抬臂会牵涉锁骨、肩胛骨与肱骨的三维运动。角色肩骨通常只能近似其中一部分。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R10**　R. Fernández-Matías 等 · 2025 · Brazilian J. Physical Therapy　·　摘要及综述节选　·　DOI `10.1016/j.bjpt.2025.101261`  
[Scapular Kinematics Variability in Individuals With and Without Rotator Cuff-related Shoulder Pain: A Systematic Review With Multilevel Meta-regression](https://pmc.ncbi.nlm.nih.gov/articles/PMC12398250/)  
纳入 20 项研究，不支持固定静止起动段或全程恒定节律。论文研究肩胛运动，不能直接给角色锁骨定角度。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R11**　R. L. Klatzky, T. G. Fikes, J. W. Pellegrino · 1995 · Acta Psychologica　·　PubMed 摘要　·　DOI `10.1016/0001-6918(93)E0068-D`  
[Planning for Hand Shape and Arm Transport When Reaching for Objects](https://pubmed.ncbi.nlm.nih.gov/7597925/)  
手形和手臂运送在到达前就有规划。动画可预先张手，具体时机随目标与精度要求改变。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R12**　M. Santello, M. Flanders, J. F. Soechting · 1998 · J. Neuroscience　·　PubMed 摘要　·　DOI `10.1523/JNEUROSCI.18-23-10105.1998`  
[Postural Hand Synergies for Tool Use](https://pubmed.ncbi.nlm.nih.gov/9822764/)  
工具使用相关手形有协同变化，也包含精细差别。实验研究静态手势，不能推出固定的手指先后顺序。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R13**　E. G. Freedman · 2008 · Experimental Brain Research　·　PubMed 摘要　·　DOI `10.1007/s00221-008-1504-8`  
[Coordination of the Eyes and Head During Visual Orienting](https://pubmed.ncbi.nlm.nih.gov/18704387/)  
眼头协同受初始眼位和转移任务影响。眼先、头后可以试演，不能定成通用帧差。  
对应章节　[头颈、注视、表情与口型](theory-face.md)

**R14**　Paul Ekman Group · FACS 方法说明　·　方法介绍页  
[Facial Action Coding System](https://www.paulekman.com/facial-action-coding-system/)  
以可见面部动作分解表演。不能从某个动作单元直接断言情绪，PMX 表情也未必与动作单元逐项对应。  
对应章节　[头颈、注视、表情与口型](theory-face.md)

**R15**　J. P. Lewis 等 · 2014 · Eurographics STAR　·　综述摘要与公开节选　·　DOI `10.2312/egst.20141042`  
[Practice and Theory of Blendshape Facial Models](https://diglib.eg.org/items/8be51042-1c33-463e-954d-9221658e6172)  
线性混合表情的模型、工业实践和局限。组合引起的局部冲突需另外检查。  
对应章节　[头颈、注视、表情与口型](theory-face.md)

**R16**　P. Edwards, C. Landreth, E. Fiume, K. Singh · 2016 · SIGGRAPH　·　论文 PDF 节选　·　DOI `10.1145/2897824.2925984`  
[JALI: An Animator-Centric Viseme Model for Expressive Lip Synchronization](https://dgp.toronto.edu/~elf/JALISIG16.pdf)  
把下颌与嘴唇分开考虑，并处理相邻音影响。直接使用五个元音表情不能复现整套算法。  
对应章节　[头颈、注视、表情与口型](theory-face.md)

## 蒙皮、格式与布料

**R17**　L. Kavan, S. Collins, J. Žára, C. O’Sullivan · 2008 · ACM TOG　·　作者页面与摘要　·　DOI `10.1145/1409625.1409627`  
[Geometric Skinning with Approximate Dual Quaternion Blending](https://users.cs.utah.edu/~ladislav/kavan08geometric/kavan08geometric.html)  
解释线性变换混合的局限与近似双四元数混合。没有保证任意网格在极端姿势下都不鼓包或自交。  
对应章节　[蒙皮与发丝动力学](theory-skin.md)

**R18**　J. P. Lewis, M. Cordner, N. Fong · 2000 · SIGGRAPH　·　出版索引与摘要　·　DOI `10.1145/344779.344862`  
[Pose Space Deformation: A Unified Approach to Shape Interpolation and Skeleton-Driven Deformation](https://doi.org/10.1145/344779.344862)  
从姿态空间映射到局部形变。示例按角度手调修形只是简化用法，导出后需验证驱动。  
对应章节　[蒙皮与发丝动力学](theory-skin.md)

**R19**　極北P · PMX 日文格式资料镜像　·　日文格式资料镜像  
[PMX 仕様 / 頂点・ウェイト・ボーン・剛体](https://raw.githubusercontent.com/hirakuni45/glfw3_app/master/glfw3_app/docs/PMX_spec.txt)  
查顶点、骨、刚体和 SDEF 的 C、R0、R1 字段。格式能记录不等于每个宿主都按同样方式求值。  
对应章节　[理论路线与分层排障](theory-map.md) · [头颈、注视、表情与口型](theory-face.md) · [蒙皮与发丝动力学](theory-skin.md) · [手 K 衣物实操](theory-cloth.md)

**R20**　OpenMMD · 社区格式整理　·　开源社区规范  
[PMX 2.1 Specification](https://github.com/dskjal/OpenMMD/blob/main/docs/specification/pmx2.1-specification.md)  
交叉核对 BDEF、SDEF、QDEF 和刚体模式。社区实现与原生 MMD 的实际差异必须回放确认。  
对应章节　[理论路线与分层排障](theory-map.md) · [蒙皮与发丝动力学](theory-skin.md) · [手 K 衣物实操](theory-cloth.md)

**R21**　babylon-mmd · 开源实现文档　·　项目实现文档  
[Introduction to VMD and VPD](https://noname0310.github.io/babylon-mmd/docs/reference/understanding-mmd-behaviour/introduction-to-vmd-and-vpd/)  
核对骨骼轨、表情轨、插值和定长名称。该实现能读的混合文件未必能在其他宿主使用。  
对应章节　[理论路线与分层排障](theory-map.md)

**R22**　MMD-Blender · 项目说明　·　项目说明  
[MMD Tools for Blender](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/README.md)  
查插件的格式与功能范围。实测记录给出具体版本，不能从 README 推断与原生物理等价。  
对应章节　[理论路线与分层排障](theory-map.md)

**R23**　D. Baraff, A. Witkin · 1998 · SIGGRAPH　·　研究机构摘要　·　DOI `10.1145/280814.280821`  
[Large Steps in Cloth Simulation](https://publications.ri.cmu.edu/large-steps-in-cloth-simulation)  
连续材料的三角网格近似、内力、约束和稳定积分。手 K 骨链可以借鉴形变思路，不能声称算出了真实布料应力。  
对应章节　[蒙皮与发丝动力学](theory-skin.md) · [手 K 衣物实操](theory-cloth.md)

**R24**　R. Bridson, R. Fedkiw, J. Anderson · 2002 · SIGGRAPH　·　论文 PDF 节选　·　DOI `10.1145/566654.566623`  
[Robust Treatment of Collisions, Contact and Friction for Cloth Animation](https://graphics.stanford.edu/papers/cloth-sig02/cloth.pdf)  
分开讨论内部形变和碰撞接触、摩擦、厚度。相交计数不能替代这套碰撞响应算法。  
对应章节　[手 K 衣物实操](theory-cloth.md) · [裙腿、后摆与袖带对照实测](theory-evidence.md)

## 衣发动力学、验证与着色

**R25**　M. Macklin, M. Müller, N. Chentanez · 2016 · MIG　·　论文 PDF 节选　·　DOI `10.1145/2994258.2994272`  
[XPBD: Position-Based Simulation of Compliant Constrained Dynamics](https://mmacklin.com/xpbd.pdf)  
解释传统位置约束的刚度对时间步和迭代次数的依赖，以及柔度的作用。不能把 XPBD 参数直接填进 PMX。  
对应章节　[手 K 衣物实操](theory-cloth.md)

**R26**　F. Bertails 等 · 2006 · SIGGRAPH　·　研究机构摘要　·　DOI `10.1145/1141911.1142012`  
[Super-Helices for Predicting the Dynamics of Natural Hair](https://researchportal.ip-paris.fr/en/publications/super-helices-for-predicting-the-dynamics-of-natural-hair-2/)  
把发丝视为可弯、可扭的不可伸长弹性杆。内置发骨振子是简化近似，未实现这篇论文的求解器。  
对应章节　[蒙皮与发丝动力学](theory-skin.md)

**R27**　A. Kaur, H. Leo, N. Pujari, B. Bays · 2025 · SIGGRAPH Talk　·　片厂演讲摘要　·　DOI `10.1145/3721239.3734105`  
[Choreography of Hair and Cloth in Disney’s “Moana 2”](https://disneyanimation.com/publications/choreography-of-hair-and-cloth/)  
制作案例，说明发衣运动如何经过视觉规划和逐镜迭代来服务表演。它提供流程经验，未给 MMD 通用预设。  
对应章节　[蒙皮与发丝动力学](theory-skin.md) · [手 K 衣物实操](theory-cloth.md)

**R28**　Blender · Python API　·　API 文档与检索节选  
[BVHTree Utilities / FromPolygons / overlap](https://docs.blender.org/api/current/mathutils.bvhtree.html)  
查三角面树和重叠索引对。当前手册解释 API，实际测试使用记录中的 Blender 版本。  
对应章节　[裙腿、后摆与袖带对照实测](theory-evidence.md)

**R29**　B. Burley · 2012 · SIGGRAPH 课程笔记　·　课程笔记节选  
[Physically Based Shading at Disney](https://media.disneyanimation.com/uploads/production/publication_asset/48/asset/s2012_pbs_disney_brdf_notes_v3.pdf)  
从测量、可控性与微表面模型理解材质参数。不同渲染器的同名参数未必等价。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R30**　M. Pharr, W. Jakob, G. Humphreys · PBRT 第四版　·　教材正文节选  
[Roughness Using Microfacet Theory](https://www.pbr-book.org/4ed/Reflection_Models/Roughness_Using_Microfacet_Theory)  
法线分布、遮蔽和掩蔽共同影响高光。物体几何、光源大小和粗糙度必须分开测试。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R31**　S. Marschner 等 · 2003 · SIGGRAPH　·　论文 PDF 节选　·　DOI `10.1145/882262.882345`  
[Light Scattering from Human Hair Fibers](https://graphics.stanford.edu/papers/hair/hair-sg03final.pdf)  
单纤维的多条散射路径解释方向性与多重高光。二次元发片通常需要艺术化近似。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R32**　A. Gooch, B. Gooch, P. Shirley, E. Cohen · 1998 · SIGGRAPH　·　出版索引与公开节选　·　DOI `10.1145/280814.280950`  
[A Non-Photorealistic Lighting Model for Automatic Technical Illustration](https://doi.org/10.1145/280814.280950)  
通过冷暖和有限明暗保留边线、高光与形体。论文面向技术插图，迁移到角色为本文建议。  
对应章节　[角色渲染与时序验收](theory-render.md)

## 采样、实现与扩展阅读

**R33**　M. Pharr, W. Jakob, G. Humphreys · PBRT 第四版　·　教材正文节选  
[Monte Carlo: Basics](https://www.pbr-book.org/4ed/Monte_Carlo_Integration/Monte_Carlo_Basics)  
独立同分布、有限方差下，样本均值的方差随样本数反比缩小。实际降噪、相关采样另计。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R34**　Blender · 4.5 LTS 手册　·　官方手册检索节选  
[Color Management](https://docs.blender.org/manual/en/4.5/render/color_management.html)  
区分场景线性值、输入色彩空间、视图变换与显示。视图变换会影响明亮颜色的饱和度。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R35**　Blender · 4.5 LTS 手册　·　官方手册检索节选  
[Cycles / Sampling](https://docs.blender.org/manual/en/4.5/render/cycles/render_settings/sampling.html)  
自适应采样会让各区域实际样本量不同。报告最大采样数时应同时写阈值及降噪状态。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R36**　ray-cast · Ray-MMD 原项目　·　项目说明  
[Materials / material_2.0](https://github.com/ray-cast/ray-mmd/blob/master/Materials/README.md)  
查贴图通道和 smoothness 的含义。移植粗糙度图时须核对着色器读取与转换方式。  
对应章节　[角色渲染与时序验收](theory-render.md)

**R37**　P. de Leva · 1996 · J. Biomechanics　·　PubMed 摘要　·　DOI `10.1016/0021-9290(95)00178-6`  
[Adjustments to Zatsiorsky-Seluyanov’s Segment Inertia Parameters](https://pubmed.ncbi.nlm.nih.gov/8872282/)  
体段质量与质心位置依赖体段定义和样本。夸张比例或背负道具的角色需注明估计假设。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R38**　Blender · 4.5 LTS 手册　·　官方手册检索节选  
[Armature Modifier / Preserve Volume](https://docs.blender.org/manual/en/4.5/modeling/modifiers/deform/armature.html)  
用同一姿势切换骨架修改器保体积选项做诊断。此开关不能证明游戏引擎或 MMD 使用相同蒙皮。  
对应章节　[蒙皮与发丝动力学](theory-skin.md)

**R39**　D. Baraff, A. Witkin, M. Kass · 2003 · SIGGRAPH　·　出版索引与摘要　·　DOI `10.1145/882262.882357`  
[Untangling Cloth](https://doi.org/10.1145/882262.882357)  
处理布被夹住、已经穿入和解缠问题。动作导致夹层空间消失时，应检查初始状态和碰撞几何。  
对应章节　[手 K 衣物实操](theory-cloth.md)

**R40**　I. Sadeghi, H. Pritchett, H. W. Jensen, R. Tamstorf · 2010 · SIGGRAPH　·　片厂研究摘要　·　DOI `10.1145/1778765.1778793`  
[An Artist Friendly Hair Shading System](https://disneyanimation.com/publications/an-artist-friendly-hair-shading-system/)  
把物理毛发着色改造成便于艺术控制的系统。将主次高光分开调是这里借用的工作思路。  
对应章节　[角色渲染与时序验收](theory-render.md)

## 衣物、重定向与动画信号

**R41**　F. de Goes, D. Fong, M. O’Malley · 2020 · SIGGRAPH Talks　·　会议论文节选　·　DOI `10.1145/3388767.3407348`  
[Garment Refitting for Digital Characters](https://doi.org/10.1145/3388767.3407348)  
换体型时要照顾缝线、翻折与叠层的空间结构。研究对象是衣服重适配，本文借它解释为何不能简单复制角度。  
对应章节　[手 K 衣物实操](theory-cloth.md)

**R42**　C. Wojtan, P. Mucha, G. Turk · 2006 · SCA　·　出版方与研究机构摘要　·　DOI `10.2312/SCA/SCA06/015-023`  
[Keyframe Control of Complex Particle Systems Using the Adjoint Method](https://diglib.eg.org/items/75d5f02b-469d-4217-af7e-b224139607e9)  
用关键目标控制粒子系统及布料模拟。它处理的是带动力学的优化问题，手调少数骨的旋转属于另一种近似。  
对应章节　[裙腿、后摆与袖带对照实测](theory-evidence.md)

**R43**　Unity · Unity 6.0 手册　·　引擎手册与检索节选  
[How Root Motion Works](https://docs.unity3d.com/6000.0/Documentation/Manual/RootMotion.html)  
区分根运动与烘入姿势的分量。以脚为高度参考有助于理解混合时的高度变化，不能消除一切水平滑动。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R44**　Epic Games · Unreal Engine 文档　·　引擎文档与检索节选  
[IK Rig Animation Retargeting](https://dev.epicgames.com/documentation/en-us/unreal-engine/ik-rig-animation-retargeting-in-unreal-engine)  
按骨链重定向，必要时用 IK 保持手脚接触。骨名或数目不同时也可建立对应关系。需在实际版本、运动片段和混合状态中复核。  
对应章节　[重心、腿脚、肩臂和手指](theory-motion.md)

**R45**　B. Ren · 2024 · 几何笔记　·　作者笔记第 1 节  
[The Distance of Two Triangles and the Gradient and Hessian of Its Square](https://ren-bowen.github.io/assets/note.pdf)  
第 1 节将分离三角形的距离分解为点到三角形和边到边。这里另测边穿面，不需要求梯度或模拟碰撞响应。  
对应章节　[裙腿、后摆与袖带对照实测](theory-evidence.md)

**R46**　A. Bruderlin, L. Williams · 1995 · SIGGRAPH　·　论文引言和第 2 节节选　·　DOI `10.1145/218380.218421`  
[Motion signal processing](https://research.cs.wisc.edu/graphics/Courses/cs-838-1999/Papers/BRUDRLIN.PDF)  
动作可作为信号分频修改。论文举例说明过滤后可能违反关节或地面约束。这里的双向指数平滑是另一种处理，不沿用论文的滤波器。  
对应章节　[补充实测 · 去抖、减键与支撑](theory-filter.md)

**R47**　K. Shoemake · 1985 · SIGGRAPH　·　论文首页检索节选与出版记录　·　DOI `10.1145/325334.325242`  
[Animating rotation with quaternion curves](https://doi.org/10.1145/325334.325242)  
单位四元数和球面曲线提供旋转插值的几何基础。选怎样的插值器、如何表示时间与采样误差，还要查看具体实现。  
对应章节　[补充实测 · 去抖、减键与支撑](theory-filter.md)

**R48**　R. Roberts 等 · 2018 · SIGGRAPH Asia　·　出版方摘要检索节选　·　DOI `10.1145/3283254.3283256`  
[Optimal and interactive keyframe selection for motion capture](https://doi.org/10.1145/3283254.3283256)  
作者把动作关键帧选择表述成最短路问题并用动态规划求解。本工具使用局部递归分段思想，没有求全局最少键数。  
对应章节　[补充实测 · 去抖、减键与支撑](theory-filter.md)

## 末端误差、过阶与抓点

**R49**　N. Frechette · 2016 · 工程文章　·　技术文章正文节选  
[Animation Compression: Measuring Accuracy](https://nfrechette.github.io/2016/11/01/anim_compression_accuracy/)  
父骨的一点误差会沿层级影响末端。文章用对象空间和虚拟顶点讨论压缩误差。本例直接量鞋底点，未把文中的虚拟点距离当作合格线。  
对应章节　[补充实测 · 去抖、减键与支撑](theory-filter.md)

**R50**　MMD-Blender · VMD 导入器源码　·　在线源码与本机版本片段  
[MMD Tools · core/vmd/importer.py](https://github.com/MMD-Blender/blender_mmd_tools/blob/main/mmd_tools/core/vmd/importer.py)  
查看旋转转换与插值的注释。平行核对本机 4.5.13 的实现。角度检查同时比较球面插值与归一化分量插值，仍需在目标播放器回读。  
对应章节　[补充实测 · 去抖、减键与支撑](theory-filter.md)

**R51**　A. Telonio 等 · 2013 · J. Biomechanics　·　PubMed 摘要检索节选　·　DOI `10.1016/j.jbiomech.2013.02.013`  
[The detailed measurement of foot clearance by young adults during stair descent](https://pubmed.ncbi.nlm.nih.gov/23523014/)  
17 名年轻人下楼的测量中，鞋底、跟点、趾点所得间距不同。鞋底最近点随人和阶次改变。  
对应章节　[全身案例 · 提裙下台阶](theory-step.md)

**R52**　K. L. Loverro 等 · 2013 · J. Biomechanics　·　PubMed 摘要及图注　·　DOI `10.1016/j.jbiomech.2013.05.002`  
[Location of minimum foot clearance on the shoe and with respect to the obstacle changes with locomotor task](https://pubmed.ncbi.nlm.nih.gov/23747230/)  
10 人跨任务对照，每鞋测 72 点。最低间距所在的鞋区和障碍物区域都可能改变。  
对应章节　[全身案例 · 提裙下台阶](theory-step.md)

**R53**　A. R. Den Otter 等 · 2011 · Gait & Posture　·　PubMed 摘要检索节选　·　DOI `10.1016/j.gaitpost.2011.04.004`  
[The role of tread fixations in the visual control of stair walking](https://pubmed.ncbi.nlm.nih.gov/21550247/)  
踏面注视与实际踏步并非一一对应。注视可能还有维持姿态等用途，不给动画规定固定提前量。  
对应章节　[全身案例 · 提裙下台阶](theory-step.md)

**R54**　V. Miyasike-daSilva 等 · 2011 · Exp. Brain Research　·　PubMed 摘要检索节选　·　DOI `10.1007/s00221-010-2520-z`  
[Where do we look when we walk on stairs? Gaze behaviour on stairs, transitions, and handrails](https://pubmed.ncbi.nlm.nih.gov/21188360/)  
11 人在七级楼梯上的注视行为。过渡阶没有比中间阶要求更多注视。场景与参与者限制了外推。  
对应章节　[全身案例 · 提裙下台阶](theory-step.md)

**R55**　R. Goldenthal 等 · 2007 · SIGGRAPH　·　作者页摘要和论文节选　·　DOI `10.1145/1275808.1276438`  
[Efficient simulation of inextensible cloth](https://www.cs.columbia.edu/cg/ESIC/esic.html)  
讨论经纬方向低应变的布料模拟。把材料线长度用于可达性初筛是本文的几何推导。  
对应章节　[全身案例 · 提裙下台阶](theory-step.md)
