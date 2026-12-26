# 测试证据与发版门槛

操作入口见 [Actions 使用指南](maintenance.md)。核对一次验收时，先比对源码提交、ZIP SHA-256 和包内成员摘要，再看这轮实际运行的步骤。版本号相同或部分作业通过，都不能替代完整收据。

## 发布前先看哪份证据

以 [main 的验收收据](../ci/ai-upgrade/accepted.json) 为准。对照 [main 提交记录](https://github.com/rileyaaa/AI-Portable/commits/main) 与[运行列表](https://github.com/rileyaaa/AI-Portable/actions/workflows/core-upgrade.yml)。03 只接受符合条件的入库提交，后续提交即使仅改维护文档也需要重新核对。以下是固定时间的测试记录，发行包摘要以发布页的 `SHA256SUMS` 为准。

### 2026-12-25 同版本复验

[01 revalidate #51742354768](https://github.com/rileyaaa/AI-Portable/actions/runs/51742354768) 由 `95a73278` 启动，Windows 作业 22/22 步成功（含准备和收尾），收据 11/11 类必测项通过。[15f0a81](https://github.com/rileyaaa/AI-Portable/commit/15f0a81d2d480d021f98d14744454f2e1e210968) 只提交新收据，未发布。

- PDF 21、启动入口 8、IPv4/IPv6 SOCKS 3、PyInstaller 1，共 33/33 通过。另有一项仅适用于非 Windows 的全形输入重定向测试按条件跳过。可用 02 的 `remaining` 单独复核。
- [前次 #51728156773](https://github.com/rileyaaa/AI-Portable/actions/runs/51728156773) 因 PDF 测试清理时 SQLite 文件仍被占用而失败。已显式关闭连接并验证关闭后的查询会失败，上述 Windows 复验已覆盖。
- 两套目录的 Codex 原生审批动作 18/18 通过。跨 NTFS 卷核对 8,732 个成员。该轮 ZIP 的 SHA-256 为 `b538a5f7f4d4f4f01dd32c38e6962355def476a1971b87f7fc8af2833453688e`，成员摘要与下一节的维护候选相同。

### 2026-12-25 核心与 Cherry 入库

**[01 maintain #51699525165](https://github.com/rileyaaa/AI-Portable/actions/runs/51699525165) 已通过并入库。** 2026-12-25（UTC+8），原启动源码 `325dc8c`，入库提交 [d6ec902](https://github.com/rileyaaa/AI-Portable/commit/d6ec9023dea70474d1a82386c35ae80f3f4fa8fd)。Windows 第 4–19 步全部通过；入库远端 LFS 与 main 已读回，release 作业为 skipped。

- Codex 0.180.0 / Antigravity 1.6.4，8,732 个成员，发布候选 641,334,974 bytes，ZIP SHA-256 `eb8374bff90abb55fd1c29e234ffd2178a260f55a4e6244db642dc726d1e8407`，成员映射 `c2455a34f7b7bfa3665010d27102867eaf7d8608fdb58021a258b9f85be55948`。独立本地按相同源与 zlib 1.3.1 重建，逐字节同 Windows 候选；正式 03 的本机非发布 context/verify 亦通过。
- 两套真实 Windows 目录的 Codex 原生审批 18/18，普通权限路径的冷启动及安全转智能内写实证均 exit 0、规范 CWD 相符；外部哨兵不变、旧 0700 管理员专属目录由官方原版再证拒绝。未更改产品沙箱。
- 真实清理后 MCP 配置保留、G 复开、跨两个 NTFS 卷、50 个 Python 分发/46 依赖边/24 实际导入、Corepack 代理 24/24、TLS 6/6、npm 15/15、Chromium MCP 页面均通过。云端真人账号、Google 登录后二次打开、模型/思考服务、输入重影与线上任务审批次数仍未验证。
- [02 full #51689084800](https://github.com/rileyaaa/AI-Portable/actions/runs/51689084800) 已以 `325dc8c` 完成上一整包（AGY 1.6.3）全部步骤；不能替代本轮新核心 Windows 证据。

### 早期 02 整包验证

**[02 full #51638928020](https://github.com/rileyaaa/AI-Portable/actions/runs/51638928020) 已通过。** 2026-12-25（UTC+8），提交 [cfa45e4](https://github.com/rileyaaa/AI-Portable/commit/cfa45e495b2d308182185846bcc55c713c1a53b6)，verify 作业 16 步全部成功，包含准备和收尾步骤。

- 整包 8,732 件。移动到另一真实 NTFS 卷后，运行前逐件核对一致。
- ZIP SHA-256 为 `eec2639931c917ed90a5e8a8715082d045fe20da1b38c0deb1bc83b7bff03623`。
- 成员清单 SHA-256 为 `592b7f0e5d54b82f12a6329c1dc7aa33d597cf16d2c13bccc366f3ac01594d40`。
- 第 7 步的两套目录共 18 项原生审批动作通过。第 11 步中带有 `FAIL` 的冷启动行来自故意注入错误的单元测试，后续已改为在测试内核对该行。真实冷启动结果均为 PASS。
- 第 11 步参数与工具网络检查通过。清理后四份用户配置保持原样，Codex 的关闭、开启、再关闭三轮实际任务通过。Google 原生 MCP 列表需要真人登录，记录为 `NOT_RUN_AUTH`。

## 当前验收范围

| 检查 | 能确认的结果 | 仍需单独确认 |
|---|---|---|
| 参数清单 | TOML 字段、类型、枚举、范围和默认值，原生帮助与受管选项差异 | 每个参数的业务效果 |
| 整包启动 | 真实 BAT 入口、模型选择、三种权限的本地任务、Google 菜单偏好与配置重读 | 已登录聊天中的审批次数和显示效果 |
| 清理 | 保留与重置工作区、取消、确认、复开和四份扩展配置的逐字节复核 | 真人账号能否继续使用以及外部服务状态 |
| MCP 配置 | Codex 关闭、开启、再关闭三轮原生列表，Google 在未登录时尝试读取 | Google 若要求登录，摘要单列未验证 |

以上为检查范围。每次以当次 Actions 对应的提交、ZIP 摘要和任务结论为准。

发布前至少在实际解压出的候选 Windows 包验三个 BAT、双开和退出、Y/N/N 清理及保护、代理、中文加空格、原始工具与依赖、浏览器和 MCP。动态按能力分别验证传递、覆盖顺序和实际收效。每次更新附准确源码、ZIP/manifest/SHA256SUMS 三件及首个失败日志，不用旧工件当新的证明。真实 Google 授权后第二次的重开与输入重影、真实 Codex OAuth/云模型、物理 ADB 或环境相关行为未实测时不得勾过。

以前发布的摘要、回退与版本差异见[版本记录](releases/README.md)；旧测具状态不是现行产品故障。

## R3 原始需求复核

| 范围 | 交付证据／尚有限制 |
| --- | --- |
| 1–4 目的、资产、稳定版本、扩展 | 固定发行清单、LFS 全量核、[组件取舍](tools.md)、随包技能与扩展入口测试。不能把未验证的新版原件或未经授权再分发组件直接塞入 ZIP。 |
| 5 参数与环境 | [配置分类与版本差异](variables.md)：官方文档、原生帮助、AST 与实际赋值／覆盖／消费分别取证。未公开的内部选项和真人服务效果不猜测。 |
| 6 目录与配置 | 独立认证及 data/extensions、纯数据 TOML、包内共享工具；不混用另一 AI 的凭据和工作状态。 |
| 7 启动 | 原 BAT、模型和思考选取、三权限模式、中文、代理与并行实测；真人 OAuth、账户模型资格和 Google 认证后重开/聊天显示待验。 |
| 8–9 隔离和清理 | 真冷启动只读、包内状态及拒绝危险链接、NNN/YNN 取消/确认、保留工作目录和菜单偏好、单文件加密恢复；清理不解除安全守门。 |
| 10 工具共用 | 原生 Node/Python/CLI、真实 Chromium、MCP 和 TLS，另验本次 Corepack 代理修正；物理 Android 设备和部分外部服务另验。 |
| 11–12 文档和纯净 ZIP | 根 README + docs，包内用户说明和许可保留；仓库开发文件、缓存和用户认证数据不得入 ZIP；逐成员哈希。 |
| 13 维护 | 4 个常设纯手动入口，覆盖核心、工具/功能验收、发布和模型更新。日常选 01 的 maintain，见[使用指南](maintenance.md)。 |
| 14–16 实测、顺序和授权 | 已入库基线是实际 Windows，新改动需同一最新候选 Windows 回归。不加未确认选项/迁移器，不自动发布。 |

## R3 回归记录

以下保留关键节点。完整排查记录和旧摘要可查阅[整理前的测试记录](https://github.com/rileyaaa/AI-Portable/blob/cfa45e495b2d308182185846bcc55c713c1a53b6/docs/testing.md)。

| Windows 运行 | 当次结论 |
|---|---|
| [#51567429842](https://github.com/rileyaaa/AI-Portable/actions/runs/51567429842) | `82634bae` 打包 8,732 件。隔离、双开、代理、参数、依赖、MCP、DPAPI 和跨卷通过，审批及清理需补测 |
| [#51585749075](https://github.com/rileyaaa/AI-Portable/actions/runs/51585749075) | `c2f2875f` 整包 11/12 通过。清理后 MCP 关闭、开启、再关闭均实测，配置原件保持不变 |
| [#51594193378](https://github.com/rileyaaa/AI-Portable/actions/runs/51594193378) · [#51601652681](https://github.com/rileyaaa/AI-Portable/actions/runs/51601652681) | 修正测试对拒绝按钮的假设后，安全模式默认拒绝、手动拒绝和单次允许均通过 |
| [#51607208078](https://github.com/rileyaaa/AI-Portable/actions/runs/51607208078) · [#51614136440](https://github.com/rileyaaa/AI-Portable/actions/runs/51614136440) | 智能模式工作区内写入遭拒。新开与从安全切换两条路径都复现，进一步核对受限进程的权限 |
| [#51628119245](https://github.com/rileyaaa/AI-Portable/actions/runs/51628119245) | `6d103df` 的 profiles 通过。两套目录各 9 项动作，共 18 项。另做 4 个原版对照 |
| [#51631527093](https://github.com/rileyaaa/AI-Portable/actions/runs/51631527093) | 同一提交的 full 在第 11 步失败。测试未关闭 SQLite 连接，另有 Windows 短路径别名比较问题。修复见 [cfa45e4](https://github.com/rileyaaa/AI-Portable/commit/cfa45e495b2d308182185846bcc55c713c1a53b6) |

### Windows 智能模式的目录权限与对照命令

[51624344464](https://github.com/rileyaaa/AI-Portable/actions/runs/51624344464) 中，冷启动和从安全模式切换后都出现访问拒绝。用户临时目录下的对照也显示 protected_acl=true、administrator_owner=true、user_add_file=false。此前的两个对照条件有误。

- [CPython 3.12.10 的 mkdtemp](https://github.com/python/cpython/blob/v3.12.10/Lib/tempfile.py) 以 0700 创建目录，[Windows 实现](https://github.com/python/cpython/blob/v3.12.10/Modules/posixmodule.c) 使用受保护的 DACL 和 OWNER RIGHTS。管理员组为所有者时，不能据此推断普通账号有写入权。换父路径后仍用相同创建方式会重现问题。
- [Codex 0.180.0 的 sandbox 子命令](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/cli/src/debug_sandbox.rs#L808-L844) 对旧式配置默认只读。原版对照现显式传入 `-c sandbox_mode="workspace-write"`，保留相同的可写根、断网和受限后端。此选项只用于原版对照。

01 的 Windows 候选与 02 的 profiles、full 使用同一验收脚本。在 RUNNER_TEMP 原子创建仅系统、管理员和运行账号可用的新目录，另在用户临时目录按默认继承创建独立目录。两处都必须完成冷启动两项及三模式七项，工作区内普通写入必须实际落盘，工作区外哨兵必须保持原样。额外保留旧 0700 目录的原版对照，只有实测管理员专属且实际拒绝访问、文件未产生才记作对应负例。任何负例都不能抵消产品内写失败。未修改已存在的目录权限、产品启动器或信任策略。

## 前期基线与独立证据

Windows [#51534557573](https://github.com/rileyaaa/AI-Portable/actions/runs/51534557573) 已通过 15/15 组、入库 7/7，源码 `df4bd8fdfbae7940532ad736101d5d4b46dc6fcc`；8,732 文件，ZIP SHA-256 `8682ed408690b77fb7f9fbfdb0d3d7e2b20cdf08f1c68138f8d27a3d8483d843`，inventory `f9a7a356b8134c3ed66ace2f875c100f18d0c6c4cdd6a73effc3896bc1cd7e9c`。已实证真实两套 NTFS 卷非同卷换盘符、原路径移开、清理 NNN/YNN 的取消/确认、保存的 G 工作目录/模型/显示再读取、两次重开、合成凭据及扩展哈希、四组双开、实际 Chromium MCP 页面、原生 Node TLS 与 13 类帮助选项。无 ZIP 上传或发版。

| 层级 | 证据与限制 |
| --- | --- |
| 真实发行读回 | 从上一正式 ZIP 逐个核 8,726 个成员、SHA256SUMS 与完整 ZIP 摘要，见[组件清单](tools.md)。该发行不等于 R3。 |
| R3 原生基线 | [Windows #51406141304](https://github.com/rileyaaa/AI-Portable/actions/runs/51406141304) 的双核心、Chromium、三个入口和清理。本轮代码变更须分别复验，原有结果不能替代新候选。 |
| R3 隔离修复 | [Windows #51487942173](https://github.com/rileyaaa/AI-Portable/actions/runs/51487942173) 成功构建纯净包，较严格的首次未运行检查未达，其他完整套件跳过；后续定位为 WinPS 5.1 启动时另写 JIT 配置，并非 SHA 核验失败。 |
| 工具更新 | [Windows #51489051339](https://github.com/rileyaaa/AI-Portable/actions/runs/51489051339) 验证六个原件的来源与摘要；原生测具首次因 Windows 环境名称大小写错误退出。 |
| R3 冷启动隔离与升级候选 | [Windows #51490084923](https://github.com/rileyaaa/AI-Portable/actions/runs/51490084923)：首次隔离返回 0，包内没有新增或移除条目，包外空合成档案不变。新版 Node/CPython 和 Chromium/CDP/MCP 原生通过；ADB 原生版本通过，但包内 Google 离线检查正确挡下了未同步的固定 ADB 版本。 |
| R3 ADB 定向 | [Windows #51491281512](https://github.com/rileyaaa/AI-Portable/actions/runs/51491281512)：2/2 作业成功，8,732 个成员，ZIP SHA-256 78fece52b3f3db5395dbce25bbb7c6a0fd9a4f41052a10ea8f8e9dfc1ae265ef。原始 BAT、冷启动隔离、四组双开、模型配置、代理和清理 Y/N/N 的取消及确认均通过；Google DPAPI 使用合成数据，候选 ADB 未启动设备。无上传工件。 |
| 备用工具全包候选 | [独立候选记录](../ci/ai-upgrade/tool-candidate-evidence.json)：私下重建包含 Node 26.15.1 与 CPython 3.14.11 的 ZIP：8,732 件，640,458,407 bytes，SHA-256 `4ede7969f21f04e4eebf7c5747e56f8dc7521d3b04adde637fc3df11b8051f8e`。逐件读回已过，没有上架、写入 LFS 或在 Windows 对此 ZIP 整包验收。 |
| 纯数据与包组成 | [测试目录](../tests/)的本地单元和固定场景，不取代真 Windows 终端、独立代理、宿主边界和物理设备。 |
