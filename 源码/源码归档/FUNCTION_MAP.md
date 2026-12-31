# 当前源码函数地图（strata_launcher.py，v1.6.8）

源码行数：5369

> 由源码自动生成（2026-12-11）。

| 行号 | 作用域 | 函数 | 说明 |
|---:|---|---|---|
| 42 | 模块 | `VERSION` | `1.6.6-portable` |
| 43 | 模块 | `SIGNATURE` | `yzwyo` |
| 44 | 模块 | `REPO_URL` | `https://github.com/yzwyo`，footer 居中显示 |
| 66 | 模块 | `resolve_path` |  |
| 75 | 模块 | `to_portable` |  |
| 93 | 模块 | `from_portable` |  |
| 112 | 模块 | `profile_to_portable` |  |
| 122 | 模块 | `profile_to_local` |  |
| 132 | 模块 | `_appdata_strata` |  |
| 136 | 模块 | `default_strata_root_dir` | 便携版有 `runtime\strata` 时返回它，否则 `%LOCALAPPDATA%\Strata`。 |
| 143 | 模块 | `default_components_ui_dir` | 便携版有 `runtime\components` 时返回它，否则 `DEFAULT_COMPONENTS_DIR`。 |
| 150 | 模块 | `default_models_ui_dir` | 便携版有 `runtime\models` 时返回它，否则 `DEFAULT_MODELS_ROOT`。 |
| 300 | 模块 | `TPL_MISSING_HINT` | 模板丢失时模板输入框下方的红字文案。 |
| 342 | 模块 | `find_strata_vision_exe` | 定位视觉读取器 strata-vision.exe，找不到返回 None。 |
| 362 | 模块 | `strip_vision_flags` |  |
| 376 | 模块 | `_walk_engram` |  |
| 401 | 模块 | `mtp_ready` |  |
| 412 | 模块 | `scan_engram_candidates` |  |
| 489 | 模块 | `load_settings` |  |
| 498 | 模块 | `save_settings` |  |
| 506 | 模块 | `load_profiles` |  |
| 517 | 模块 | `save_profiles` |  |
| 524 | 模块 | `load_state` |  |
| 533 | 模块 | `save_state` |  |
| 540 | 模块 | `clear_state` |  |
| 547 | 模块 | `set_flag` | 在 args 里设置 flag 的值；已有则改值，没有则追加（含 flag 位于末尾的情况）。 |
| 560 | 模块 | `fmt_ctx` |  |
| 573 | 模块 | `parse_ctx` |  |
| 587 | 模块 | `human_size` |  |
| 599 | 模块 | `version_key` |  |
| 604 | 模块 | `network_word` |  |
| 615 | 模块 | `pid_alive` |  |
| 642 | 模块 | `port_open` |  |
| 658 | 模块 | `http_get` | 本机 HTTP 探测（绕过系统代理）。返回 (body_text, json_or_none, status)；失败返回 (None, None, None)。 |
| 676 | 模块 | `find_pid_on_port` |  |
| 705 | 模块 | `kill_tree` |  |
| 720 | 模块 | `UA_DEFAULT` |  |
| 721 | 模块 | `UA_BROWSER` |  |
| 725 | 模块 | `ua_for` |  |
| 729 | 模块 | `http_download` | 支持断点续传的单文件下载（官方地址直连；.part 完成后改名）。 |
| 792 | class | `DownloadCancelled` |  |
| 796 | 模块 | `_probe_remote` | 返回 (总字节数或 None, 是否支持 Range)。 |
| 815 | 模块 | `concurrent_download` | 多线程分段并发下载（Range 请求，断点续传，每段独立续传偏移）。 |
| 877 | 模块 | `save_meta` |  |
| 889 | 模块 | `report` |  |
| 894 | 模块 | `worker` |  |
| 971 | 模块 | `_probe_or_cancel` |  |
| 975 | 模块 | `work` |  |
| 997 | 模块 | `parallel_download_files` | 多个文件并发下载；每个文件内部再分段并发。items = [(url, dest)]。 |
| 1018 | 模块 | `report` |  |
| 1023 | 模块 | `one` |  |
| 1058 | 模块 | `stream_cmd` | 运行外部命令并逐行回调；取消时立刻结束进程树（不等待下一行输出）。 |
| 1081 | 模块 | `reader` |  |
| 1127 | class | `LogTailer` | 轮询日志文件增量，解码后放入 UI 队列（关闭启动器后文件仍由子进程写入）。 |
| 1130 | LogTailer | `__init__` |  |
| 1139 | LogTailer | `stop` |  |
| 1142 | LogTailer | `run` |  |
| 1179 | 模块 | `build_run_config` |  |
| 1297 | 模块 | `make_base_template` |  |
| 1330 | 模块 | `extract_flag` |  |
| 1337 | 模块 | `profile_from_config` | 把引擎生成的 run config 反解成启动器 profile（与「模型与地址」字段一一对应）。 |
| 1423 | class | `StrataLauncher` |  |
| 1424 | StrataLauncher | `__init__` |  |
| 1529 | StrataLauncher | `_fonts` |  |
| 1539 | StrataLauncher | `_build_ui` |  |
| 1659 | StrataLauncher | `_entry` |  |
| 1665 | StrataLauncher | `_ghost_btn` |  |
| 1671 | StrataLauncher | `_browse_btn` |  |
| 1679 | StrataLauncher | `_build_tab_paths` |  |
| 1776 | StrataLauncher | `_build_tab_params` |  |
| 1833 | StrataLauncher | `_build_tab_engine` |  |
| 1992 | StrataLauncher | `_build_tab_models` |  |
| 2165 | StrataLauncher | `_on_tab_changed` |  |
| 2173 | StrataLauncher | `_on_theme_seg` |  |
| 2176 | StrataLauncher | `_apply_theme` |  |
| 2241 | StrataLauncher | `_set_idle` |  |
| 2251 | StrataLauncher | `_refresh_profile_list` |  |
| 2261 | StrataLauncher | `_refresh_engram_candidates` |  |
| 2273 | StrataLauncher | `_selected_index` |  |
| 2280 | StrataLauncher | `_load_selected` |  |
| 2307 | StrataLauncher | `_collect` |  |
| 2343 | StrataLauncher | `_new_profile` |  |
| 2361 | StrataLauncher | `_del_profile` |  |
| 2372 | StrataLauncher | `_set_tpl_hint` | 显示/隐藏模板红字提示。 |
| 2383 | StrataLauncher | `_browse_config` |  |
| 2391 | StrataLauncher | `_browse_path` |  |
| 2403 | StrataLauncher | `_python_exe` |  |
| 2413 | StrataLauncher | `_start` |  |
| 2541 | StrataLauncher | `_start_tailer` |  |
| 2547 | StrataLauncher | `_restore_runtime` | 启动器重开后：根据状态文件 + 端口探测接管仍在运行的服务，并续读日志。 |
| 2601 | StrataLauncher | `_monitor` |  |
| 2653 | StrataLauncher | `_mark_ready` |  |
| 2663 | StrataLauncher | `_stop` |  |
| 2702 | StrataLauncher | `_set_running` |  |
| 2724 | StrataLauncher | `_drain_log` |  |
| 2810 | StrataLauncher | `_append` |  |
| 2826 | StrataLauncher | `_clear_log` |  |
| 2833 | StrataLauncher | `_safe` |  |
| 2836 | StrataLauncher | `_persist_strata_dir` |  |
| 2855 | StrataLauncher | `_template_target` | 模板落点：config 目录存在就原地；否则当前 terminal + 模型包目录名，重名追加 1/2/3。 |
| 2875 | StrataLauncher | `_sync_template` | 按 profile 生成/刷新模板（先 .bak），并写入当前 cwd。 |
| 2894 | StrataLauncher | `_save` |  |
| 2919 | StrataLauncher | `_on_close` |  |
| 2939 | StrataLauncher | `_cli_env` |  |
| 2948 | StrataLauncher | `_strata_py` |  |
| 2951 | StrataLauncher | `_setup_py` |  |
| 2954 | StrataLauncher | `_components_arg` |  |
| 2960 | StrataLauncher | `_engine_probe_worker` |  |
| 2986 | StrataLauncher | `_apply_engine_probe` |  |
| 3011 | StrataLauncher | `_update_engine_labels` |  |
| 3028 | StrataLauncher | `_refresh_update_choices` |  |
| 3069 | StrataLauncher | `_refresh_update_button` |  |
| 3080 | StrataLauncher | `_refresh_uninstall_button` |  |
| 3088 | StrataLauncher | `_uninstall_selected_components` |  |
| 3120 | StrataLauncher | `_uninstall_components_worker` |  |
| 3153 | StrataLauncher | `_install_selected_updates` |  |
| 3191 | StrataLauncher | `_install_q4_lite_in_worker` | 在“更新/安装选中项”线程里同步安装 q4_lite，供单选和混选共用。 |
| 3226 | StrataLauncher | `_selected_update_worker` |  |
| 3306 | StrataLauncher | `_start_engine_check` |  |
| 3314 | StrataLauncher | `_startup_engine_check` |  |
| 3319 | StrataLauncher | `_engine_check_worker` |  |
| 3371 | StrataLauncher | `_reach_official_repo` | 轻量连通性检查（遵循系统代理）。失败最多重连 3 次。 |
| 3387 | StrataLauncher | `_parse_update_payload` |  |
| 3483 | StrataLauncher | `_terminal_version` |  |
| 3497 | StrataLauncher | `_terminal_update_choice` |  |
| 3512 | StrataLauncher | `_apply_engine_update` |  |
| 3529 | StrataLauncher | `_install_engine_update` |  |
| 3549 | StrataLauncher | `_engine_update_worker` |  |
| 3577 | StrataLauncher | `_maybe_restart_after_update` |  |
| 3581 | StrataLauncher | `_set_busy` |  |
| 3663 | StrataLauncher | `_cancel_operation` |  |
| 3710 | StrataLauncher | `_start_cleanup_tracking` |  |
| 3718 | StrataLauncher | `_cleanup_cancelled` |  |
| 3773 | StrataLauncher | `_pause_operation` |  |
| 3791 | StrataLauncher | `_resume_operation` |  |
| 3811 | StrataLauncher | `_reset_pause_ui` |  |
| 3821 | StrataLauncher | `_pbar_for` |  |
| 3825 | StrataLauncher | `_set_pbar` |  |
| 3846 | StrataLauncher | `_reset_components_dir` |  |
| 3854 | StrataLauncher | `_sync_component_dir_from_ui` |  |
| 3859 | StrataLauncher | `_pick_engine_package` |  |
| 3871 | StrataLauncher | `_install_engine_package` |  |
| 3889 | StrataLauncher | `_install_engine_package_worker` |  |
| 3917 | StrataLauncher | `_clean_downloads` |  |
| 3937 | StrataLauncher | `_clean_cancelled_update_artifacts` | 取消更新时清掉本次下载缓存和空目录；暂停时不要调用。 |
| 3970 | StrataLauncher | `_detect_terminal` |  |
| 3984 | StrataLauncher | `_adopt_strata_dir` |  |
| 3991 | StrataLauncher | `_pick_strata_archive` |  |
| 4019 | StrataLauncher | `_strata_archive_worker` |  |
| 4077 | StrataLauncher | `_download_strata_installer` |  |
| 4095 | StrataLauncher | `_strata_installer_worker` |  |
| 4162 | StrataLauncher | `_download_engine_from_repo` |  |
| 4184 | StrataLauncher | `_download_engine_worker` |  |
| 4300 | StrataLauncher | `_fetch_feed` |  |
| 4315 | StrataLauncher | `_pick_feed_entry` |  |
| 4344 | StrataLauncher | `_current_model_type` |  |
| 4348 | StrataLauncher | `_current_version_meta` |  |
| 4357 | StrataLauncher | `_official_folder` |  |
| 4361 | StrataLauncher | `_scan_download_dirs` |  |
| 4380 | StrataLauncher | `_dir_has_model` |  |
| 4391 | StrataLauncher | `_profile_has_model_files` | 只有 profile 指向的 pack/native 实际存在，才算模型已安装；配置文件名/模板不算。 |
| 4404 | StrataLauncher | `_version_installed` |  |
| 4422 | StrataLauncher | `_version_downloaded` |  |
| 4433 | StrataLauncher | `_version_state` |  |
| 4440 | StrataLauncher | `_rebuild_versions` |  |
| 4469 | StrataLauncher | `_on_version_change` |  |
| 4479 | StrataLauncher | `_update_model_status` |  |
| 4485 | StrataLauncher | `_download_official_model` |  |
| 4488 | StrataLauncher | `_install_selected_model` |  |
| 4519 | StrataLauncher | `_quick_feed_reachable` |  |
| 4528 | StrataLauncher | `_shape_engine_ready` |  |
| 4538 | StrataLauncher | `_q4_lite_version` |  |
| 4549 | StrataLauncher | `_control_installed` |  |
| 4556 | StrataLauncher | `_main_engine_version` |  |
| 4567 | StrataLauncher | `_main_engine_ready` |  |
| 4575 | StrataLauncher | `_engine_ready_for_family` |  |
| 4582 | StrataLauncher | `_run_official_setup` |  |
| 4653 | StrataLauncher | `_qwen4_strata_items` | Compact / Balanced / Ultra 是 .strata 构建：主文件 + PLE + MTP（+ 视觉）。 |
| 4704 | StrataLauncher | `_qwen4_direct_items` | 用官方 qwen4_family 的固定 revision/路径生成直链（与官方应用相同的 ?download=true 地址）。 |
| 4746 | StrataLauncher | `_main_direct_items` |  |
| 4762 | StrataLauncher | `_direct_items` |  |
| 4767 | StrataLauncher | `_direct_official_worker` |  |
| 4890 | StrataLauncher | `_official_model_worker` |  |
| 4967 | StrataLauncher | `_download_third_party` |  |
| 4996 | StrataLauncher | `_third_party_worker` |  |
| 5045 | StrataLauncher | `_expand_urls` | 直接文件地址原样使用；Hugging Face 仓库页地址展开为该仓库的 GGUF 文件官方地址。 |
| 5073 | StrataLauncher | `_dir_has_model_direct` |  |
| 5079 | StrataLauncher | `_scan_models_in` |  |
| 5108 | StrataLauncher | `_open_model_picker` |  |
| 5142 | StrataLauncher | `_infer_third_party_family_model` |  |
| 5154 | StrataLauncher | `_install_third_party` |  |
| 5208 | StrataLauncher | `_third_party_install_worker` |  |
| 5256 | StrataLauncher | `_find_recent_config` |  |
| 5278 | StrataLauncher | `_finish_model_install` |  |
| 5328 | 模块 | `main` |  |
| 5336 | 模块 | `selftest` |  |


## v2.0.0 新增 / 重写函数（行号以 strata_launcher_v2.0.0_20270101.py 为准，可用 grep 定位）

**家族化核心**
- `_family_of_cfg(cfg)` / `profile_family(profile)` / `family_param_defs(family)` / `family_path_defs(family)` / `family_display(family)`：家族判定与参数/路径表分发（qwen4 / hy4 / dsv41 / main）
- `PARAMS_HY4` / `PARAMS_DSV41` / `PARAMS_MAIN` / `PARAM_SETS`：各家族参数表（main 独立：port/max_context/prefill/kv）
- `PATHS_HY4` / `PATHS_DSV41` / `PATHS_MAIN` / `PATH_SETS`：各家族路径字段
- `build_run_config()`：按模板家族分支；Qwen4 走原逻辑 + user_args 管理，非 Qwen4 走 `_build_run_config_other`
- `_build_run_config_other()`：非 Qwen4 只覆盖本家族参数/路径；path_flags 按家族写回；companion config 键双写（dsv41_engram/dsv41_dspark/dsv41_mmproj/hy4_engram）
- `_apply_flag_with_user(args, user_args, flag, value)`：写 args 同时同步模板 user_args（防 serve merge 回退旧值）
- `_list_remove_flag(items, flag)`：去 flag 及其值
- `profile_from_config()` / `_profile_from_config_other()`：反解（非 Qwen4 读 --pack/--native|--model/--engram/--dspark-gguf/--mmproj + config 键）

**家族化 UI**
- `_build_tab_params()` + `_render_params_for_family(family)`：运行参数页按家族重建（combo_edit 可编辑下拉）
- `_build_tab_paths()` + `_render_paths_for_family(family)`：模型与地址页按家族重建
- `_load_selected()` / `_collect()`：按家族重建与合并（隐藏字段保留）

**多引擎 / 新建**
- `SHAPE_CHECK_KEYS`：引擎页 q4_lite / hy4 / dsv41 复选键
- `_install_shape_in_worker(shape, cancel)`：按 shape 从官方 feed 安装/更新（替代 q4_lite 专用版）
- `_shape_engine_version(shape)` / `_shape_engine_ready(family)`：shape 引擎版本与就绪（`shapes/<shape>/engine/<版本>` 存在）
- `_engine_label_for_family(family)`：按家族给引擎名
- `_ask_new_family()`：「新建」家族选择对话框（CTkToplevel 四选）
- `OFFICIAL_BLANK_TEMPLATES`：hy4 / dsv41 / main 官方骨架模板（exe 用 component: 引用，args 预置必填 flag 占位）
- `_unique_profile_name(base)`：新档案命名去重
- `_new_profile()`：按家族生成（Qwen4 空白 / 其余骨架 + 引擎缺失提示不阻止）
- `_start()` 启动前校验：非 qwen4 必填路径为空阻止（hy4: native+pack+tokenizer；dsv41/main: native+tokenizer）+ 存在性警告

**2.0.0 收尾新增函数（2027-01-01）**
- `detect_gpu_env()`：实测显卡检测（nvidia-smi 读显卡名/驱动/计算能力，驱动 ≥580 → cuda13、≥525 → cuda12；回落 WMI 显卡名判断 AMD→hip / Intel→sycl）
- `_pick_feed_entry_for_env(entries, env)`：按实测环境选包（不强制偏向 cuda13）
- `_effective_gpu_env(refresh=False)`：实测优先，检测不出回落 engine_reported（带缓存）
- `_env_repair()` / `_env_repair_worker(env)`：引擎页「环境修复（换显卡后重装引擎）」按钮与重装流程（q4_lite 必装 + 已装 hy4/dsv41/主引擎）
- `_ask_new_family()`：「新建」家族选择对话框（CTkToplevel，四选）
- `_unique_profile_name(base)`：新档案命名去重（新模型 2/3/…）
