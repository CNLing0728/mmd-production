# 生成与校对 VMD

在现有动作上调整衣骨时，先查[整轨写入和局部增量的区别](cloth-keys.md)。两个工具的 JSON 格式不同。`vmd_keys.py` 直接接收四元数，`vmd_cloth.py` 用按骨名分组的旋转向量。

## 按具体关键帧制作

`vmd_keys.py` 用 UTF-8 JSON 生成新的 0002 格式 VMD。每个文件只能是角色组（骨骼、表情、显示与 IK）或摄影组（相机、灯光）。时间一律用 30 Hz 的零基整数帧，坐标使用 MMD 原生轴向。下列示例可直接保存成两份 JSON。

角色 `body.json`。原点起步，半秒抬高，再回到原点。实际模型要有同名骨与表情。

~~~json
{
  "target": "Actor",
  "bones": [
    {"name":"センター","frame":0},
    {"name":"センター","frame":15,"pos":[0,0.7,0],"curve":{"y":[32,0,95,127]}},
    {"name":"センター","frame":30}
  ],
  "morphs": [
    {"name":"まばたき","frame":12,"weight":0},
    {"name":"まばたき","frame":14,"weight":1},
    {"name":"まばたき","frame":17,"weight":0}
  ]
}
~~~

摄影 `camera.json`。镜头第 15 和 16 帧相邻，适合检查硬切。距离与构图需按实际角色调整。

~~~json
{
  "camera": [
    {"frame":0,"target":[0,10,0],"distance":-45,"fov":32},
    {"frame":15,"target":[0,11,0],"distance":-42,"rotation_deg":[0,10,0],"fov":30},
    {"frame":16,"target":[0,17,0],"distance":-20,"rotation_deg":[0,-7,0],"fov":30},
    {"frame":30,"target":[0,17,0],"distance":-19,"rotation_deg":[0,-4,0],"fov":29}
  ],
  "lights": [{"frame":0,"rgb":[0.6,0.65,0.8],"direction":[-0.5,-1,0.5]}]
}
~~~

~~~powershell
$W = "D:/show/10_work"
python -B scripts/vmd_keys.py "$W/body.json" "$W/body.vmd" --model "D:/show/00_source/actor/actor.pmx"
python -B scripts/vmd_keys.py "$W/camera.json" "$W/camera.vmd"
python -B scripts/vmd_toolkit.py inspect "$W/camera.vmd" --json
python -B scripts/mmd_probe.py --motion "$W/body.vmd" --motion "$W/camera.vmd" --fps 60
~~~

- 角色可省略 `--model`，提供时分别核对骨、表情、IK 原名，每个用到的目标必须恰好出现一次。缺名与重名分别报错，未用到的重名不阻止写入。JSON 各层字段名不能重复，同轨同帧也不能重复。纯显示轨可写入，搭场限制见[兼容性](blender.md)。名称用 CP932，骨和表情限 15 字节，目标名限 20 字节。为兼容读取器，IK 名也限定在前 15 字节。角色可加 `"display_ik":[{"frame":0,"visible":true,"ik":{"左足ＩＫ":true}}]`。
- 位置 `pos` 是局部偏移。旋转 `quat` 是 [x,y,z,w]，写出时归一化。表情 `weight` 为 0 至 1。相机 `target` 是注视点，`distance` 有正负，`rotation_deg` 以度输入，`fov` 取 1 至 179 的整数，`perspective` 为布尔值。
- `curve` 是 [x1,y1,x2,y2]，每项为 0 至 127 的整数。也可按 `x y z r` 分通道，摄影另有 `d f` 表示距离和视角。默认线性。骨骼补间矩阵和工具箱使用同一写法。不要手动交换相机曲线的字节序。

## 由节拍、声音或现有动作开始

~~~powershell
python -B scripts/vmd_toolkit.py generate-camera "$W/beat.vmd" --bpm 128 --beat-offset 0.35 --duration 24 --style dynamic --head-y 15.8
python -B scripts/vmd_toolkit.py lipsync "D:/show/30_audio/voice.wav" "$W/lips.vmd" --model-name "Actor" --no-blink
python -B scripts/vmd_toolkit.py smooth "$W/raw.vmd" "$W/clean.vmd" --alpha 0.35 --decimate 0
python -B scripts/vmd_toolkit.py transform "$W/raw.vmd" "$W/scale.vmd" --pos-scale 0.95
~~~

- `--beat-offset` 指第一拍在音频中的秒数，默认 0。开场从零起，包含引子。dynamic、idol 每 4 拍切一次，cinematic 每 8 拍切一次。按各切点的绝对时间取最近的 30 Hz 帧。上例第一个切点在 `0.35 + 4 × 60 / 128` 秒附近，即第 67 帧。变速曲要按实际重拍另排镜头。
- 口型用 8/16 位 PCM WAV 的音量与过零率估算 あ、い、う、お。默认每个时间窗用能量最强的声道。人声只在右侧时，可加 `--channel 2` 锁定右声道，`--channel 1` 为左声道。优先用独立人声，伴奏也会触发张嘴。需按歌词、闭唇音、呼吸和缺少的 え 口型人工修订。
- `smooth` 只处理骨骼。`--decimate 0` 禁用精简，`--alpha 1` 可单独试精简。自定义补间和急转前的保持键尽量保留。稀疏动作先核对原有停顿，滤波后对比手脚接触。
- `transform` 可调位置比例。`--fps-scale 2` 表示把键所在时间拉长一倍，存在非空灯光、自阴影、显示或 IK 尾段时改用下方的 `retime`。两者都不用于将成片输出到 60 fps，正常输出请在 [Blender 时间线](blender.md) 换算。

## 动捕去抖和减键要分开

**先看目标。** 只查理论或预检时不写文件。若希望少一些键而保持姿势，先用 `--alpha 1`。若只去抖，先用 `--decimate 0`。不选骨名会处理所有骨轨。下面用角色确有的骨名替换示例。命令从技能根目录运行，实写指定不存在的新文件。

~~~powershell
python -B scripts/vmd_toolkit.py smooth "$W/raw.vmd" --alpha 1 --decimate 0.002 --rotation-deg 0.02 --dry-run
python -B scripts/vmd_toolkit.py smooth "$W/raw.vmd" --only-bone "首" --only-bone "頭" --alpha 0.35 --decimate 0 --dry-run
python -B scripts/vmd_toolkit.py smooth "$W/raw.vmd" "$W/head-test.vmd" --only-bone "首" --only-bone "頭" --alpha 0.35 --decimate 0
~~~

| 选项 | 作用与限制 |
|---|---|
| `--alpha` | 默认 0.35，范围 0.05–1。按键序前后向指数平滑，1 跳过。较小值更平滑，也可能改变停顿、支撑和端点。键间隔不等时，同一系数覆盖的秒数不同 |
| `--decimate` | 默认 0.002。在线性段检查局部三维位移误差，使用 VMD 原单位。0 整体禁用减键。每场景单位 1 米且无额外缩放时，0.002 乘导入比例 0.1 对应 0.2 mm，乘默认搭场比例 0.08 对应 0.16 mm。两者都是局部位移，须另测鞋底 |
| `--rotation-deg` | 默认 0.02，范围大于 0 且不超过 180。比较四元数球面插值与归一化分量插值两种估计，取较大角误差。只在减键时生效 |
| `--only-bone` | 逐个指定准确骨名，可重复使用选项。缺失或重复名会报错。其余骨键记录字节原样保留，父级、付与或 IK 仍可能带动它们 |
| `--dry-run` | 在内存重建、回读和计算 SHA-256。报告列出总键数及所选轨的前后计数，edited_retained 是保留键中被改写的数量。预检不证明宿主播放效果 |

1. **旧版差异。** 新版按最多 90 个键间隔分窗，在本工具标准线性补间上，使用原来的帧号计算插值进度。对整个候选区间找超限最大的原键并分段。保护首尾、自定义补间相邻键与方向有歧义的半周转动。旧参数数值相同也可能保留更多键。
2. **误差相对谁。** 若同时启用平滑，减键比较的是**平滑后的键**。误差限制覆盖这些局部键时刻，不覆盖平滑前的动作、世界坐标、变形表面、亚帧、相机或物理。自定义补间的键虽受减键保护，仍可能被平滑改动。不许动的轨请排除。
3. **回读。** 先对照只读写、只平滑、只减键，最后看两者组合。按同一批接触点量每段漂移，再对原片段同帧量位置差。观察握持、支撑、头发、手脸接触和衣物。若漂移大，检查父骨、贴身骨与 IK，不要只盯脚键。见[七段支撑实测](theory-filter.md)。

### 从原 v2 更新的注意事项

原来的 `smooth 输入.vmd 输出.vmd --alpha 0.35 --decimate 0.002` 仍可调用，输出路径须未被占用。新版把成功时的标准输出改为 UTF-8 JSON，旧脚本若解析英文完成提示，需改读 `before`、`after`、`tracks`、`sha256` 和 `dry_run`。先确认进程成功退出。参数越界会报错退出，旧版对有限的越界系数会截到边界。要完全跳过平滑用 `--alpha 1`，非负位移容差为 0 才关闭减键。完全直通用 `--alpha 1 --decimate 0`，可检查结果摘要与原件相同。保留骨键数量不等于保留姿势。

## 合并口型，保留原表演

用 [vmd_edit.py](../scripts/vmd_edit.py) 把表情源中选定的通道放进角色动作。示例将口型延后 3 帧，即 0.1 秒。先试算，读清 `imported`、`replaced`、`removed_keys` 和 `skipped`。确认要整轨替换后再写新文件。

~~~powershell
$W = "D:/show/10_work"
$actor = "D:/show/00_source/actor/actor.pmx"
$faceOpts = @("--mouth-only","--conflict","replace","--offset-frames","3","--model",$actor)
python -B scripts/vmd_edit.py merge-face "$W/body.vmd" "$W/lips.vmd" @faceOpts --dry-run
python -B scripts/vmd_edit.py merge-face "$W/body.vmd" "$W/lips.vmd" "$W/actor-v02.vmd" @faceOpts
~~~

- `--mouth-only` 选择表情源已有的 あ、い、う、え、お。自定义口型改用 `--morph "MouthOpen" --morph "Smile"`，按原名匹配。不指定选择器时导入源文件的全部表情。可选 `--model` 用 PMX 或 PMD 核对本次导入的名称是否存在且唯一。
- 同名表情默认报错。`--conflict keep` 保留已有轨道，只补缺失轨道。`--conflict replace` 删除该名字原有的全部键，也包括新片段范围以外的键。只想改几句时，应在编辑器内按区间修订。没有新通道时工具停止。
- 身体文件中的骨骼、未选表情、显示与 IK 等保留原始字节。表情源中的非表情键不导入。只接受角色 VMD，摄影轨分开处理。模型头名称不同的文件，合并前后都要核对实际角色和表情效果。

## 同步调整时间

~~~powershell
python -B scripts/vmd_edit.py retime "$W/actor-v02.vmd" --scale 3/2 --offset-frames 7 --dry-run
python -B scripts/vmd_edit.py retime "$W/actor-v02.vmd" "$W/actor-slow.vmd" --scale 3/2 --offset-frames 7
~~~

骨骼、表情、相机、灯光、自阴影、显示与 IK 六类记录只改帧号。先乘正倍率并取最近整数，恰好半帧取偶数，再加偏移。上例第 30 帧落在第 52 帧。只移动起点可省略 `--scale`。独立的摄影文件需要另用相同参数处理，音频需另行对齐。放慢后原本相邻的切镜键可能产生插值，请逐个检查硬切。

上述两项编辑支持 `--dry-run` 在内存中试算并回读，正式写出要求新的 `.vmd` 文件名。检测到负帧、越界、同轨同帧冲突、无效数值、截断或未知尾段时停止，保留原件。修改后再用 `mmd_probe.py` 和目标软件复核。

## 末键时间和片长

验收优先看 `mmd_probe.py` 的 `sections` 与 `last_key_seconds`，逐轨核对骨骼、表情、相机、灯光、自阴影和显示／IK。`vmd_toolkit.py inspect` 和批量检查共用该读取器。旧字段 `estimated_duration_30fps_sec` 与 `duration_seconds_at_30fps` 为兼容保留，均表示末键时间。无键时看 `last_key` 是否为 null。

按 120 BPM、4 秒生成的节拍相机共有 120 个 30 Hz 采样位置，从 0 到 119。末键在 119 ÷ 30 ≈ 3.967 秒。按 60 fps 从 Blender 第 1 帧开始，原键 0、59、60、119 分别落在 1、119、121、239 帧。输出范围取 1 到 240 帧，末帧保持姿态。硬切时留意 119 和 121 中间的第 120 帧，需要时设为常量插值或补一个保持键。片长由输出帧数除以帧率得到，不能直接用最后一个键的时间代替。
