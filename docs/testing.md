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

## 当前验收范围

| 检查 | 能确认的结果 | 仍需单独确认 |
|---|---|---|
| 参数清单 | TOML 字段、类型、枚举、范围和默认值，原生帮助与受管选项差异 | 每个参数的业务效果 |
| 整包启动 | 通过真实 Windows 控制台依次选择两个客户端的三种模式，在代理选择页取消，复查 Google 偏好与配置 | 已登录聊天中的审批次数和显示效果 |
| 清理 | 保留与重置工作区、取消、确认、复开和四份扩展配置的逐字节复核 | 真人账号能否继续使用以及外部服务状态 |
| MCP 配置 | Codex 关闭、开启、再关闭三轮原生列表，Google 在未登录时尝试读取 | Google 若要求登录，摘要单列未验证 |

以上为检查范围。每次以当次 Actions 对应的提交、ZIP 摘要和任务结论为准。

## 已入库基线与历史自查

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

最后一次 02 `full` 必须测试实际新解包产品：原生两核心、两 NTFS 卷、真实 Codex 三模式 TUI 审批和拒绝的沙箱边界、实际解压包的 50 项 Python 依赖（校验脚本只从仓库加载，检查包内锁、安装版本和生效依赖，另选代表模块导入和实测）、真实 Chromium/MCP、三个 BAT 及连续复用；只有实际到达本机服务、工具返回和审批结果才算相应运行通过。Google 真人账号/云模型、认证后聊天重影、物理 ADB、实际外部第三方账号操作仍分别未验。静态检查、合成模型（真实程序调用）与真人服务不混算。


### R3 整包验收及定向补验

[Windows #51567429842](https://github.com/rileyaaa/AI-Portable/actions/runs/51567429842) 对 `82634bae` 的 8,732 个文件完成真实 Windows 打包，ZIP SHA-256 `38e64715d26441a79c80442e656c53ea21efc9a0b9e0170090cc6b7e7d3596c1`。整包隔离、两入口、双开、代理、原生 13 组参数帮助/配置、50 个安装依赖/46 条生效依赖/24 个原生导入、Corepack 24 个路径、npm 15 个路径、浏览器 MCP、DPAPI 同账号单档恢复与跨 NTFS 磁盘均实际通过。清理 N/N/N、Y/N/N 取消、确认、连续清理、配置和凭证哈希、工作区重启也已通过；但原生三模式审批和清理后 Codex MCP 最终读取未达标。Google MCP 原生列表要求登录，保留配置字节已通过，认证后的使用仍未验。

保留独立复核 cc409542 的原生命令 schema 兼容及去敏诊断、MCP 启用/禁用和原件保留断言；进一步改用正常任务实测而非直接调用管理入口。两处验收改用正常受控路径，不改产品：先从实际菜单获得所选模式配置，再用同样审批、沙箱、网络与模型设置进入便携入口已支持的初始提示 TUI；如有原生 Folder access，只选 Open restricted（不更改信任）。MCP 管理子命令本来有意被拦截，保留拦截，改用正常 `exec` 及本地模拟模型实际发现与读取两个保留的只读 MCP，关闭／开启／关闭三轮。官方同版本 Linux 核心已实际复验后者三轮以及初始提示产生标准 Responses 请求；不作为 Windows 原生审批成功。使用现有 02 `profiles` 可只重验这两块及原配置模型测试，既有 `full` 与正式候选仍保留完整门槛。补验未通过前不定稿。


[Windows #51585749075](https://github.com/rileyaaa/AI-Portable/actions/runs/51585749075) 对 `c2f2875f` 再次完整运行 scope=full，同一 8,732 个成员摘要 `592b7f0e5d54b82f12a6329c1dc7aa33d597cf16d2c13bccc366f3ac01594d40`，实际 ZIP SHA-256 `d358c0bf70a2cfd9755af61fc02335cc5566cf3ff2c47488de4abab41f21ae17`。11/12 验收步骤成功：新增的清理后 Codex MCP 正常任务关闭／开启／关闭三轮已在真实 Windows 通过，管理命令仍拒绝，四份配置原件不变；Google 原生命令仍需登录。两 NTFS 卷、其余原生工具与隔离均再次成功。唯一未过是第7审批治具的第二次 BAT 尚未启动：治具错误地把四个受保护权限字段写进 `env.local.ps1`，正是产品预设保护所禁止的。保留独立复核 6b189f42 的原预设唯一值及原件恢复守门，先核产品实际菜单选择，再在经过校验的临时 ZIP 内按既有主预设 `env.ps1` 的正常设置方式写入四个等价字段，测试结束恢复其原字节；本地数据项使用产品真实 allowlist 做前置检查。官方同版 Linux 还真实观察到 TUI 另行发送会话标题请求，合成模型按官方标题指令严格区分旁请求，只有实际 shell 返回才进入下一项，不把标题当工具输出。真实 Linux 非交互拒绝请求已取得原生工具回执，未写目标；真实 TUI 审批仍须 Windows 定向补验，不能替代。请使用已有 02 `profiles` 复验，不重跑已成功的完整矩阵、不发版。

[Windows #51594193378](https://github.com/rileyaaa/AI-Portable/actions/runs/51594193378) 针对 `ddf1919f` 的 profiles 实测：同 ZIP 成员重建、原生模型配置烟测、保留 MCP 正常任务均通过；安全模式实菜单、等价主预设、第二次 BAT 及原生 Open restricted 通过。唯一未过为治具等待不存在的拒绝按钮。独立使用已校验官方 Linux 0.180.0、隔离本地合成模型，真实命令审批事件可用决定为 accept / prefix / cancel，非 decline。官方固定版本 UI 把 cancel 显示为 No, and tell Codex what to do differently，按 n 中断当前回合；新治具在实际原生 TUI 观察当前命令与真实选项、待重绘就绪才按 n，在关终端前从包内原生 SQLite 读到新回合 interrupted 且该命令 declined，目标未产生，已真实通过。分别启动每项正常初始提示，取消不强求后续模型调用，允许写入仍须实际文件与原生模型回执同时通过。原位 y 单次允许的真实 UI 与工具回执已到达，但云端 Linux 嵌套沙箱在 app-server socket 目录 0700 检查拒绝执行，文件断言未过；不规避宿主隔离、不计 Windows 或已允许写入的验收。继续用现有 02 profiles 实测全部模式，专项真通过后按用户要求做最终 full，未确认前不发版。

[Windows #51601652681](https://github.com/rileyaaa/AI-Portable/actions/runs/51601652681) 针对 `7fcb7de` 的 profiles 实测：产品库存仍为 8,732 件、摘要 `592b7f0e5d54b82f12a6329c1dc7aa33d597cf16d2c13bccc366f3ac01594d40`；原生配置烟测、清理后 MCP 再过。Codex 安全模式 3/3 真实通过：默认拒绝；原生 n 拒绝后 SQLite 证明中断与命令拒绝；原生 y 单次同意实际产生正确文件，三种均验证所选主预设和原生回执。智能模式所选 workspace-write 配置及正常启动已过，第一条普通工作区命令返回但未产生文件；以后独立动作未跑，原结果不能算全部通过。官方 [0.180.0 Windows 沙箱测试](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/tests/suite/mcp_sandbox_tests.rs) 明确使用普通 Set-Content 以兼容 PowerShell Constrained Language。另以校验原件 Microsoft PowerShell 7.7.1 Linux 独立复现 4/4：普通语言旧 .NET 写与新 cmdlet 均成功，受限语言旧方法返回错误不写入、新普通 cmdlet 精确写入同一字节。上轮 Windows 没留下实际 shell 失败错误，故此复现实证是确切测试命令兼容缺陷而非结论性 Windows 唯一根因。统一各模式为原生普通 cmdlet、保留原本 unelevated、精确工作区/临时目录、审批与外部哨兵；真实退出码及已知错误类别、PowerShell 错误 ID 单独记录，不泄露路径或原文。每个独立动作实际失败仍必标失败，允许其余独立动作取得结果，拒绝后的任何内容变化立即停止。专项、full 绿色才定稿；Google 真人账号权限审批仍单列未验。

[Windows #51607208078](https://github.com/rileyaaa/AI-Portable/actions/runs/51607208078) 针对 `aebe4ca` 同一 8,732 成员库存完整取得三模式七个独立动作：6/7。安全默认原生拒绝 exit 1、手动 n 拒绝中断、y 单次放行实际内写 exit 0，三项全部通过；智能外部默认拒绝与明确拒绝通过，唯普通工作区内标准 Set-Content 返回 exit 1 / file-access-denied（无 PowerShell 错误 ID），文件确实不存在；YOLO 同一标准命令直接实际内写 exit 0。清理后保留 MCP 和原配置/模型 smoke 再通过。标准 cmdlet 的兼容改进没有解决此真 Windows 问题，故不能再将其归因于 .NET 或认定语法是唯一根因；本轮仍不能定稿。

按用户复核加入独立同 ZIP 的智能冷启动（普通内写及外部哨兵）与安全→智能共用包对照，二者均是真正启动 BAT、保持 Open restricted 不信任项目；同一套既定七动作仍须通过。普通命令用实到达标记及 Get-Location 路径比较 (只记匹配布尔值、不公布路径) 区分 shell 未启动与工作目录/写入问题。读原生模型实际 filesystem 上下文并仅记工作区/临时写根布尔值；在自有暂存目录只读比较安全前后/智能前后普通 ACL 与原生自生 capability，标识均不外传。失败时用同一真实智能模式额外执行一次普通只读当前子进程令牌查询（TOKEN_QUERY，不修改令牌/ACL，不授予权限）并记受限、elevation 和 capability 匹配布尔值；再用同版原版 codex sandbox，在新 ASCII 与中文空格临时目录内使用明确 unelevated、仅工作区和临时目录可写/禁止联网的新配置，对照正式 PowerShell 内写及外部哨兵。只允许正常受限命令，不绕产品保护、不默认改其他沙箱；原产品普通写入失败仍不通过。已使用同版实际 Linux 原生 TUI 验明 Open restricted 后模型元数据依然包含正确工作区和临时目录可写、非 unrestricted；不等同 Windows 实际权限。真实 Microsoft PowerShell 解析器验证 ACL 查询语法，实际受限语言模式运行新普通命令得到 shell 已进入、实际工作目录匹配、exit 0 和精确文件字节；不宣称 Windows ACL 或令牌已查完。所有新 Windows 对照尚待一次实际专项验收，结果出来前不猜 ACL、路径、切换残留或宿主根因。

[Windows #51614136440](https://github.com/rileyaaa/AI-Portable/actions/runs/51614136440) 针对 `749deb9`：相同 8,732 个成员，真实九动作 7/9（安全 3、智能外部保护 3、YOLO 1）；全新智能冷启动与安全→智能转入均是普通内写 exit 1 / file-access-denied，shell 真实进入但原始 CWD 字符串不匹配；两者的原生模型有效 managed workspace/tmp 可写均可见、未见额外显式写根。ACL 真证：两组 work/tmp 开始均为 Administrators 所有、宿主 elevated，普通当前用户和 ordinary group 均无 AddFile allow，管理员有；智能执行后原生成功添加对应工作区/临时 capability AddFile allow，无对应 deny；安全前后未发现新增 readonly capability deny。说明失败并非仅因安全切换残留；官方 [0.180.0 restricted-token 源码](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/windows-sandbox-rs/src/token.rs) 使用 LUA_TOKEN 与 WRITE_RESTRICTED，[Microsoft 受限令牌文档](https://learn.microsoft.com/en-us/windows/win32/secauthz/restricted-tokens) 明确 Windows 同时检查普通启用 SID 与受限 SID，均满足才允许，故管理员权限/真正普通用户 DACL 是强根因线索，但令牌探针两次 command-not-found 尚无进程令牌实值，不认定唯一根因。两次原版对照 exit 2 无 shell、无 native capability，不能算独立原版拒绝。已通过同版官方原生本机 CLI 实证 `sandbox -C` 无 --permission-profile 是解析错误（exit 2）；改为进程工作目录 + `sandbox --` 读正常 config，参数已被接受，Linux 隔离仍按原限制拒绝执行，非 Windows 通过。清理后 MCP 和 profile smoke 再通过。

下一轮只在 GitHub hosted 仓本身账号的标准 LOCALAPPDATA/Temp 中另建唯一一次性正常继承权限的目录，先只读确认拥有普通用户/组 AddFile allow；若条件不符，诚实显示缺件，不创建或修改任何 ACL、所有权或全局设置、不访问本人机器。原 D:/runner temp 的冷/热及三模式完整失败仍为失败；另在该天然普通用户目录使用同一 ZIP 独立冷智能及完整七动作、原生 token 查询与 ASCII/中文空格同配置原版对照，既定外部哨兵仍必须未变。CWD 新增 Resolve-Path 规范化比较及查询子进程自身 CWD samefile 布尔值，不公布路径；真实本机受限 PowerShell 已验证普通命令两个 CWD 标记均匹配、实际字节正确。未经真实正常用户对照与安全拒绝证据，不将管理员专属目录的拒绝直接当作产品通过，也不改沙箱或自动授予普通用户额外权限。

### Windows 智能模式的目录权限与对照命令

[51624344464](https://github.com/rileyaaa/AI-Portable/actions/runs/51624344464) 中，冷启动和从安全模式切换后都出现访问拒绝。用户临时目录下的对照也显示 protected_acl=true、administrator_owner=true、user_add_file=false。此前的两个对照条件有误。

- [CPython 3.12.10 的 mkdtemp](https://github.com/python/cpython/blob/v3.12.10/Lib/tempfile.py) 以 0700 创建目录，[Windows 实现](https://github.com/python/cpython/blob/v3.12.10/Modules/posixmodule.c) 使用受保护的 DACL 和 OWNER RIGHTS。管理员组为所有者时，不能据此推断普通账号有写入权。换父路径后仍用相同创建方式会重现问题。
- [Codex 0.180.0 的 sandbox 子命令](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/cli/src/debug_sandbox.rs#L808-L844) 对旧式配置默认只读。原版对照现显式传入 `-c sandbox_mode="workspace-write"`，保留相同的可写根、断网和受限后端。此选项只用于原版对照。

02 profiles 与 full 使用同一验收脚本。在 RUNNER_TEMP 原子创建仅系统、管理员和运行账号可用的新目录，另在用户临时目录按默认继承创建独立目录。两处都必须完成冷启动两项及三模式七项，工作区内普通写入必须实际落盘，工作区外哨兵必须保持原样。额外保留旧 0700 目录的原版对照，只有实测管理员专属且实际拒绝访问、文件未产生才记作对应负例。任何负例都不能抵消产品内写失败。未修改已存在的目录权限、产品启动器或信任策略。结果以新一轮 Windows 记录为准。
