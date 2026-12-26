# 引擎适配

本文说明各引擎适配器的输入要求、文本来源、演出还原范围和开发接入职责。

[文档索引](README.md) · [使用指南](usage.md) · [剪辑规范](editing.md)

## 兼容表

| 引擎 | `--engine` 标识 | 输入 | 额外依赖 |
| --- | --- | --- | --- |
| AdvHD | `advhd` | 根目录的 `Rio.arc` 及配套 `*.arc`，可选 `zh-CN/Rio.arc` | [GalRev](https://github.com/Madao-1639/GalRev) 的 `galrev.advhd` 模块，见[依赖与适用范围](#依赖与适用范围)。 |
| KiriKiri | `krkr` | 根目录的 `*.xp3`（普通明文或 Hxv4 加密变体） | [GalRev](https://github.com/Madao-1639/GalRev) 的 `galrev.krkr` 模块；Hxv4 加密归档另需对应构建的密钥配置，见[KiriKiri](#kirikiri)。 |

引擎标识只选择解析器，不保证同引擎的所有发行版都兼容。游戏目录由用户提供，脚本、语言包和素材须来自同一发行版。审计能检查素材引用，不能证明素材可解码。

## 适配器说明

### AdvHD

#### 依赖与适用范围

下载或克隆 [GalRev 源码](https://github.com/Madao-1639/GalRev/tree/09c2cd77650ea5ad8bf42d9fa7072f66516b533c)，将环境变量 `GALREV_ROOT` 指向解压或克隆后的仓库根目录，该目录下应有 `galrev/advhd/`。如果 Python 已能直接导入 `galrev.advhd`，可省略此设置。

当前配置 `advhd.imhhw-steam` 以《If My Heart Had Wings》Steam 主篇为验证样本，并在《A Sky Full of Stars》Steam 主篇的早期片段上验证过同类指令与素材解码。支持单个脚本内路径确定的线性片段；其他作品或发行版可能使用不同的指令布局、语言包或图层规则。

#### 输入与文本来源

适配器索引根目录的归档与 `.dat` 动画文件，另从 `zh-CN/Rio.arc` 仅收录 `.lng` 成员，按需读取素材。同名脚本、语言包、图像或音频内容不同时报错。

- 默认请求 `zh-CN`，优先读取与 `.ws2` 同名的官中 `.lng`（`text_source: lng`）。仅缺少该成员时回退到内嵌英文；语言包的逐字节 XOR 密钥由字符串终止空字节推断，解析失败或对白条数不匹配时报错。
- 请求 `en` 时直接读取 `.ws2` 内嵌英文（`text_source: ws2`）。镜头表的 `lang` 记录实际使用的语言。

#### 脚本解析与还原限制

- **路径**：先解析整份 `.ws2`，校验尾表和对白序号，再截取线性片段。即使分支在选段之外，遇到无法确定路径的条件、跳转或菜单也会拒绝生成镜头表。Steam 跳过已读机制的 `GetMsgSkip` 条件门（两路只切换同一槽的 `StopMusic` 并汇聚到同一 `Jump2` 目标）按非跳过路径线性化，不计为剧情分支。
- **入场**：片首继承本脚本内已建立的图层、正在进行的动画状态和配乐，不继承前一句语音。适配器不执行子脚本，也不继承跨脚本状态。
- **画面**：按 `LAYER_ORDER.ws2` 顺序从底到顶合成图层，支持图像、PNA 子层选帧和 `.dat` 动画层；按槽绑定与清除图层，支持缩放、旋转、不透明度、`sepia` 滤镜和 `add` 混合。立绘缺少有效定位时回退到 `(0, 0)`。
- **演出**：模拟单行前的多阶段过场转场与等待（`intro`、`landing`、`hold`）、图层属性补间、循环位移与画面震动（`quake`），以及各阶段边界上的配乐和音效切换。不模拟遮罩转场纹理（以溶接近似）、图层 UV 滚动与独立的非相邻定时等待。`notes` 标记未模拟的指令、定位回退、全白前景遮挡和入场画面缺失等情况；空 `layers` 不一定表示原作黑场。

### KiriKiri

#### 依赖与适用范围

复用 [GalRev 源码](https://github.com/Madao-1639/GalRev) 的 `galrev.krkr` 模块（通过 `GALREV_ROOT` 指向仓库根目录）。若游戏归档为 wamsoft Hxv4 加密变体，需通过环境变量 `GAL2FILM_KRKR_HXV4_PROFILE` 或游戏目录下的 `hxv4_profile.json` 提供该构建的运行时密钥与 DRIP 配置；普通明文 `.xp3` 归档无需额外密钥。

当前配置 `krkr.mashiro-fhd-steam` 以《纯白交响曲 FHD》Steam 主篇（krkrz + M2 MDF `.scn`）为验证样本。适配器严格遵循官方归档加载顺序，不解析第三方民间汉化补丁及其运行时挂钩机制。

#### 输入与文本来源

适配器只读索引游戏根目录的 `*.xp3`（按官方 `data.xp3` < 资源包 < `data_fhd.xp3`/`data_sana.xp3` < `patch.xp3` < `patch2.xp3` 优先级覆盖），按需解密与读取素材，不修改原归档。

- 支持 `--lang zh-CN`（默认，优先读取 `cn/scn/`，缺省回退 `scn/` / `en/scn/`）、`zh-TW`（`tw/scn/`）与 `en`（`en/scn/`），镜头表的 `lang` 和 `text_source` 记录实际命中的语言与域，`cps` 分别为 `6`（中文）或 `15`（英文）。
- 图像支持 `.png`、`.tlg`（TLG5/TLG6）、`.pimg`（PSB + TLG 子层）及常见位图，音频支持 `.ogg` / `.opus` / `.wav`。

#### 脚本解析与还原限制

- **路径**：以有符号整数模式解析 M2 MDF 的 PSB v3 脚本，从 `*start` 沿无条件 `nexts` 串联本脚本内的确定性线性场景；遇到选项 `selects`、多路或带 `eval` 条件的 `nexts` 均拒绝生成镜头表，不跨脚本串联。
- **入场与画面**：每条对白按脚本内状态快照建立图层与 BGM（片首不继承前句语音），读取 `Config.tjs` 中的 `scWidth`/`scHeight`（如 1920×1080）等比映射到 1280×720 画布，按 `(-zpos, order)` 从底到顶合成，自动跳过头像窗（`msgwin`/`face`）与隐藏态（`showmode` 为 0 或 2）图层。
- **演出**：解析对白行前的 `envupdate` 与 `wait` 生成多阶段 `intro`、`landing`、`hold` 和 `dissolve`，支持 `MoveAction` 位移/缩放/透明度补间以及 BGM、一次性 SE 与循环 SE（`loopse`）的起停。不模拟 `.amv` / `.mmv.json` 动画素材及自定义遮罩纹理转场，均在 `notes` 中标明。

## 接入新适配器

1. 在 `gal2film/engines/` 下新建适配包，导出唯一的 `PROFILE` 和 `open_game(game: Path | None) -> GameSession`。
2. 按[适配器协议](../gal2film/engines/__init__.py)实现 `GameSession`。`list_scripts()` 和 `audit()` 使用同一组候选脚本；`plan(script, lang, start, end)` 校验输入和路径，将脚本指令与槽状态转换为共用的 [Project](../gal2film/film/project.py)，其 `profile` 必须等于 `PROFILE`。
3. 通过 `GameSession.assets` 提供 `AssetSource`：`read(name)` 返回素材字节，`image(name, frames)` 返回 RGBA 图像。归档、选帧和解码留在适配包内，`director`、`film` 和 `render` 不依赖具体引擎。
4. 在 `ENGINES` 静态注册 `引擎标识: (PROFILE 的字符串值, 模块路径)`，用对应格式的样本验证引擎选择、脚本校验、素材解码、按 `profile` 路由及配置冲突拒绝。
