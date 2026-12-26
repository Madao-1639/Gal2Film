# Gal2Film

Gal2Film 是一款面向 Galgame / Visual Novel 的离线影片制作工具。它直接只读解析游戏归档、脚本与素材，将背景、CG、立绘、动画、语音、配乐、音效和文本按统一帧时基合成为视频，无需录制游戏窗口，也不修改游戏文件。

## 工作原理与分层架构

Gal2Film 以引擎无关的**镜头表 JSON（`Project`）**作为层间契约，自上而下分为五层。下图中**方框区块**代表代码分层，**圆角胶囊**代表输入、中间契约与最终产物：

```mermaid
flowchart TD
    subgraph L0["入口与编排层 · cli.py / .agents/skills/"]
        CLI["CLI 命令路由 · AI Skill 工作流编排"]
    end

    Game(["输入：游戏目录（只读）"])
    Recipe(["输入：导演配方 JSON（可选）"])

    subgraph L1["引擎适配层 · gal2film/engines/"]
        EngAsset["AssetSource 按需读图 / 音"]
        EngPlan["归档索引 · 脚本与动效解析"]
    end

    Source(["中间契约：源镜头表 JSON"])

    subgraph L2["配方编译层 · gal2film/director/"]
        DirCompile["选镜重排 · 分镜拆段 · 机位 / 滤镜 / 声音校验"]
    end

    DirProj(["中间契约：导演镜头表 JSON"])

    subgraph L3["排程与契约层 · gal2film/film/"]
        Schedule["24 fps 帧排程 · 独白过滤 · 字幕分页 · 运镜与混音曲线"]
    end

    subgraph L4["合成与编码层 · gal2film/render/"]
        RenderCore["图层合成 · 视差取景 · 动效渲染 · ffmpeg 混音编码"]
    end

    OutAna(["输出：analyze 时间线诊断 JSON"])
    OutBoard(["输出：storyboard 分镜图 PNG"])
    OutMP4(["输出：render 成片 MP4 / SRT"])

    Game --> EngAsset
    Game --> EngPlan
    CLI -.->|"驱动解析与导出"| EngPlan
    CLI -.->|"编写并编译配方"| DirCompile
    Recipe --> DirCompile

    EngPlan -->|"plan"| Source
    Source --> Schedule
    Source -->|"direct（纯 JSON）"| DirCompile
    DirCompile --> DirProj
    DirProj --> Schedule

    EngAsset -.->|"按需解码素材"| RenderCore
    Schedule --> RenderCore
    RenderCore --> OutAna
    RenderCore --> OutBoard
    RenderCore --> OutMP4
```

### 各层分工与输入输出

| 分层 | 对应目录 | 输入 | 输出 | 职责与隔离边界 |
| --- | --- | --- | --- | --- |
| **入口与编排层** | `gal2film/cli.py`、`.agents/skills/` | 命令行参数 / 用户剪辑意图 | 驱动各子命令并输出 JSON 报告 | 统一 CLI 入口并按 `profile` 自动路由引擎；附带 `gal2film-faithful`（原生还原）与 `gal2film-director`（电影化剪辑）两份 Agent Skill |
| **引擎适配层** | `gal2film/engines/` | 只读游戏目录 | 源镜头表 JSON、`AssetSource` | 吸收各游戏引擎的归档、脚本指令、图层槽位与选帧差异，不涉及剪辑和视频编码 |
| **配方编译层** | `gal2film/director/` | 源镜头表 JSON + 导演配方 JSON | 导演镜头表 JSON | 纯 JSON 变换与规则校验，无需游戏目录；始终基于源表编译，不叠加也不改动源表 |
| **排程与契约层** | `gal2film/film/` | 源镜头表或导演镜头表 + 音频时长 | 帧级画面段、字幕页与混音轨道 | 定义共用 `Project` 契约，以 24 fps 为统一时基完成排程，完全不依赖具体游戏引擎 |
| **合成与编码层** | `gal2film/render/` | 排程结果 + `AssetSource` 素材 | 诊断 JSON / 分镜 PNG / MP4 与 SRT | 负责图层合成、视差取景、动态图层与震屏渲染，并调用 `ffmpeg` / `ffprobe` 混音与封装 |

### 三条核心设计原则

- **源表与剪辑解耦**：同一份源镜头表可反复编译出多个导演剪辑版本，既能保真复现原作，也方便人或 AI 迭代实验。
- **引擎与管线解耦**：下游的 `director/`、`film/`、`render/` 只认共用镜头表与资源协议，接入新引擎只需实现 `engines/` 适配包。
- **先验证后编码**：正式编码前先用 `analyze` 检查字幕、音轨和诊断，再用 `storyboard` 抽帧预审构图与运镜，避免盲渲返工。

## 两种制作方式

- **还原原作**：按原作脚本的图层、表情、动画与声音演出导出源镜头表，直接渲染为 MP4 与外挂字幕（或烧录字幕）。
- **导演剪辑**：基于同一份源镜头表编写配方，精简旁白与支线、修复脚本瑕疵、调整镜头与声音层次，并与配乐节奏自然收束。

## 仓库结构与阅读入口

- 详细文档：[使用指南](docs/usage.md) · [剪辑规范](docs/editing.md) · [引擎适配](docs/engines.md) · [文档索引](docs/README.md)
- 示例与测试：通用配方样例见 [recipes/](recipes/)，回归测试见 [tests/](tests/)，包与依赖定义见 [pyproject.toml](pyproject.toml)。
