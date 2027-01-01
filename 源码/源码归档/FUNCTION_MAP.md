# 当前源码函数地图（strata_launcher.py，v2.2.0）

源码行数：8305

> 由源码自动生成（2027-01-01，按 AST 提取模块/类级函数与首行说明）。

| 行号 | 作用域 | 函数 | 说明 |
|---:|---|---|---|
| 42 | 模块 | `_app_dir` | 程序所在目录（打包后是 exe 目录，源码运行时是脚本目录）。 |
| 73 | 模块 | `resolve_path` | settings 里的相对路径按启动器所在目录解析；绝对路径保持原样。 |
| 82 | 模块 | `to_portable` | 存盘用：BASE 目录内的路径转成相对路径（runtime/models/...），BASE 外保持绝对。 |
| 100 | 模块 | `from_portable` | 读盘用：相对路径按 BASE 解析成绝对；已经是绝对的保持原样。 |
| 112 | 模块 | `_path_like` | 像路径的字符串才做相对化：含分隔符、且不是命令行开关。 |
| 117 | 模块 | `to_portable_tree` | 递归：dict/list/str 里的 BASE 内绝对路径转相对，BASE 外与非路径字符串保持原样。 |
| 128 | 模块 | `from_portable_tree` |  |
| 138 | 模块 | `sha256_file` |  |
| 152 | 模块 | `profile_to_portable` |  |
| 164 | 模块 | `profile_to_local` |  |
| 176 | 模块 | `_appdata_strata` |  |
| 180 | 模块 | `default_strata_root_dir` | 「默认目录」用的 Strata 安装根目录：便携版落在自己目录，安装版才落 AppData。 |
| 187 | 模块 | `default_components_ui_dir` | 「默认目录」用的引擎安装目录：便携版 runtime\components，安装版 AppData\components。 |
| 194 | 模块 | `default_models_ui_dir` | 「默认目录」用的模型根目录：便携版 runtime\models，安装版沿用 DEFAULT_MODELS_ROOT。 |
| 431 | 模块 | `_P` |  |
| 436 | 模块 | `_shared_serve_adv` | 各家族共用的服务 / 采样 / 思考 / 工具（MCP）高级参数（顶层 run config 键，官方 serve 读取）。 |
| 860 | 模块 | `param_tip` |  |
| 902 | 模块 | `_family_of_cfg` | 从 run 配置判断模型家族：qwen4（q4_lite）/ hy4（Hy4.1-Flash）/ dsv41（DeepSeek-V4.1）/ main。 |
| 921 | 模块 | `profile_family` |  |
| 935 | 模块 | `family_param_defs` |  |
| 939 | 模块 | `family_display` |  |
| 974 | 模块 | `family_path_defs` |  |
| 978 | 模块 | `detect_gpu_env` | 2.0.1：检测当前显卡环境，决定下载哪个引擎包。 |
| 1043 | 模块 | `find_strata_vision_exe` | 定位视觉读取器 strata-vision.exe，找不到返回 None。 |
| 1073 | 模块 | `strip_vision_flags` |  |
| 1087 | 模块 | `_walk_engram` | 限深、剪枝地找 engram 表与 PLE 分片，避免在 160 GB 模型树上全量 rglob。 |
| 1112 | 模块 | `mtp_ready` | MTP 草稿层是否可用：Q8_0 rt 布局是 dense.bin，BF16 安装出来是 tensors/ 目录。 |
| 1123 | 模块 | `scan_engram_candidates` | 扫描 engram 候选：优先调用方给的 models_root，再叠加旧目录（存在才扫）。 |
| 1200 | 模块 | `load_settings` |  |
| 1209 | 模块 | `save_settings` |  |
| 1217 | 模块 | `load_profiles` |  |
| 1228 | 模块 | `save_profiles` |  |
| 1235 | 模块 | `load_state` |  |
| 1244 | 模块 | `save_state` |  |
| 1251 | 模块 | `clear_state` |  |
| 1258 | 模块 | `set_flag` | 在 args 里设置 flag 的值；已有则改值，没有则追加（含 flag 位于末尾的情况）。 |
| 1271 | 模块 | `fmt_ctx` |  |
| 1284 | 模块 | `parse_ctx` |  |
| 1298 | 模块 | `human_size` |  |
| 1310 | 模块 | `version_key` |  |
| 1315 | 模块 | `network_word` |  |
| 1326 | 模块 | `pid_alive` |  |
| 1353 | 模块 | `port_open` |  |
| 1369 | 模块 | `http_get` | 本机 HTTP 探测（绕过系统代理）。返回 (body_text, json_or_none, status)；失败返回 (None, None, None)。 |
| 1387 | 模块 | `find_pid_on_port` |  |
| 1416 | 模块 | `kill_tree` |  |
| 1436 | 模块 | `ua_for` |  |
| 1440 | 模块 | `_part_real_bytes` | `.part` 的真实已下载字节：有 meta 取分段之和（预分配文件的长度不可信），否则取文件长度。 |
| 1458 | 模块 | `http_download` | 支持断点续传的单文件下载（官方地址直连；.part 完成后改名）。 |
| 1528 | class | `DownloadCancelled` |  |
| 1532 | 模块 | `_probe_remote` | 返回 (总字节数或 None, 是否支持 Range)。 |
| 1551 | 模块 | `concurrent_download` | 多线程分段并发下载（Range 请求，断点续传，每段独立续传偏移）。 |
| 1707 | 模块 | `_probe_or_cancel` | 探测远端大小，但取消信号优先：探测在后台线程里跑，主线程轮询取消。 |
| 1733 | 模块 | `parallel_download_files` | 多个文件并发下载；每个文件内部再分段并发。items = [(url, dest)]。 |
| 1801 | 模块 | `stream_cmd` | 运行外部命令并逐行回调；取消时立刻结束进程树（不等待下一行输出）。 |
| 1870 | class | `LogTailer` | 轮询日志文件增量，解码后放入 UI 队列（关闭启动器后文件仍由子进程写入）。 |
| 1873 | LogTailer | `__init__` |  |
| 1882 | LogTailer | `stop` |  |
| 1885 | LogTailer | `run` |  |
| 1922 | 模块 | `find_dflash2_pack` | 在默认位置查找可用的 DFlash2 .pack（只查本地，不下载）。 |
| 1959 | 模块 | `_list_remove_flag` | 返回去掉 flag（及其值）后的新列表；只用于启动器自己管理的 user_args 标志。 |
| 1971 | 模块 | `_apply_flag_with_user` | 2.0.1：set_flag 写 args 的同时，若模板 user_args 已含该 flag（安装时用户显式选过），同步其值。 |
| 1986 | 模块 | `_is_unset_val` |  |
| 1990 | 模块 | `_to_int` |  |
| 1997 | 模块 | `_to_num` |  |
| 2004 | 模块 | `_strip_bare` |  |
| 2009 | 模块 | `_set_user_flag` | 2.2.0：参数显式写入 args 与 user_args（Terminal 合并 user_args 时保留用户值）。 |
| 2017 | 模块 | `_clear_param` | 2.2.0：参数被清空时，把启动器写入过的值从配置/参数里撤掉（恢复模板默认）。 |
| 2062 | 模块 | `_apply_managed_param` | 2.2.0：按参数定义的 mode 写入 run config / 引擎 args / env。 |
| 2172 | 模块 | `_read_param_from_cfg` | 2.2.0：从 run config / args 反解一个参数值（用于导入模板）；无则返回 None。 |
| 2237 | 模块 | `_read_adv_params` |  |
| 2248 | 模块 | `_build_run_config_other` | 1.8.3：非 Qwen4 家族（hy4 / dsv41 / 主引擎）只覆盖该家族参数表里列出的参数，其余完全沿用模板。 |
| 2399 | 模块 | `build_run_config` |  |
| 2595 | 模块 | `make_base_template` | A new Qwen4 template when no source JSON exists (new profile / deleted template). |
| 2628 | 模块 | `extract_flag` |  |
| 2635 | 模块 | `_profile_from_config_other` | 1.8.3：Hy4.1-Flash / DeepSeek-V4.1 / 主引擎的 run config 反解成通用 profile。 |
| 2715 | 模块 | `profile_from_config` | 把引擎生成的 run config 反解成启动器 profile（与「模型与地址」字段一一对应）。 |
| 2807 | 模块 | `sync_profile_from_template` | 模板自上次吸收后被外部改过（或首次迁移）时，以模板为准刷新 profile。 |
| 2827 | class | `StrataLauncher` |  |
| 2828 | StrataLauncher | `__init__` |  |
| 2944 | StrataLauncher | `_fonts` |  |
| 2954 | StrataLauncher | `_build_ui` |  |
| 3074 | StrataLauncher | `_entry` |  |
| 3080 | StrataLauncher | `_ghost_btn` |  |
| 3086 | StrataLauncher | `_browse_btn` |  |
| 3094 | StrataLauncher | `_build_tab_paths` |  |
| 3185 | StrataLauncher | `_render_paths_for_family` | 2.0：模型与地址页按模型家族重建路径字段（Qwen4 原 9 项；Hy4.1 / DeepSeek / 主引擎各自适用项）。 |
| 3237 | StrataLauncher | `_sync_drafter_fields` | 2.2.0：Qwen4 按草稿器模式互斥启用/置灰两个草稿深度： |
| 3273 | StrataLauncher | `_build_tab_params` |  |
| 3312 | StrataLauncher | `_toggle_adv_params` | 2.2.0：显示/隐藏高级参数行（不重建控件，保留已填的值）。 |
| 3331 | StrataLauncher | `_show_tip` | 2.0.1：鼠标悬浮参数项时，在窗口底部中央显示浮窗提示（样式同 BasaltDeck）。 |
| 3349 | StrataLauncher | `_bind_tip` |  |
| 3359 | StrataLauncher | `_render_params_for_family` | 1.8.3/2.2.0：按模型家族重建运行参数控件（常用优先显示；高级参数随开关展开）。 |
| 3483 | StrataLauncher | `_build_tab_engine` |  |
| 3647 | StrataLauncher | `_build_tab_models` |  |
| 3839 | StrataLauncher | `_on_tab_changed` |  |
| 3847 | StrataLauncher | `_on_theme_seg` |  |
| 3850 | StrataLauncher | `_apply_theme` |  |
| 3918 | StrataLauncher | `_set_idle` |  |
| 3928 | StrataLauncher | `_refresh_profile_list` |  |
| 3938 | StrataLauncher | `_refresh_engram_candidates` |  |
| 3955 | StrataLauncher | `_selected_index` |  |
| 3962 | StrataLauncher | `_load_selected` |  |
| 4008 | StrataLauncher | `_collect` |  |
| 4071 | StrataLauncher | `_ask_new_family` | 2.0.1：「新建」先选模型家族。返回 family（qwen4/hy4/dsv41/main）或 None（取消）。 |
| 4107 | StrataLauncher | `_unique_profile_name` | 2.0.1：新档案名去重（连续新建不再都叫「新模型」导致下拉选错）。 |
| 4117 | StrataLauncher | `_new_profile` |  |
| 4170 | StrataLauncher | `_del_profile` |  |
| 4181 | StrataLauncher | `_set_tpl_hint` | 模板缺失红字提示：有文案就显示在模板输入框下方，空则隐藏。 |
| 4192 | StrataLauncher | `_browse_config` |  |
| 4200 | StrataLauncher | `_browse_path` |  |
| 4213 | StrataLauncher | `_find_df2_for_profile` |  |
| 4217 | StrataLauncher | `_fetch_dflash2` | 路径行「获取 DFlash2」按钮 / 启动缺 pack 时：本地有就直接填路径，没有则下载并打包。 |
| 4271 | StrataLauncher | `_dflash2_fetch_worker` |  |
| 4297 | StrataLauncher | `_finish_dflash2_fetch` |  |
| 4324 | StrataLauncher | `_python_exe` |  |
| 4334 | StrataLauncher | `_start` |  |
| 4514 | StrataLauncher | `_start_tailer` |  |
| 4520 | StrataLauncher | `_restore_runtime` | 启动器重开后：根据状态文件 + 端口探测接管仍在运行的服务，并续读日志。 |
| 4574 | StrataLauncher | `_monitor` |  |
| 4627 | StrataLauncher | `_mark_ready` |  |
| 4637 | StrataLauncher | `_stop` |  |
| 4676 | StrataLauncher | `_set_running` |  |
| 4698 | StrataLauncher | `_drain_log` |  |
| 4786 | StrataLauncher | `_append` |  |
| 4802 | StrataLauncher | `_clear_log` |  |
| 4809 | StrataLauncher | `_safe` |  |
| 4812 | StrataLauncher | `_persist_strata_dir` |  |
| 4831 | StrataLauncher | `_template_target` |  |
| 4854 | StrataLauncher | `_sync_template` | Create/refresh the template under Strata\terminal from the current profile. |
| 4880 | StrataLauncher | `_save` |  |
| 4906 | StrataLauncher | `_on_close` |  |
| 4926 | StrataLauncher | `_cli_env` |  |
| 4935 | StrataLauncher | `_strata_py` |  |
| 4938 | StrataLauncher | `_setup_py` |  |
| 4941 | StrataLauncher | `_components_arg` |  |
| 4947 | StrataLauncher | `_engine_probe_worker` |  |
| 4973 | StrataLauncher | `_apply_engine_probe` |  |
| 5009 | StrataLauncher | `_update_engine_labels` |  |
| 5026 | StrataLauncher | `_refresh_update_choices` |  |
| 5070 | StrataLauncher | `_refresh_update_button` |  |
| 5081 | StrataLauncher | `_refresh_uninstall_button` |  |
| 5089 | StrataLauncher | `_uninstall_selected_components` |  |
| 5122 | StrataLauncher | `_uninstall_components_worker` |  |
| 5155 | StrataLauncher | `_install_selected_updates` |  |
| 5194 | StrataLauncher | `_env_repair` | 2.0.1：环境修复——换显卡/驱动后按实测显卡重装对应版本引擎。 |
| 5227 | StrataLauncher | `_env_repair_worker` |  |
| 5252 | StrataLauncher | `_install_shape_in_worker` | 在“更新/安装选中项”线程里同步安装一个 shape 引擎（q4_lite / hy4 / dsv41），供单选和混选共用。 |
| 5289 | StrataLauncher | `_install_q4_lite_in_worker` |  |
| 5292 | StrataLauncher | `_selected_update_worker` |  |
| 5374 | StrataLauncher | `_start_engine_check` |  |
| 5382 | StrataLauncher | `_startup_engine_check` |  |
| 5387 | StrataLauncher | `_engine_check_worker` |  |
| 5439 | StrataLauncher | `_reach_official_repo` | 轻量连通性检查（遵循系统代理）。失败最多重连 3 次。 |
| 5455 | StrataLauncher | `_parse_update_payload` |  |
| 5555 | StrataLauncher | `_terminal_version` |  |
| 5569 | StrataLauncher | `_terminal_update_choice` |  |
| 5584 | StrataLauncher | `_apply_engine_update` |  |
| 5601 | StrataLauncher | `_install_engine_update` |  |
| 5621 | StrataLauncher | `_engine_update_worker` |  |
| 5649 | StrataLauncher | `_maybe_restart_after_update` |  |
| 5653 | StrataLauncher | `_set_busy` |  |
| 5735 | StrataLauncher | `_cancel_operation` |  |
| 5811 | StrataLauncher | `_start_cleanup_tracking` |  |
| 5823 | StrataLauncher | `_mark_paused` | 暂停：在模型目录里落一个标记，重启/后续取消都能认出“这是用户要留的”。 |
| 5832 | StrataLauncher | `_clear_paused` |  |
| 5838 | StrataLauncher | `_settle_cancel` | 取消的收尾判定：一次性。目录已清 -> 立即完成；目录还在 -> 补清一次后完成。 |
| 5861 | StrataLauncher | `_finish_cancel` | 取消完成：只执行一次；之后 worker 的取消分支不再重复清理与改状态。 |
| 5911 | StrataLauncher | `_purge_model_download` | 取消：只清这一次操作绑定的目录。本次新建 → 整棵删；已存在 → 只删临时件并收空目录。 |
| 5947 | StrataLauncher | `_cleanup_cancelled` |  |
| 6002 | StrataLauncher | `_pause_operation` |  |
| 6023 | StrataLauncher | `_resume_operation` |  |
| 6043 | StrataLauncher | `_reset_pause_ui` |  |
| 6053 | StrataLauncher | `_pbar_for` |  |
| 6057 | StrataLauncher | `_set_pbar` |  |
| 6078 | StrataLauncher | `_reset_components_dir` |  |
| 6086 | StrataLauncher | `_sync_component_dir_from_ui` |  |
| 6091 | StrataLauncher | `_pick_engine_package` |  |
| 6103 | StrataLauncher | `_install_engine_package` |  |
| 6121 | StrataLauncher | `_install_engine_package_worker` |  |
| 6149 | StrataLauncher | `_clean_downloads` |  |
| 6169 | StrataLauncher | `_clean_cancelled_update_artifacts` | 取消更新时清掉本次下载缓存和空目录；暂停时不要调用。 |
| 6202 | StrataLauncher | `_detect_terminal` |  |
| 6216 | StrataLauncher | `_adopt_strata_dir` |  |
| 6223 | StrataLauncher | `_pick_strata_archive` |  |
| 6251 | StrataLauncher | `_strata_archive_worker` |  |
| 6309 | StrataLauncher | `_download_strata_installer` |  |
| 6327 | StrataLauncher | `_strata_installer_worker` |  |
| 6394 | StrataLauncher | `_download_engine_from_repo` |  |
| 6423 | StrataLauncher | `_download_engine_worker` |  |
| 6547 | StrataLauncher | `_fetch_feed` |  |
| 6562 | StrataLauncher | `_pick_feed_entry` |  |
| 6588 | StrataLauncher | `_pick_feed_entry_for_env` | 2.0.1：按 detect_gpu_env() 的实测环境选包——NVIDIA 按驱动选 cuda13/cuda12， |
| 6612 | StrataLauncher | `_effective_gpu_env` | 实测显卡环境优先；检测不出（vendor 为空）回落到已装引擎上报的 backend/variant。 |
| 6630 | StrataLauncher | `_current_model_type` |  |
| 6634 | StrataLauncher | `_current_version_meta` |  |
| 6643 | StrataLauncher | `_official_folder` |  |
| 6656 | StrataLauncher | `_scan_download_dirs` |  |
| 6675 | StrataLauncher | `_dir_has_model` |  |
| 6686 | StrataLauncher | `_profile_has_model_files` | 只有 pack/native 实际存在才算已安装；配置文件名/模板不算。 |
| 6709 | StrataLauncher | `_version_installed` |  |
| 6733 | StrataLauncher | `_norm_dir_name` |  |
| 6736 | StrataLauncher | `_version_downloaded` | 只有当前模型类型自己的官方目录（或同名子目录）里真有模型文件才算已下载。 |
| 6755 | StrataLauncher | `_version_state` |  |
| 6762 | StrataLauncher | `_rebuild_versions` |  |
| 6791 | StrataLauncher | `_on_version_change` |  |
| 6801 | StrataLauncher | `_update_model_status` |  |
| 6807 | StrataLauncher | `_download_official_model` |  |
| 6810 | StrataLauncher | `_install_selected_model` |  |
| 6841 | StrataLauncher | `_quick_feed_reachable` |  |
| 6850 | StrataLauncher | `_shape_engine_ready` |  |
| 6860 | StrataLauncher | `_shape_engine_version` |  |
| 6871 | StrataLauncher | `_q4_lite_version` |  |
| 6874 | StrataLauncher | `_control_installed` |  |
| 6881 | StrataLauncher | `_main_engine_version` |  |
| 6892 | StrataLauncher | `_main_engine_ready` |  |
| 6901 | StrataLauncher | `_engine_label_for_family` |  |
| 6912 | StrataLauncher | `_engine_ready_for_family` |  |
| 6921 | StrataLauncher | `_run_official_setup` |  |
| 6996 | StrataLauncher | `_qwen4_strata_items` | Compact / Balanced / Ultra 是 .strata 构建：主文件 + PLE + MTP（+ 视觉）。 |
| 7047 | StrataLauncher | `_qwen4_direct_items` | 用官方 qwen4_family 的固定 revision/路径生成直链（与官方应用相同的 ?download=true 地址）。 |
| 7089 | StrataLauncher | `_main_direct_items` |  |
| 7105 | StrataLauncher | `_direct_items` |  |
| 7110 | StrataLauncher | `_direct_official_worker` |  |
| 7249 | StrataLauncher | `_official_model_worker` |  |
| 7340 | StrataLauncher | `_download_third_party` |  |
| 7370 | StrataLauncher | `_third_party_worker` |  |
| 7424 | StrataLauncher | `_expand_urls` | 直接文件地址原样使用；Hugging Face 仓库页地址展开为该仓库的 GGUF 文件官方地址。 |
| 7452 | StrataLauncher | `_dir_has_model_direct` |  |
| 7458 | StrataLauncher | `_scan_models_in` |  |
| 7487 | StrataLauncher | `_third_party_category` |  |
| 7494 | StrataLauncher | `_third_party_engine_status` | 返回 (就绪?, 引擎名称, 安装指引) |
| 7508 | StrataLauncher | `_open_model_picker` | 2.1.0：按「模型类别」下拉框分流——选中哪个模型类别，就调用该引擎家族的官方安装方法； |
| 7532 | StrataLauncher | `_pick_gguf_file` |  |
| 7555 | StrataLauncher | `_confirm_third_party` |  |
| 7561 | StrataLauncher | `_launch_third_party_install` | 通用第三方安装启动：交给 _third_party_install_worker（日志/进度/完成后反解 profile）。 |
| 7579 | StrataLauncher | `_open_qwen4_picker` |  |
| 7607 | StrataLauncher | `_open_hy4_picker` |  |
| 7702 | StrataLauncher | `_open_dsv41_picker` |  |
| 7765 | StrataLauncher | `_open_main_picker` |  |
| 7875 | StrataLauncher | `_infer_third_party_family_model` | 从文件名推断 setup.py 的 --family/--model。只返回官方认可的取值，绝不瞎猜。 |
| 7903 | StrataLauncher | `_third_party_foreign_data_dir` | 全局 %APPDATA%\Strata\settings.json 的 data_dir 若不在本便携包内，返回提示文本（否则空）。 |
| 7925 | StrataLauncher | `_ple_table_kind` | 把量化名归到它共享的 Engram 表档位： |
| 7938 | StrataLauncher | `_ple_prefer_rank` | 分片二候选与目标 shard1 的 PLE 表匹配度：3=同一张官方表，1=未知命名，0=其他档位的表。 |
| 7956 | StrataLauncher | `_third_party_gguf_set` | 2.0.1：按「用户选定的分片一 + 同目录分片二（-00002-of-0000N）」组成一组。 |
| 8036 | StrataLauncher | `_third_party_gguf_args` |  |
| 8046 | StrataLauncher | `_install_third_party` |  |
| 8142 | StrataLauncher | `_third_party_install_worker` |  |
| 8190 | StrataLauncher | `_find_recent_config` |  |
| 8212 | StrataLauncher | `_finish_model_install` |  |
| 8264 | 模块 | `main` |  |
| 8272 | 模块 | `selftest` |  |
