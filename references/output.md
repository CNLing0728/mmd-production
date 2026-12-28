# 取景检查、出图与交付

[画面判读](theory-render.md)区分动作、材质和采样问题。文件可解码之外，还需要复看眼神、接触和快动作。

## 检查工程

在技能根目录运行。用可信 Blender 完整路径，打开工程前保存交互会话中的修改。下列命令运行独立进程，不回写工程。

~~~powershell
$P = "D:/show"
$B = "C:/path/to/blender.exe"
$opts = @("--background","--factory-startup","--disable-autoexec","--python-exit-code","1")
$scene = "$P/10_work/blocking-v01.blend"
& $B @opts -P scripts/blender_review.py -- --blend "$scene" --mmd --json "$P/90_logs/framing-v01.json"
~~~

无 `--render-dir` 时只查工程，默认从可见段取五个样本。非 MMD 工程可省略 `--mmd`。`--scene` 使用场景精确名称。脚本搭建的角色有标签，其余工程用 `--actor "角色网格或父对象名"`，多部件可重复传参。只列出相机而未选到角色时，没有出框测量值。

报告中的 `project.file`、`project.sha256` 用来核对实际打开的工程。外部动作、音源、贴图和模拟缓存要另存版本清单。五帧抽查只能说明这些帧的构图，连续动作和材质另做短样。

`edges_pct_LRBT` 依次为左、右、下、上到画边的百分比。负数代表有顶点出框。`depth_or_invalid` 是落在深度范围外或无效的顶点数。使用当前视口求值网格，限普通透视或正交相机。可发现全身机位意外裁边。近景预期裁切、服装遮挡、粒子发丝、渲染专用修改器和合成后画面仍要人工看。

## 同参数续渲

先确保物理已烘焙、场景相机正确。检查边框、多视图和合成器 File Output 节点，在工程副本里处理冲突。选实际范围内的帧。`--frames 1,31,61` 为离散取样，`--frames 1-61:5` 为步长 5，`--frames all` 为整个可见段。

~~~powershell
$run = @("--blend",$scene,"--mmd","--render-dir","$P/20_render/preview/v01","--percent","25","--samples","4","--revision","textures-v01")
& $B @opts -P scripts/blender_review.py -- @run --frames "1,31,61" --json "$P/90_logs/preview-v01.json"
~~~

- 以上为 Cycles 预览。`--device` 可指定 CPU、OPTIX、CUDA、HIP、ONEAPI 或 METAL，须有匹配设备。其他引擎省略 `--samples` 和 `--device`。默认比例 25%，目标尺寸须传 `--percent 100`。完整渲染按目标尺寸、正式采样用新目录。先测数帧，确认画面与预算后再扩到整段。
- 该脚本只出 3D 相机的 8 位 RGB PNG。它关闭序列编辑器画面和透明背景，不混声音。剪辑成片、透明、EXR 或多层合成走对应原生输出。样片的首帧耗时与后续中位数分开统计，估时仅适用于同一设置与相近复杂度。
- 每批用空目录，单进程写入。保留 `.mmd-render.json`。继续时使用同样的工程、参数和目录，调整帧范围，报告文件名要换新。已登记且散列一致的帧可复用。外部贴图、模拟、插件有变时更新 `--revision` 并换目录。已有文件内容改变时先人工移到备份处再补帧。
- 文件名为时间线帧号补足六位，例如第 31 帧是 `000031.png`。包含预滚时从实际可见首帧开始封装，检查编号连续、音源起点、帧率、首尾与波形。见 [手册第七章](practical-handbook.md) 和 [编码细节](rendering.md)。

## 查缺帧再续渲

下面是独立的正式输出例子。工程可见段为第 61 至 300 帧，首尾都计入，共 240 帧。`$P`、`$B`、`$opts`、`$scene` 沿用本页开头的定义。`$fullRun` 的参数和目录必须与这批帧原有的设置相同。

~~~powershell
$seq = "$P/20_render/full/v01"
$fullRun = @("--blend",$scene,"--mmd","--render-dir",$seq,"--percent","100","--samples","64","--revision","textures-v01")
$check = @("scripts/mmd_delivery.py","frames",$seq,"--start","61","--end","300","--size","1920x1080","--blend",$scene)
python -B @check --json "$P/90_logs/frames-v01.json"
~~~

[mmd_delivery.py](../scripts/mmd_delivery.py) 逐张读取六位编号的非交错 RGB / RGBA PNG，核对 8 或 16 位深、尺寸、块校验、像素流和清单散列。`--blend` 同时核对工程散列。只要求存在渲染清单时用 `--require-manifest`。外部来源可省略两项，缺少清单时报告 `review`。

若报告只有 `ranges.missing` 一项异常，例如 `62,64-65`，就把这段文字原样传给 `--frames`。先确认其他渲染进程已结束，依赖的物理缓存仍有效，再补这三帧并重新检查。

~~~powershell
& $B @opts -P scripts/blender_review.py -- @fullRun --frames "62,64-65" --json "$P/90_logs/repair-v01.json"
python -B @check --json "$P/90_logs/frames-v02.json"
~~~

`invalid_png`、`changed`、`unregistered`、`non_regular` 和 `size_or_format` 都表示路径已有内容。先核对损坏、修改、来源和尺寸，保留备份。工程或渲染参数变化时请开新目录。脚本只检查，不删除或重写图片。

## 音源与混流

先核对输入时长。示例按画面决定终点，短音轨用静音补齐。需要保留更长的尾音时，先延长末镜，再封装。第一条把音源转成 48 kHz 双声道 PCM。第二条适合已有成品视频流、只要替换配乐的情况。视频流必须与目标封装兼容。

~~~powershell
ffmpeg -n -i "$P/00_source/song.flac" -vn -ar 48000 -ac 2 -c:a pcm_s16le "$P/30_audio/bgm_48k.wav"
ffmpeg -n -i "$P/20_render/picture.mp4" -i "$P/30_audio/bgm_48k.wav" -filter_complex "[1:a]apad[a]" -map 0:v:0 -map "[a]" -c:v copy -c:a aac -b:a 320k -ar 48000 -movflags +faststart -shortest "$P/40_delivery/final.mp4"
~~~

若需重编码，先查 `ffmpeg -hide_banner -encoders`。H.264 可把 `-c:v copy` 换成 `-c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p`。目标设备明确支持 HEVC 时可单独试 `-c:v libx265 -preset medium -crf 20 -tag:v hvc1`。保留高质量母版。

Windows 缺少 `libx264` 且能列出 `h264_mf` 时，可先试 `-c:v h264_mf -b:v 12M -pix_fmt yuv420p`。这是 1080p30 的试编起点。不要沿用 x264 的 `-crf` 和 `-preset`。先全片解码一秒测试视频，再用运动最复杂的实际片段判断码率、速度和兼容性。需要音乐的交付物要确认存在音轨，可将下面的可选映射 `-map 0:a?` 换为 `-map 0:a:0`。

## 末次检查

延续 240 帧的例子，目标为 60 fps、4 秒、48 kHz 双声道。按实际交付规格替换参数。工具调用 FFprobe 读取元数据，用 FFmpeg 全程解码第一条非封面画面和第一条音轨，核对实际帧数并记录文件 SHA-256。

~~~powershell
python -B scripts/mmd_delivery.py video "$P/40_delivery/final.mp4" --size 1920x1080 --fps 60 --frames 240 --pix-fmt yuv420p --audio required --sample-rate 48000 --channels 2 --scan --json "$P/90_logs/video-v01.json"
~~~

- `--fps` 核对平均帧率，可用 `30000/1001`。恒定帧间距和运动流畅度仍需复查。`--audio` 默认为 `optional`，有声片选 `required`，无声片选 `forbidden` 并去掉采样率和声道数。`audio_minus_video_s` 的正值表示音频开始或结束得更晚。容器时间戳不能证明口型准确。
- `--scan` 标记至少 0.25 秒黑场、至少 1 秒停帧或静音的候选。`events` 按秒列出起止，`end_s` 为空时查看到片尾。刻意的淡入、定格和休止可以保留。长片可用 `--timeout` 调整单个程序的秒数上限，默认 1800。
- 两种检查均输出 JSON。`--json` 另存一份，须使用新路径。`failed` 表示检查失败，退出码 1。`review` 有待复核项，`passed` 表示本次所查条件通过，二者退出码均为 0。参数错误或指定报告已存在时退出码 2。登记验收前先读报告并检查画面。

如需手动复核，可分开读取流信息、解码和定位黑场或停帧。

~~~powershell
ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,avg_frame_rate,nb_read_frames,duration,sample_rate,channels,pix_fmt -of json "$P/40_delivery/final.mp4"
ffmpeg -v error -xerror -i "$P/40_delivery/final.mp4" -map 0:v:0 -map 0:a? -f null -
ffmpeg -hide_banner -i "$P/40_delivery/final.mp4" -vf "blackdetect=d=0.25,freezedetect=n=-55dB:d=1" -an -f null -
~~~

## 交付验收单

- [ ] 起始和结束完整，片头、段中、片尾三个重拍均同步，尾音保留。
- [ ] 逐镜查看手脚、衣服与头发，检查穿模、飞肢、滑步和物理异常。
- [ ] 核对表情通道与角色，近景检查闭唇、视线和眨眼。
- [ ] 镜头没有意外穿过模型或裁掉关键动作，竖屏复核双手与字幕安全区。
- [ ] 静帧检查脸部曝光、肤色、透明边缘、地面阴影与反射。
- [ ] 动态检查闪烁、重影、突然拉焦与切镜拉丝，排除多余坐标轴、辅助线和控制器。
- [ ] 字幕没有错字和缺字，避开脸部，字体的使用范围已核对。
- [ ] 核对帧数、时长、像素格式、音轨与解码结果，记录目标设备实播情况。60 fps 检查交替帧和切镜点。
- [ ] [借物表](../templates/credits-and-licenses.md) 包括原舞蹈与各项素材，公开交付包仅含获准分发的文件。
- [ ] 按约定交付成片、可复现工程或脚本、版本与资产清单。需要复查记录时附 [报告](../templates/run-report.json)，列明未验证项。
