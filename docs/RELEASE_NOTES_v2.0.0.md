# StrataDeck v2.0.0 发布说明

> 版本号：`2.0.0-portable`（exe 资源 `2.0.0.0`，UA `StrataDeck/2.0.0`）
> 适配：Strata 0.2.48（q4_lite / Control 0.1.100、Terminal v0.2.48、feed seq 174）
> 包含 v1.8.3 的全部改动，并新增模型与地址页家族切换、多引擎并存与灵活切换。
> 现有 Qwen4 配置（默认参数、DFlash2/MTP、内置 engram 等）行为不变。

## 一、多引擎并存与灵活切换

- `q4_lite`（Qwen4-35B-A3B）、`hy4`（Hy4.1-Flash）、`dsv41`（DeepSeek-V4.1-Flash-1214）、主引擎（Qwen3.8/3.6）各自独立安装到 `runtime/components/shapes/<shape>/engine/<版本>` 与 `runtime/components/engine/`，**可同时存在，无需卸载重装**。
- 引擎页新增 `hy4` / `dsv41` 复选框与下拉，走官方签名 feed 安装/更新/卸载，顶部状态同时列出已装模型引擎。
- 每个模型档案模板的 `exe` 指向自己的 `component:strata-*`，**切换上方模型即自动切换引擎与参数表**。
- 引擎就绪判定收紧为 `shapes/<shape>/engine/<版本目录>` 存在，避免空目录误判为已装。
- 官方 `setup.py` 的 `--models-dir` 语义修正：Hy4.1 / DeepSeek 传模型保存根目录（setup 会再拼 `<family>`），避免双层嵌套。

## 二、参数菜单与模型与地址页随模型家族切换

- 档案记录 `family`（`qwen4` / `hy4` / `dsv41` / `main`），切换模型时两页自动重建：
  - **Qwen4-35B-A3B**：运行参数 18 项、路径 9 项（含「获取 DFlash2」「扫描 engram 表」）；
  - **Hy4.1-Flash**：运行参数 3 项（端口、最大上下文 `--context`、KV 量化）；路径 6 项（主权重 `--native`、模型包 `--pack`、共享 Engram `--engram`、视觉 `--vision-shard`、DFly2.1 草稿器 `--draft-model`、分词器）；
  - **DeepSeek-V4.1-Flash-1214**：运行参数 2 项（端口、最大上下文 `--max-context`）；路径 5 项（主权重 `--model`、Engram、视觉 `--mmproj`、DSpark-3 `--dspark-gguf`、分词器）；
  - **主引擎**：native / ple / mmproj / mtp / tokenizer。
- 非 Qwen 模板只覆盖本家族参数，不写任何 Qwen4 专用键；切换家族时隐藏字段（路径与参数）原样保留，不会丢失。
- 路径改动按家族写回对应引擎参数；可选件只在模板已有该 flag 时替换，并同步官方 config 键（`dsv41_engram` / `dsv41_dspark` / `dsv41_mmproj` / `hy4_engram`）。

## 三、Qwen4 运行参数 5 项改动

1. **预填充长度**：改为可编辑下拉（`auto / 2048 / 4096 / 8192 / 16384`，可手输自定义值）。`auto` 只写 `--prefill auto`；数字同时写 `args` 与 `user_args`，Terminal 0.2.47+ 不再把 4096 自动改写成 auto。非法手输（非数字或 0）兜底为 `auto`。
2. **DFlash2 草稿深度**：`--spec N` 写入 `user_args`，填 8 即真传 8（此前写在 `args` 里会被 Terminal 按显卡默认窗口覆盖）。MTP / off 模式会清掉 `user_args` 中的 `--spec`，MTP 深度仍走 `qwen4_mtp_spec`。
3. **视觉**：选项 `off / on（GPU 动态）/ on（CPU）`。`on（GPU 动态）` 写 `vision.gpu=true` 触发 0.2.48 弹性 GPU 视觉；旧配置的 `on` 仍按 CPU 读图，行为不变；`vision.max_tokens` 更新为 1024。
4. **KV 量化**：补全 `int8 / fp16 / fp8 / k8v4 / q4_0 / q8_0`（q8_0 为旧档保留）。
5. **最大上下文**：预设增加 `512K`（32K/64K/128K/256K/512K/1M）。

## 四、模型地址与新增模型入口

- Qwen4 模型下载按 0.2.48 官方清单新增：UD-Q4_K_M、UD-Q2_K_XL、UD-IQ2_XS、GSQ-RCO-Q3_K_XXS / Q3_K / Q3_K_XL / Q4_K_S、GSQ-RCO-Q4_K_S-abliterated（地址仍由官方 `qwen4_family` 运行时解析）。
- 新增 **Tencent Hy4.1-Flash**（7 档：GSQ-RCO-IQ2_XXS / IQ2_S / Q2_K_XL / Q3_K_S、AngelSlim IQ2_CH / IQ2_AH / Q4_K_M）与 **DeepSeek-V4.1-Flash-1214**（GSQ-RCO-IQ1_S / IQ1_M / IQ2_XXS）安装入口，走官方 `setup.py --family hy4-flash|deepseek41`，完成后自动反解生成对应家族档案。
- 硬件提示：Hy4.1-Flash 需 ≥64 GB 内存；DeepSeek-V4.1-Flash-1214 需 ≥64 GB 内存（建议 96–128 GB）与约 208 GB 磁盘。启动器仅提供官方安装入口，不影响 Qwen4 的使用。

## 五、官方模板核验与修复

对照 0.2.48 官方 `hy4_flash.config()` / `setup.py install_dsv41` / `serve/*_kind.py` / `user_args.py` 逐项核验并修复：

1. **user_args 覆盖**：serve 启动时 `user_args.merge` 会用模板 `user_args` 中同 flag 的旧值覆盖 `args`。启动器改动现在同步落到 `user_args` 并更新 `args_written`，避免“改了参数但被旧值覆盖回去”。
2. **config 键双写**：官方模板把 companion 路径同时记在 config 键中，serve 的图片模块读键优先于 args；改路径时 args 与这些键同步更新。
3. **Hy4 KV 语义键**：顶层 `cfg["kv"]` 随 UI 同步 `fp16/int8`；`args` 无 `--kv` 时仅 `int8` 追加 `--kv q8_0`，`fp16` 为引擎默认不凭空加 flag。

## 六、验证

- 官方模板结构回归测试：Qwen4 两套档案生成参数零回归；Hy4.1 / DeepSeek 完整字段模板反解 → 改路径/参数 → 重新生成，全部写回且无 Qwen4 专用键。
- Terminal 0.2.48 `serve --plan` 实测：Qwen4 的 `--prefill 4096` 不再被改写为 auto，DFlash2 `--spec 8` 生效；Hy4 模板旧 `user_args --kv f16` 下改为 int8 后引擎实际收到 `--kv q8_0`，新 engram / draft 路径生效。
- GUI 冒烟：三家族来回切换，路径页与参数页控件分别重建，隐藏字段保留。
- `StrataDeck.exe --selftest` 返回 `2.0.0-portable`。

## 七、升级与回退

1. 停止模型与启动器，备份当前目录（至少含 `strata_launcher.py`、exe、`profiles.json`、`settings.json`、`run/`）。
2. 用本仓库 `strata_launcher.py` 替换包内启动器程序（或按 `StrataDeck.spec` 重建 exe）。
3. 在「引擎下载」页检查更新：按需勾选 `q4_lite` / `hy4` / `dsv41` / `Control`；Terminal 可通过原有更新流程升级。
4. 启动后核对日志：引擎版本与 `--prefill` / `--spec` / 视觉设置符合预期；如出现 `experts via mmap` 而非 `expert arena ... pinned`，多为可用内存不足，先关闭占内存程序再启动。
5. 回退：旧版启动器与旧版引擎目录仍在，恢复备份文件即可；`runtime/components/shapes/<shape>/engine/` 下保留的历史版本目录可继续选用。

## 八、许可与致谢

- 启动器代码：MIT；Strata Terminal / 引擎：MIT（© 2026 Niko1221 and the Strata contributors）。
- 第三方依赖与随包 DFlash2 草稿器（Apache-2.0，含 LICENSE/NOTICE）见 `THIRD_PARTY_NOTICES.md`。
- 本项目与 Strata 官方无隶属关系；主模型权重不随任何附件分发。

## 九、「新建」按模型家族生成官方模板

- 点「新建」先选家族：Qwen4-35B-A3B / Hy4.1-Flash / DeepSeek-V4.1 / 主引擎（Qwen3.6 / 3.8）。
- Qwen4 为空白模板；其余三个按官方 `setup.py` / 官方 `config()` 生成的真实结构生成骨架（exe 为 `component:strata-hy4|strata-dsv41|strata-engine` 引用，args 预置必填项占位），路径在「模型与地址」页填写后自动写回。
- 检测到对应引擎未安装时弹窗提示安装路径，**不影响模板生成与保存**。
- 连续新建自动命名去重（新模型 2/3/…）。
- 启动前新增校验：必填路径（主权重 / 模型包 / 分词器目录）为空会明确阻止并指明缺项（官方 Terminal 对空分词器直接拒绝）；路径指向不存在的文件会警告确认，不再静默失败。
- 主引擎家族参数表独立：端口 / 最大上下文 / 预填充（auto 或数字）/ KV 量化（int8、fp16）。

## 十、「环境修复」按钮与按显卡自动选引擎包

- 引擎页新增「环境修复（换显卡后重装引擎）」：自动检测当前显卡（NVIDIA 走 nvidia-smi 读显卡名 / 驱动 / 计算能力：驱动 ≥580 选 CUDA 13 包，≥525 选 CUDA 12 包；AMD → HIP；Intel → SYCL），确认后按新环境重装 q4_lite 与已安装的 hy4 / dsv41 / 主引擎，模型文件不受影响。
- 「下载并安装所选引擎」与更新流程同步改为按实测显卡选包，不再依赖已装引擎上报的 backend；检测不出时才回落。
- 说明：**portable-full 发布包只随包了 CUDA 13 构建的 q4_lite 引擎**；AMD / Intel / 驱动不支持 CUDA 13 的 NVIDIA 显卡，以及要使用 Hy4.1-Flash / DeepSeek-V4.1 等其他模型家族时，请下载 terminal-init 包，由官方安装流程自动匹配对应版本引擎。

## 十一、默认示例模板名加「（示例）」

- 随包 / 内建的两套默认示例模板改名为 `UD-IQ4_XS（示例）`、`AD-IQ4_XS (Uncensored)（示例）`，新用户不会误把它当成已安装好的真实配置；已有 `profiles.json` 的用户配置不受影响。
- v2.0.0 四个发布包已重新打包（`portable-full` 1.2 GB / `terminal-init` 494 MB / `launcher-only` 18 MB / `source` 0.86 MB），包内 `profiles.json` 与 `settings.json` 同步使用 `UD-IQ4_XS（示例）`。
