# Blender 搭场与时间线

原生 MMD 特效不会随 PMX 导入。先对齐模型、动作、声音与镜头，再按 [导入细节](blender-pipeline.md) 和 [材质与物理](advanced-blender-npr-bridge.md) 调整。手工操作示例见 [实用手册](practical-handbook.md)。

## 从素材建可编辑工程

需要 Blender、与之匹配的 MMD Tools 及其自带的 Python 环境。准备好 [预检](assets.md) 通过的副本，使用可信的 Blender 完整路径。示例在技能根目录执行。脚本只在独立后台进程建空场景，不改用户偏好，不保存到已有工程。

~~~powershell
$P = "D:/show"
$B = "C:/path/to/blender.exe"
$opts = @("--background","--factory-startup","--disable-autoexec","--python-exit-code","1")
$src = "$P/00_source"
& $B @opts -P scripts/blender_stage.py -- --model "$src/actor/actor.pmx" --motion "$src/body.vmd" --stage "$src/stage/main.pmx" --audio "$P/30_audio/mix.wav" --fps 60 --physics skip --output "$P/10_work/blocking-v01.blend"
if ($LASTEXITCODE -ne 0) { throw "Blender import failed" }
~~~

- 只要求 `--model` 和新 `--output`。一个角色、一个角色 VMD、一套静态 PMX/PMD 场景与 PCM WAV，均按实际需要传入。单独的表情与身体动作可先[选择表情轨合并](vmd.md)，或在工程副本里分轨叠加。`--camera` 接独立的相机或灯光 VMD。阴影轨需手工重建。`--pack` 用于允许打包的本地工程，交付前检查授权。
- 默认 `--scale 0.08`，角色、动作与镜头共用。`--stage-scale` 可单独校准。默认 1920×1080，可指定 `--width 1080 --height 1920`。没有舞台时添加地面，没有摄影数据时生成固定全身机位和基础灯光。取景基于抽样包围盒，不能担保每一帧无遮挡。另查角色脚下真实地面、近裁切、舞台灯强度和穿墙。
- `--physics skip` 用于动作核对，默认 `defer` 载入物理数据暂不构建，`build` 仅尝试构建角色刚体。后两者需要在 Blender 继续检查。预滚时间以原生 30 Hz 帧数表示，`--preroll 15 --fps 60` 时声音与可见镜头从第 31 帧起。保留时间线第 1 帧供模拟，从头顺播、烘焙后再跳帧检查。
- 允许 `--fps 30` 或 `--fps 60`。脚本先在第 1 帧按 30 Hz 导入，再统一转换新动作的曲线和左右手柄。按最长轨或音频覆盖范围确定末帧，`--frames` 可指定可见帧数。预滚不计入可见长度。参见 [时间基准](assets.md)。
- 打开工程核对 `SHOT IN`、`SHOT LAST`、形态键、相机距离、视角和音乐。后续人工改长度时同步更新场景属性 `mmd_shot_in` 和 `mmd_shot_last`，或显式指定检查范围。保存新版本后看 [出图与验收](output.md)。

## 兼容性

`blender_stage.py` 依赖 `blender_common.py` 和 `mmd_probe.py` 同目录存在。扩展安装后脚本尝试在当前会话启用它。插件版本不匹配时，先查导入操作参数和加载日志。Blender 新版本的动作槽要区分灯光对象位置和灯光数据颜色。搭场脚本分开写入两套关键帧，避免颜色动作绑定到对象槽。

把 PMX 解析、另存回读、插件导入、工程重开、画面检查分栏记录。本机 Blender 4.5.12 LTS 与 MMD Tools 4.5.13 对合成 PMX 2.0 修前修后均能导入，对 2.1 均在文件头拒绝。换环境后需重测。保留原文件，选择支持实际格式的工具，不要只改版本号。重开有 MMD 镜头驱动的工程前先启用插件，后台复核用 `blender_review.py --mmd`，检查视角与焦距。

搭场遇到本次轨道对应多个同名目标时停止。纯显示开关 VMD 没有骨、表情或 IK 名，不能单独作为 `--motion`。可在同一份角色 JSON 计划中加入 `display_ik` 和匹配的身体或表情键，再用 `vmd_keys.py` 另存。已有动作须保留所有原轨和补间，可在宿主副本合并。重开后单独检查可见性曲线与切换帧画面，其他轨有键不能证明显示开关已生效。

旧的 `blender_mmd_pipeline.py` 提供独立嘴形、球法线、描边和 ABC/FBX 导出实验。它与搭场脚本参数不同，未验证的宿主先试副本。它的 `--fps` 不能替代完整曲线转换。不要在同一工程重复套同一组动作。
