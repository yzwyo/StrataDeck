# StrataDeck v2.1.0 更新说明

**版本号**：`2.1.0-portable`（exe 资源 `2.1.0.0`，UA `StrataDeck/2.1.0`），基于 v2.0.0。

## 一、自选模型按模型类别分流到各引擎安装

「模型下载」页第三方/自选区域新增「**模型类别**」下拉（在「安装自选模型」按钮左侧）：

- `Qwen4-35B-A3B（q4_lite 引擎）`
- `Hy4.1-Flash（hy4 引擎）`
- `DeepSeek-V4.1-Flash-1214（dsv41 引擎）`
- `Qwen3.8-Flash-Next / Qwen3.6-35B-A3B（主引擎）`

点击「安装自选模型」时先检查所选类别对应的引擎是否已安装：**未安装会弹出「缺少对应引擎」并给出引擎下载页安装指引，不会继续选文件或调用 setup**；已安装才进入该引擎家族的官方安装流程。

各分支：

- **Qwen4-35B-A3B**：选分片一 `*-00001-of-0000N.gguf`（选到分片二/其他文件会提示重选）；同目录按 `-00002-of-0000N` 找分片二，多个分片二按官方共享 PLE 表偏好选（Q2–Q4→`UD-Q4_K_XL` 表 / Q5→`UD-Q5_K_XL` 表 / Q6·Q8→`UD-Q6_K_XL` 表），再按官方表字节数/同 stem/标签排序；调用 `setup.py --family qwen4-35b-a3b --gguf-dir … --gguf-file shard1/shard2/mmproj --custom-label …`。
- **Hy4.1-Flash**：两分片构建（IQ2_CH / IQ2_AH / Q4_K_M / IQ2_M / IQ3_XXS / IQ3_S / IQ4_XS）选分片一 `Hy4.1-flash-<构建>-00001-of-00002.gguf`，要求同目录有官方名分片二 `Hy4.1-flash-<构建>-00002-of-00002.gguf`（各量化分片二字节相同，改名即可）；GSQ-RCO 单文件构建选 `Hy4.1-flash-GSQ-RCO-<构建>.gguf`，要求同目录有共享 Engram 表（`Hy4.1-flash-Engram-BF16.gguf` / `-IQ4_NL.gguf` / `ngram.gguf`）；可选 `mmproj-Hy4.1-flash-*.gguf` 与 DFly2.1 草稿器自动识别；调用 `--family hy4-flash --model <构建> --gguf-dir <目录> --custom-label …`。
- **DeepSeek-V4.1-Flash-1214**：选分片一 `DeepSeek-V4.1-Flash-1214-GSQ-RCO-<IQ1_S|IQ1_M|IQ2_XXS>-00001-of-00005.gguf`，要求同目录 5 个官方原名分片齐全；自动识别 Engram 表（IQ4_NL / Q8_0 / 官方 safetensors）、DSpark-3 草稿器（`dspark*`）、视觉（`mmproj*`）并在确认框列出；调用 `--family deepseek41 --model <构建> --gguf-dir <目录>`（官方不支持 deepseek41 的 `--custom-label`，故不传）。
- **主引擎**：Qwen3.8-Flash-Next Unsloth 分片（UD-IQ1_M … UD-Q6_K_XL / Q8_0）或 GSQ-RCO 分片（Q2_0 / IQ2_XS / IQ3_XXS / IQ3_S）选分片一，要求同主干全部分片齐全；Qwen3.6-35B-A3B 单文件（UD-Q4_K_XL / UD-Q6_K_XL / Q8_0）；可选视觉 `mmproj-Qwen3.8-Flash-Next-BF16.gguf` / `mmproj-F16.gguf`；调用 `--family unsloth|qwen|qwen36 --model <构建> --gguf-dir <分片一/单文件> --custom-label …`。

确认框会列出模型类别、官方 family/model、文件清单与伴随文件；安装完成后自动从生成的 run 配置反解 profile，并切换到该模型家族的路径/参数页。

## 二、v2.0.0 收尾修复（一并包含在 2.1.0）

- **模型下载状态误判**：`Qwen3.8-Flash-Next` 不再被 Qwen4 的 `UD-IQ4_XS` 目录误显示「已下载」；按当前模型类型官方目录匹配（Qwen3.8 → `unsloth-<版本>`、Qwen3.6 → `qwen36-<版本>`）并修复 Qwen3.8「已安装」识别。
- **运行参数补全 + 随模型切换**：Hy4.1 6 项（端口/最大上下文/KV 量化/KV 常驻/视觉设备/推理强度）、DeepSeek-V4.1 6 项（端口/最大上下文/并发请求数/视觉设备/DSpark-3 草稿器/推理强度）、主引擎 5 项（端口/最大上下文/预填充/KV fp32/fp16/fp8/fp4/并发请求数）；Qwen4 维持 18 项。
- **参数悬浮提示**：鼠标悬浮参数项时窗口底部显示「官方默认/常用：… 说明」浮窗。
- **自选模型分片误报**：Qwen4 UD 共享 Engram（分片二文件名与分片一量化名不同）不再误报不匹配；改为分片一起步 + 同目录按 `-0000N-of-0000N` 查找分片二 + PLE 偏好选择。
- 最小提示：Hy4/DeepSeek 自选安装要求官方文件名布局（官方 setup 自身按文件名/固定哈希校验）；缺伴随文件时确认框会标注哪些功能会关闭。

## 三、升级说明

- 已有 `profiles.json` / `settings.json` 不做迁移；v2.1.0 为启动器程序与源码更新，直接替换 `StrataDeck.exe` / `strata_launcher.py` 即可。
- 新装模型前请确认对应引擎已在「引擎下载」页安装（q4_lite / hy4 / dsv41 / 主引擎）。
- 发布附件（portable-full / terminal-init / launcher-only / source）尚未针对 2.1.0 重新打包，当前 GitHub Release 附件仍为 v2.0.0；仓库内的 `strata_launcher.py`、`version_info.txt`、`StrataDeck.spec` 已是 v2.1.0。
