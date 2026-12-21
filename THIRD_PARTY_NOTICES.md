# 第三方组件与许可

本仓库（源码仓）只包含启动器源码、图标、文档与截图。

Release 的 `portable-full` 与 `terminal-init` 附件额外包含下列运行时（`terminal-init` 不含引擎 / CUDA 运行库 / Shape 引擎）：

| 组件 | 许可 | 说明 |
|---|---|---|
| Strata Terminal / 引擎 | MIT（© 2026 Niko1221 and the Strata contributors） | https://github.com/Niko1221/Strata ，随包保留 LICENSE |
| **DFlash2 草稿器（Qwen4-35B-A3B）** | **Apache-2.0** | 来源 `RadixArk/Qwen4-35B-A3B-Dflash2`（https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2 ，commit `162f0a55c9d0649a91eaf7d4514df15f6c5c95c8`）；pack 由上游 `model.safetensors` 经 Strata Terminal `drafting fetch` / `tools/dflash2_pack.py` 转换打包。位于 `runtime/models/dflash2/`（约 223 MB），随附 `LICENSE` 原文与 `NOTICE.md`。**仅 `portable-full` 与 `terminal-init` 含**，`launcher-only` / 源码包含不含 |
| Python 3.x | PSF License | `runtime/**/python`，随包保留 LICENSE |
| CustomTkinter 6.0.0 | CC0-1.0 | UI |
| darkdetect 0.8.0 | BSD-3-Clause | 深色探测 |
| NumPy 2.4.6 | BSD-3-Clause | 数值计算 |
| packaging 26.4 | Apache-2.0 / BSD-2 | 版本解析 |
| Pillow 13.0.0 | HPND | 图像 |
| PyInstaller | GPL-2.0-with-exception | 打包工具，例外允许分发产物 |

## NVIDIA CUDA 运行库

`cublas64_13.dll` / `cublasLt64_13.dll` 等由 NVIDIA 提供，不适用开源许可，
再分发受 **NVIDIA CUDA EULA** 限制。

- 源码仓**不含**这些文件
- `portable-full` 附件包含它们，面向个人便利分发；如你不接受该许可，请改用
  `launcher-only` 附件并自行通过 Strata 官方安装流程获取引擎

## 模型权重

- **主模型**（Qwen4-35B-A3B 等）权重不随任何附件分发，遵循各模型许可（Unsloth 量化 GGUF 等）。
- **DFlash2 草稿器**（`runtime/models/dflash2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack` + `draft_vocab.bin`，约 223 MB）
  随 `portable-full` 与 `terminal-init` 分发；上游 `RadixArk/Qwen4-35B-A3B-Dflash2` 采用 **Apache-2.0**，
  包内 `runtime/models/dflash2/LICENSE` 与 `NOTICE.md` 随附；再分发时请保留这两份文件。
