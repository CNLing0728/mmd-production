# 任务与命令速查

在技能根目录运行。下面用 PowerShell 举例，`$P` 换成独立项目目录。使用可信的 Python 3.10+。普通检查工具不需要 pip 包，Blender 脚本由 Blender 自带的 Python 执行。文件名只是例子。素材无需复制到技能目录。新文件用新版本号。

## 选择检查工具

| 目的 | 命令 | 结果怎么看 |
|---|---|---|
| 列出解压包内文件 | `python -B scripts/mmd_probe.py --inventory "$P/00_source"` | 只列清单，不解压，不运行其中程序 |
| 扫整批 PMX/VMD | `python -B scripts/mmd_audit.py "$P/00_source" --json` | 看文件级错误与缺贴图，非零退出后查明具体文件 |
| 查 PMX 关节、权重与推荐骨 | `python -B scripts/pmx_inspector.py "$P/00_source/actor/actor.pmx" --json` | 区分空引用、真实结构风险与可选建议，读取 hazards |
| 校对特定角色与动作 | [mmd_probe 组合命令](assets.md) | 能比较 PMD、PMX、VMD、WAV，报告缺失有效轨道与末帧 |
| 查看或生成 VMD | [VMD 脚本](vmd.md) | 区分角色和相机。键值先回读，再在目标宿主连播 |
| 让衣服随身体弯曲、修复贴身穿模 | [绑定、预览与检查](cloth-follow.md) · [多区模板](../templates/cloth-zones.json) | 用 `cloth_follow.py` 在副本按区域调整权重和间隙。核对受保护的顶点与外推限幅，采样时用 `--hotspots 10` 定位常相交的面，再用 `cloth_compare.py --reference` 核对身体选区 |
| 给指定衣骨打键或局部让位 | [vmd_cloth.py 用法](cloth-keys.md) | 先区分整轨写入与局部增量，核对旋转方向、驱动和控制区间，再复测邻层 |
| 调发骨关键帧与回摆 | `python -B scripts/hair_editor.py` 或 [批处理命令](hair.md) | 确认发束、原有键和刚体，再用骨架或网格对照 |
| 查鞋底、衣物或分离网格 | [变形网格采样](surface-audit.md) | 先用 `--list` 核对对象。要测实际间距加 `--clearance-mm` 和搜索半径，超出范围时保留空值 |
| 查 Blender / FBX 关节、脚滑和权重 | [工程采样与映射](rig-audit.md) | 查活动动作、骨名映射与单位，复看最直、最快及接触点漂移最大的帧 |
| 转台上站立、手抓裙边或持物 | [相对运动模板](../templates/surface-relative.json) | 在 `relative_contacts` 写参照对象和可选姿态骨，按需给出局部法向。相对位移稳定仍要查初始间距 |
| 查变形后鞋底、裙子和袖带 | [网格采样、配置和失败样例](surface-audit.md) | 查首个命中帧与峰值帧，核对选区是否漏掉独立骨组，逐帧数列用 `--series` |
| 动捕去抖与减键 | [VMD 选轨预检](vmd.md) · [减键误差](theory-filter.md) | 只减键用 `--alpha 1`，只平滑用 `--decimate 0`。先限定 `--only-bone`，检查 `--dry-run` 与回读结果 |
| 查抬臂、弯膝、走路僵硬 | [关节与步态排查](game-rigging.md) | 固定相机依次检查单关节、全身节奏与支撑期脚底漂移 |
| 导入口型或改速 | [vmd_edit.py](../scripts/vmd_edit.py) 的 `merge-face` 或 `retime` | 先用 `--dry-run`，核对同名表情、末键和偏移，见[示例](vmd.md) |
| 搭场和续渲 | [Blender 导入](blender.md) · [取景与出图](output.md) | 先保存新工程，静帧验证后再扩大帧范围 |
| 检查序列或成片 | [mmd_delivery.py](../scripts/mmd_delivery.py) 的 `frames` 或 `video` | 查 `ranges.missing` 和 `events`。`review` 需复看，不能凭退出码登记通过 |

## 有多个阶段才建项目

~~~powershell
$P = "D:/show"
python -B scripts/mmd_agent.py init "$P" --title "舞台短片"
python -B scripts/mmd_agent.py doctor --project "$P"
python -B scripts/mmd_agent.py status "$P"
~~~

已有 `mmd_state.json` 就用 `status`，不要重复初始化。目录按 `00_source` 原件、`10_work` 副本、`20_render` 预览和序列、`30_audio` 音源、`40_delivery` 交付、`90_logs` 检查结果分工。只写文档或读包时无需建项目。Windows 首先用 `Get-Command python.exe -All` 核对解释器，确认 `python --version` 可运行。遇到 WindowsApps 占位入口时，改用可信 Python 的绝对路径。

`doctor` 会列出候选程序，包括 Windows 当前用户 Steam 目录及已登记的库，也查用户与系统的 32/64 位卸载登记中 Blender 的本地安装目录。只把目录下存在的 `blender.exe` 列为候选，不执行卸载命令。`blender_candidates_found` 表示找到候选，`blender_present` 表示已通过 PATH 或 `MMD_BLENDER` 配置运行路径。核实 `tools.blender` 的来源后，才把可信绝对路径放入当前进程的 `MMD_BLENDER` 并执行 `doctor --deep`。同样可指定 `MMD_FFMPEG` 和 `MMD_FFPROBE`。不要运行下载包里附带的同名程序。

`blender_probe_ok` 为 true 表示后台启动成功且返回了探测标记。为 false 时读 `blender_probe_error`，为 null 时没有执行测试。`mmd_tools_loaded` 只描述这次运行，实际导入时还要检查所需算子。编码器需[短片试编并解码](output.md)。

确认核对完成之后再记录，例如下列调用的前提是报告实际存在、已打开检查且符合要求。

~~~powershell
python -B scripts/mmd_agent.py record "$P" --stage assets_audited --result passed --artifact "90_logs/check-01.json" --note "已检查角色、动作、贴图和音频"
~~~

`--result` 支持 `in_progress`、`passed`、`failed`、`blocked`。只有 `passed` 推进当前阶段。凡标为通过，所列 `--artifact` 都要是非空文件。预览、成片和验收通过至少列一个实际文件，最终 `verified` 还需 `--note` 说明检查方法和范围。路径相对于项目目录，可重复传参。请把交付文件放在项目内，外部资料另记在清单。

`status` 的 `verification.files_match` 是对最近一次最终验收文件的复查。true 表示字节与登记的 SHA-256 一致，false 表示发生变化或丢失，null 表示缺少可核对的最终记录或需要手动复核路径。登记成功不能证明画面质量。即使 `current_stage` 仍为 `verified`，也要核对 `last_result`、文件和实际检查内容。

项目中途换素材时，重新检查受影响阶段。阶段名由 `record --help` 列出。可复制 [交付报告空表](../templates/run-report.json) 为项目的 `40_delivery/run_report.json`，只写实际获得的证据。

## 依赖与可选项

- 原生 MMD / PMXEditor 需要匹配的运行环境。桌面操作看保存结果及画面，不能从探测报告判定已经做完。
- [PowerShell 工具](../scripts/mmd_tools.ps1) 依赖本机 .NET 的 CP932 支持。`-Action` 有 `inspect-pmx`、`inspect-vmd`、`generate-camera`、`lipsync-wav`，路径用 `-InputPath`、`-OutputPath`。镜头每四拍切换，`-BeatOffset 0.35` 指定首拍在 0.35 秒。口型使用 16 位 PCM WAV，`-Channel 0` 自动选声道，`-Channel 2` 固定用右声道。不需改执行策略。
- [序列与成片检查](output.md) 中，`frames` 只用 Python 标准库。`video` 还需要可信的 FFprobe 和 FFmpeg，`--scan` 需要对应的黑场、停帧和静音检测滤镜。
- [网页预览模板](../examples/web_babylon_mmd_template.html) 使用在线模块，先看 [准备事项](../examples/README.md)。网络和版本受限时仍可用离线检查工具。
