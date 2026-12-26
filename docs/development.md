# 开发与维护记录

本文只记录开发里程碑。当前操作见[维护指南](maintenance.md)，测试分母与边界见[测试证据](testing.md)，已发行的包、摘要及回退见[版本记录](releases/README.md)。

## R3 验收与发布

- [同版本复验 #51742354768](https://github.com/rileyaaa/AI-Portable/actions/runs/51742354768) 完成 Windows 补验，修复 PDF 测试的 SQLite 文件占用，未修改产品逻辑。
- 维护入口统一为 01 至 04。首次发布与补发使用相同的验收条件。03 按完整标签选取专项说明，常规升级自动比较已发布版本，回读发布正文与三件资产。

## R3 收敛

- [7f3e749 开发基线](https://github.com/rileyaaa/AI-Portable/commit/7f3e7492cfdc3333ab5c23f75d327c59c7f409b4)：统一配置和三个入口、便携式浏览器及共享技能的原有测试基础。
- [e4c6c61](https://github.com/rileyaaa/AI-Portable/commit/e4c6c61187d8717315817204f0c1db6a0d3a25d0)：按旧发布包实际字节建立组件清单，核对完整 ZIP、逐文件摘要和源码 LFS。
- [46d026e6](https://github.com/rileyaaa/AI-Portable/commit/46d026e6781e8d2ec90c9c7cf8239e2c7fc2ca7a)：隔离不初始化运行目录；修复缺失固定 TOML 的厂态恢复，同时保留已有用户配置。
- [2fccb59d](https://github.com/rileyaaa/AI-Portable/commit/2fccb59d72f6d3902f6fd1aec51fc8e6409835db)：固定的官方工具候选与原生验证只在临时包内进行；没有变更已发包或把候选当正式。
- [ed6c04a6](https://github.com/rileyaaa/AI-Portable/commit/ed6c04a60f44463c13c6a0204f129fc1cded4ed4)：隔离检查在真 Windows 固定了启动前残留，不创建常规运行目录。
- [871fdf4a](https://github.com/rileyaaa/AI-Portable/commit/871fdf4a2446834987408471a7caabdc427c6f8b)：候选 ADB 精确校验不降低设备运行门槛。
- 将常用维护收敛为手动分层。查新、技能验证、整包及跨盘不使用发版入口；完整的历史快照仍能回读。
- [51699525165](https://github.com/rileyaaa/AI-Portable/actions/runs/51699525165)：01 maintain 真 Windows 整包验证、Cherry 目录与 Antigravity 1.6.4 自动入库，Codex 0.180.0 不变；该次收据和独立重建同摘要，未发版。

## 正式发布索引

- 私有 0.179.0 R2 RC1 的原发布、同标签替换、预检和回退证据保存在[版本记录](releases/README.md#01790-r2-rc1)。不要清除仍被该恢复流程使用的收据，不用已过期的 artifact 制作新版。
- 老版环境变量逐项结果、真账号和特殊终端未验证项保存在[环境审计](environment-audit.md)。
- [完整历史记录（重整前固定提交）](https://github.com/rileyaaa/AI-Portable/blob/7f3e7492cfdc3333ab5c23f75d327c59c7f409b4/docs/development.md)仍可追溯全部旧 Windows 构建、Android 工具、OCR、SSH、传输、浏览器案例与未确认事项；不把旧版本的失败或通过套到新包。
