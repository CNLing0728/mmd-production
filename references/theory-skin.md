# 蒙皮与发丝动力学

## 关节变细，究竟量的是什么

先拿相同的一圈顶点做比较。宽度、三维环面积、投影面积、封闭体积和自交，是五个不同问题。

### 为什么线性混合会变细

线性混合蒙皮把不同骨变换后的点按权重相加。两骨同心且等权时，垂直旋转轴的向量和它旋转 θ 后的位置取平均，长度比例为 |cos(θ/2)|。纯弯 90° 得约 70.7%。换旋转轴、权重或采样方向后，不能继续套这个单轴公式。

双四元数蒙皮先混合刚性变换，改善扭转塌陷，但仍可能鼓包。PMX 的 SDEF 有两骨和 C、R0、R1 字段，QDEF 另列。Blender 的保体积开关适合做诊断，不能替代目标宿主回放。[R17](https://users.cs.utah.edu/~ladislav/kavan08geometric/kavan08geometric.html) [R19](https://raw.githubusercontent.com/hirakuni45/glfw3_app/master/glfw3_app/docs/PMX_spec.txt) [R20](https://github.com/dskjal/OpenMMD/blob/main/docs/specification/pmx2.1-specification.md) [R38](https://docs.blender.org/manual/en/4.5/modeling/modifiers/deform/armature.html)

![中心环面积和投影对比](../assets/research/skin.svg)

在离线动作实验室中，取膝部中心环 36 点，弯 90° 并扭 120°。三维环面积按环心三角扇求和，投影取弯曲平分面法向上的分量。示意 DQS 共用旋转中心。环发生倾斜时，大小不变也能使投影缩小。

### 修复优先级

先查关节中心、网格环与权重归一化，再分摊长轴扭转。只在特定姿势丢失的体积，可用姿态驱动局部修形。修形要在目标姿势、半程、叠加扭转和导出重开后复查。原例的解析轮廓修正与通用姿态空间插值有所区别。[R18](https://doi.org/10.1145/344779.344862)

> **读数口径**　“本例 LBS 投影剩 18%，三维环剩 28%。”即使折返计数为零，仍需检查真实网格面相交。

## 头停了，发梢为什么还要动

发束既有沿长度传递的运动，也有造型约束。比较时要分清头骨带着整束转、发骨相对父级转，以及发梢在世界中走过的路径。

### 一条可解释的近似

将一段发束的偏转角写成 θ。简化的受迫阻尼振子可写成 **θ″ + 2ζω θ′ + ω²(θ − θ₀) = u(t)**。ω 表示响应快慢，ζ 影响振荡衰减，θ₀ 是目标姿态，u 概括惯性等驱动。这是理解参数的模型。原脚本还有分段、耦合、非线性阻力与限幅。真实弹性杆可以进一步描述弯曲与扭转。[R26](https://researchportal.ip-paris.fr/en/publications/super-helices-for-predicting-the-dynamics-of-natural-hair-2/)

| 表现 | 最小对照 | 复核风险 |
|---|---|---|
| 歪头停住，长发仍斜着钉死 | 只改变重力平衡项 | 静止造型是否被拉散 |
| 根梢同拍，像整块板 | 看逐段峰值，调整耦合或传递时差 | 梢端累积过量，假鞭甩 |
| 刹停后持续摆动 | 固定驱动，提高阻尼再比较 | 过强时响应迟钝，发尾跟不上 |
| 快转穿肩 | 先查碰撞体覆盖，再看手调叠加 | 求解后加的键可能再次压进肩膀 |

### 自然物理参数的读数口径

内置发丝自然模式每个 VMD 帧分六个子步，30 帧每秒时相当于每秒做 180 个求解子步。它不增加动作文件的播放帧率。压力测试中报告的碰撞推离次数（`collision_pushes`，如历史基准 1,373 次或重力修正后的 1,495 次）是按求解子步累加的修正事件数，同帧、同束都可重复计数，不能等同于穿模帧数，随求解器版本更新时应核对对应基准版本。

> **从头发迁移到衣服**　惯性、相位和回摆值得借用。头发可以分束看，裙片还通过横向布面相连。相邻片差异过大，即使骨链各自平顺，布面也可能被拉成锯齿。[R23](https://publications.ri.cmu.edu/large-steps-in-cloth-simulation) [R27](https://disneyanimation.com/publications/choreography-of-hair-and-cloth/)

参阅[文献与证据边界](theory-sources.md)、[研究记录表](../templates/research-note.md)和[技能入口](../SKILL.md)。
