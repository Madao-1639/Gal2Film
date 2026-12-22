# Gal2Film

Gal2Film 把《If My Heart Had Wings》（IMHHW）Steam 主篇的线性对白片段剪成离线影片，不追求完整复现游戏引擎。以对白为镜头单位：先让画面入场，再起语音和字幕，句末留出无字幕的停顿；用静态构图、溶接和可选的居中缩放组织节奏。

## 环境与素材

在项目根目录运行。本工作区使用默认目录时可省略示例中的环境变量赋值及 `--game` 参数。`GalRev` 环境需要 Pillow、NumPy；可用 `GALREV_ROOT` 指向包含 `galrev/` 的 GalRev 源码根目录。渲染需要本机 FFmpeg 9（含 `libx264`）及 `ffprobe`，两者须在 `PATH` 中。仅烧录字幕和烧录测试需要 FFmpeg 支持 `libass`。Node.js 仅用于可选对照测试，不是 CLI 或常规单元测试的依赖。

游戏素材外置，不随项目分发。`--game` 指向含 `Rio.arc` 和配套归档的单一版本游戏目录；官中 `.lng` 成员也可从该目录下的 `zh-CN/Rio.arc` 读取。

## 命令行工作流

全局参数 `--game` 和 `--engine advhd` 放在子命令之前。引擎可省略：`render` 按镜头表的 `profile` 自动选择，显式指定不匹配的引擎会报错；其他命令默认使用 AdvHD。

`inspect` 和 `plan` 接不带 `.ws2` 的脚本名，行号从 0 开始，两端均包含。省略行号范围时处理整份脚本。

AdvHD 默认 `--lang zh-CN`，优先读取同名 `.lng`，仅在缺少该成员时自动使用 `.ws2` 内嵌英文。语言包损坏或条目数错配时报错，不回退。`--lang en` 强制使用内嵌英文。`plan` 和 `inspect` 显示实际的 `lang` 和 `text_source`：官中为 `zh-CN`、`lng`，英文为 `en`、`ws2`；镜头表的 `cps` 分别为 6 和 15。

下面以 `CO1_001` 的第 122 至 129 行为例：先列出候选脚本，检查对白与音频引用，再导出镜头表。可先编辑 JSON，再执行最后一条命令渲染。

```powershell
$env:GALREV_ROOT = '<GalRev 源码根目录>'
mamba run -n GalRev python -m gal2film --game '<游戏目录>' list
mamba run -n GalRev python -m gal2film --game '<游戏目录>' inspect CO1_001 --start 122 --end 129
mamba run -n GalRev python -m gal2film --game '<游戏目录>' plan CO1_001 --start 122 --end 129 -o out/clip.json
mamba run -n GalRev python -m gal2film --game '<游戏目录>' render out/clip.json -o out/clip.mp4
```

`render` 默认输出 1280×720、24 fps 的干净 MP4 和同名外挂 SRT，兼容显式指定 `--no-burn`。显式指定 `--burn` 时只输出烧录字幕的 MP4；若同名 SRT 已存在，命令会拒绝渲染并提示更换输出名。字幕取自 `text`，不附 `speaker`，自动换行并按文字量分配分页时间，每页最多两行。

SRT 和烧录字幕均按过滤后有正文的镜头判断是否混排。旁白与台词并存时，旁白不加符号，台词每页用「」包住；正文已有成对外引号时逐页沿用，不重复嵌套。纯对白不额外加引号。

### 跳过独白

默认保留所有镜头，已有 JSON 无需修改。启用 `--skip-monologue` 时，自动跳过 `text` 非空、`speaker` 为空且 `voices` 为空的镜头（文本和姓名均忽略首尾空白）。无字空镜默认保留。全部跳过时报错。

`inspect` 只显示保留行；`plan` 将保留镜头和跳过的原行号 `skipped_rows` 写入 JSON，可直接渲染；`render` 可在排程前过滤，不改写输入文件。重复过滤不会重复记录行号。

先导出完整镜头表，再用 JSON 布尔值覆盖分类：`"monologue": true` 按旁白处理，`false` 按台词处理。分类同时影响混排标点和跳过判断；只有启用 `--skip-monologue` 才跳过无语音的旁白，有语音的镜头始终保留。

```powershell
mamba run -n GalRev python -m gal2film inspect CO1_001 --start 80 --end 95 --skip-monologue
mamba run -n GalRev python -m gal2film plan CO1_001 --start 80 --end 95 -o out/edit.json
# 编辑 out/edit.json 后执行：
mamba run -n GalRev python -m gal2film render out/edit.json --skip-monologue -o out/edit.mp4
```

跳过整镜会移除字幕、阅读时间和句后停顿。音效事件按原顺序移到下一保留镜头的音效之前；`dissolve` 和 `music_fade` 分别继承跳过段内最后一个非零值，但保留镜头自身的正值优先。画面和配乐以保留镜头为准。片尾若没有下一镜头，待移交的事件不会播放。

### 复现验收样片

使用本机默认目录和官中。CG 和立绘样片均在导出镜头表时使用 `--skip-monologue`。CG 切换样片跳过 9 行，保留 7 个镜头，时长 16.25 秒；立绘样片跳过 6 行，保留 10 个镜头，时长 27.417 秒。

```powershell
mamba run -n GalRev python -m gal2film plan CO1_001 --start 80 --end 95 --skip-monologue -o out/cg-switch.json
mamba run -n GalRev python -m gal2film render out/cg-switch.json -o out/cg-switch.mp4
mamba run -n GalRev python -m gal2film plan CO1_001 --start 116 --end 131 --skip-monologue -o out/sprites.json
mamba run -n GalRev python -m gal2film render out/sprites.json -o out/sprites.mp4
```

混排样片保留同段旁白，不加 `--skip-monologue`。默认渲染同时生成 `out/mixed.mp4` 和 `out/mixed.srt`。

```powershell
mamba run -n GalRev python -m gal2film plan CO1_001 --start 116 --end 131 -o out/mixed.json
mamba run -n GalRev python -m gal2film render out/mixed.json -o out/mixed.mp4
```

`out/cg-switch.png` 和 `out/sprites.png` 是从各自的 MP4 成片单独抽帧得到的预览图，不由 Gal2Film CLI 自动生成。

## 编辑镜头表

| 字段 | 含义 |
| --- | --- |
| `cuts`、`text` | `cuts` 数组决定镜头顺序；`text` 是字幕正文，留空可隐藏该镜头字幕。 |
| `layers` | 按数组顺序从底到顶合成。`file` 为归档内素材名，`frames` 为 PNA 记录下标列表，子层按下标从大到小叠加，`x`、`y` 为像素坐标，`scale` 为横纵缩放，`opacity` 为 0–1 的不透明度。 |
| `dissolve`、`zoom`、`black` | `dissolve` 为镜头开头的溶接秒数；可选 `zoom: [起始倍率, 结束倍率]` 在 1–3 倍间做居中缩放；无图层且有意留黑时显式设 `black: true`。 |
| `cps`、`duration`、`pause` | `cps` 为全片每秒字符数；可选 `duration` 覆盖对白段秒数，不能短于最长语音；`pause` 为字幕结束后的停顿秒数。 |
| `voices`、`music`、`music_fade`、`sounds`、`gain` | `voices` 为同一入点播放的语音列表；`music` 为循环 BGM，空字符串表示停止，`music_fade` 为换曲或停曲时旧轨的淡出秒数；`sounds` 在镜头起点按 `slot` 播放 `file` 或以 `stop` 指定淡出秒数后停止，`*` 可停止所有音效槽；全局 `gain` 分别控制 `voice`、`music`、`se` 的音量。 |

用 `inspect` 查看图层的 `slot`、`x`、`y`、`position_source` 和镜头的 `notes`。AdvHD 优先使用当前绑定后最后一次有效的 `0x46` 定位（模式/掩码 `0/0`），标为 `script`，坐标仅在绘制时取整。`CO1_001` 第 122 行立绘位于 `(550, -100)`。仅缺少有效定位时才回退到 `(0, 0)`，标为 `fallback`；立绘回退会写入 `notes`，如 `CO2_004` 第 58–60 行的 `st04`。

IMHHW Steam 主篇 PNA 内嵌 PNG 的半透明像素（`0 < A < 255`）在混合前按 `np.rint(255 * RGB / A)` 反预乘，取最近整数，恰好居中时取偶数，保留原 Alpha。普通 PNG 不做反预乘。

对白段默认取最长语音、1.1 秒和 `text` 字符数除以 `cps` 三者的最大值，向上对齐到整帧。溶接从上一镜头的末帧开始，片首从黑场开始；溶接完成后同时起语音和字幕，BGM 切换及音效则在镜头起点处理。

## 接入新引擎

`gal2film/engines/` 负责脚本、归档和素材解码。`film` 负责剪辑、排程和字幕，`render` 负责画面合成、混音和编码，两者均不依赖具体引擎。

1. 在 `gal2film/engines/` 下新建适配包，导出唯一的 `PROFILE` 和 `open_game(game: Path | None) -> GameSession`。
2. 按 `engines/__init__.py` 的协议实现 `GameSession` 的 `list_scripts()`、`audit()`、`plan(script, lang, start, end)` 和 `assets`。`assets` 遵循 `AssetSource`，用 `read(name)` 返回字节，用 `image(name, frames)` 返回 RGBA 图像。`plan` 返回 `film/project.py` 定义的共用 `Project`，其中 `profile` 与 `PROFILE` 一致。
3. 在 `ENGINES` 静态注册 `引擎名: (PROFILE 的字符串值, 模块路径)`，用本作样本验证 `--engine` 选取、脚本校验和按 `profile` 渲染。

## 范围与限制

选段会继承同一脚本前文推导出的画面和 BGM 状态；片首 BGM 从曲目开头播放，不恢复原游戏进度。若缺少入场画面，须手动补齐 `layers` 或显式留黑。`notes` 用于排查缺失状态和未模拟指令，不会补做效果。含条件跳转或菜单的整份脚本会被拒绝，即使选段在分支之前。工具不追踪跳转、不执行子脚本、不继承跨脚本状态，也不还原游戏内动画、遮罩或多阶段转场；脚本转移后若仍有对白，不会将其拼入影片。

## 只读审计与测试

`list` 和 `audit` 均包含所有同名配对脚本（`pairs`）及能识别到对白的无语言包脚本（`ws2_only`）。`audit` 返回 JSON。`summary` 统计这两类候选数、可生成镜头表的脚本、分支与失败、带提示行、空图层行及未命中的资源名数量；`scripts` 提供逐脚本结果。资源检查只查名称，不解码所有素材。`ok` 表示可以生成镜头表，不等于每个镜头都能直接成片。

```powershell
mamba run -n GalRev python -m gal2film audit
```

`tests/test_visual_export.py` 用合成素材编码无字幕 MP4，再用 FFmpeg 解码全部 24 帧。在第 3、9、14、21 帧（从 0 计）抽查背景、立绘透明区、身体和表情，验证表情变化、CG 溶接中间色和切换后的稳定画面。每区取 9 个像素，RGB 各通道允许误差 16。缺少 FFmpeg 或 ffprobe 时跳过；不能替代真实样片和字幕抽检。

`tests/test_gallery.py` 的独立对照分两层：第一层给画廊函数和 Python 合成器输入相同的直通 RGBA，逐字节比较整数 over 合成后的整张透明画布；第二层从主篇真实归档读取 `ST_KOTORI_02L.PNA`，将记录 0、9、29 反预乘后的 RGBA 分别与《飞行日志》画廊对应层逐字节比较。身体层 53 存在发行版差异，不能用整张立绘做跨版本对照。

在有字幕的时段直接解码 MP4 抽帧，不加载外挂字幕。默认模式和 `--no-burn` 须确认画面无烧录且有同名 SRT；`--burn` 须确认画面有字幕且无同名 SRT。

`tests/test_imhhw.py` 检查本篇实作的 CG、入场状态、表情差分及声音引用。没有本机对应资料时会跳过相应检查。

```powershell
mamba run -n GalRev python -B -m unittest discover -s tests -v
```
