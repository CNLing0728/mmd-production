# MMD Production

面向 Codex 的中文 MikuMikuDance 制作技能。可检查 PMX 模型与 VMD 动作的兼容性，编辑发骨和衣物关键帧，规划 Blender 运镜与灯光，并检查角色绑骨和成片。

## 快速开始

下载仓库 ZIP 并解压，将包含 [SKILL.md](SKILL.md) 的目录命名为 `mmd-production`，放入 Codex 的技能目录（通常为 `~/.codex/skills/`）。已有同名技能时请先备份。新建会话后可以这样提问：

> 用 $mmd-production 检查项目中的角色 PMX 和舞蹈 VMD，列出缺失贴图、动作使用但角色没有的骨骼，以及需要在播放器中复查的片段。保留原件。

也可以单独使用 Python 3.10+ 在仓库根目录运行检查。请把示例路径换成自己的素材目录。

```powershell
python -B scripts/mmd_audit.py "./my-project/00_source" --json
```

## 按任务查阅

| 任务 | 文档 |
| --- | --- |
| 制作流程和工具选择 | [实用手册](references/practical-handbook.md) · [命令速查](references/tools.md) |
| 动作与二次运动 | [VMD 编辑](references/vmd.md) · [头发](references/hair.md) · [衣物](references/cloth-keys.md) |
| 宿主与渲染 | [Blender](references/blender.md) · [原生 MMD](references/native-mmd.md) · [输出验收](references/output.md) |
| 游戏角色 | [绑骨排查](references/game-rigging.md) · [骨架检查](references/rig-audit.md) |
| 实验与参考 | [示例](examples/README.md) · [资料来源](references/sources.md) |

Blender 脚本使用 Blender 自带的 Python。按任务另行准备 mmd_tools、原生 MMD 或 FFmpeg 等工具。仓库不附带角色模型、舞蹈动作或音乐，使用素材前请核对作者的授权和署名要求。

## 本地测试

```sh
python -B -m unittest discover -s tests
```

单元测试覆盖脚本和技能包结构。实际项目还需在目标播放器中检查足部接触、衣物穿插和物理效果。
