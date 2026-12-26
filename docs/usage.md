# 使用指南

本文介绍如何用命令行从游戏脚本导出镜头表、跳过独白、编译导演配方、预览分镜并输出影片。

[文档索引](README.md) · [引擎适配](engines.md) · [剪辑规范](editing.md)

## 运行准备

- Python 3.11+，第三方依赖与包入口见 [pyproject.toml](../pyproject.toml)。如需在仓库目录之外直接调用 `gal2film` 或 `python -m gal2film`，可在目标环境中以可编辑方式安装本包（`pip install -e . --no-deps`）。
- `ffmpeg` 和 `ffprobe` 需在 `PATH` 中。视频编码需要 `libx264`，烧录字幕另需 `libass`，音量包络与对白压低配乐需要 `amultiply` 滤镜。
- 按[引擎兼容表](engines.md#兼容表)确认发行版和额外依赖。游戏素材需自行提供，仓库不包含游戏数据。
- 若使用 AI 协作制作，仓内 `.agents/skills/` 提供 `gal2film-faithful`（原生还原）与 `gal2film-director`（导演剪辑）两份 Skill，按需加载。

在项目根目录执行示例，将 `<游戏目录>` 和 `<引擎>` 替换为实际路径和[兼容表](engines.md#兼容表)中的引擎标识。全局参数 `--game`、`--engine` 放在子命令之前。

省略 `--engine` 时，`list`、`audit`、`inspect` 和 `plan` 使用默认适配器；`analyze`、`storyboard` 和 `render` 按镜头表的 `profile` 选择适配器，显式指定不匹配的引擎会报错。

各命令向标准输出打印 JSON。`plan`、`direct`、`storyboard` 和 `render` 还须用 `-o` 或 `--output` 指定输出文件。

## 导出镜头表

用 `list` 列出候选脚本，将后续命令中的 `<脚本>` 替换为返回的名称。可用 `audit` 只读检查脚本可解析性和素材引用。

```sh
python -m gal2film --game "<游戏目录>" --engine "<引擎>" list
python -m gal2film --game "<游戏目录>" --engine "<引擎>" audit
python -m gal2film --game "<游戏目录>" --engine "<引擎>" inspect "<脚本>" --start 0 --end 9
python -m gal2film --game "<游戏目录>" --engine "<引擎>" plan "<脚本>" --start 0 --end 9 -o out/clip.json
```

`inspect` 查看文本、语音、配乐、音效和图层，`plan` 导出 `.json` 镜头表。两者的 `--start` 和 `--end` 从 0 计，包含首尾行，省略时处理整份脚本。`--lang` 默认请求 `zh-CN`，实际语言和来源见 `lang`、`text_source`。

## 渲染还原版

先检查镜头表的 `notes` 和 `layers`，再用 `analyze` 校验字幕、探测音频并查看时间线，无需解码画面或编码影片。

```sh
python -m gal2film --game "<游戏目录>" analyze out/clip.json
python -m gal2film --game "<游戏目录>" render out/clip.json -o out/clip.mp4
```

如果音效没有响起或字幕时间不对，参照[时间线与诊断](editing.md#时间线与诊断)检查报告。

- 默认或指定 `--no-burn`：输出 1280×720、24 fps 的无烧录字幕 MP4 和同名外挂 SRT。
- 指定 `--burn`：只输出烧录字幕的 MP4。若同名 SRT 已存在，渲染会被拒绝，请更换输出名。两个字幕选项互斥。

## 跳过独白

默认保留全部镜头。用 `inspect --skip-monologue` 预览保留行，再用 `plan --skip-monologue` 将保留镜头和跳过的原行号 `skipped_rows` 写入新表。

```sh
python -m gal2film --game "<游戏目录>" --engine "<引擎>" inspect "<脚本>" --start 0 --end 9 --skip-monologue
python -m gal2film --game "<游戏目录>" --engine "<引擎>" plan "<脚本>" --start 0 --end 9 --skip-monologue -o out/filtered.json
```

若只想在本次渲染时过滤，可先按[旁白与字幕](editing.md#旁白与字幕)中的分类规则调整源表的 `monologue` 字段，再执行以下命令。渲染不会改写输入文件。

```sh
python -m gal2film --game "<游戏目录>" render out/clip.json --skip-monologue -o out/filtered.mp4
```

导演版不接受 `render --skip-monologue`。需要跳过独白时，在 `plan` 阶段过滤，再用 `out/filtered.json` 作为 `direct` 的源表。

## 编译导演版并预览分镜

从同一份还原版分别编译不同配方，不在导演版上叠加配方。`direct` 只读写 JSON，无需游戏目录或引擎参数，输出不得覆盖源表或配方。

```sh
python -m gal2film direct out/clip.json --recipe recipes/dialogue.json -o out/cut.json
python -m gal2film direct out/clip.json --recipe recipes/slow-push.json -o out/push.json
python -m gal2film direct out/clip.json --recipe recipes/scene-dialogue.json -o out/scene.json
```

`scene-dialogue.json` 结合[场景摄影机](editing.md#场景摄影机)和[声音设计](editing.md#声音设计)。用 `analyze` 对照源表复查排程，再用 `storyboard` 检查构图、运镜和溶接。以下以缓推版为例，其他版本将文件名中的 `push` 换成 `cut` 或 `scene`。

```sh
python -m gal2film --game "<游戏目录>" analyze out/push.json
python -m gal2film --game "<游戏目录>" storyboard out/push.json --page 1 -o out/push.png
python -m gal2film --game "<游戏目录>" render out/push.json -o out/push.mp4
```

`--page` 从 1 开始，默认第 1 页，每页最多 10 个画面段。PNG 每行展示一段的首、中、末帧，重复帧号只展示一次。图中标签和 JSON 标明内容行、画面源行和全片帧号。预览不含字幕或声音，但排程仍需读取语音时长。
