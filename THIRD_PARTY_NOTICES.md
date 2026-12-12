# 第三方组件与许可

本仓库（源码仓）只包含启动器源码、图标、文档与截图。

Release 的 `portable-full` 附件额外包含下列运行时：

| 组件 | 许可 | 说明 |
|---|---|---|
| Strata Terminal / 引擎 | MIT（© 2026 Niko1221 and the Strata contributors） | https://github.com/Niko1221/Strata ，随包保留 LICENSE |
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

不随任何附件分发，遵循各模型许可。
