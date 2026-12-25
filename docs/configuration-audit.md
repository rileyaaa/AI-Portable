# AI Portable 配置取舍与覆盖清单

基准为 2026-12-23 的 Codex CLI 0.180.0 与 Google Antigravity CLI 1.6.3。适用 Windows x64。实际用法见[随包说明](package/README.md#r3-日常使用)，测试与发版见[升级流程](core-upgrade.md)。1.6.4 的真实 Windows 候选未发现受管原生帮助声明增删或变化。二进制字符串增加 `ANTIGRAVITY_PLUGIN_CLI_CONFIG_DIR`，公开契约与真人插件消费未证，不新增或透传；入口已通过白名单重建环境。见[最新收据](../ci/ai-upgrade/accepted.json)。

## 这次补什么

| 目的 | 新增便携入口 | 生效边界 |
|---|---|---|
| 控制内置联网检索 | CODEX_WEB_SEARCH | 留空不覆盖。cached 在完整访问模式下可能被原生提升为 live。中转需要另行支持。 |
| 限制长任务的上下文成本 | CODEX_AUTO_COMPACT_LIMIT、CODEX_MAX_AGENT_THREADS | 分别对应压缩阈值和会话可同时打开的子线程上限。不能扩大模型窗口或保证并发。 |
| 减少屏幕噪声 | CODEX_TUI_ANIMATIONS、CODEX_TUI_COPY_ON_SELECT | 控制动画和释放鼠标时复制，不动原有全屏缓冲方案。 |
| 输出偏好 | CODEX_VERBOSITY、CODEX_REASONING_SUMMARY | 客户端接收设置后仍由模型决定。第三方接口不兼容时留空。 |
| 本地数据 | CODEX_IMAGE_STORAGE、CODEX_USE_MEMORIES | 前者仅决定原生生图结果位置。后者仅针对记忆使用提示，不启用记忆功能、不替代清理、不控制写入。 |
| 保持审批行为可预期 | CODEX_APPROVALS_REVIEWER | 常用模式明确 user，YOLO 不写审批人。不得用本地覆盖文件改审批人。 |
| Google 额度和界面 | G → 4 → U | 继承、仅上下文、全指标、全指标且精简、关闭五种选择。交互启动时合并，命令行明确指定的显示键优先。 |

## Codex 的全部 106 个顶层键

来源为 [官方配置结构](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/config.schema.json)及[配置解析代码](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/config/mod.rs)。同组共享取舍。部分表只接管必要子字段。未接入项不接受任意透传。

- **本轮扩展，审批仅预设可改**　`approvals_reviewer`、`web_search`、`model_verbosity`、`model_reasoning_summary`、`model_auto_compact_token_limit`、`agents`、`memories`、`tools`、`tui`
- **已有模型、路由和提示配置，保持单一来源**　`model`、`model_context_window`、`model_instructions_file`、`model_provider`、`model_providers`、`model_catalog_json`、`model_reasoning_effort`、`openai_base_url`、`chatgpt_base_url`、`developer_instructions`、`service_tier`
- **便携包统一维护，避免写入宿主或覆盖权限**　`allow_login_shell`、`approval_policy`、`sandbox_mode`、`sandbox_workspace_write`、`shell_environment_policy`、`cli_auth_credentials_store`、`mcp_oauth_credentials_store`、`project_root_markers`、`projects`、`windows`、`log_dir`、`sqlite_home`、`check_for_update_on_startup`、`analytics`、`history`
- **已有部分管理，按原有信任与扩展规则处理**　`features`、`apps`、`plugins`、`mcp_servers`、`skills`
- **不另开绕过隔离、授权、配置来源和路径管理的入口**　`allow_symlinked_codex_home`、`auto_review`、`default_permissions`、`forced_chatgpt_workspace_id`、`forced_login_method`、`hooks`、`marketplaces`、`mcp_enterprise_managed_auth`、`mcp_oauth_callback_port`、`mcp_oauth_callback_url`、`notify`、`permissions`、`profile`、`profiles`、`responses_api_metadata`
- **原生交互偏好，暂不重复包装**　`disable_paste_burst`、`file_opener`、`hide_agent_reasoning`、`notice`、`personality`、`show_raw_agent_reasoning`、`suppress_unstable_features_warning`
- **暂留上游策略，避免覆盖模型或默认指令**　`compact_prompt`、`include_apps_instructions`、`include_collaboration_mode_instructions`、`include_environment_context`、`include_environment_context_time`、`include_permissions_instructions`、`instructions`、`model_auto_compact_token_limit_scope`、`model_post_turn_compact_threshold_percent`、`oss_provider`、`plan_mode_reasoning_effort`、`project_doc_fallback_filenames`、`project_doc_max_bytes`、`responses`、`review_model`、`tool_output_token_limit`
- **需独立集成或实测收益，暂不引入**　`apps_mcp_product_sku`、`audio`、`background_terminal_max_timeout`、`browser_use`、`cloud`、`code_mode`、`computer_use`、`daybreak`、`desktop`、`feedback`、`ghost_snapshot`、`goals`、`mcp_optional_startup_grace_ms`、`orchestrator`、`otel`、`realtime`、`rollout_trace`、`thread_unload_delay_secs`、`tool_suggest`
- **实验项，不纳入稳定预设**　`experimental_compact_prompt_file`、`experimental_realtime_start_instructions`、`experimental_realtime_webrtc_call_base_url`、`experimental_realtime_ws_backend_prompt`、`experimental_realtime_ws_base_url`、`experimental_realtime_ws_model`、`experimental_realtime_ws_startup_context`、`experimental_thread_store`、`experimental_use_unified_exec_tool`

## Google 官方参考列出的 41 个设置键

以 [CLI 设置参考](https://antigravity.google/docs/cli/reference/)和 [1.6.1 至 1.6.3 发布说明](https://github.com/google-antigravity/antigravity-cli/releases)为准。官方在线文档可能随版本滚动。闭源客户端未公开的内部变量无法穷举。下列分组说明便携层处理方式，并不表示客户端没有其他入口。

- **本次开放的显示组合，不修改官方文件**　`usageIndicators`、`verbosity`、`runningLightSpeed`、`showTips`
- **现有模型、模式、账号、渲染及受限显示参数**　`agentMode`、`model`、`modelProvider`、`altScreenMode`、`colorScheme`、`showFeedbackSurvey`
- **继续由官方界面管理，避免同项双写**　`agentViewOnStart`、`lightColorScheme`、`darkColorScheme`、`notifications`、`editorMode`、`vimInsertFirst`、`copyOnSelect`、`hideActiveItems`、`pickerGrouping`、`queuedMessages`、`clearScrollbackOnResize`、`disableSlashCommands`、`historySize`、`showThinking`、`useTerminalCursor`
- **不在便携菜单开放后台、脚本、权限、网络与付费入口**　`sharedServer`、`toolPermission`、`artifactReviewPolicy`、`editor`、`allowNonWorkspaceAccess`、`enableTerminalSandbox`、`useG1Credits`、`trustedWorkspaces`、`permissions`、`statusLine`、`title`、`sandboxProxy`
- **依赖特定账号、后端或硬件，留给官方管理**　`customModelsConfig`、`gcp`、`orchestrator`、`voice`

- 保留 `AGY_CLI_DISABLE_AUTO_UPDATE=true`、`AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` 和独立会话 `--no-server`。不自动启用共享服务、Web UI 或远程控制。
- `AGY_CLI_GRAPHICS`、`AGY_CLI_OSC94`、`AGY_CLI_OSC7501_MESSAGES` 依赖终端协议，暂不全局强制，避免进度条、标题和图片控制序列影响传统 cmd。额度显示不需要这些开关。
- Google 官方公开的启动选项按用途核对。模型与会话选择、提示输入、输出格式、工作目录、日志路径、沙箱与参数文件沿用现有检查。云端和项目管理参数不新增默认值。新增账号凭据、代理及自动付费设置不属于显示配置。
- Codex 的 `--effort`、`--verbosity`、`--reasoning-summary` 等受命令范围限制。[本地任务参数](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/exec/src/conversation_options.rs)中的 `--no-read-memories` 仅适用于相应新任务或审查，不能等同于长期禁止记忆。审批与服务档位由预设接管。

## Codex 的 255 个实际 FeatureSpec（另有 11 个历史别名）

依据[官方 FeatureSpec](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/features/src/lib.rs)中直接可解析的阶段标记分组。稳定标记不代表默认开启。仅管理已验证的应用、插件、语音、速度和图片开关。其余稳定项沿用客户端策略，实验、过期或无法确认的项不写入固定预设。

### 稳定（86）

- `api_key_cyber_access_programs`、`api_key_model_discovery`、`apps`、`auth_elicitation`、`bedrock_setup_wizard`、`browser_annotation_api`、`browser_use`、`browser_use_external`、`browser_use_full_cdp_access`
- `cli_daybreak`、`code_mode_host`、`code_mode_host_output_truncation`、`code_mode_interrupt`、`command_sessions_world_state`、`compaction_image_budget`、`computer_use`、`concurrent_reasoning_summaries`、`content_item_kinds`
- `daemon_auto_start`、`daemon_updates`、`defer_async_user_messaging`、`defer_goal_tools`、`deferred_tool_world_state`、`enable_request_compression`、`external_agent_memory_import`、`fast_mode`、`gateway_setup_wizard`
- `gcp_setup_wizard`、`goals`、`guardian_approval`、`guardian_include_additional_context`、`guardian_reuse_parent_compaction`、`hide_model_catalog_in_context`、`hooks`、`image_generation`、`in_app_browser`
- `in_app_chat`、`in_app_dictation`、`in_app_local_automation`、`in_app_updates`、`in_app_voice`、`incremental_exec_tools`、`incremental_tools`、`incremental_tools_legacy`、`mcp_connection_sharing`
- `mcp_lazy_stdio_startup`、`mcp_oauth_refresh_coordination`、`mcp_shared_repl_cwd`、`memories`、`mentions_v2`、`model_catalog_in_context`、`model_catalog_lookup`、`multi_agent_v2`、`omit_skill_descriptions`
- `pets`、`pets_creation`、`plugin_sharing`、`plugins`、`prediction_preserve_parent_tools`、`reasoning_effort_override`、`recommended_plugins`、`remote_plugin`、`retain_client_tool_outputs`
- `secret_auth_storage`、`shell_snapshot`、`shell_tool`、`skill_mcp_dependency_install`、`sleep_tool`、`statsig_gates`、`suppress_model_change_announcements`、`system_proxy_fallback`、`tool_call_mcp_elicitation`
- `tool_suggest`、`tui_extensions_statusline`、`tui_multi_backend`、`tui_workspace`、`ultrafast_mode`、`unbounded_connection_retries`、`unified_exec`、`unified_exec_tty`、`unified_image_budget`
- `untrusted_as_tool_output`、`view_image`、`web_search_indexed_default`、`workspace_dependencies`、`write_stdin_approval`

### 实验（3）

- `login_shell_package_path`、`network_proxy`、`respect_system_proxy`

### 开发中（108）

- `agent_message_board`、`agent_message_board_mcp`、`app_server_websocket_compression`、`apply_patch_streaming_events`、`apps_early_resource_discovery`、`artifact`、`async_compaction`、`async_compaction_root_only`、`background_paginated_rollout_migration`、`catalog_apps_instructions`
- `chatgpt_account_switching`、`chronicle`、`cli_resume_account_check`、`code_mode`、`code_mode_all_tools_schema`、`code_mode_mcp_result_dedup`、`code_mode_only`、`code_mode_only_strict_3p_tools`、`code_mode_prewarm`
- `code_mode_schema_composition`、`code_mode_tool_search`、`codex_apps_mcp_2026_07_28`、`compact_filesystem_context`、`compress_skill_paths`、`config_tools`、`connector_tool_result_passthrough`、`context_management`、`credential_masking`
- `critical_path_timing`、`current_time_reminder`、`cwd_relative_turn_diffs`、`daybreak_program_propagation`、`default_mode_request_user_input`、`defer_current_time_tool`、`defer_image_generation`、`defer_mailbox_preemption`、`deferred_executor`
- `enable_mcp_apps`、`exec_permission_approvals`、`executed_tool_call_metadata`、`executor_capability_discovery`、`executor_capability_discovery_v2`、`file_backed_tool_audio`、`guardian_audio_transcription`、`guardian_conversation_history_tools`、`guardian_denial_reconsideration`
- `guardian_enhanced_node_repl_transcripts`、`guardian_native_multi_agent_history`、`guardian_nested_approval_context`、`guardian_node_repl_transcript_images`、`guardian_recorded_items`、`guardian_root_handoff_context`、`guardian_trust_orchestrator_connectors`、`guardianv2`、`guardianv2_decisions_comparison`
- `guardianv3`、`guardianv3.shadow_enabled`、`host_skills_read`、`image_generation_animation`、`image_resize_notice`、`instant_interrupt`、`interrupt_on_cancel`、`local_thread_store_compression`、`mcp_2026_07_28`、`mcp_direct_call_mixed_output`
- `mcp_refresh_reason_telemetry`、`mcp_tool_list_changed`、`multi_agent_v2_dynamic_tools`、`multi_env_copy_file`、`multi_environment_mcp`、`non_prefixed_mcp_tool_names`、`nonfatal_clock_read_errors`、`omit_app_server_notification_media`、`omit_tool_namespace_descriptions`
- `output_token_replay`、`pathless_host_skills`、`per_environment_context`、`powershell_shell_version`、`prefer_mxc`、`prefer_search_mcp`、`psp`、`realtime_frames_local`、`request_permissions_tool`
- `restored_history_prewarm`、`retain_client_developer_messages`、`reuse_executor_config_for_mcp`、`rollout_budget`、`rollout_image_blobs`、`runtime_agent_instances`、`runtime_metrics`、`safe_image_decoder`、`send_message_to_user_async`
- `shell_snapshot_v2`、`simplified_selection_hints`、`skill_catalog_deltas`、`skip_host_skill_discovery`、`standalone_web_search`、`step_model_switching`、`subagent_default_context_limits`、`subagent_thread_environments`、`terminal_visualization_instructions`
- `token_budget`、`tui_dots`、`use_agent_identity`、`use_xaa`、`utc_environment_date`、`wake_on_agent_messages`、`windows_sandbox_service`

### 弃用（4）

- `multi_agent`、`use_legacy_landlock`、`web_search_cached`、`web_search_request`

### 移除（53）

- `analytics_plan_history`、`apply_patch_freeform`、`apply_patch_preserve_line_endings`、`apps_mcp_path_override`、`code_mode_buffered_exec`、`code_mode_host_grpc`、`code_mode_tool_description_first`、`codex_git_commit`、`collaboration_modes`
- `defer_environment_context`、`elevated_windows_sandbox`、`enable_fanout`、`experimental_windows_sandbox`、`external_migration`、`guardian_ext`、`guardian_native_action_framing`、`guardianv2.thread_context`、`image_detail_original`、`item_ids`
- `js_repl`、`js_repl_tools_only`、`local_thread_store_shared_compression`、`multi_agent_mode`、`personality`、`plugin_discovery_prefetch`、`plugin_hooks`、`realtime_conversation`、`remote_compaction_v2`
- `remote_control`、`remote_models`、`request_rule`、`resize_all_images`、`responses_websockets`、`responses_websockets_v2`、`search_tool`、`send_async_message`、`shell_zsh_fork`
- `skill_env_var_dependency_prompt`、`skill_search`、`sqlite`、`stable_environment_tools`、`steer`、`terminal_resize_reflow`、`tool_search`、`tool_search_always_defer_mcp_tools`、`transcript_v2`
- `tui_app_server`、`unavailable_dummy_tools`、`undo`、`unified_exec_zsh_fork`、`use_linux_sandbox_bwrap`、`workspace_owner_usage_nudge`、`worktrees`

### 条件阶段（1）

- `prevent_idle_sleep`：随目标平台判断阶段，保持原生默认。

### 历史别名（11）

- `codex_hooks`、`collab`、`connectors`、`enable_experimental_windows_sandbox`、`experimental_use_unified_exec_tool`、`imagegenext`、`memory_tool`、`request_permissions`
- `telepathy`、`tool_registry`、`web_search`

## 当前便携环境变量（74 项）

以下只列名称，不读取本机环境或账号。包括启动器自己的控制项和共用工具路径，不能据此判断客户端原生支持同名变量。

### 预设和路径保护（21）

- `ADB_VENDOR_KEYS`
- `ANDROID_HOME`、`ANDROID_SDK_HOME`、`ANDROID_SDK_ROOT`、`ANDROID_USER_HOME`
- `APK_LAB_CACHE_DIR`、`APK_LAB_JOBS_DIR`、`APK_LAB_TMP_DIR`
- `APKTOOL_FRAMEWORK_DIR`
- `APPIUM_HOME`
- `CODEX_APPROVALS_REVIEWER`、`CODEX_APPROVAL_POLICY`、`CODEX_FAST_MODE`、`CODEX_INSTALL_DIR`、`CODEX_PORTABLE_PROFILE`、`CODEX_PYTHON`
- `CODEX_SANDBOX_MODE`、`CODEX_SANDBOX_NETWORK_ACCESS`
- `FRIDA_CACHE_DIR`
- `JAVA_HOME`
- `MITMPROXY_HOME`

### 允许从 env.local.ps1 覆盖（48）

- `CODEX_AUTH_MODE`、`CODEX_AUTO_COMPACT_LIMIT`、`CODEX_BROWSER_LOGIN_FLOW`、`CODEX_DISABLE_APPS`、`CODEX_DISABLE_WEBSOCKET`、`CODEX_ENABLE_PLUGINS`
- `CODEX_ENABLE_PLUGIN_SHARING`、`CODEX_ENV_HTTP_HEADERS_TOML`、`CODEX_HTTP_HEADERS_TOML`、`CODEX_IMAGE_STORAGE`、`CODEX_LOGIN_JSON_CONNECT_TIMEOUT_SEC`、`CODEX_LOGIN_JSON_HTTP_BACKEND`
- `CODEX_LOGIN_JSON_JOB_TIMEOUT_SEC`、`CODEX_LOGIN_JSON_MAX_FILES`、`CODEX_LOGIN_JSON_PROXY_MODE`、`CODEX_LOGIN_JSON_THROTTLE`、`CODEX_MAX_AGENT_THREADS`、`CODEX_MODEL`
- `CODEX_MODEL_CATALOG_JSON`、`CODEX_MODEL_CONTEXT_WINDOW`、`CODEX_MODEL_INSTRUCTIONS_FILE`、`CODEX_MODEL_MODALITIES`、`CODEX_PORTABLE_ALLOW_USER_MCP`、`CODEX_PROVIDER_ID`
- `CODEX_PROVIDER_MODE`、`CODEX_PROVIDER_NAME`、`CODEX_PROXY_BRIDGE_HOST`、`CODEX_PROXY_BRIDGE_PORT`、`CODEX_PROXY_BYPASS_MODEL`、`CODEX_PROXY_ENABLED`
- `CODEX_PROXY_FOR_SUBPROCESS`、`CODEX_PROXY_HOST`、`CODEX_PROXY_HTTP_BRIDGE`、`CODEX_PROXY_PORT`、`CODEX_PROXY_PROTOCOL`、`CODEX_QUERY_PARAMS_TOML`
- `CODEX_REASONING_EFFORT`、`CODEX_REASONING_SUMMARY`、`CODEX_STARTUP_INTERACTIVE`、`CODEX_STATUS_LINE_DIR_ITEM`、`CODEX_TUI_ANIMATIONS`、`CODEX_TUI_COPY_ON_SELECT`
- `CODEX_TUI_FULLSCREEN_TRANSCRIPT`、`CODEX_USE_MEMORIES`、`CODEX_VERBOSITY`、`CODEX_WEB_SEARCH`、`CODEX_WIRE_API`
- `OPENAI_API_KEY`

### 仅本地提供（5）

- `CODEX_ALLOW_HOST_SYSTEM_CONFIG`、`CODEX_BASE_URL`、`CODEX_LOGIN_JSON_ALLOW_DIRECT`、`CODEX_LOGIN_JSON_ALLOW_DIRECT_PARALLEL`、`CODEX_LOGIN_JSON_MAX_CREDENTIALS`

## 嵌套配置索引

同一类型的键只列一次。上游的动态映射按类型或名称匹配，未逐一展开用户自定义名称。完整类型定义与枚举以基准版本的 schema 为准。第 6 号工作流比较所有属性和定义，重点检查实际生成的字段和引用类型。

| 类型 | 具名子键 |
|---|---|
| AgentRoleToml | `config_file`、`description`、`nickname_candidates` |
| AgentsToml | `default_subagent_model`、`default_subagent_reasoning_effort`、`enabled`、`interrupt_message`、`max_concurrent_threads_per_session`、`max_depth` |
| AnalyticsConfigToml | `enabled` |
| AppConfig | `approvals_reviewer`、`default_tools_approval_mode`、`default_tools_enabled`、`destructive_enabled`、`enabled`、`links`、`omit_tools_from`、`open_world_enabled`、`tools` |
| AppLinkConfig | `approvals_reviewer`、`default_tools_approval_mode` |
| AppToolConfig | `approval_mode`、`approvals_reviewer`、`enabled` |
| AppsConfigToml | `_default` |
| AppsDefaultConfig | `approvals_reviewer`、`default_tools_approval_mode`、`destructive_enabled`、`enabled`、`open_world_enabled` |
| AsyncCompactionConfigToml | `enabled`、`model_async_compact_threshold_percent` |
| AutoReviewToml | `circuit_break_action`、`conversation_history_max_output_tokens`、`experimental_conversation_history_prompt`、`policy`、`timeout_ms` |
| AwsAuthRefreshConfig | `args`、`command`、`timeout_ms` |
| AwsSigV4Config | `access_key_id`、`max_body_bytes`、`placeholder_access_key_id`、`port`、`region`、`secret_access_key`、`service`、`session_token` |
| BodySecretReplacement | `placeholder`、`secret` |
| BodySecretSubstitutionConfig | `max_body_bytes`、`port`、`replacements` |
| BrowserUseConfigToml | `allow_history_access`、`default_origin_policy`、`origins` |
| BrowserUseOriginPolicyConfigToml | `access`、`downloads`、`full_cdp_access`、`uploads` |
| BundledSkillsConfig | `enabled` |
| CloudToml | `skills` |
| CodeModeConfigToml | `default_exec_yield_time_ms`、`direct_only_tool_namespaces`、`enabled`、`excluded_tool_namespaces`、`experimental_show_cell_overhead`、`tool_input_schema_max_bytes` |
| CodeModeHostConfigToml | `disable_in_process_fallback`、`enabled` |
| CodeModeToml | `heartbeat_interval_s` |
| ComputerUseConfigToml | `default_app_access`、`macos`、`windows` |
| ComputerUseMacosConfigToml | `bundle_ids` |
| ComputerUseWindowsConfigToml | `aumids`、`exes` |
| ComputerUseWindowsExeConfigToml | `access`、`binary_name`、`product_name`、`publisher_name` |
| ConfigProfile | `analytics`、`approval_policy`、`approvals_reviewer`、`chatgpt_base_url`、`experimental_compact_prompt_file`、`experimental_use_unified_exec_tool`、`features`、`include_apps_instructions`、`include_collaboration_mode_instructions`、`include_environment_context`、`include_environment_context_time`、`include_permissions_instructions`、`model`、`model_catalog_json`、`model_instructions_file`、`model_provider`、`model_reasoning_effort`、`model_reasoning_summary`、`model_verbosity`、`oss_provider`、`personality`、`plan_mode_reasoning_effort`、`sandbox_mode`、`service_tier`、`tools`、`tui`、`web_search`、`windows` |
| ContextManagementConfigToml | `experimental_mode` |
| CredentialExportConfig | `args`、`command`、`timeout_ms` |
| CredentialFileRule | `extract`、`path`、`url_prefixes` |
| CredentialPermissionsToml | `files`、`mask_files` |
| CredentialProviderConfig | `auth`、`env`、`header`、`patterns`、`prefix`、`url_prefix_from_env`、`url_prefixes` |
| CurrentTimeReminderConfigToml | `clock_source`、`delivery_mode`、`enabled`、`reminder_interval_seconds`、`sleep_tool` |
| ExperimentalRequestUserInput | `enabled` |
| ExternalConfigMigrationPrompts | `home`、`home_last_prompted_at`、`project_last_prompted_at`、`projects` |
| FeatureToggleToml | `enabled` |
| FeedbackConfigToml | `enabled` |
| FilesystemPermissionsToml | `glob_scan_max_depth` |
| GatewayOAuthSettings | `authorization_url`、`client_id`、`credentials_store`、`delivery`、`device_authorization_url`、`openai_delivery`、`redirect_port`、`resource`、`scopes`、`token_url` |
| GhostSnapshotToml | `disable_warnings`、`ignore_large_untracked_dirs`、`ignore_large_untracked_files` |
| GoalsToml | `max_goal_token_budget` |
| GranularApprovalConfig | `mcp_elicitations`、`request_permissions`、`rules`、`sandbox_approval`、`skill_approval` |
| GuardianElasticSectionConfigToml | `max_section_entry_tokens`、`max_total_section_tokens`、`min_total_section_tokens`、`nested_tool_names` |
| GuardianV2ConfigToml | `async_classifier_conversation_token_limit`、`async_classifier_mode`、`async_elastic_budgeting`、`async_elastic_sections`、`classifier_instructions`、`enabled`、`free_guardian`、`max_action_tokens`、`max_classifier_instruction_tokens`、`max_parent_compaction_tokens`、`max_tool_call_lag`、`persist_scores`、`reasoning_effort`、`reuse_parent_compaction`、`review_scope`、`review_threshold`、`sync_elastic_budgeting`、`sync_elastic_sections`、`thread_context`、`transcript`、`transcript_mode` |
| GuardianV2ReviewScopeConfigToml | `computer_use_only`、`sandboxed_exec_commands` |
| GuardianV2TranscriptConfigToml | `include_images`、`max_message_entry_tokens`、`max_message_transcript_tokens`、`max_recent_non_user_entries`、`max_tool_entry_tokens`、`max_tool_transcript_tokens`、`sources` |
| GuardianV3ConfigToml | `enabled`、`housekeeper`、`max_instruction_tokens`、`message_board_in_memory`、`reviewer`、`shadow_board_limit_mib`、`shadow_enabled`、`shadow_variant_split` |
| GuardianV3HousekeeperConfigToml | `batch_limit`、`batch_timeout_ms`、`routing_instructions` |
| GuardianV3ReviewerConfigToml | `retrieval_instructions` |
| GuardianV3ShadowVariantSplit | `dedicated_turn`、`persistent` |
| History | `max_bytes`、`persistence` |
| HookStateToml | `enabled`、`trusted_content_hash`、`trusted_hash` |
| HooksToml | `Interrupt`、`PermissionRequest`、`PostCompact`、`PostModelRequest`、`PostToolUse`、`PreCompact`、`PreModelRequest`、`PreToolUse`、`SessionEnd`、`SessionStart`、`Stop`、`SubagentStart`、`SubagentStop`、`UserPromptSubmit`、`state` |
| ImageGenerationToolConfig | `storage` |
| MarketplaceConfig | `auto_update`、`last_revision`、`last_updated`、`ref`、`source`、`source_type`、`sparse_paths` |
| MatcherGroup | `hooks`、`matcher` |
| McpEnterpriseManagedAuthConfig | `idp` |
| McpServerIdpOAuthConfig | `client_id`、`client_secret`、`issuer`、`token_endpoint_auth_method` |
| McpServerOAuthConfig | `authorization_server_issuer`、`callback_port`、`callback_url`、`client_id`、`client_secret`、`token_endpoint_auth_method` |
| McpServerToolConfig | `approval_mode`、`output_token_limit` |
| MemoriesToml | `consolidation_model`、`consolidation_service_tier`、`dedicated_tools`、`disable_on_external_context`、`dual_write`、`extract_model`、`generate_memories`、`max_raw_memories_for_consolidation`、`max_rollout_age_days`、`max_rollouts_per_startup`、`max_unused_days`、`min_rate_limit_remaining_percent`、`min_rollout_idle_hours`、`use_memories`、`version` |
| ModelProviderAuthInfo | `args`、`command`、`cwd`、`refresh_interval_ms`、`timeout_ms` |
| ModelProviderAwsAuthInfo | `auth_refresh`、`credential_export`、`profile`、`region` |
| ModelProviderCapabilities | `cyber_access_programs`、`external_web_access`、`remote_compaction` |
| ModelProviderInfo | `auth`、`aws`、`base_url`、`capabilities`、`credential_file`、`env_http_headers`、`env_key`、`env_key_instructions`、`experimental_bearer_token`、`gateway_oauth`、`http_headers`、`location`、`model_catalog_url`、`name`、`project_id`、`query_params`、`request_max_retries`、`requires_openai_auth`、`stream_idle_timeout_ms`、`stream_max_retries`、`supports_standalone_web_search`、`supports_websockets`、`usage_url`、`websocket_connect_timeout_ms`、`wire_api` |
| MultiAgentV2ConfigToml | `default_wait_timeout_ms`、`disable_direct_message`、`disable_native_tools`、`enabled`、`expose_spawn_agent_environment_ids`、`expose_spawn_agent_model_overrides`、`expose_spawn_agent_service_tier`、`hide_spawn_agent_metadata`、`interrupt_at_item_boundary`、`max_concurrent_threads_per_session`、`max_wait_timeout_ms`、`message_board_in_memory`、`message_board_remote`、`min_wait_timeout_ms`、`multi_agent_mode_hint_text`、`non_code_mode_only`、`preserve_fork_prefix`、`root_agent_usage_hint_text`、`subagent_developer_instructions`、`subagent_usage_hint_text`、`tool_namespace`、`usage_hint_enabled`、`usage_hint_text`、`wait_agent_enabled` |
| NetworkMitmActionToml | `aws_sigv4`、`body_secret_substitution`、`inject_request_headers`、`strip_request_headers` |
| NetworkMitmHookToml | `action`、`body`、`headers`、`host`、`methods`、`path_prefixes`、`ports`、`query`、`schemes` |
| NetworkMitmInjectedHeaderToml | `name`、`placeholder`、`prefix`、`secret_env_var`、`secret_file` |
| NetworkMitmToml | `actions`、`hooks`、`version` |
| NetworkProxyConfigToml | `allow_local_binding`、`allow_upstream_proxy`、`credential_broker`、`credentials`、`dangerously_allow_all_unix_sockets`、`dangerously_allow_non_loopback_proxy`、`domains`、`enable_socks5`、`enable_socks5_udp`、`enabled`、`mode`、`proxy_url`、`socks_url`、`transparent_tcp`、`unix_sockets` |
| NetworkToml | `allow_local_binding`、`allow_upstream_proxy`、`dangerously_allow_all_unix_sockets`、`dangerously_allow_non_loopback_proxy`、`domains`、`enable_socks5`、`enable_socks5_udp`、`enabled`、`mitm`、`mode`、`proxy_url`、`socks_url`、`transparent_tcp`、`unix_sockets` |
| NonPrefixedMcpToolNamesConfigToml | `enabled`、`server_names` |
| Notice | `external_config_migration_prompts`、`fast_default_opt_out`、`hide_full_access_warning`、`hide_gov_cloud_guidance`、`hide_gpt-5.1-codex-max_migration_prompt`、`hide_gpt5_1_migration_prompt`、`hide_rate_limit_model_nudge`、`hide_world_writable_warning`、`model_migrations` |
| OrchestratorToml | `mcp`、`skills` |
| OtelConfigToml | `environment`、`exporter`、`headers_helper`、`headers_helper_refresh_interval_ms`、`log_agent_responses`、`log_guardian_assessments`、`log_sse_deltas`、`log_user_prompt`、`metrics_exporter`、`resource_attributes`、`span_attributes`、`tool_result`、`trace_exporter`、`tracestate` |
| OtelTlsConfig | `ca-certificate`、`client-certificate`、`client-private-key` |
| PermissionProfileToml | `credentials`、`description`、`extends`、`filesystem`、`network`、`workspace_roots` |
| PluginConfig | `apps`、`auto_provision`、`enabled`、`mcp_servers`、`release_id`、`remote_plugin_id` |
| PluginMcpServerConfig | `default_tools_approval_mode`、`disabled_tools`、`enabled`、`enabled_tools`、`tools` |
| PluginsConfigToml | `_default` |
| PluginsDefaultConfig | `enabled` |
| Preset | `input`、`label` |
| ProfileTui | `session_picker_view` |
| ProjectConfig | `trust_level` |
| RawMcpServerConfig | `args`、`auth`、`bearer_token_env_var`、`command`、`cwd`、`default_tools_approval_mode`、`disabled_tools`、`enabled`、`enabled_tools`、`env`、`env_http_headers`、`env_vars`、`environment_id`、`http_headers`、`http_headers_helper`、`http_headers_helper_env_vars`、`name`、`oauth`、`oauth_resource`、`omit_tools_from`、`required`、`scopes`、`startup_readiness`、`startup_timeout_ms`、`startup_timeout_sec`、`supports_parallel_tool_calls`、`tool_input_schema_max_bytes`、`tool_timeout_sec`、`tools`、`url` |
| RealtimeAudioToml | `microphone`、`microphone_channel`、`speaker` |
| RealtimeToml | `transport`、`type`、`version` |
| RemoteMessageBoardConfigToml | `bearer_token`、`bearer_token_env_var`、`url` |
| ResponsesToml | `process_mode` |
| RolloutBudgetConfigToml | `enabled`、`enforce_limit`、`limit_budget`、`limit_tokens`、`prefill_token_weight`、`reminder_at_context_start`、`reminder_at_remaining_tokens`、`sampling_token_weight` |
| RolloutTraceToml | `max_bytes`、`max_payload_bytes` |
| RuntimeAgentInstancesConfigToml | `enabled`、`mode` |
| SandboxWorkspaceWrite | `exclude_slash_tmp`、`exclude_tmpdir_env_var`、`network_access`、`writable_roots` |
| SendMessageToUserAsyncConfigToml | `direct_only`、`root_agent`、`subagents` |
| ShellEnvironmentPolicyToml | `exclude`、`experimental_use_profile`、`filters`、`ignore_default_excludes`、`include_only`、`inherit`、`set` |
| SkillConfig | `enabled`、`name`、`path` |
| SkillsConfig | `bundled`、`catalog_layout`、`config`、`include_instructions`、`max_context_tokens` |
| SleepToolConfigToml | `enabled`、`mode` |
| StatusLineProviderId | `server`、`tool` |
| TokenBudgetConfigToml | `auto_compact_fallback_buffer_tokens`、`auto_compact_fallback_prompt`、`context_window_as_tool_output`、`enabled`、`guidance_message`、`reminder_message_template`、`reminder_threshold_tokens`、`use_history_notes_extension` |
| ToolRegistryConfigToml | `error_on_tool_collisions`、`turn_metadata_includes_tool_info` |
| ToolResultLogConfig | `max_bytes` |
| ToolSuggestConfig | `disabled_tools`、`discoverables` |
| ToolSuggestDisabledTool | `id`、`type` |
| ToolSuggestDiscoverable | `id`、`type` |
| ToolsToml | `experimental_request_user_input`、`image_generation`、`update_plan`、`web_search` |
| Tui | `agents_overview_grouping`、`alternate_screen`、`animations`、`auto_recap`、`close_command_center_on_chat_switch`、`collapse_turn_details`、`copy_on_select`、`copy_on_select_clear_selection`、`default_cloud_environments`、`default_hosts`、`disable_paste_burst`、`effects`、`fullscreen_transcript`、`keymap`、`max_conversation_width`、`model_availability_nux`、`mouse_scroll_speed`、`notification_condition`、`notification_method`、`notifications`、`pet`、`pet_anchor`、`presets`、`question_esc_back`、`raw_output_mode`、`recap_2026_seen`、`rendering`、`resume_cwd`、`right_click_paste`、`screen_reader_detection_done`、`session_picker_view`、`show_server_version_notice`、`show_tooltips`、`sidebar_width_percent`、`status_line`、`status_line_provider`、`status_line_use_colors`、`terminal_resize_reflow_max_rows`、`terminal_title`、`theme`、`vim_mode_default` |
| TuiAgentsKeymap | `archive`、`delete`、`fork`、`hide`、`new_task`、`new_worktree`、`next_group`、`previous_group`、`rename`、`resume`、`search`、`stop`、`toggle_grouping`、`toggle_pin` |
| TuiApprovalKeymap | `approve`、`approve_for_prefix`、`approve_for_session`、`cancel`、`decline`、`deny`、`open_fullscreen`、`open_thread` |
| TuiChatKeymap | `decrease_reasoning_effort`、`edit_queued_message`、`increase_reasoning_effort`、`interrupt_turn`、`next_permission_mode`、`open_presets`、`previous_permission_mode`、`prompt_stack_back`、`scroll_down`、`scroll_up`、`skip_question`、`toggle_voice`、`toggle_voice_mute` |
| TuiComposerKeymap | `history_search_next`、`history_search_previous`、`queue`、`redo`、`submit`、`toggle_shortcuts`、`undo` |
| TuiEditorKeymap | `delete_backward`、`delete_backward_word`、`delete_forward`、`delete_forward_word`、`insert_newline`、`kill_line_end`、`kill_line_start`、`kill_whole_line`、`move_down`、`move_left`、`move_line_end`、`move_line_start`、`move_right`、`move_up`、`move_word_left`、`move_word_right`、`yank` |
| TuiEffects | `effort`、`progress`、`shimmer`、`starfield`、`title`、`welcome` |
| TuiGlobalKeymap | `change_host`、`choose_cloud_environment`、`clear_terminal`、`close_sidebar_tab`、`copy`、`equalize_pane_widths`、`find_transcript`、`focus_activity`、`focus_main_composer`、`focus_pane_left`、`focus_pane_right`、`focus_sidebar_content`、`focus_sidebar_tabs`、`hide_all_sidebars`、`hide_pane`、`leader`、`maximize_pane_width`、`minimize_pane_width`、`move_divider_left`、`move_divider_right`、`open_agents`、`open_external_editor`、`open_transcript`、`queue`、`resize_panes`、`select_transcript`、`sidebar_down`、`sidebar_up`、`submit`、`toggle_fast_mode`、`toggle_pane_zoom`、`toggle_raw_output`、`toggle_shortcuts`、`toggle_side_conversation`、`toggle_vim_mode` |
| TuiKeymap | `agents`、`approval`、`chat`、`composer`、`editor`、`global`、`list`、`pager`、`vim_normal`、`vim_operator`、`vim_search`、`vim_text_object` |
| TuiListKeymap | `accept`、`cancel`、`jump_bottom`、`jump_top`、`move_down`、`move_left`、`move_right`、`move_up`、`page_down`、`page_up` |
| TuiPagerKeymap | `close`、`close_transcript`、`find`、`half_page_down`、`half_page_up`、`jump_bottom`、`jump_top`、`mark_markdown`、`page_down`、`page_up`、`scroll_down`、`scroll_up` |
| TuiRendering | `lists`、`math`、`mermaid`、`tables` |
| TuiVimNormalKeymap | `append_after_cursor`、`append_line_end`、`cancel_operator`、`change_to_line_end`、`delete_char`、`delete_char_backward`、`delete_to_line_end`、`enter_insert`、`enter_replace_mode`、`find_backward`、`find_forward`、`insert_line_start`、`jump_bottom`、`jump_top`、`move_down`、`move_left`、`move_line_end`、`move_line_start`、`move_right`、`move_up`、`move_word_backward`、`move_word_end`、`move_word_forward`、`open_line_above`、`open_line_below`、`paste_after`、`paste_before`、`redo`、`repeat_last_change`、`replace_char`、`start_change_operator`、`start_delete_operator`、`start_yank_operator`、`substitute_char`、`substitute_line`、`till_backward`、`till_forward`、`undo`、`yank_line` |
| TuiVimOperatorKeymap | `cancel`、`delete_line`、`motion_down`、`motion_find_backward`、`motion_find_forward`、`motion_jump_bottom`、`motion_jump_top`、`motion_left`、`motion_line_end`、`motion_line_start`、`motion_right`、`motion_till_backward`、`motion_till_forward`、`motion_up`、`motion_word_backward`、`motion_word_end`、`motion_word_forward`、`select_around_text_object`、`select_inner_text_object`、`yank_line` |
| TuiVimSearchKeymap | `backward`、`forward`、`next`、`previous` |
| TuiVimTextObjectKeymap | `backtick`、`big_word`、`braces`、`brackets`、`cancel`、`double_quote`、`parentheses`、`single_quote`、`word` |
| UpdatePlanToolConfig | `enabled` |
| WebSearchLocation | `city`、`country`、`region`、`timezone` |
| WebSearchToolConfig | `allowed_domains`、`context_size`、`location` |
| WindowsToml | `allow_mxc`、`sandbox` |
