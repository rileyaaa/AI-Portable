# 测试证据与发版门槛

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

发布前至少在实际解压出的候选 Windows 包验三个 BAT、双开和退出、Y/N/N 清理及保护、代理、中文加空格、原始工具与依赖、浏览器和 MCP。动态按能力分别验证传递、覆盖顺序和实际收效。每次更新附准确源码、ZIP/manifest/SHA256SUMS 三件及首个失败日志，不用旧工件当新的证明。真实 Google 授权后第二次的重开与输入重影、真实 Codex OAuth/云模型、物理 ADB 或环境相关行为未实测时不得勾过。

以前发布的摘要、回退与版本差异见[版本记录](releases/README.md)；旧测具状态不是现行产品故障。

## 已入库基线与此次最终自查

Windows [#51534557573](https://github.com/rileyaaa/AI-Portable/actions/runs/51534557573) 已通过 15/15 组、入库 7/7，源码 `df4bd8fdfbae7940532ad736101d5d4b46dc6fcc`；8,732 文件，ZIP SHA-256 `8682ed408690b77fb7f9fbfdb0d3d7e2b20cdf08f1c68138f8d27a3d8483d843`，inventory `f9a7a356b8134c3ed66ace2f875c100f18d0c6c4cdd6a73effc3896bc1cd7e9c`。已实证真实两套 NTFS 卷非同卷换盘符、原路径移开、清理 NNN/YNN 的取消/确认、保存的 G 工作目录/模型/显示再读取、两次重开、合成凭据及扩展哈希、四组双开、实际 Chromium MCP 页面、原生 Node TLS 与 13 类帮助选项。无 ZIP 上传或发版。

最终自查另发现 Corepack 0.35+ 的 Node 内建代理开关需在子进程启动前生效。用同版本官方 Linux Node 26.15.1 与包内 Corepack 0.37.0、无外部请求的本地 HTTP/SOCKS/TLS 证据，旧入口只设置代理变量实际直连；修正后按明确代理/直连设置处理。Linux 结果不能替代修改后 Windows 的实入口。该回归加入常设 01/02，旧收据仍只证明旧源码。临时接纳流程已退役。最终本机单元共 60 套、767 例，36 个平台／依赖限制跳过，其余通过；追加参数差异正反 1 例通过。原生代理 8 例、TLS 2 例和 npm wrapper 20 例另计。重新从冻结产品源码打包 8,732 件，与 Windows 已验库存相比零增零删，仅 7 个 Node 包装文件和生成的清理器哈希变化；新成员摘要 `c721d0654a0739cefae90818b09310a8c68bc5c5d1ea6a169d5cdd39ef0584c5`。包内没有测试文件、个人数据或发布附件；该库存仍待本轮真 Windows 验收。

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
| 13 维护 | 4 个常设纯手动入口，覆盖核心、工具/功能验收、已验候选发布、模型更新；无 push/定时/门铃。一批通过后才认可新母本。 |
| 14–16 实测、顺序和授权 | 已入库基线是实际 Windows，新改动需同一最新候选 Windows 回归。不加未确认选项/迁移器，不自动发布。 |


### 独立复核追加验收

以主线 `7946590` 的两个复核提交为母本，保留新增 MCP 长期设置和未恢复原件、代理字段约束及打包锁。真实本机清理 36/36：四种个人 MCP 配置路径，连续取消/确认/清理不改字节。Windows 同一 ZIP 还必须验证初始不含这四类个人文件、NNN/YNN 及重复 YNN、隔离与重启，Codex 原生 MCP list 在显式双重许可前后再关闭；Google 官方 `agy mcp list` 实际列出本地配置，如官方账号拦截则明确 NOT_RUN_AUTH。没有用模拟结果冒充原生已验。

参数语义/类型/默认/枚举、实际 npm 181 定义和本地原生 transport 5/5、ADB 及浏览器配对独立覆盖与全部原件回退均取得本机证据（非 Windows 执行）。[非核心四态机器可读清单](../ci/ai-upgrade/noncore-review.json) 记录官方来源、当前摘要、候选兼容和保留原因。

最后一次 02 `full` 必须测试实际新解包产品：原生两核心、两 NTFS 卷、真实 Codex 三模式 TUI 审批和拒绝的沙箱边界、真实包内 Python 49 依赖、真实 Chromium/MCP、三个 BAT 及连续复用；只有实际到达本机服务、工具返回和审批结果才算相应运行通过。Google 真人账号/云模型、认证后聊天重影、物理 ADB、实际外部第三方账号操作仍分别未验。静态检查、合成模型（真实程序调用）与真人服务不混算。
