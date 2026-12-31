# Strata 启动器 AI 交接单

- 交接时间：2026-12-11
- 启动器：exe 1.6.7-portable；源码 5265 行（2026-12-11 修订，已重打包）
- 源码：`<安装目录>`（5265 行）
- 目标：让下一个 AI 在不读全部聊天记录的情况下，能继续维护、复现或重构

## 1. 先读什么

按顺序：

1. `开发文档.md`：0/2/4/5/7/9/14/15
2. `开发要求说明书.md`：需求/验收基线
3. `会话开发记录.md`：历史决策与踩坑
3. `源码归档/文档/FUNCTION_MAP.md`：函数与行号
4. `源码归档/文档/VERSION_INDEX.md`：版本/hash
5. `源码归档/DIFF_v1.3.9_to_v1.4.1.diff`：最近改动

## 2. 当前运行环境

```text
启动器目录   <本地路径>
Strata 程序  <Strata 目录>（strata 0.2.29，Python 3.11.9）
组件目录     <用户目录>\AppData\Local\Strata\components
模型根目录   <模型目录>
引擎         q4_lite 0.1.77（0.1.75.1 保留）
Control      0.1.78
当前模型     未运行，components 为空
参数         —（引擎未安装）
MTP          未运行
```

这些是快照；以 `settings.json`、`profiles.json`、engine log 为准。

## 3. 三条红线

1. 改配置/源码前，按开发文档 14.2 完整备份到 `<测试目录>`。
2. 不要在 worker 线程改 Tk；统一 `log_q`。
3. 不要删除 `<Strata 目录>`、`terminal\.venv`、`components`。

## 4. 最小可运行命令

```text
cd <本地路径>
.\StrataLauncher.exe --selftest

cd <Strata 目录>
.venv\Scripts\python.exe strata.py update --check
.venv\Scripts\python.exe strata.py components engines --output human

curl http://127.0.0.1:8080/v1/models
```

## 5. 代码关键点

- `BASE`：frozen 时用 exe 目录；有 legacy `<Strata 目录>` 回退。
- `build_run_config()`：模板 + paths + params → `run\<profile>.json`。
- `resident_headroom` 非空 → `memory_guard:false`（关闭 Terminal 0.2.29 的 7 GiB guard）。
- Qwen4 MTP 用 run config `qwen4_mtp` / `qwen4_mtp_mode`，不是 `--mtp`。
- PLE/engram：`builtin` 与 `q8_0` 都传 `--ple-gguf`；`--no-ple` 仅诊断。
- 更新复选：引擎 / Control / Terminal；映射见开发文档 7.5。
- Strata 安装：本地 zip 校验 `bin/strata.cmd`、`python/python.exe`、`strata.py`、`setup.py`。
- 2026-12-10：安装 Qwen4 且 profile `drafting=mtp` 时，启动器给 setup 追加 `--mtp on`；否则先下载再安装会 defer MTP。
- 2026-12-10：第三方安装追加 `--prepared-beside-files`，prepared 写进模型自己的目录，避免 AD 覆盖 UD；未改 setup.py。
- 2026-12-10 上午：`<Strata 目录>\strata_control\qwen4_family.py` 更新了官方模型 pin（HF/GGUF revision、shard1/MTP 哈希）；这是 Terminal 源码，更新 Terminal 后可能被覆盖。备份在 `<测试目录>`。
- 2026-12-10 18:30：两个便携版同步到 1.6.5-portable；源码保留便携版相对路径逻辑，qwen4_family pin 已同步，exe 重打包并 --selftest 通过。

## 6. 已知问题

- 31 GB 内存 + 262144 + Q8_0：arena 需要 16.25–17.35 GiB，常不足；回退 RAM copy。
- 当前 UD 106 tok/s；历史 120–134 是 131072 + arena。
- AD 当前约 40–70；旧引擎单独回滚不能解决 arena 不足。
- Terminal-only 更新只 `git pull` + pip，不跑完整 `setup --update`。
- profiles 全是绝对路径，换机/换盘要逐项改。
- 两个便携版的 profiles/settings 已改为便携版 `runtime` 路径；模型文件未复制，未复制前 MTP 会关闭。
- 2026-12-10 18:54：便携版目录改名到 v1.6.5 后，profiles 再次统一到 v1.6.5 根路径；两份说明已补充功能实现/源码结构。
- 2026-12-10 19:10：两个便携版新增 `源码\` 目录（仅启动器源码/文档/DIFF，约 480 KB，不含引擎和 Terminal）。
- 1.4.0 源码未保存，1.3.9/1.4.1 有归档。

## 7. 修改后必须做

```text
python -m py_compile strata_launcher.py
pyinstaller --clean StrataLauncher.spec
StrataLauncher.exe --selftest
```

测试放 `<本地路径>`，不要污染生产目录；更新前备份到 `<测试目录>`。
- 2026-12-11 1.6.6：默认窗口 1120x920（修复复选框被切）、状态区与按钮同基线、footer 仓库链接、签名 yzwyo。
- 2026-12-11：模板 JSON 缺失时模板框留空 + 红字提示，启动不再暗地生成；「默认目录」改用便携版 `runtime\...`；草稿器标签去掉“可留空自动”，DFlash2 自动推断。
- 2026-12-11 1.6.7：profiles/settings 的 BASE 内路径改存相对路径，目录改名无需手改配置；外置盘模型仍为绝对路径。
- 2026-12-11 r3：修 engram 扫描根、dflash2 无 pack、重名 profile、_monitor 卡死、模板相对路径、engram 静默回落；关窗后 after 闸门。
