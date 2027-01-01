<p align="center">
  <img src="docs/logo.png" width="112" alt="StrataDeck">
</p>

<h1 align="center">StrataDeck</h1>

<p align="center">把本地大模型从命令行里救出来 · 多模型家族 / 多引擎并存 / 下载安装 / 参数调优</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6?style=flat-square" alt="platform">
  <img src="https://img.shields.io/badge/version-2.2.0-2DD4BF?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/engine-multi--shape%20%C2%B7%20CUDA%2012%2F13%20%C2%B7%20HIP%20%C2%B7%20SYCL-76B900?style=flat-square" alt="engine">
  <img src="https://img.shields.io/badge/license-MIT-3DA639?style=flat-square" alt="license">
  <img src="https://img.shields.io/badge/main%20model-not%20included-lightgrey?style=flat-square" alt="main model">
  <img src="https://img.shields.io/badge/DFlash2%20drafter-bundled-2DD4BF?style=flat-square" alt="DFlash2 drafter">
  <img src="https://img.shields.io/badge/telemetry-none-brightgreen?style=flat-square" alt="telemetry">
</p>

<p align="center"><b>中文</b> | <a href="#english">English</a></p>

把 Strata 本地推理变成"点几下就能用"的 Windows 桌面工具。

[Strata](https://github.com/Niko1221/Strata)（MIT）的推理引擎很强，但命令行参数多、模型部件杂、
版本和路径一改就报错。StrataDeck 在它外面做了一层可视化壳：**模型下载安装、引擎更新、参数调优、
多套搭配模板**全在界面里完成，配置随身携带、目录可整体搬移。

> 不是"起服务脚本"，而是把最容易出错的环节（下载、切分、路径、部件搭配）做成可点、可看、可复用的流程。

## 为什么会有 StrataDeck

想本地跑 Qwen4-35B-A3B（主打，实测 256K 下 160 tok/s）？也想试 Tencent Hy4.1-Flash、DeepSeek-V4.1-Flash-1214、Qwen3.6 / 3.8 主引擎，或装自定义第三方大模型？**Strata 支持 NVIDIA（GTX / RTX 等全系，按驱动自动选 CUDA 13 或 CUDA 12）、AMD（HIP）与 Intel（SYCL）显卡**，StrataDeck 为每个模型家族接好了官方专用引擎（q4_lite / hy4 / dsv41 / 主引擎）——多引擎并存、随选随切，参数表和路径页也跟着模型走。注意：**随包引擎只有 CUDA 13 构建的 q4_lite**（portable-full），AMD / Intel / 驱动不支持 CUDA 13 的 NVIDIA 显卡请用 terminal-init 包，由安装流程自动匹配对应版本。
不想用体积大、功能少的官方桌面版？不想每换一个版本就把所有分片重下一遍？用轻量终端版又嫌命令和参数太多？

这就是做这层壳的原因：**留下 Strata 终端的速度与自由，去掉命令行的坑。**

- 官方模型**分段多线程下载 + 断点续传**，装完自动切分、生成模型包
- 第三方 GGUF **贴个地址就能装**，自动识别分片与 mmproj
- **引擎部署安装范围（4 类引擎家族 × 4 种 Windows 后端）**：启动器可为 **主引擎**（Qwen3.8-Flash-Next / Qwen3.6 等）、**q4_lite**（Qwen4-35B-A3B）、**hy4**（Hy4.1-Flash）、**dsv41**（DeepSeek-V4.1-Flash-1214）四个引擎家族执行官方安装/更新/卸载；Windows x86_64 上按实测显卡从官方 feed 选包：NVIDIA 驱动 ≥580 → **CUDA 13**、≥525 → **CUDA 12**，AMD → **HIP**，Intel → **SYCL**（官方 feed 还含 ling32 / inkling2 / glimmer / nemochonk 等 shape 包，但启动器目前只开放上述 4 类入口）
- **引擎 / Control / Terminal 分项更新**，版本可比对、可离线包安装；**多引擎并存**（q4_lite / hy4 / dsv41 / 主引擎各自独立安装，切换模型即切引擎）；**环境修复**一键检测显卡重装对应引擎（NVIDIA 按驱动选 CUDA 13 / 12，AMD → HIP，Intel → SYCL）
- **运行参数与路径按模型家族自动切换**（Qwen4 / Hy4.1-Flash / DeepSeek-V4.1 / 主引擎），只显示当前家族适用的参数，隐藏字段保留不丢
- 多模型**混搭复用 n-gram / 视觉 / MTP**，省几十 GB 磁盘
- **DFlash2 草稿器随包**（约 223 MB .pack）：路径页「获取 DFlash2」一键补齐，切到 dflash2 自动识别路径

**实测（12 GB 显存 + 32 GB 内存，256K 上下文）**：
Qwen4-35B **IQ4_XS 150 tok/s** · **IQ3_XXS 160 tok/s**，专家缓存命中 90%+。

MIT 开源；轻量包约 500 MB 起，**推荐直接下 full 全量包，解压即用**。

![模型下载](docs/screenshots/01-model-download.png)

---

## 它解决什么问题

| 原生使用的痛点 | StrataDeck 的做法 |
|---|---|
引擎/模型/参数全靠命令行，错一个字母就跑不起来 | 表单化配置，路径与参数即时校验，保存即生效 |
几十 GB 模型只能整包重下、断了重来 | **分段多线程下载**，可暂停、续传、切源，装完自动切分与安装 |
第三方 GGUF 要自己拼 `--pack/--native/--ple` | **第三方模型下载器**：贴地址即下载并安装，自动识别分片与 mmproj |
引擎版本靠手动比对，更新靠翻 Release | **引擎与程序管理**：检查官方版本、分项安装/更新、离线包安装 |
每种搭配都要重配一遍，重复占几十 GB | **搭配模板 + 部件复用**：第三方权重可共用 UD 的 n-gram/视觉/MTP |
换目录/换机器配置全丢 | **便携化**：配置只存相对路径，整目录改名搬移都不失效 |

## 五大核心能力

### 1. 官方模型：分段多线程下载 + 自动安装

- 三类下载源：HuggingFace 官方直链、HF 国内镜像、ModelScope，可随时切换
- 大文件分片并行下载，实时进度与速度，支持暂停 / 继续 / 取消 / 清理
- 完成后自动切分权重、生成模型包、构建 MTP 草稿层，无需再敲命令
- 随包附带 DFlash2 草稿器（`runtime/models/dflash2`）；缺失时可在路径页一键「获取 DFlash2」自动下载/打包
- 断点续传：中断后重新开始会复用已有分片

### 2. 第三方模型下载器

- 粘贴 GGUF 直链或 HuggingFace 仓库地址，自动解析仓库内的 GGUF 文件
- 支持多分片（`00001-of-00002` …）、自定义模型名与保存目录
- 支持"只下分片一"，其余部件（n-gram / 视觉 / MTP）复用已有文件
- 下载后一键「安装自定义模型」，生成配置并可立即启动

### 3. 引擎与程序管理（安装 / 更新）

![引擎更新](docs/screenshots/02-engine-update.png)

- 显示当前引擎版本与构建（如 `0.1.81 · cuda13 · sm_120`），并比对官方最新版本
- 分项管理：主引擎（Qwen3.8/3.6）、`q4_lite`（Qwen4 专用）、Control、Terminal
- 三种安装方式：官方仓库下载、选择官方引擎包、选择 Strata 安装包（zip）
- 网络不通时明确提示检查连通性，已安装版本仍可正常使用

### 4. 运行参数可视化管理

![运行参数](docs/screenshots/03-runtime-params.png)

| 类别 | 可调项 |
|---|---|
容量 | 最大上下文（32K / 64K / 128K / 256K / 1M）、预填充长度、KV 常驻、显存预留、RAM 余量 |
性能 | 专家缓存、KV 量化（int8）、DFlash2 草稿深度（仅 DFlash2，留空/0 自动 6）、MTP 草稿深度（仅 MTP，推荐 3）、GPU 编号、多 GPU 询问 |
行为 | 草稿器（MTP / DFlash2）、推理强度、思考模式、视觉开关、engram（内置 IQ4_NL / 高精度 Q8_0）、内存守卫 |

保存后写入模板并同步 `profiles.json`（相对路径），下次启动直接复用；参数与模板不一致时会提示。
- **高级参数开关（v2.2.0）**：运行参数页右上角「高级参数」开关——**关闭只显示常用参数，打开显示该家族全部参数**（Qwen4 19+45=64 项 / Hy4.1 7+30=37 项 / DeepSeek 6+21=27 项 / 主引擎 5+36=41 项；Qwen4 常用 19 项：端口、预填充长度、最大上下文、DFlash2 草稿深度、预留显存、RAM 余量、KV 常驻、KV 量化、专家缓存、草稿器、MTP 草稿深度、推理强度、思考模式、视觉、engram 表、内存守卫、GPU 编号、多 GPU 询问、并发请求数），状态记在 `settings.json` 的 `show_adv`。补齐了官方 0.2.48 的并发/采样/缓存/草稿细节/视觉 token/MCP/服务超时等参数，按分组显示并保留悬浮提示；未填参数统一显示 `auto`（auto 或留空=自动/沿用模板默认），清空会撤掉启动器写入值；已去重/纠正 `--draft-cap`、`--ram-reserve-mib`、Hy4 对话缓存、DeepSeek 视觉懒加载等重复或无效项。

- 草稿器选 `dflash2` 时「DFlash2 草稿深度」生效（即引擎 `--spec`，推荐 6，留空/0 自动用 6；置信度 `--draft-conf` 由服务端默认 0.35），「MTP 草稿深度」置灰忽略；选 `mtp`/`off` 时仍由「MTP 草稿深度」决定 `--spec`。
- 路径为空或失效时，切到 `dflash2` / 启动会自动扫描 `runtime\models\dflash2\*.pack` 回填；缺失且本地没有时启动弹窗三选（现在自动获取 / 按 MTP 回退启动 / 取消），也可点路径行右侧「获取 DFlash2」。

### 5. 模型自由搭配（省空间的关键）

![模型与地址](docs/screenshots/04-model-paths.png)

Strata 的 Qwen4 模型由多个部件组成，本工具允许按部件自由组合：

```text
第三方主权重（分片一）
  + UD 的内置 n-gram 表（IQ4_NL 分片二）
  + 任意可用的 mmproj 视觉投影
  + 可复用的 MTP 草稿层（mtp-rt）
```

收益：

- 新模型只下"分片一"，n-gram / mmproj / MTP 直接复用 → **省下数十 GB**
- 每套组合保存为独立模板（名称 + 模板路径 + 各部件路径），随时切换
- 官方与第三方模型共用同一份视觉/草稿组件，便于集中管理

## 系统要求

| 项 | 要求 |
|---|---|
系统 | Windows 10 / 11 x64 |
显卡 | NVIDIA（GTX / RTX 等，驱动 ≥580 选 CUDA 13、≥525 选 CUDA 12）；AMD → HIP；Intel → SYCL；启动器按实测显卡自动选包 |
显存 | 12 GB 起可跑 256K（IQ4_XS 150 tok/s、IQ3_XXS 160 tok/s，实测 12G 显存 + 32G 内存） |
磁盘 | 引擎约 1.3 GB；模型 20–80 GB（按量化与部件） |
内存 | 建议 32 GB（MoE 模型的专家层会占用较多内存） |
网络 | 安装引擎与模型时需要；之后可离线推理 |

AMD / Apple Silicon / 纯 CPU 暂不支持（本发行版为 CUDA 构建）。

## 下载与安装

> 当前启动器版本 **v2.2.0**：运行参数全面补齐（四大家族常用+高级，官方 0.2.48 对齐）并新增「高级参数」开关（关闭只看常用、打开显示全部）；同时包含 v2.1.0/v2.0.0 全部功能——自选模型按类别分流安装（Qwen4 / Hy4.1 / DeepSeek / 主引擎）、多引擎并存、模型与地址/运行参数按模型家族自动切换、环境修复等。详见 [v2.2.0 更新说明](docs/RELEASE_NOTES_v2.2.0.md)、[v2.1.0 更新说明](docs/RELEASE_NOTES_v2.1.0.md)、[v2.0.0 更新说明](docs/RELEASE_NOTES_v2.0.0.md) 与 [便携版说明](便携版说明.md) #29。
> 下表为 **v2.2.0 发布包**（启动器 v2.2.0；运行时仍为 q4_lite 0.1.100 / Control 0.1.100 / Terminal 0.2.48，**portable-full 与 terminal-init 随包附带 DFlash2 草稿器**，RadixArk/Qwen4-35B-A3B-Dflash2，Apache-2.0，约 223 MB 含 LICENSE/NOTICE；随包 `profiles.json` 内置一套示例模板 `UD-IQ4_XS（示例）`，仅占位）。已下载 2.0.0 的用户可直接替换为 v2.2.0 的 `StrataDeck.exe` / `StrataDeck_Portable.exe` / `strata_launcher.py`，或重新解压对应 v2.2.0 发布包。

| 附件（点名字直接下载） | 大小 | 含引擎 / CUDA | 适合 |
|---|---|---|---|
[`StrataDeck-2.2.0-portable-full-win64.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-portable-full-win64.zip) | ≈ 1.2 GB | ✅ / ✅ | **推荐（仅 NVIDIA，驱动支持 CUDA 13）**：解压即用；**随包引擎只是 CUDA 13 构建的 q4_lite 0.1.100**（含 NVIDIA CUDA 13 运行库，见下方合规提示）+ Terminal 0.2.48 + Control 0.1.100 + DFlash2 草稿器；非 RTX 的 NVIDIA 只要驱动 ≥580 也可直接用；AMD / Intel / 旧驱动 / 其他模型请选 terminal-init |
[`StrataDeck-2.2.0-terminal-init-win64.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-terminal-init-win64.zip) | ≈ 494 MB | ❌ / ❌ | **其他显卡（AMD / Intel / 驱动只支持 CUDA 12 的 NVIDIA）或其他模型家族（Hy4.1 / DeepSeek 等）选这个**：含 Terminal 0.2.48 + Control 0.1.100 + DFlash2 草稿器，首次用「安装引擎」/「环境修复」自动检测显卡，从官方 feed 获取 CUDA 13 / CUDA 12 / HIP / SYCL 对应版本 |
[`StrataDeck-2.2.0-launcher-only.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-launcher-only.zip) | ≈ 18 MB | ❌ / ❌ | 已装过 Strata，只要一个启动器（不含 DFlash2 草稿器） |
[`strata-deck-v2.2.0-source.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/strata-deck-v2.2.0-source.zip) | ≈ 2.4 MB | ❌ / ❌ | 源码（不含模型与 DFlash2 pack） |

> v1.8.2 及更早的附件仍保留在各自 Release；旧版启动器不含 DFlash2 参数与获取体验。

> **⚠️ 合规提示（CUDA 13）**：`portable-full` 随包包含 NVIDIA CUDA 13 运行库（`cublas64_13.dll` / `cublasLt64_13.dll` 等），其再分发受 **NVIDIA CUDA EULA** 限制；不接受该许可请改用 `terminal-init` / `launcher-only`，由 Strata 官方安装流程自行获取引擎。源码仓不含这些运行库，详见 `THIRD_PARTY_NOTICES.md` 与下方「许可与合规」。

使用步骤（以 **full 全量包** 为例）：

1. 解压到任意目录（建议非系统盘，预留 100 GB）
2. 双击 `StrataDeck_Portable.exe`
3. 「模型下载」→ 选择模型与源 → 安装
4. 「启动」→ 浏览器访问 `http://127.0.0.1:8080/v1`（OpenAI 兼容）或勾选自动打开

> 用 terminal-init 轻量包时，多一步「引擎下载」→ 安装引擎（官方源，按显卡自动匹配）。
> 所有附件**都不含主模型权重**；`portable-full` 与 `terminal-init` 随包附带 DFlash2 草稿器（约 223 MB，Apache-2.0，见 `THIRD_PARTY_NOTICES.md`），`launcher-only` 与源码包不含。详细步骤见包内 `首次使用说明.md`。

> **合规提示（请先读）**：`portable-full` 内含 NVIDIA CUDA 运行库（`cublas64_13.dll` 等），
> 其再分发受 **NVIDIA CUDA EULA** 限制；本仓库源码不包含这些文件。
> 若你不接受该许可，请改用 `terminal-init` 或 `launcher-only`，引擎由 Strata 官方安装流程获取。

## 技术要点

- **便携**：`profiles.json` / `settings.json` 只保存 BASE 内相对路径，目录改名、搬盘都不失效
- **配置双写**：`profiles.json` 为每套配置保存完整快照（`base` + `base_hash`）；
  模板被外部工具改动时自动吸收一次，平时以启动器配置为准，避免"保存后被旧模板覆盖"
- **部件校验**：`pack / tokenizer / native / PLE / expert_profile / mtp / dflash2` 分项存在性检查，缺失直接提示
- **家族适配（v2.0.0）**：profile 记录 `family`（qwen4 / hy4 / dsv41 / main），切换模型时「模型与地址」与「运行参数」两页自动重建为该家族适用字段；非 Qwen 模板只覆盖本家族参数，不写任何 Qwen4 专用键
- **新建按家族生成官方模板（v2.0.0）**：「新建」先选家族（Qwen4 / Hy4.1-Flash / DeepSeek-V4.1 / 主引擎），非 Qwen4 按官方模板骨架生成配置（exe 用 `component:` 引用），未装引擎仅弹窗提示不影响生成；启动前校验必填路径（主权重 / 模型包 / 分词器目录）与文件存在性，不再静默失败
- **多引擎并存（v2.0.0）**：q4_lite / hy4 / dsv41 / 主引擎各自安装到 `runtime/components/shapes/<shape>/engine/<版本>`，引擎页顶部列出已装模型引擎，切换模型即自动切换对应引擎
- **user_args 同步（v2.0.0）**：启动器改动与模板 `user_args` 保持同步，避免 serve 启动时被旧显式值覆盖；companion 路径同时写回官方 config 键
- **DFlash2 草稿器**：自动发现 `runtime/models/dflash2/*.pack`；缺失可一键调用 Terminal `drafting fetch --mode dflash2`（默认走 hf-mirror）下载/打包并回填
- **参数补齐 + 高级开关（v2.2.0）**：四大家族参数表扩至 Qwen4 64（常用 19）/ Hy4 37 / DeepSeek 27 / 主引擎 41 项，分「常用 / 高级」两层；`_apply_managed_param` 按模式写 args/user_args/cfg/vision/sampling/mcp/env，清空可撤销；`settings.json.show_adv` 记忆开关状态
- **默认 auto（v2.2.0）**：未填参数界面显示 `auto`，逻辑上 `auto` 与留空等价（自动/引擎默认，不写配置）；`_collect` 对 `prefill/drafting/expert_cache/dspark` 保留字面 `auto`；清空或选 `auto` 撤销启动器写入的 flag/cfg/env
- **模板自愈**：模板丢失时可由 profile 快照重建，或按当前"模型包目录"重新生成
- **栈**：Python + CustomTkinter（CC0）+ PyInstaller；单文件程序 `strata_launcher.py`

## 从源码构建

```bat
python -m pip install customtkinter pillow pyinstaller
python -m PyInstaller --noconfirm --clean StrataDeck.spec
```

产物 `dist\StrataDeck.exe`，重命名为 `StrataDeck_Portable.exe` 即可。

## 目录结构（发行包）

```text
StrataDeck_Portable.exe    主程序
runtime\components         引擎（q4_lite 0.1.100 cuda13）与 Control 0.1.100   ← 仅 full 含引擎
runtime\strata             Strata Terminal（0.2.48，MIT）
runtime\models\dflash2    随包 DFlash2 草稿器（.pack + draft_vocab.bin + LICENSE/NOTICE.md，Apache-2.0）
runtime\models             模型与模型包（主模型安装后生成）
profiles.json / settings.json  启动器配置（相对路径）
源码\                      开发文档、版本索引、会话记录、历史 diff
便携版说明.md / 首次使用说明.md
```

## 常见问题

**启动报 `index.txt` / `vocab.json` 缺失**
模型包或分词器没生成。确认「模型包目录」指向实际存在的 `packs\<tag>` 目录，或重新执行「安装所选模型」。

**提示「模板丢失」**
模板被删除或改名。确认其余路径正常后点「保存配置」，会按当前配置重建模板。

**改了目录名后启动失败**
本版用相对路径，正常不受影响；若曾手工填过绝对路径，点一次「保存配置」即可刷新。

**速度慢 / 显存不足**
降低上下文、KV 常驻或换更小量化；日志里 `expert cache hit rate` 与 `resident RAM` 是关键指标。

**无法连接官方仓库**
引擎安装依赖 github.com；可改用「选择官方引擎包」离线安装。

## 许可与合规

- 本项目代码：MIT（见 `LICENSE`）
- Strata Terminal / 引擎：MIT（© 2026 Niko1221 and the Strata contributors）
- 第三方依赖：见 `THIRD_PARTY_NOTICES.md`
- `portable-full` 附件含 NVIDIA CUDA 运行库（cublas 等），再分发受 **NVIDIA CUDA EULA** 限制；
  源码仓与 `terminal-init` 附件均不含这些文件
- `portable-full` 与 `terminal-init` 内附 DFlash2 草稿器 pack：RadixArk/Qwen4-35B-A3B-Dflash2，**Apache-2.0**；
  `runtime/models/dflash2/` 随附 `LICENSE` 与 `NOTICE.md`，详见 `THIRD_PARTY_NOTICES.md`

## 致谢

- **引擎与 Terminal**：[Strata](https://github.com/Niko1221/Strata)（MIT，© 2026 Niko1221 and the Strata contributors）
- **模型**：Qwen 团队（Qwen4-35B-A3B）；量化：[Unsloth](https://huggingface.co/unsloth)
- **DFlash2 草稿器**：[RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2)（Apache-2.0；随包附带 Apache-2.0 许可与 NOTICE）
- **界面库**：CustomTkinter（Tom Schimansky，CC0）；darkdetect（BSD-3）
- **打包**：PyInstaller（GPL-2.0 + 例外条款）
- **下载源**：HuggingFace、ModelScope
- **开发工具**：WorkBuddy（AI 编码助手）、DeepSeek（模型辅助）

> 以上仅作致谢，不构成代码作者身份；仓库 Contributors 仅统计真实提交者。

## 免责声明

第三方启动器，与 Strata 官方无隶属关系。主模型权重不随任何附件分发，使用者需遵守各模型许可；随包附带的 DFlash2 草稿器按 Apache-2.0 分发（附 LICENSE/NOTICE）。

---

# English

**A visual manager that turns [Strata](https://github.com/Niko1221/Strata) (MIT) local inference into a point-and-click experience on Windows.**

Strata's engine is fast, but its CLI has many flags, its models have multiple parts, and any path or
version change breaks the launch. StrataDeck wraps it with a GUI: download & install models, update
engines, tune runtime parameters, and keep reusable model-mix templates — portable, with all paths
stored relatively so the whole folder can be moved or renamed.

![Model download](docs/screenshots/01-model-download.png)

## Pain points it solves

| Native workflow | StrataDeck |
|---|---|
Everything via CLI flags; one typo fails the run | Form-based config with instant validation; save to apply |
Re-download tens of GB from scratch after a drop | **Segmented multi-threaded downloads** with pause/resume/source switching |
Third-party GGUF needs manual `--pack/--native/--ple` | **Third-party downloader**: paste a URL, it parses shards and mmproj |
Engine versions compared by hand | **Engine & runtime manager**: version check, per-component install/update, offline packages |
Each combination re-configured and stored again | **Mix templates + part reuse**: third-party weights reuse UD n-gram/vision/MTP |
Moving the folder loses the config | **Portable**: relative paths only; rename or relocate freely |

## Five core capabilities

1. **Official models — segmented downloads with auto-install**
   HuggingFace direct, HF mirror and ModelScope sources; parallel chunks with pause/resume/cancel;
   automatic sharding, pack generation and MTP draft-layer build.

2. **Third-party model downloader**
   Paste a GGUF link or a HuggingFace repo URL; multi-shard support; custom model name and folder;
   install with one click and launch immediately.

3. **Engine & runtime management**

   ![Engine update](docs/screenshots/02-engine-update.png)

   Shows the installed engine build (e.g. `0.1.100 · cuda13 · sm_120`) and compares with the latest
   release; manages the main engine, `q4_lite`, `hy4`, `dsv41`, Control and Terminal separately —
   all shape engines can coexist and switch by model; supports official downloads, official engine
   packages and Strata installer zips.

4. **Visual runtime tuning**

   ![Runtime parameters](docs/screenshots/03-runtime-params.png)

   **The parameter menu and path fields follow the selected model family** (Qwen4 / Hy4.1-Flash /
   DeepSeek-V4.1 / main engine), hiding irrelevant options while keeping hidden fields intact.
   Qwen4 options: context size (32K–512K/1M), prefill (`auto` or custom value), KV precision,
   KV residency, VRAM reserve, RAM headroom, expert cache, DFlash2 spec depth, MTP depth, GPU index,
   drafting mode (MTP/DFlash2), effort, thinking, vision (off / dynamic GPU / CPU), engram selection,
   memory guard.

5. **Free model mixing (the big disk saver)**

   ![Model paths](docs/screenshots/04-model-paths.png)

   ```text
   third-party main shard
     + UD built-in n-gram table (IQ4_NL shard 2)
     + any available mmproj vision projector
     + reusable MTP draft layer (mtp-rt)
   ```

   Download only shard 1 of a new model and reuse existing parts — saving tens of GB — and store
   each combination as its own template.

**While Qwen4-35B-A3B is the flagship (measured 160 tok/s at 256K on a 12 GB card), StrataDeck is no
longer Qwen4-only**: it ships official install entries and dedicated engines for Tencent Hy4.1-Flash,
DeepSeek-V4.1-Flash-1214 and the main engine (Qwen3.6 / 3.8), plus third-party GGUF support — all
shape engines coexist and switching models switches the engine, parameter menu and path fields with it.

## Requirements

Windows 10/11 x64 · NVIDIA (GTX/RTX; CUDA 13 for driver ≥580, CUDA 12 for ≥525), AMD (HIP), Intel (SYCL) — auto-selected · 12 GB VRAM + 32 GB RAM is
enough for 256K context (IQ4_XS 150 tok/s, IQ3_XXS 160 tok/s measured) · ~1.3 GB for the engine ·
20–80 GB for models. AMD / Apple Silicon / CPU-only are not supported by this CUDA build.

## Downloads

> Current launcher **v2.2.0**: the runtime parameter menu is completed for all four model families (common + advanced, aligned with Strata 0.2.48) with an **Advanced parameters** toggle (off shows common options only; on reveals every parameter). It also includes everything from v2.1.0 / v2.0.0: per-category install of custom models (Qwen4 / Hy4.1 / DeepSeek / main engine), coexisting shape engines, family-aware path/parameter pages, environment repair and more. See the [v2.2.0 release notes](docs/RELEASE_NOTES_v2.2.0.md), [v2.1.0 notes](docs/RELEASE_NOTES_v2.1.0.md), [v2.0.0 notes](docs/RELEASE_NOTES_v2.0.0.md) and [portable notes](便携版说明.md).
> parameter and path menus, Strata 0.2.48 adaptation, plus official install entries for Hy4.1-Flash and
> DeepSeek-V4.1. Existing Qwen4 defaults are unchanged. See the [v2.0.0 release notes](docs/RELEASE_NOTES_v2.0.0.md).
> The assets below are the **v2.2.0 packages** (launcher v2.2.0; runtime q4_lite 0.1.100, Control 0.1.100, Terminal 0.2.48; **portable-full and terminal-init bundle the DFlash2 drafter**, RadixArk/Qwen4-35B-A3B-Dflash2, Apache-2.0, ~223 MB incl. LICENSE/NOTICE). v2.0.0 users can drop in the 2.2.0 `StrataDeck.exe` / `StrataDeck_Portable.exe` / `strata_launcher.py`, or unzip the matching v2.2.0 asset.
> **portable-full and terminal-init bundle the DFlash2 drafter**, RadixArk/Qwen4-35B-A3B-Dflash2,
> Apache-2.0, ≈ 223 MB with LICENSE/NOTICE). The bundled `profiles.json` ships one example template
> `UD-IQ4_XS（示例）` (placeholder only; rebuilt from the real paths after installing a model).

| Asset (click to download) | Size | Engine/CUDA | For |
|---|---|---|---|
[`StrataDeck-2.2.0-portable-full-win64.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-portable-full-win64.zip) | ≈ 1.2 GB | yes / yes | **Recommended (NVIDIA, CUDA 13 driver ≥580)**: unzip and run; the bundled engine is the **CUDA 13 build of q4_lite 0.1.100 only** (bundles NVIDIA CUDA 13 runtime libraries — see the compliance note below; non-RTX NVIDIA works too if the driver supports CUDA 13) + Terminal 0.2.48 + Control 0.1.100 + DFlash2 drafter; AMD / Intel / CUDA 12 drivers / other model families → use terminal-init |
[`StrataDeck-2.2.0-terminal-init-win64.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-terminal-init-win64.zip) | ≈ 494 MB | no / no | **For other GPUs (AMD / Intel / NVIDIA with CUDA 12 drivers) and other model families (Hy4.1 / DeepSeek …)**: Terminal 0.2.48 + Control 0.1.100 + DFlash2 drafter; engine install / environment repair auto-detects the GPU and picks the matching CUDA 13 / CUDA 12 / HIP / SYCL build from the official feed |
[`StrataDeck-2.2.0-launcher-only.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/StrataDeck-2.2.0-launcher-only.zip) | ≈ 18 MB | no / no | For users who already have Strata (launcher only; no DFlash2 pack) |
[`strata-deck-v2.2.0-source.zip`](https://github.com/yzwyo/StrataDeck/releases/download/v2.2.0/strata-deck-v2.2.0-source.zip) | ≈ 2.4 MB | no / no | Source only (no models, no DFlash2 pack) |

> No main model weights are bundled. `portable-full` and `terminal-init` include the DFlash2 drafter pack (≈ 223 MB, Apache-2.0, see `THIRD_PARTY_NOTICES.md`); `launcher-only` and source do not.

> **⚠️ Compliance note (CUDA 13)**: `portable-full` bundles NVIDIA CUDA 13 runtime libraries (`cublas64_13.dll` / `cublasLt64_13.dll`, etc.), whose redistribution is governed by the **NVIDIA CUDA EULA**. If you do not accept it, use `terminal-init` / `launcher-only` and obtain the engine through the official Strata install flow; the source repository contains none of these libraries. See `THIRD_PARTY_NOTICES.md` and "License & compliance" below.


## Technical notes

- Portable: `profiles.json` / `settings.json` store only paths relative to BASE
- Config mirroring: each profile keeps a full snapshot (`base` + `base_hash`); external template
  edits are absorbed once, otherwise the launcher config wins
- Part validation: `pack / tokenizer / native / PLE / expert_profile / mtp / dflash2` are checked individually
- Family-aware config (v2.0.0): profiles store `family`; path and parameter menus rebuild per family, non-Qwen templates keep their own CLI schema
- New-profile by family (v2.0.0): the New button asks the family first (Qwen4 / Hy4.1-Flash / DeepSeek-V4.1 / main engine); non-Qwen4 skeletons follow the official config structure (`component:` exe references); a missing engine only warns and does not block; startup validates required paths (main weights / pack / tokenizer) and file existence
- Coexisting shape engines (v2.0.0): `q4_lite / hy4 / dsv41 / main` install independently under `runtime/components/shapes/<shape>/engine/<version>`
- `user_args` sync (v2.0.0): launcher edits mirror the template's explicit `user_args` and companion config keys so serve does not revert them
- Engine install scope (4 families × 4 Windows backends): the launcher deploys/updates/uninstalls the **main engine**, **q4_lite**, **hy4** and **dsv41**; Windows packages are picked from the official feed by detected GPU — NVIDIA driver ≥580 → **CUDA 13**, ≥525 → **CUDA 12**, AMD → **HIP**, Intel → **SYCL** (the feed also carries ling32 / inkling2 / glimmer / nemochonk shapes, not exposed in the launcher yet); the "environment repair" button reinstalls installed engines after a GPU swap
- DFlash2 drafter: auto-discovers `runtime/models/dflash2/*.pack`; a missing pack can be fetched/packed via Terminal `drafting fetch --mode dflash2` from the path row button
- Self-healing templates: a missing template can be rebuilt from the profile snapshot
- Stack: Python + CustomTkinter (CC0) + PyInstaller; single-file program `strata_launcher.py`

## Build from source

```bat
python -m pip install customtkinter pillow pyinstaller
python -m PyInstaller --noconfirm --clean StrataDeck.spec
```

## License

MIT for this launcher; Strata Terminal/engine is MIT (© 2026 Niko1221 and the Strata contributors);
third-party notices in `THIRD_PARTY_NOTICES.md`. The `portable-full` asset contains NVIDIA CUDA
runtime libraries whose redistribution is governed by the NVIDIA CUDA EULA.

## Acknowledgements

- **Engine & Terminal**: [Strata](https://github.com/Niko1221/Strata) — MIT, © 2026 Niko1221 and the Strata contributors
- **Model**: Qwen team (Qwen4-35B-A3B); quantization by [Unsloth](https://huggingface.co/unsloth)
- **DFlash2 drafter**: [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) (Apache-2.0; bundled with LICENSE and NOTICE)
- **UI**: CustomTkinter (Tom Schimansky, CC0); darkdetect (BSD-3)
- **Packaging**: PyInstaller (GPL-2.0 with exception)
- **Download sources**: HuggingFace, ModelScope
- **Development tools**: WorkBuddy (AI coding assistant), DeepSeek (model assistance)

> Acknowledged for transparency only; not authorship. The contributor list counts real commits.

## Disclaimer

An independent third-party launcher, not affiliated with the Strata project. Main model weights are not
redistributed here; follow each model's license. The bundled DFlash2 drafter is distributed under Apache-2.0
(LICENSE/NOTICE included).
