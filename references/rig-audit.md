# 从工程定位关节与接触问题

需要测已经变形的实际鞋底、衣服和皮肤时，再做[表面采样](surface-audit.md)。骨点稳定无法保证鞋底形状没有改变。

用 [blender_rig_audit.py](../scripts/blender_rig_audit.py) 在独立 Blender 后台进程采样当前视图层。适合带骨架的 `.blend` 和 `.fbx`。原始 PMX/VMD 先按[导入流程](blender.md)在副本中核对时间和骨架。脚本不保存场景，不改权重。没有工程可用时，打开[离线动作对照实验室](../examples/rig-lab.html)演示排查方法。

## 从一个短片段开始

在技能根目录运行。`$B` 指向本机已核实的 Blender 可执行文件。把下面的路径、骨架名与帧号换成实际值。脚本输出到尚不存在的 JSON，省略 `-o` 时报告打印在控制台，旁边会有 Blender 日志。

~~~powershell
$B = "C:/Tools/Blender/blender.exe"
$P = "D:/show"
$S = (Resolve-Path "scripts/blender_rig_audit.py").Path
& $B --background --factory-startup --disable-autoexec "$P/actor.blend" --python-exit-code 1 --python $S -- --list -o "$P/bones.json"
& $B --background --factory-startup --disable-autoexec "$P/actor.blend" --python-exit-code 1 --python $S -- --armature Rig --start 1 --end 60 -o "$P/baseline.json"
~~~

- `--list` 列出当前视图层骨架、骨名和文件内 Action 的帧区间。仅一副骨架可省略 `--armature`。用 `mapping.mapped` 核对评估点，`missing` 为缺少或明确停用的槽，`ambiguous` 为多候选。只算能定位的部分。
- 检查 `active_action`、`action_range`、`fps`、`start`、`end` 和 `warnings`。同一文件的其他 Action 不会自动逐个播放。脚本按场景实际求值，约束、NLA、父对象、缓存和脚本驱动的可用性都会影响结果。停用自动脚本会影响依赖它的工程，交付说明应指出差异。
- 原生工程默认采样场景帧范围，最多 100000 帧。FBX 在新进程导入，动画偏移设为 0，默认使用导入后活动 Action 的范围，无活动 Action 时默认只取一帧。先核对时间和单位，尤其注意原地动画、空动作及导入后的根位移。

~~~powershell
& $B --background --factory-startup --disable-autoexec --python-exit-code 1 --python $S -- --fbx "$P/walk.fbx" --list
& $B --background --factory-startup --disable-autoexec --python-exit-code 1 --python $S -- --fbx "$P/walk.fbx" --map "$P/contact.json" --max-influences 4 -o "$P/walk-check.json"
~~~

## 何时需要映射或接触标注

`--map` 接受 UTF-8 JSON。`bones` 与 `contacts` 均可省略。脚本用完整骨名匹配常见 MMD、Mixamo 和左右后缀风格，手工指定时用实际骨名。每侧有 `thigh`、`shin`、`foot`、`clavicle`、`arm`、`elbow` 六个槽，后缀为 `.L` 或 `.R`。选骨头位于髋、膝、踝、锁骨内端、肩、肘的骨骼，避免用 IK 目标或扭转辅助骨充当变形关节。槽值为 `null` 可停用该槽。

~~~json
{
  "bones": {
    "thigh.L": "DEF-thigh.L",
    "shin.L": "DEF-shin.L",
    "foot.L": "DEF-foot.L"
  },
  "contacts": [
    {"bone": "heel_marker.L", "start": 1, "end": 4, "ground_z": 0},
    {"bone": "toe_marker.L", "start": 9, "end": 12, "ground_z": 0}
  ]
}
~~~

每个接触段指定一根骨和至少两个整数帧，首尾都计入。默认跟踪骨头原点。若已有足底标记骨，直接指定该骨。只有足骨时，在绑定姿势量出实际鞋底接触点，填写 `"offset": [x, y, z]`，使用相对骨头原点的**骨骼局部坐标**。`ground_z` 可选，用世界坐标的地面高度。坐标用 Blender 单位，长度按工程 `scale_length` 换算。必要时用 `--metres-per-unit 0.01` 声明一个单位为一厘米，不要重复应用导入缩放。

脚本只测固定世界地面。原地动作要叠加预期角色位移，移动平台要转换到平台坐标后另测。若需检查鞋底网格相对转台的位移，改用[表面工具](surface-audit.md)的 `relative_contacts`。脚跟接触和前掌蹬离分开标。没有合适的标记点或接触时间时保留空的 `contacts`，说明暂未测脚滑。

## 怎样读报告

| 读数 | 算法与回看位置 |
|---|---|
| `knee_flex_deg`、`leg_reach` | 用髋到膝、膝到踝两个向量求夹角，直腿为 0°。伸展比为髋踝距离除以两段长度之和。检查最直帧与前后两帧的弯曲方向。 |
| `knee_speed_deg_s` | 相邻整数帧屈膝角变化的绝对值乘有效帧率，峰值标记后一帧。重合关节跳过，缺帧两侧不连算。快动作也会产生高峰。 |
| `arm_lift_deg`、`clavicle_slope_deg` | 肩到肘相对世界向下的夹角、锁骨内端到肩相对水平面的仰角。`clavicle_at_peak_deg` 给同帧锁骨倾角。先排除身体侧倾，再看肩带配合。不能从两个点推断上臂轴向旋转。 |
| `contacts` | `max_drift_cm` 为接触点相对于首帧的最大 XY 距离。`drift_frame` 指向最远帧。`vertical_range_cm` 为高度极差。给了地面时 `clearance_cm.min` 负值表示采样点在平面以下。 |
| `meshes` | 查绑定到该骨架修改器的原始网格。`unweighted`、`over_budget`、`non_unit_sum` 给出数量及各类前 8 个顶点索引。只计大于 0.000001 的变形骨组权重，非零和偏离 1 超过 0.001 单列。默认预算 4，可按目标引擎调整。包络、修改器遮罩、禁用状态、导出裁剪和运行时变形需另查。 |

同一角色修前修后沿用相同映射、区间、帧率和单位。报告给出骨名、帧号、数值、复现姿势和建议验证动作。峰值只是回看线索，关节方向、网格穿插和游戏内重定向仍要在目标宿主复看。
