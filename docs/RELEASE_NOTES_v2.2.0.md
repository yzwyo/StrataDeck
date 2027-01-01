# StrataDeck v2.2.0 更新说明

**版本号**：`2.2.0-portable`（exe 资源 `2.2.0.0`，UA `StrataDeck/2.2.0`），基于 v2.1.0（并包含 v2.1.0 全部改动：自选模型按类别分流安装、下载/已安装识别修复、家族参数与悬浮提示、分片识别修复）。

## 一、运行参数全面补齐（四大家族）

对照 Strata 0.2.48 官方源码/文档，运行参数表扩充为「常用 + 高级」两层（未列出的项仍沿用官方模板）：

| 模型家族 | 常用 | 高级 | 合计 |
|---|---:|---:|---:|
| Qwen4-35B-A3B（q4_lite） | 19 | 45 | 64 |
| Hy4.1-Flash（hy4） | 7 | 30 | 37 |
| DeepSeek-V4.1-Flash-1214（dsv41） | 6 | 21 | 27 |
| 主引擎（Qwen3.8 / Qwen3.6） | 5 | 36 | 41 |

- **Qwen4 常用 19 项**（与旧版常用项一致、只多不少）：端口、预填充长度、最大上下文、DFlash2 草稿深度、预留显存、RAM 余量、KV 常驻、KV 量化、专家缓存、草稿器（MTP/DFlash2）、MTP 草稿深度、推理强度、思考模式、视觉、engram 表、内存守卫、GPU 编号、多 GPU 询问、并发请求数。其余 45 项（KV 弹性增长、弹性显存分段、CPU 专家池线程/选核、专家 mmap、GPU 排序/分层/单卡优先、DFlash2 置信阈值、MTP 细项、视觉 token、缓存/确定性、输出/空闲/超时/别名/排队、思考预算/位置/Anthropic、采样、MCP 等）放入「高级参数」。
- **草稿深度互斥**：选 `dflash2` 时只启用「DFlash2 草稿深度」、置灰「MTP 草稿深度」；选 `mtp` 时反过来；`off` 两者都置灰。
- **补齐的高频项**：
  - **Qwen4**：KV 弹性增长、弹性显存分段、CPU 专家池线程/选核策略、专家 mmap、多卡分层/排序/单卡优先、DFlash2 置信阈值、MTP 置信阈值/长文单步阈值/4-bit 投影/归一化/窗口上限/后缀草稿/提示词查找/并发 MTP、视觉最大/最小 token、提示词与对话缓存、确定性输出、输出上限/延迟加载/空闲卸载/引擎超时/api_monitor/别名/排队上限与超时、思考预算/推理强度位置/Anthropic 思考/裁剪超长输出、采样 temperature/top_p/top_k/min_p、MCP 超时/最大轮数/结果字符上限。
  - **Hy4.1-Flash**：GPU 专家预算、专家分驻显存/内存、草稿器开关、草稿 token 数/窗口策略、CPU 专家线程、预填充块大小/借用显存、Engram 读取方式（mmap/direct）、会话缓存上限/槽位，以及共用的服务/采样/思考/MCP/排队参数。
  - **DeepSeek-V4.1-Flash-1214**：视觉常驻显存、多 GPU 列表，以及共用的服务/采样/思考/MCP/排队参数。
  - **主引擎**：MTP 草稿层开关、草稿器选择（auto/mtp/dflash2/off）、草稿深度/置信阈值、并发 MTP、KV 常驻、显存预留、专家缓存、CPU 池线程、分层切分/GPU 排序/单卡优先、弹性显存分段、分散提示词检查点、视觉 token，以及共用的采样/思考/服务/缓存/MCP/排队参数。
- **去除重复 / 无效项**：Qwen4 删除与 `--spec` 重复的「DFlash2 最大窗口（`--draft-cap`）」和当前主引擎不接受的「预留内存（`--ram-reserve-mib`）」；Hy4 删除与会话缓存重复的「对话缓存 GiB」；DeepSeek 删除与视觉常驻重复的「视觉懒加载」。

## 二、高级参数开关

- 运行参数页右上角新增「**高级参数**」开关（与 BasaltDeck 风格一致），并显示「常用 N 项 · 高级 M 项」。
- **关闭（默认）**：只显示当前家族的常用参数；**打开**：显示该家族全部参数。
- 开关状态保存在 `settings.json` 的 `show_adv`，下次打开保持。
- 参数按分组显示（基础 / 上下文·KV / 显存·内存 / 草稿·投机 / 视觉 / 多卡·分层 / 服务·接口 / 思考·采样 / 缓存·性能 / 工具 MCP），全部参数保留鼠标悬浮底部完整提示。

## 三、默认 `auto` 与写入 / 恢复规则

- 未填写参数不再留空或显示「默认」，统一显示 `auto`；**逻辑上 `auto` 与留空等价**，都表示自动 / 沿用引擎或模板默认，不写进 run config。
- 高级参数留空或选 `auto` = 沿用官方模板；填写后按类型写入 `args`、`user_args`、顶层配置键、`vision.max_tokens/min_tokens`、`sampling.*`、`mcp.*` 或 Hy4 `env`。
- 草稿/投机类（`--draft-conf`、`--spec-min-p` 等）同时写入 `user_args`，避免 Terminal 启动时被默认策略覆盖。
- 输入 `auto` 或清空已填项会撤掉启动器写入的 flag / 配置键 / env 值，恢复模板默认；从未填写过的项不改动模板原有内容（如 DeepSeek 模板自带的 `sampling` 默认保持）。
- `prefill`、`drafting`、`expert_cache`、`dspark` 本身接受 `auto` 字面值，按 `auto` 写入。
- 从模板反解 profile 时同步回显这些高级项。

## 四、验证

- 四大家族构建/清空/回显断言全过；Qwen4 两套现有 profile 回归不变；全参数设为 `auto` 不产生多余参数。
- Terminal 0.2.48 `serve --profile <配置> --plan --output json` 验证通过（DFlash2 `--spec 6 --draft-conf 0.35`；高级配置下 `--draft-conf 0.5`、`--vram-elastic --vram-segment-mib 512`、`--prompt-cache-spread` 等进入 engine_argv）。
- GUI 冒烟：Qwen4 常用 19 项 · 高级 45 项（共 64 项）；高级开关打开显示全部并保存 `show_adv`；未填参数显示 `auto`。
- exe 重建（18,803,182 B，两份 exe 一致，sha256 `e2a7aaf1…`），`--selftest` 返回 2.2.0-portable。

## 五、升级说明

- 直接替换 `StrataDeck.exe` / `StrataDeck_Portable.exe` 和 `strata_launcher.py` 即可；已有 `profiles.json` / `settings.json` 无需迁移（原有配置默认值不变）。
- **v2.2.0 发布包（GitHub Release v2.2.0）**：`StrataDeck-2.2.0-portable-full-win64.zip`（约 1.2 GB，仅 CUDA 13 的 q4_lite 0.1.100 + DFlash2）、`StrataDeck-2.2.0-terminal-init-win64.zip`（约 494 MB，Terminal + Control + DFlash2，按需安装引擎）、`StrataDeck-2.2.0-launcher-only.zip`（约 18 MB）、`strata-deck-v2.2.0-source.zip`（约 2.4 MB）；均为脱敏版，不含内部会话记录/AI 交接清单。
