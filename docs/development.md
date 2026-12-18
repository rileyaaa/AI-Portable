# 开发与维护记录

## 2026-12-18：Google 登录备份与清理候选（未发布）

- 已发 Windows RC 会对 `antigravity/home/.gemini/antigravity-cli/cli.log` 的硬链接在清理清单阶段停止。候选只处理当前包内同一份日期日志的两个普通 NTFS 文件名：两边文件身份相同，链接数确为 2，名称和目录匹配，且并非包文件／保留文件；不读取日志内容。仍需最后输入 `RESET`，其他链接保持拦截。
- 官方短命子命令也生效包内会话日志设置。Google 登录备份为当前 Windows 使用者 DPAPI 加密的 `home/auth-google-antigravity.dat`，读取／还原只限包内原生固定文件。还原异常保留恢复记录；有真实登录或无法判断时不覆盖。隔离入口只检查备份路径与未完成标志，不打开凭据。
- Linux 的合成数据结果：28 项清理、115 项 Google 菜单、6 项单文件备份、19 项离线打包兼容与手动检查通过。
- [真 Windows 只读验收 #50251555883](https://github.com/rileyaaa/AI-Portable/actions/runs/50251555883)：所有者手动在 `main / r2 / agy-recovery` 运行，只执行私仓定向任务。两核心 LFS 校验、8,726 个候选成员和包内恢复清单通过（库存摘要 `9988bb1dafba73a432a9567d9612b625cf662800ba8ded29bf0a4ce9426a9992`），旧正式 ZIP 先按原 SHA-256 验证；没有上传包、附件或凭证，也没有发布。
- **通过**：同一份受控 NTFS 日期日志的两个文件名，旧正式包真实 `清理缓存.bat` 的 Y/N/N 停在清单；候选取消后不变，输入 `RESET` 后清掉 work、tmp 和两份日志名称，插件、技能、PS1、两家凭证样本及单文件备份不变。真实 `检查隔离.bat -PackageOnly` 的 Unicode 搬移包报告 OK，备份路径类型错误或存在未完成标记报告 WARN，不读宿主；真实 `启动AI.bat` 拒绝未登录匯出、缺档／坏档还原，并阻止在未完成还原时访问原生账号。真正 Windows DPAPI 用同一用户两个独立便携目录完成合成登录文件往返，备份与还原文件均仅授权该用户和 SYSTEM，备份 7/7、清理 28/28、Google 菜单 115/115。
- **未验证**：旧、新两份官方 agy 1.6.0 在未登录状态下各重新检查账号两次，且读取本机历史通过，都没有自然生成 `cli.log`。已证明用户报告的硬链接形态可以清理，不等于已在真人登录后找到该文件形成的精确步骤。仍须用真实账号确认旧凭证还原后的登入续用及放大后聊天重影；跨机或不同 Windows 用户不在此功能支持范围。新旧 Releases 均未修改。


## 2026-12-18：0.179.0 私有 RC1 发布后归档

- [#50244979907](https://github.com/rileyaaa/AI-Portable/actions/runs/50244979907) 由所有者手动发布。Windows 按固定产品提交 `5072c01879bb18cd3301c51a718e03d15c4a87ec` 重建，8,725 个成员；Tag 指向独立发版控制提交 `ef5c9a4ac61e630b03c69add299993efc2192e55`。原 ZIP 和两份校验文件逐一读回一致，R1／旧 R2 的 Tag 与资产未改。发布流程未指定 Latest；GitHub 目前的版本徽章以发布页为准。资产、校验值及仍待真人实测项目见 [版本索引](releases/README.md#01790-r2-rc1)。
- 保留正式发布、Windows 母本 [#50226943303](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303)、只读收据交接 [#50228116860](https://github.com/rileyaaa/AI-Portable/actions/runs/50228116860)、环境实效 [#50226620229](https://github.com/rileyaaa/AI-Portable/actions/runs/50226620229)、双核心入库和旧 R2 验证链。[#50242170621](https://github.com/rileyaaa/AI-Portable/actions/runs/50242170621) 是最初发布尝试的独有 GitHub 403 证据；不会因后续发布成功就删除。
- 移除只用于早期 R1 原地换包和已撤销旧发布入口的脚本／配套测试。四个现有 Actions 继续只手动；Windows 工作流的 `workflow_call` 不能自行触发。普通打包、启动、开发工具和可重复使用的验证脚本均保留。
- 此前的清理任务 [#50202907724](https://github.com/rileyaaa/AI-Portable/actions/runs/50202907724) 已记载旧 R1 定向核验 `49451487942` 被删除；现在 API 也确认已不存在，可从 [R1 版本说明](releases/v0.177.3-portable.1-rc.1.md) 及原发布资产查核现有证据。本轮未恢复批量删除。

### 已确认可逐条清理的试跑

这五条已结束、无附件，且不属于发布、正式校验、双核心入库或独有故障证据。后继运行、发布资产及其校验须保留；是否确实删除，以 GitHub 当时状态为准。

| 可清理运行 | 原因 | 应保留的后续证据 |
|---|---|---|
| [50223886385](https://github.com/rileyaaa/AI-Portable/actions/runs/50223886385) | 临时子程序环境收据夹具不匹配，没有独立成果 | [#50224719909](https://github.com/rileyaaa/AI-Portable/actions/runs/50224719909) 的真实 BAT／Python、[#50225822307](https://github.com/rileyaaa/AI-Portable/actions/runs/50225822307) 的浏览器及 [#50226620229](https://github.com/rileyaaa/AI-Portable/actions/runs/50226620229) 的原版环境实效 |
| [49951880283](https://github.com/rileyaaa/AI-Portable/actions/runs/49951880283) | 浅检出时测试脚本找不到 `HEAD^`，未开始包体验收 | [#49952017710](https://github.com/rileyaaa/AI-Portable/actions/runs/49952017710) 在相同产品树完成 Windows 实际 BAT 与文件核验 |
| [49948470831](https://github.com/rileyaaa/AI-Portable/actions/runs/49948470831) | Windows 终端观察夹具漏检出脚本，在观测前停止 | [#49948659817](https://github.com/rileyaaa/AI-Portable/actions/runs/49948659817)、[#49949089563](https://github.com/rileyaaa/AI-Portable/actions/runs/49949089563) 完成实际保护输入与取消交接 |
| [49939749720](https://github.com/rileyaaa/AI-Portable/actions/runs/49939749720) | 夹具误依赖验证副本不随包发出的旧模式文件，未执行验证 | [#49939849250](https://github.com/rileyaaa/AI-Portable/actions/runs/49939849250) 用真正随包的 Codex 入口重验 |
| [49920388142](https://github.com/rileyaaa/AI-Portable/actions/runs/49920388142) | 无法辨识原生菜单焦点，未取得输入重绘观察 | [#49920577301](https://github.com/rileyaaa/AI-Portable/actions/runs/49920577301) 已确认焦点并观察授权前编辑；不等于真人聊天重影通过 |

## 2026-12-18：Windows 临时定稿验收（不发布）

- [整轮私库 Windows QA #50218194385](https://github.com/rileyaaa/AI-Portable/actions/runs/50218194385)：基于 `781cd606` 重建和解压，8,725 个成员逐一对上当前已验候选，ZIP 634,478,516 字节。20 组 Python／PowerShell 通过，覆盖 Codex 登录交易、保存模型与思考强度、Google 偏好、参数、移动后边界、清理八组保留组合、链接、锁及中断恢复。保留既有 R2 签证与源码快照。
- 实际 BAT、宿主观察、Google／Codex 两种等待顺序、HTTP／SOCKS5／HTTPS 本地代理、双窗口退出、共享 Chromium 158.0.8127.88、包内 Python／Node 与 CP936 菜单重开已验。真实读取仅限合成测试树和本地回环；用户原 R2 触发拦截的具体路径未知，两家真人账号均未用于本轮。
- 整轮原始状态保留为失败：唯一红项是测试治具把 Google 离线检查的成功标记误写成版本字符串，当时实际退出码为 0。[只补此项的 Windows #50220680127](https://github.com/rileyaaa/AI-Portable/actions/runs/50220680127) 通过：同一 ZIP、实际 BAT 退出 0，且输出 `ANTIGRAVITY_OFFLINE_CHECK=OK`。没有重跑其他通过项目。两轮均未上传 ZIP、私有附件或凭证。
- 验收结论：可暂定稿制作私有测试 RC，不等于已发版或真人 Google 验收。Google 成功登录后再次按 2 的续用，以及聊天输入／斜线时重影仍未验证。R1、R2 与发版授权闸门不改；临时验收入口已清理。

## 2026-12-18：官方双核心私有入库（未发布）

- [首次输入及实测 #50214533290](https://github.com/rileyaaa/AI-Portable/actions/runs/50214533290)：Windows 重建及成员核对通过，五个 Git LFS 对象从独立缓存读回复核后，GitHub 拒绝在同一推送内修改工作流。主线没有半更新；没有提高凭证权限。
- [私有入库 #50215489537](https://github.com/rileyaaa/AI-Portable/actions/runs/50215489537)：Windows 再次通过与验收母本的 8,725 个成员摘要比对。先独立下载并验证五个 LFS 对象，再按产品范围一次快进至 [`ee1fe543`](https://github.com/rileyaaa/AI-Portable/commit/ee1fe54314b1de437b541b64ab29dd5bcd49dab6)。Codex **0.179.0**、Google Antigravity **1.6.0** 与相应启动脚本、版本锁和打包清单一起入库。
- 本轮私有 runner 建出的 ZIP SHA-256：`81cb612f7fa596e3efcad0b59ecb13e464690974c853b174d576e59aa71039d7`。不上传整包，不创建或替换 Release／Tag；R1／R2 原资产未改，#1 仍只认原 R2。验证未使用真人账号；成功登录后重开及聊天重影仍未验证。仅清理一次性入库工具，保留上述运行和证据。

## 2026-12-18：清理诊断与官方核心升级候选（未发布）

- [Windows 正式 R2 对照 #50209526223](https://github.com/rileyaaa/AI-Portable/actions/runs/50209526223)：下载并解压正式 R2，8,725 个成员逐一校验。包内隔离检查的正常包和错误配置负例通过，不扫描宿主。原版清理 BAT 的 `Y/N/N` 遇到测试联接点时在确认前停止；新版报告类型与包内相对位置，普通工作区、tmp、log 仅在 `RESET` 后清理，保留插件、技能、PS1、登录文件和包外数据。真实用户触发的是哪个项目尚无证据。
- [核心检查及候选构建 #50210417621](https://github.com/rileyaaa/AI-Portable/actions/runs/50210417621)：固定 [Codex 0.179.0](https://github.com/openai/codex/releases/tag/rust-v0.179.0) 与 [Antigravity CLI 1.6.0](https://github.com/google-antigravity/antigravity-cli/releases/tag/1.6.0) 官方摘要。Windows 原生核心与参数、45 项管理变量（另有 2 项计算值）、包内隔离、HTTP／SOCKS5／HTTPS 代理、两种顺序的手动授权等待，以及已知相对／绝对旧日志符号链接测试通过。初跑的双开补验未开始，因为夹具没有收到已校验 ZIP 的路径。
- [同内容 Windows 补验 #50212127670](https://github.com/rileyaaa/AI-Portable/actions/runs/50212127670)：重建的 8,725 个成员与前一候选逐文件 SHA-256 一致；相对正式 R2，文件路径完全相同，17 个成员更新。Windows 已验证启动版本、包内隔离、四种双开与关闭顺序、共用 Chromium 158.0.8127.88 及两次中文终端启动。实际程序把拒绝后台模式的 `[AGY-STANDALONE]` 输出到 stderr，临时检查只匹配 stdout，故该轮原始状态仍是失败，不能记为整轮全绿。
- 初轮候选 ZIP 为 634,478,516 字节，SHA-256 `e1c3567d75dfffe3634c523cf11ef68da29e558dbd20218d2fb10a95bc9aedd6`。仅在私有 Windows runner 制作；保留校验收据与源差异，不上传整包。这轮候选验证没有写入主线 Git LFS，R1／R2 不变。未使用真人账号，也未验证真实授权后的会话重开和重影。

## 2026-12-15 私人 Windows 双 AI 预览与历史维护

- 仅为仓库所有者提供 `v0.177.3-portable.1-rc.1`。个人包由 `tool/package-release.py --ai-development --version r1 --owner-only` 从干净 main、固定 LFS 和项目内离线输入构建。与开发 ZIP 分离，保留双核心、Chrome for Testing、共用工具和迁移所需的模板；不带个人授权、第三方插件缓存或旧版 Office 脚本。6 项项目技能、4 项自编文档指南，Google 按适用范围生成 9 份；来源见 [发布包组件来源](package/sources.md)。PDF 手册库已移除对未交付脚本的依赖。
- `ci/ai-release/inventory.sha256` 校验每个解压成员的名称、字节数和 SHA-256，不等于 ZIP 本身的哈希。第一轮离线样本独立复核 8,721 项、1,610,300,252 字节；修改交付内容须重新审核清单、技能、授权和真实解压行为，不要直接重算后跳过审核。
- 当时有手动 `Owner • clear earlier Actions runs` 入口。该入口会删除截至运行时的已结束记录且范围过大，现已撤销；此段仅作历史说明，不是操作指引。
- 确认自己有权将各组件存为私有整包且仓库仅本人可读后，手动运行 `AI Portable｜本人手動發布測試版` 并勾选确认。先在同一次运行重新执行只读 Windows 验收，只传清单与校验文件作为验证附件；另一个作业重建比对，仅读回无误后把本次新草稿改成预发布。拒绝同名标签、历史版本、其他读者或 main 变化；不设为 Latest。中断留下草稿时先检查，不自动覆盖。当时的发布说明现归档于 [版本记录](releases/README.md)。
- Windows CI 不能证明真实账号/原生界面重新登录、标准用户跨机、ADB 设备或干净系统的 MSVCP140 能力。本人下载测试后再决定正式版本。

## 2026-12-14 Chromium Simple 缓存残缺记录保留

- 对照 Chromium [记录结构](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/net/disk_cache/simple/simple_entry_format.h)和[写入与读取流程](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/net/disk_cache/simple/simple_synchronous_entry.cc)。旧版对 `_0` 只核验末尾标记，对 `_s` 只核验第一段。现在按流长度与可选的摘要位置核对两处尾标，限制独立流标志及长度，逐段核对稀疏文件边界与整数溢出。超过 4,096 段时保留。格式判断不验证 CRC 或正文，不放宽现有目录、索引、锁与删除前复核。
- Linux PowerShell 7，在独立临时目录用 4851f23 开发 ZIP 的脚本与本次脚本分别运行 `-WhatIf` 和 `-Yes`：两者原先各多选 168 份结构异常样本，现在只选 48 份结构完整样本，其他 5 份无关文件和索引都保留。Windows 回归另设解压副本用例，检查 5 份完整与 13 份其他样本。以上均为合成结构，不代表浏览器使用 Simple 后端；Blockfile 整库保留规则不变。

## 2026-12-14 Google 全局 npm 命令

- Google 的全局安装位于 `antigravity/cache/npm-prefix`，旧版在入口和 npm 脚本中都不能按名称调用它们。现在把专属目录放在 PATH 末尾，保留公共及系统工具优先级。离线检查拒绝缺失、重复、顺序错误和混入 Codex 前缀。
- Linux PowerShell 7、随包 npm、主机 Node 与离线示例命令：直接查找由失败变成 Google 路径，npm run 从 127 变为 0。Windows .cmd 另行验证。

## 2026-12-14 Google 单次显示设置

- [Google 参数参考](https://antigravity.google/docs/cli/reference/) 及固定 1.5.29 的参数说明支持会话设置对象和文件名。旧入口把内联对象误当成文件名。现仅接受 7 个界面显示字段，检查类型、枚举和重复键；其余内联内容在调用 CLI 之前拒绝，不回显原值。原有项目内设置文件限制不变。
- 分开传入选项与值。Linux PowerShell 7 的 -File 可能先拆开带等号的 JSON 参数，入口不拼接猜测。离线验证用临时目录、模拟 CLI 和实际 PowerShell 转发；Windows 另用解压包 BAT 与版本命令检查受限参数，不登录真实账号。

## 2026-12-14 Google 独立检查不再同步或修复技能

- 旧入口在检查前运行同步，更新说明后执行检查就会改写发现指引和状态文件；临时移走整个技能源目录时，检查还会把它建成空目录并移除原有受管指引。
- 仅对独立 `--antigravity-check` 先检查依赖，再以只读方式检查技能源、已有的指引路径和状态。普通启动仍同步技能。检查本身仍有进程锁和临时目录，不是整个环境零写入。
- 在临时配置上检查首次使用、编辑后、源目录缺失、状态损坏和恢复后的普通同步。Windows 另在解压副本上核对缺少 YAML 模块、技能源目录时的报告及保留行为。

## 2026-12-14 搬移后验证 Google 技能依赖

- Windows 搬移检查原先只收集 PDF 模块来源，加入 YAML 摘要后会误报缺少 `yaml/__init__.py`。现在还检查随包 PyYAML 的实际版本、解析结果和所有已锁定模块的导入路径；没有放宽 PDF 校验。
- Linux 用随包 PyYAML 6.0.3 搭配模拟的 Windows / PDF 加载信息复现并验证：16 项正常导入通过，缺模块、包外 YAML、包外 PDF、版本不符均被拒绝。真实 Windows 加载路径以对应 Actions 为准。

## 2026-12-14 整包校验与 Windows 流程

- Windows 集成 #49237294517 的切换账号、四种双端启动/退出顺序、解压包搬移和隔离检查通过；第 18 步因维护检查只认识两个流程而失败。补登记现有 Codex 候选验证，单独核对只读权限、main 限制和检出设置；保留官方文件导入的人工授权限制，不改变任何工作流与已发布版本。
- Google 启动需要 PyYAML 6.0.3。过去只查入口文件，另 15 个必需模块缺失时打包仍会通过。根据随包发行记录核实 16 个纯 Python 模块的大小及摘要，开发包、隔离检查与 Google 离线检查统一校验。可选 C 加速器未计为必需。
- Linux 逐个移走 16 个测试副本均可复现导入失败，修复后整包检查逐个拒绝；PowerShell 在 Linux 下用临时路径映射执行实际共享检查函数，完整包通过、缺失和等长变更各报出 16 项。9 套离线回归 104 项通过；本地兼容检查不等于 Windows 原生验证。

## 2026-12-14 Google 启动与自定义技能说明

- 启动时同步公共技能。修复 YAML 解析后成对的 JSON Unicode 转义导致无法写出 UTF-8 指引，以及控制字符和行分隔符使说明不能原样读回的问题。单份说明不完整或格式错误时仅跳过该技能，保留原件和上次可用的指引；修复说明后自动恢复同步。路径、文件类型和用户编辑保护不变。
- 随包 PyYAML 6.0.3 下，14 项技能回归由 10 个子例异常变为全部通过。另在 Linux 临时中文路径中运行实际同步入口，6 种合法说明、8 种损坏说明、1 次修复全部通过；其他技能 15 次正常更新，30 份输入内容未改变。此检查不涉及登录或执行技能。Windows 整包结果以对应提交的 Actions 为准。

## 2026-12-14 Google 账号切换与菜单内重复校验

- 菜单 6 原来先退出原账号，才检查终端能否手动授权。现在确认切换后，先检查交互终端和输入回显控制，成功后才退出并核对登录状态，随后只走官方 `login --no-browser`。重试授权不重复退出。未改菜单 7、显式 logout 或官方程序。
- 同一次操作中的状态查询和会话启动共用一次核心校验，回到菜单后重新校验。离线检查开始即清空旧结果，即使提早发现文件缺失也不能复用之前的成功状态。Linux 使用临时目录和模拟进程回放，35 组菜单测试从 6 个失败子例降至 0。Windows 回归在独立解压副本中暂时移开 agy.exe，验证真实 BAT 的重定向切换在调用 CLI 前拒绝，并能回到菜单。不能据此推断真实账号切换或原生 TUI 重认证行为。

## 2026-12-14 清理确认期间的文件变化

- 默认清理和明确选择的逐项清理会在第一次删除前复核文件摘要，大小及时间相同但内容变化的文件也会使整份计划失效。实际删除时仍逐项复查；此阶段如又有变化，只跳过受影响的项目并返回非零状态，不保证整个目录的原子操作。增加一次文件读取，不执行缓存内容。
- pip HTTP v2 配对记录校验补齐 status、version、reason 的格式和结束位置，保留截断/错误的元数据及正文。实际清理正文前同时核对配对元数据的摘要和修改时间；重新保存了内容相同的元数据也会保留整对。Windows BAT 测试增加四组中间字段损坏的保留样本，预览和实际清理都检查。未改变显式整包重置。

## 2026-12-14 Python、npm 工具环境和首次并发启动

- 原先直接使用 pip、pip3 时，真实离线构建子进程可能继承包外的 ProgramData 等目录；两个新工具同时初始化同一个目录时，后创建的一方也可能误报失败。现在按两套启动器分别设置用户目录、应用数据、ProgramData 与 XDG 目录。保留格式正确的 Codex 会话缓存和 Antigravity 临时目录，其他环境遗留值不能把缓存改到工作目录。明确传入的包内 `--cache-dir` 仍按命令选项处理。
- 并发创建后重新检查胜出的目录，不接受同名文件或链接。Linux 下使用随包 pip 26.1.2 的离线工具路径 14 组及配置隔离 1 组通过，Windows 解压包另测原生解释器的路径映射及两个实际 CMD 入口。
- Codex 的公共 npm 入口曾将工作区里任意文件作为继承的用户配置，或把工作目录当作缓存。现按当前包内布局还原工具路径，仅允许在包内临时目录和浏览器自动化运行目录中继承专用路径；正常的项目配置、显式包内前缀不变。两端同时校正 PNPM_HOME、YARN_CACHE_FOLDER 及 Windows 主目录盘符和路径。Linux Node 26.14.0 配套 npm 11.21.3 测试 19 组通过；另测两个实际离线 npm 进程，双启动顺序且两侧分别查询配置、缓存，正确 4/8 → 8/8，合成工作文件未变。

## 2026-12-14 清理缓存：不再按文件名判定可删除

- 仅收窄默认清理范围。Python 模块按 [3.14 版本号](https://github.com/python/cpython/blob/v3.14.10/Include/internal/pycore_magic_number.h#L295-L299)、标志、顶层代码对象和字节码长度识别，不载入或执行文件。[npm cacache](../tool/node/node_modules/npm/node_modules/cacache/lib/entry-index.js) 的索引核对每条记录的格式、校验值和所属分桶；内容文件的 SHA-512 必须与路径一致。超长、转义键或未知布局保留。
- [pip](../tool/python/Lib/site-packages/pip/_vendor/cachecontrol/serialize.py) 只处理已知的 HTTP v2 配对文件：核对空 Vary 的 cc=4 元数据和 Content-Length，不解析下载内容。确认后再比对配对摘要，先删正文，只有本次确实删掉该正文才处理相应的元数据。孤立、缺少长度、非空 Vary、锁定或无法识别的记录不清理。以上检查用于识别包内缓存，不是内容来源或完整反序列化验证；不改变显式整包重置。
- Linux PowerShell 7：同一组实际预览、冻结及删除函数从误删 52 个样本降至 0，16 个有效样本仍全部移除。包内 python314.zip 的 555 个模块通过头部检查；另用原包 pip 生成 72 对离线样本，24 对正常清理，48 对应保留的均未改变。替换、链接、锁定及移走配对文件等 13 组保护检查通过。Windows 解压包的 BAT 验收增加 6 个正例、11 个保留样本。
- [Windows #49159173414](https://github.com/rileyaaa/AI-Portable/actions/runs/49159173414) 的阶段标记将超时缩小到工具搜索检查的子进程环境初始化。改用临时目录保存模块分析缓存，在覆盖 PATH 前从 PowerShell 自带目录显式加载模块；[后续检查](https://github.com/rileyaaa/AI-Portable/actions/runs/49159953302) 的同一离线步骤通过，保留真实 cmd、子进程和配置断言。

## 2026-12-14 工具子进程隔离、编译缓存识别和测试超时

- Google 环境下，缺失的 npm 路径原来会回退到另一端，包内的旧设置也可能让 npm 使用错误的用户配置。现在 npm、npx 和 Corepack 按启动器的专属布局恢复路径，带回 Codex 的 Google 路径不沿用。pip、pip3 等入口也区分两套工具环境；启动离线构建子进程前，清除旧 Python 安装设置并限定工具查找路径。命令别名不是选择器：测试两端时必须传各自的启动器标记。Windows 验收对 Google 注入另一端的旧路径，检查返回值和实际配置。
- 过去只看 Node 缓存文件名，符合命名的普通文档也可能出现在删除清单。现对原有范围增加 [Node 26.14.0 头部](https://github.com/nodejs/node/blob/v26.14.0/src/compile_cache.h#L113-L118)和 [V8 x64 结构](https://github.com/nodejs/node/blob/v26.14.0/deps/v8/src/snapshot/code-serializer.h#L118-L127)检查：核对外层标记及长度、V8 标记高位和内层长度。无法识别的记录（包括不是 V8 字节码的 TypeScript 转写结果）保留；不执行或反序列化缓存，不等同于验证完整内容。
- Linux 离线测试：原包 npm 11.21.3 配合 Node 26.14.0 全部 17 组通过，包内 pip 26.1.2 共 11 组和配置隔离 1 组通过。PowerShell 7 的实际预览、冻结和删除函数使用 Node 24.24.0 与 26.14.0 生成的 7 份已知记录和 31 份保留样本。已知记录全部移除，误删 30 → 0；锁定、只读、硬链接和替换样本均保留。Windows 另测解压包中的 Node 真实记录和 4 个修改头部的副本。
- [Windows #49158166515](https://github.com/rileyaaa/AI-Portable/actions/runs/49158166515) 在工具搜索回归的 20 秒等待内没有返回，未确定具体耗时点。改为只遍历启动器和外层 try 的语句，不再两次遍历所有函数体；增加阶段标记与 40 秒总上限，保留原生 cmd 的 5 秒限制和实际命令来源断言。主机模式 4 组和两项负例通过，不能替代 Windows 结果。

## 2026-12-14 搬移后优先调用当前包里的工具

- 原 npm、npx 和 Corepack 的首个 Node 已固定，但 npm 脚本仍可能从旧包目录、空路径或工作目录选到同名程序。现在把当前包的 Node、工具箱与 Python 放在搜索路径最前，继承项只保留本包工具、当前 AI 的指定工具目录和识别到的 Windows 系统目录。Codex 启动器、两份模式模板及生成的子进程设置也与 Google 一致，给 cmd 传递 `NoDefaultCurrentDirectoryInExePath`。这是默认命令查找规则，不限制显式路径或 npm 提供的项目本地命令。
- Linux 下用包内 npm 11.21.3 离线运行六组路径组合，改前只有一组命中当前包的测试标记，改后六组全部命中。Node 测试 16 项、命令入口结构检查 3 项、模式模板和子进程环境检查 4 项通过。Windows 原生 cmd 查找由 Windows 流程单独验证。

## 2026-12-14 识别 Google 目录错配，不让错误提示冒充成功

- Antigravity 菜单 I 和 `--antigravity-check` 原来只确认路径在专属目录内。例如 Node 编译缓存错放到个人目录，或个人 npm 配置被指到退出即清的临时目录，检查仍可能通过。现在分别核对 35 个目录变量、6 个状态文件位置，以及 TEMP / TMP / TMPDIR 与当次日志是否共用一个规范的会话目录。只检查路径和类型，不读取文件内容，不改启动器赋值，不改变清理范围。
- 双开测试不再用输出中是否出现 `cores/antigravity/agy.exe` 判断成功，因为缺少该程序的错误消息也包含此路径。仅本次离线检查全部完成后打印独立的 `ANTIGRAVITY_OFFLINE_CHECK=OK` 行。双开验收只看本次新增的输出，缺少共享组件的负例也不得含成功标记。
- 本地回归：Linux 下取启动器 PowerShell 路径赋值片段生成临时测试目录，用模拟的外部工具结果测试菜单分派。130 项包括 2 项正常、41 项包内错位、3 项不规范会话和 84 项其他缺失或错位；原来误放行 44 项，修复后全部通过。菜单测试 30 组；重放实际缺件提示与合成终端输出，双开判定 5 项、共享组件负例 4 项通过。这是检查器的盲点，并未发现正常启动器本身把这些路径设错；不代表真实登录或跨机迁移通过。

## 2026-12-14 保护混用缓存格式时留下的文件

- 旧版即使识别到整库式 Blockfile，仍会选中同一目录里外形像 Simple 的遗留文件。默认清理现要求同目录存在可读的普通 `index`，符合 Chromium 158 的 [24 字节标志结构](https://github.com/chromium/chromium/blob/158.0.8127.88/net/disk_cache/simple/simple_version_upgrade.h#L81-L99)和 [Simple 后端 v9](https://github.com/chromium/chromium/blob/158.0.8127.88/net/disk_cache/simple/simple_backend_version.h#L21-L34)，只接受无实验、未加密的格式，且记录本身仍须通过原有检查。索引不删除。混有 `data_N` 或 `f_六位以上十六进制数` 的目录单独跳过。确认后、删除前再次核对布局；索引和候选记录在逐项删除时再检查。
- Linux PowerShell 7 用清理器实际函数测试 25 项，修复前失败 21 项，修复后全部通过；合成的两个独立目录中 4 条已知记录正常删除。另用临时目录运行 Windows 用例中的测试逻辑（模拟文件属性），实测旧版误删混合目录的测试文件，修复版保留，已有同名文件不重用。Windows 用例仅在一次性测试副本内添加临时样本，分别检查真实 Blockfile 目录和合成 Simple 目录，不读取真实用户资料。
- 不更改浏览器启动路径，不把整库清理试验接入日常清理。旧目录内文件的归属无法逐一证明；识别到 Blockfile 时保留并提示，浏览器仍可能直接命中该缓存。

## 2026-12-14 诊断启动阻塞与保护个人指令

- 补查 Codex 启动时拒绝的 home/.env 和 tool/node/install_tools.bat，以及根目录 env.local.ps1 的类型。前两者出现或无法确认时报告 PACKAGE_STATE_INVALID；后者允许缺少或为普通文件。只核对路径元数据，不加载设置、不改清理范围。Windows 回归只在临时解压目录独占创建空标记，核对检查报告和实际启动拒绝提示，不接管已有文件。
- Windows 验证 #49149848497 在第 9 步因宿主观察不完整失败，未据此判定隔离通过或发生包外写入。原检查未记录具体原因；补充固定观察区、异常类别和计数，保留失败条件，结束前再检查一次。仅在临时目录验证了三处创建/删除通知和 12 组模拟异常，不输出原始路径、内容或错误文本。
- 禁止把运行时输出文件名用作个人指令名；旧设置若把生成结果当成原始输入，启动器和两份模式模板在写入前停止，避免原文被覆盖或越写越长。重定向输出使用不支持完整路径的旧代码页时，仅在提示中转义显示，文件名和设置本身保持原样。
- 合并后的本地测试：状态路径 24 项原先漏报 16 项，修后 24 项、已有文件 71 项、目录 105 项通过。另用 6 项空标记测试核对启动器相关代码段，4 项检查 CI 标记保留与回收。指令安装器 38 项、入口 3 项、模板 3 项及 PowerShell 指令路径 4 项通过。Linux 下 PowerShell 路径测试使用模拟目录边界，不替代 Windows 或真实账号验收。

## 2026-12-14 搬移后更新 Codex 指令与选择旧版文件

- 修正更新指令文件名后破坏 env.local.ps1 的问题。只把 CRLF、CR 或 LF 当作换行；保留原有 BOM、换行、其他设置及行尾注释。遇到格式无法识别的目标赋值不覆写设置。更新后即使旧位置仍有同名文件，实际入口也从移动后的目录加载。
- 默认环境及两份模式模板选择模型指令时只接受指定文件。原先候选名被文件夹占用时可能读入其中的无关文件；现在跳过文件夹，继续按原顺序寻找精确文件名，旧版命名和 Version_History 回退仍有效。
- 本地合并验证：Python 指令安装器 36 项、PowerShell 入口 3 项及模板 3 项通过。使用临时目录和模拟适配器，不代表真实账号登录。

## 2026-12-14 Playwright 启动核对与状态检查

- 以前网页任务和浏览器服务只检查依赖树路径，同长度受损的 Playwright 入口仍能进入加载流程。现在两处在加载驱动前均按包内清单核对 8 个固定文件的 SHA-256，同时核对两个已安装包的实际版本、版本锁与清单。隔离检查、Antigravity、打包输入和 ZIP 复核也对照已安装版本。Playwright 自带的下载目录版本不是本包选定的 Chromium 版本，不能用前者替代后者。
- 补查 14 个按需设置路径。首次使用可以缺少这些文件；若固定文件被目录或链接占用，隔离检查报告 PACKAGE_STATE_INVALID，Antigravity 遇到异常 menu.json 在读写前提示，不自动重置。未扩大缓存删除范围。Windows 回归只破坏临时测试副本并恢复。
- 修正候选包进程跟踪判定：父进程创建了子进程却缺少相符的启动记录、父进程或 PID 生存期不明确、先有加载事件再补启动记录，均不能作为可归属的完整证据。未确认人工审阅时命令退出码与报告一致。缺记录不等于已证实写出包外。
- 本地核对：Node + Playwright 1.65.1 驱动回归 25 项，PowerShell 7 状态文件 71 项、目录 105 项，Antigravity 菜单 29 项及进程记录检查器 5 组通过。进程记录为合成 CSV，并非标准用户实机取证。Windows 验证中的专属 HTTP 缓存试验只使用临时配置，不迁移用户数据、不清空旧 Blockfile。

## 2026-12-14 隔离检查、Chromium 实际启动与专属缓存实验

- 修复隔离快照漏报 Codex 的十处按需目录：归档会话、Android 用户目录、本地状态、PowerShell 模块、Corepack、Yarn、pnpm 与其存储区、Gradle、Maven。目录缺少时不报警；被普通文件占用或无法确认时报告 `PACKAGE_STATE_INVALID` 和警告。原先 `cache/powershell/modules` 被文件占用时 Codex 创建目录失败，检查却不报错。仅核对固定路径元数据，不读取账号和会话，不修改清理范围。
- 实际 Task／MCP 启动内置浏览器前增加 ICU、资源包、V8 快照三项大小和 SHA-256 校验，并比对浏览器版本、修订号与版本锁。空闲服务不启动 Chromium，不增加对大型 DLL 的读取。Windows 检查在一次性副本中直接调用相同的启动前检查，不执行受损程序。
- 修复旧浏览器验收：搬运浏览器清单，清理预览先备好 Codex、Antigravity、浏览器三把锁，按当前带范围标签的列表核对 tmp、cache 与 work 的保留。主机 Node 24 项通过，实际清理预览未改动三锁测试副本。
- 仅在 Windows CI 一次性副本中实验[独立磁盘缓存目录](https://chromium.googlesource.com/chromium/src/+/main/chrome/browser/net/profile_network_context_service.cc)：新建专属空目录，使用同一合成 profile 和回环站点，验首次冷读、重启暖读、由独立空白配置清理、重开冷读、旧目录仍暖。清理期间核对原 profile 及旧缓存树摘要，旧目录混放文件和 Cookie、localStorage、Cache Storage 必须保留。仅试验，不修改正式启动参数或默认清理范围，不能据此判断用户目录归属。

## 2026-12-14 Codex 显式重新授权

- 原先在终端执行 `login` 或 `login --device-auth` 时，只要旧快照结构完整，就直接报告就绪，不能借此重新授权。现在仅显式交互登录强制走指定的手动流程；常规启动、状态查询和非交互恢复不强制换号。
- 在既有独占锁内延后切换：保留上次选择，临时移开旧活动文件，避免它被当成本次成功。取消、异常或收到无效结果时隔离未确认的输出并恢复原文件。成功写入持久快照才提交选择。若进程被强制结束或提交中断，继续依靠原有未完成标记、恢复材料和持久快照，不把未知归属的文件自动提升成可用凭证。
- 合成状态测试覆盖两条授权路径和恢复。Windows 伪终端检查取消后的模式及未完成标记。未登录真实账号，不代表官方程序内部的重新认证已受入口控制。

## 2026-12-14 打包约束与 Windows 浏览器实测

- [Windows #49138453074](https://github.com/rileyaaa/AI-Portable/actions/runs/49138453074)：独立空白配置的官方清理命令使两种大小的资源恢复冷读，每项请求两次、各回源一次；原配置摘要、合成 Cookie、localStorage 和 Cache Storage 保留，但数据库目录中混放的普通测试文件也被清除（`decoy_retained=False`）。不能直接对用户目录执行此操作。

- 补齐打包器与运行时诊断的约束：ICU、V8 快照和共用资源包都是开发 ZIP 的必需项；缺文件与空文件都应拒绝。回归使用独立合成的 Git LFS 仓库和解压清单。
- [Windows #49134195358](https://github.com/rileyaaa/AI-Portable/actions/runs/49134195358) 在包内 Chromium 158.0.8127.88 观察到 5 个 Blockfile 索引或数据文件、0 个 Simple 记录。默认清理后两项 HTTP 资源仍然命中；现在明确显示 `CHROMIUM_BLOCKFILE=RETAINED`，不按文件名拆删数据库，不启动浏览器。
- 另在 Actions 一次性副本用三个独占锁、隔离空白 profile 与[官方缓存操作](https://chromedevtools.github.io/devtools-protocol/tot/Network/#method-clearBrowserCache)测量清后读取、混放文件与原 profile 是否保留。仅用于合成流量，不接入用户清理器；不代表账号实测、任意用户目录安全或磁盘空间已全部回收。

## 2026-12-14 双端浏览器离线检查

- 只校验三个执行文件时，缺少 ICU 数据、V8 快照或共用资源包仍会误报正常。隔离检查和 Antigravity 离线检查现在同时核对固定清单内 `icudtl.dat`、`v8_context_snapshot.bin`、`resources.pak` 的大小与 SHA-256。浏览器版本和修订号须与自动化工具的版本清单一致。
- 本地合成样本覆盖缺失、空文件、等长改写与版本不符。Windows 回归仅在一次性解压目录检验损坏、缺失与清单错配，不联网修复。静态核对不等于实际启动成功；另用双开回归验证真实 Chromium。

## 2026-12-14 手动登录等待与完整网址

- Codex 等待授权时按 Page Down 或 Insert，不应当作 Q 取消或 R 重试。按 [Microsoft 的扩展键读取约定](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/getch-getwch)处理前缀与后续[扫描码](https://learn.microsoft.com/en-us/windows/win32/inputdev/about-keyboard-input)，不阻塞等待第二个字符。离线测试覆盖两种前缀与真实热键，Windows BAT 回归在独立伪终端向等待中的实例发送导航键，再按 Q 正常取消。
- 入口和 Windows 可见链接检查均拒绝残缺的百分号转义、截断省略号、缺少等号的查询项以及无效 UTF-8。对正常网址只校验，不改写。仅验证手动登录入口，不代表原生 TUI 登录过期或账号授权成功。

## 2026-12-14 双开回归：真实 HTTP 缓存与站点状态

- 仅在 Windows Actions 的全新 ZIP 副本，用同一台仅监听 127.0.0.1 随机端口的静态服务器跨两次浏览器启动。页面不缓存，只允许同源连接；大小两种可缓存资源各取两次，核对完整内容与服务端实际请求数。沿用原包内启动参数，不启用路由拦截，不强制指定缓存后端。
- 在两个客户端和浏览器都退出后，默认清理前后比对 Local State 与非 Simple 记录的摘要，重开后核对本地合成站点状态。仅记录计数：文件头、合成正文标记、实际删除数和回源次数分别是不同证据；零样本不等于清理通过，命中也不等于真实账号已登录。此测试不扩大删除范围。

## 2026-12-13 浏览器磁盘缓存的默认清理边界

- 旧版只按目录和文件名选择 Chromium Simple Cache，碰巧同名的普通文件也会被删除。现在沿用原路径范围，额外检查[固定格式](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/net/disk_cache/simple/simple_entry_format.h)的头部、版本、长度及尾标记或稀疏范围。未知格式、Blockfile、无法读取的候选项不纳入计划。既有链接检查、锁、删除前摘要复核和显式重置规则不变。
- Windows 回归将结构样本与真实浏览器分开：在独立解压副本测试同名非缓存、损坏记录和目录联接；另由双开用例读取包内 Chromium 的实际版本，检查占用时拒绝清理、退出后保留浏览器状态及已观察到的 Blockfile 文件。不强制切换后端，不将合成样本当作真实缓存命中。

## 2026-12-13 共用浏览器驱动的导入与打包校验

- Node 在载入 Playwright 时会读取 `playwright-core/browsers.json`，即使任务使用自带的 Chromium 路径。缺件或首字节损坏时，原来的打包输入、隔离检查和 Google 离线检查都可能通过，实际导入却直接失败。
- AI 开发包在构建前和 ZIP 回读时各自对照 `dependency-manifest.json` 的完整驱动文件集合及摘要，核对 MCP 与两个 Playwright 包的版本。隔离检查和 Google 离线检查只读固定入口的摘要，不按清单任意选取路径。测试用实际 Node 导入记录检查覆盖范围，Windows 解压副本加入等长损坏及缺件负例。不启动人工授权浏览器，不改变浏览器版本或用户资料。

## 2026-12-13 同一入口的双登录回归

- Windows 验证包在独立伪终端中两次运行 `启动AI.bat`。现有 HTTP 回环拒绝用例同时等待 Codex 与 Google 手动授权，交换启动和退出顺序；Codex 按 Q 取消，Google 只提交合成无效值至拒绝代理并拒绝重试。不记录终端原文、网址或账号，不代表已登录、真实会话过期再授权或标准用户环境通过。
- 若观察到 `default-browser-agent.exe`，只读比对 [Mozilla 的 Windows 后台任务](https://firefox-source-docs.mozilla.org/toolkit/mozapps/defaultagent/default-browser-agent/index.html)最近运行时间。时间接近只作线索，不变更计划任务，也不豁免任何浏览器启动。
- AI 开发包要求两项 Chromium DLL 即使更新后的浏览器清单漏列也不能缺少。Windows 工作流覆盖浏览器、ADB 配套 DLL、启动环境等关键输入的独立变更。未变更历史发行包。

## 2026-12-13 共用 Chromium 与 ADB 启动文件

- Android Platform Tools 37.0.1 的 adb.exe 直接依赖 AdbWinApi.dll；[AOSP 说明](https://android.googlesource.com/platform/development/+/refs/heads/main/host/windows/usb/api/AdbWinApi.cpp#82)其 WinUSB 后端按条件加载同目录的 AdbWinUsbApi.dll。固定包保留三者并校验 SHA-256。ADB 预检只读取文件，保持原来的原生调用拦截，不代表已在真实设备执行。

- 固定版本的 chrome.exe 和 chrome.dll 都依赖 chrome_elf.dll。隔离检查、Google 环境检查和每次默认自动化浏览器实际启动前，按包内清单校验三者的长度和 SHA-256，包括 MCP 关闭后重新打开。空闲服务初始化仍仅核对主程序，显式指定浏览器不套用默认文件摘要。
- Windows 解压回归移走 chrome_elf.dll 检查两条诊断路径，结束后原样归位。校验这些文件不替代完整分发清单，也不启动登录浏览器。

## 2026-12-13 必需入口与包管理器

- 补齐四个 BAT 和关联脚本的离线检查。统一包拒绝遗漏入口、必需文件为空；仅允许 Codex 资源占位文件保留为空。
- Google 环境检查也要求 pip、npm、npx、Corepack 的 21 个现用入口或依赖文件存在、非空、类型正常。可编辑脚本不按第三方二进制摘要锁死。更新 pip 时需同步 lock 指向的 entry_points.txt 及检测脚本的固定目录。Windows 回归另测入口缺失、npm 命令与两个 pip 命令的缓存路径，不安装包或登录账号。

## 2026-12-13 共用压缩工具和命令行校验

- 按 [7-Zip 官方 26.06](https://github.com/ip7z/7zip/releases/tag/26.06) 的 `7z2606-x64.exe`（SHA-256 `9b697f65ecc2d9b0152f5ee96d72dde522a7827690349d9307935dacf40f42ec`）解包核对。现有 7z.exe 和 7z.dll 与原件字节一致；授权文件更正为同一安装包中的 License.txt，不是 7-Zip Extra 的 7za.exe 文本。三份文件的摘要在 [cli-versions.json](../tool/cli-versions.json)。
- 解压后的 Windows 回归用 `7z i` 核实 DLL 来自当前包，再做中文文件名的压缩解压。不能只读 EXE 版本：[上游实现](https://github.com/ip7z/7zip/blob/26.06/CPP/7zip/UI/Common/LoadCodecs.cpp#L187-L207) 在缺少相邻 DLL 和组件目录时会查找已安装的目录。打包回读同时核对 fd、rg、jq 的包内路径及 SHA-256，不允许缺项或重名。
- Codex 的无效登录选项返回上一级，不再误选 API 并覆盖 `home/mode`。根启动器与两份现行打包模板保持一致。

## 2026-12-13 PDF 转换依赖

- 共用运行库清单补入 14 个 Python 模块（PyMuPDF 1.26.6、PyMuPDF4LLM 0.2.9）。同版本离线转换逐一移除 22 个 Python 文件，只有影响当前导入或转换的 14 个列为必需。Windows 在解压包内核对已加载的模块来源，缺少入口时不要创建空库。
- PyPI 提供的这两个组件不能解决 Windows 的 MSVCP140 依赖。核对 1.26.6、1.26.7、1.27.2.3、1.28.2、2.2 的 Windows x64 abi3 wheel 后，均发现 3 个 PyMuPDF 二进制文件依赖 MSVCP140.dll。勿从宿主系统、其他 Python 包或非官方镜像拷贝 DLL。若后续采用应用本地部署，先按 [Microsoft 再分发清单及许可](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)确认资格及未修改的来源，固定摘要后重新核实已加载的真实路径。

## 2026-12-13 终端登录检查

- Google 两条 Windows 登录探针先拼接折行，再等待可见网址的结束标记。不能仅凭当前读到的半条链接已有必要字段就报告成功；不记录网址、验证码和账号。
- Windows 回归增加 7 组 Codex 合成用例，覆盖旧 JSON 结构、选择和缓存、刷新与异常处理。探针只验证授权前的手动入口与取消，不代表真实账号登录或官方交互界面内的重新认证已经验证。

## 2026-12-13 共用运行库校验

- `tool/cli-versions.json` 固定 Python 3.14.10、Node 26.14.0 和 PyMuPDF 1.26.6 的 20 个关键文件。打包回读、检查隔离与 Google 菜单 I 核对这些摘要，覆盖菜单 ctypes、网络、SQLite 和 PDF 原生依赖。升级时须同步更新清单。
- Windows 回归在解压后的包内导入模块，核对版本及已加载的固定 DLL、PYD 来源。另报 `MSVCP140` 来源；该文件属于 [Visual C++ 运行库](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)，不是 Windows 自带的 UCRT。本包未附带该文件；托管环境测试通过不代表干净系统可直接运行 PDF 工具。

## 2026-12-13 共用技能同步与 PDF 导出

- Google 指引刷新或退役时，先移动并核对原托管文件，再向空闲的名称写入，避免把刚保存的个人指引替换掉。意外中断时下一次启动按同步记录恢复；如用户同时改了旧文件又创建了同名文件，新文件保留在原位，另一份改动在同目录的 `.portable-*.previous`，请按提示比较。原始共用技能不改。此机制不锁定外部编辑器，不保证通过一直打开的旧句柄或直接改动恢复文件的写入。
- 共用 PDF 工具从同一 SQLite 读取快照生成 ZIP 内四份自动报告，检查正文摘要。严格检查未通过不产出新 ZIP；草稿明确显示未完成。导出不刷新库内前三份报告，外部 SHA256.md 只更新最近 ZIP 收据；ZIP 发布与收据写入不是一个跨文件事务。

## 2026-12-13 共享工具清单、批注回复与登录诊断

- 打包必需项加入 tool/cli-versions.json 和独立 fd、rg、jq。隔离检查与 Google 菜单按此清单核对固定路径和 SHA-256；不替代 Codex 自带 rg 的核心校验。Windows 回归同时覆盖原大小、原 EXE 文件头仍在但内容已变的场景。
- 共享 DOCX 工具按 [MS-DOCX §2.5.3.1](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-docx/9660dacc-2ceb-4352-87d2-42ba1184f522) 指向父批注末段。末段缺 ID 时拒绝回复，不错误挂接到前一段。
- 登录测试在执行前留存已知系统及浏览器服务进程的名称与 PID 基线，另标记同会话、其他或未知。测试期间的进程启动记录优先于基线。基线和会话仅供排障，不能据此放行任何浏览器事件。

## 2026-12-13 共用 DOCX 注释、Android 离线检查与代理回归

- 旧注释没有声明 w14、使用其他命名空间前缀或 UTF-16 时，按实际 XML 命名空间识别并补齐新增元素需要的声明。数字相同的注释 ID（如 03 和 3）不能重复使用。先检查四份注释内容再写入，旧注释没有段落 ID 时可追加新注释，但不能直接回复该条。
- Windows 回归调用包内 Python，对合成文档做新增、重开、回复、重复 ID 和异常附属文件检查。这里只验证文档结构与原件保留，未启动 Word 或 LibreOffice；正文锚点仍需按脚本提示另加。
- 共用 ADB 只读预检原先只认 Codex 的目录与环境标记，导致隔离正常的 Google 进程反而失败。现在按启动器分别校验，Google 不需要也不允许借用 Codex 变量。菜单 I 使用同一检查器、相同的工具摘要；只接受明确的「配置通过，未启用原生调用」结论，不允许静默成功或未识别结果。
- 同次 Windows 回归纳入已有的代理配置测试和本机合成桥接器生命周期测试，检查正常结束、重复清理与所属启动器意外退出。只使用回环测试端点，不验证外部代理或真实账号。

## 2026-12-13 共享技能的隔离与长名称兼容

- 修正 DOCX、PPTX、XLSX 工具和 Office 子进程曾共用 14 个状态与临时目录变量的问题。Antigravity 使用本次启动的独立临时区；若工具没有取得有效的会话名，仍只在本包的 antigravity/tmp 下分配工作区。Codex 与独立脚本维持原布局。相同文件名、不同启动与结束顺序的临时目录回归不等于实际运行 LibreOffice。
- Google 指引为长技能名追加摘要时，截断点若是连字符，就只保留一个分隔符，遵守 [Agent Skills 名称规范](https://agentskills.io/specification)；[Google CLI 技能位置](https://antigravity.google/docs/skills/) 不变。原始技能和脚本不改名、不复制。
- 旧指引只迁移有归属记录、摘要未变、无额外文件且新位置未占用的目录。用户编辑、明确删除或有同名自定义目标时不覆盖。回归覆盖 1,953 个合法名称及迁移中断恢复；这不是已登录 CLI 的技能调用实测。

## 2026-12-13 共用自动化浏览器与 Google 网络设置

- Google 菜单已支持 HTTPS 代理。共用自动化浏览器现在保留无账号 HTTPS 代理的协议，不降级成 HTTP 或直连；继续拒绝多组冲突值及带用户名或密码的 HTTPS 代理。人工授权仍由用户自行选择浏览器，不继承此配置。
- Windows 双开回归在两种退出顺序下保持独立 Chromium 任务。两个客户端退出后，清理预览仍须因浏览器占用而拒绝；原页面正常响应并释放锁后才允许预览。此用例与授权阶段禁止自动开浏览器的观测分开执行。

## 2026-12-13 Google 共享资源检查与手动登录观测

- Google 菜单 I 和 --antigravity-check 不再只看目录是否存在。对照包内版本及文件清单，校验 Chromium 主程序、DLL 与 Playwright 的关键入口；只读检查 ADB 文件头及配置路径类型。不启动浏览器或 ADB，不安装任何内容；可选 PDF 依赖不作启动门槛。隔离检测与打包同步要求这些清单及入口存在。
- Windows 登录检查保留全机浏览器启动即失败的规则。LOGIN_TRACE 仅记录 UTC 时间、进程号、白名单进程名与映像位置类别；已退出的进程可能无法定位。父进程未观测到时记为 unattributed，不能当作无关进程豁免。观测只覆盖实际执行的登录路径，不代表真实账号登录或 CLI 内部所有重新认证流程。

## 2026-12-13 重置后重新进入 Google 菜单

- `-CleanAll` 仍是明确选择的旧版重置。重置时重建空的共用技能根目录。对于已被旧版本重置的包，Google 启动时也能在原有 home 内补回空目录，保留用户修改和个人指引；不重装技能或替换同名文件。默认清缓存及 `-PreserveSkills` 的保留规则不变。`tests/test_cleanup_partial_failure.ps1` 同时检查自定义技能、修改过的共享技能、Google 个人指引及重置后的真实同步。
- 已保存工作区不可访问时保留原选项，菜单可按 W 重选；继续任务不会退回另一个目录。Windows 原有回归组纳入 `test_isolated_skill_imports.py`。18 个文档入口检查的是用法提示或明确的可选依赖缺失提示，不代表已执行格式转换。

## 手动授权网址验收

Codex 按 [固定 CLI 的请求参数](https://github.com/openai/codex/blob/rust-v0.177.3/codex-rs/login/src/oauth/authorization.rs#L18-L35) 和本机回调检查完整性，原样输出，不拼接替代网址。Windows 验证在 Google 官方客户端和 BAT 伪终端两条路径检查 [授权必填参数](https://developers.google.com/identity/protocols/oauth2/native-app)，不能只匹配域名。检查仅返回是否满足条件，不记录网址，也不接受只藏在终端超链接元数据中的地址。无账号观察不代表真实授权成功或原生 TUI 内部登录过期后不会唤起浏览器。

## 2026-12-13 双核心运行依赖验证

补齐 Python 标准库、技能 YAML 解析、pip 启动、Node 包管理器、Codex 配置转换、代理和 ADB 守卫等固定文件检查。打包器与隔离检测必须同时覆盖，缺项时拒绝交付或显示告警；浏览器 DLL 由独立清单校验。用 `tests/test_release_package.py` 逐项移除必需文件，并在 Windows 解压副本中临时移走代表性文件测试 BAT。Google 工作目录失效时，离线检查和任务在登录前停止；仍可手动管理账号和重新选择工作目录。

## Google 登录与便携检查

对照 [Google CLI 参考](https://antigravity.google/docs/cli/reference/) 和固定版本 1.5.29 的参数说明：`--project` 是名称或 ID，与 W 切换本地目录无关；`--json-schema` 可内联或读取项目文件。`tests/test_antigravity_menu.py` 用临时目录与模拟状态覆盖路径边界、交互续谈手动授权、取消、状态异常和非交互提示词。提示词即使是 `-h` 也不应当作帮助跳过登录状态检查。

Windows 验收从 ZIP 启动 BAT，在临时伪控制台中观察官方授权网址出现。测试只输入无效的合成文本，本机测试代理仅检查首字节并关闭连接，不转发请求，不输出终端内容。分别检查 HTTP、SOCKS5 和 HTTPS 代理，并用 HTTP 复查未登录时交互式 --continue 的手动授权路径，随后复核未登录状态和浏览器进程事件。登录成功、真实令牌存储与刷新、模型服务代理、Windows 凭据管理器均需另行验证。文件观察覆盖模拟宿主目录、用户目录和 ProgramData 中的产品相关路径，不具备全盘写入归因能力。

Google 个人目录检查用 os.stat(..., follow_symlinks=False) 获取真实硬链接数。Windows 的 DirEntry.stat() 不能用于此判定。受管应用程序参数只接受工作项目内的相对路径，避免将日志写到宿主路径。测试普通文件与多链接文件两种场景。

## 2026-12-13 从 main 离线构建

[入库记录](https://github.com/rileyaaa/AI-Portable/actions/runs/49058531494) 已从独立 LFS 缓存回读 Antigravity 1.5.29。自 f3cac40 起，两个核心均由 Git LFS 管理。构建使用干净检出的源码及 LFS 实体。不要把 GitHub 自动生成的源码 ZIP 当作成品。正式发行时沿用下方同一个打包器和回读校验，单独核对发行授权、标签、清单和成品摘要。验收工作流不发布成品。

分支保留开发资料、三份固定 wheel、旧 Cherry 脚本与空目录占位文件。统一 ZIP 排除这些开发输入与可重建占位文件，保留 codex-resources、模式模板、转换工具、第三方运行依赖及许可。发现意外日志、转储、临时文件、调试符号或字节码时构建失败，避免无提示地删除用户文件。源码和已有运行目录不做清理。

## 2026-12-13 双核心目录整理

- `cores/codex/` 保持官方 exe、Host、沙箱助手、资源及搜索路径的相对关系。`codex-package.json` 中的路径相对核心目录，`runtime-manifest.json` 的 files 键始终相对便携包根。upstream_path 仍表示官方压缩包内路径。
- `cores/antigravity/` 保存固定清单和构建时校验的 agy.exe。运行时只离线校验。禁止将账户状态放入 cores。根目录 `antigravity/` 只保存 Google 运行数据。
- 共用工具以 `run-ai.ps1` 和 `env.ps1` 定位根目录，避免把 Codex 主程序当作使用共用技能的前提。维护、隔离检查、历史模式及测试夹具使用相同布局。既有认证、用户配置和工作目录均未迁移。
- Windows 集成可从 Actions 在 main 手动运行，不需要保留固定开发分支。工作流只生成验收结果，不发布 Release。

## 2026-12-12：Codex 0.177.3 官方运行时升级候选（人工维护）

在独立检出目录中从官方 rust-v0.177.3 准备固定 Windows x64 工件，核对官方发布摘要与独立程序摘要，替换本地文字/Agent 所需主程序、Host、搜索和沙箱助手，并同步版本固定值、登录映射、运行清单、相关配置与模式副本。语音及独立 Exec Server 继续不打包；官方原始程序字节不修改。

**状态：候选源码更新，尚不能视为正式版或已确认兼容。** 必须在 Windows x64 上完成离线与原生兼容性检查、环境变量与工具/浏览器验证，处理新版 schema、请求协议与真实功能不兼容项；经 ZIP 解压、移位和哈希复核后方可人工发布。实际账号、联网 Agent 和用户终端显示须另行实测。

## AI Portable 开发分支（2026-12-12）

基线为 Portable `803e6d5` 和只读参考 Gp `598d77c`。改动限于 `dev/ai-portable`。下方历史发布条目没有覆盖本次整合。开发流程不创建标签，不发布 Release。

### 模块及维护边界

- `启动AI.bat` 保留原先的系统解释器和路径检查，经 `run-ai.ps1` 选择适配器。没有参数才显示选择菜单，带参数默认走 Codex。二级菜单首屏的返回值 80 由无参 BAT 重新进入选择流程，重新创建 PowerShell 进程，丢弃旧进程环境。
- `run-codex.ps1`、`env.ps1` 及两个模式模板保持同步。保留现有 Codex 活动槽、快照、退出及过渡标记。未重命名文件，避免新旧快照冲突。网页登录委托固定版本 app-server 的 `account/login/start` 和本机回调，辅助程序只处理终端交互与完成通知。入口不调用普通 `codex login`。原生 TUI 的内部认证不经过适配器。
- `run-antigravity.ps1` 单独持有 `.antigravity.instance.lock`，使用包内 Python 执行 `tool/antigravity/menu.py`，在自己的 Windows Job 中收束子进程。Google 的用户目录、AppData 和临时目录位于 `antigravity`。环境白名单参照 Gp 的 environment.go，保留系统组件。登录、状态和退出调用官方 CLI。未移入 Gp 的 API 分支或二进制启动器。
- `cores/antigravity/antigravity-core.json` 源自 Gp 的 sources.json。变更版本时同步审核打包器的独立固定值，先验证 CLI 参数、下载与 SHA-512，再交付。维护者导入后提交 LFS 对象，用户端文件缺失或不匹配即停止，不联网补齐。不要复制其他机器的用户目录来修复核心。
- 两个源码树按实际文件字节或 LFS SHA-256 比较。Chromium 305 个文件和 Android 16 个文件全部一致。Node 1,996 个文件仅 npm 包装器不同。自动化目录 201 个文件中有 5 个适配脚本不同。继续使用 Portable 的路径校验和浏览器任务锁。Python 使用已有的固定 wheel 构建步骤，未重复导入 Gp 的安装结果。Gp 额外携带的 MinGit 未纳入当前包，`tool/git` 仅为预留目录，不能假设 Git 可用。
- 公共技能源为 `home/skills`。对九个适用的内置技能和格式兼容的新增技能生成轻量指引。Google 侧发现目录中的用户改动优先。没有改写 Codex 插件或注册新的 MCP。清理及共享依赖更新同时检查两套锁。浏览器任务另用 `.codex-browser.instance.lock`。

### 旧候选清理与升级复核

本分支继承完整的 `803e6d5` 主线。旧 `ci/portable-*` 中的 0.175 候选包只用于历史验证。解开并比对后保留了本地执行参数限制及跟踪导出检查，清理沿用主线的可重建缓存白名单。一次性传输、试验夹具和 0.172.0 r4 专用发布任务均已退役。原始文件可从历史提交 `96b0f8f` 查看。下方过往发布记录中的工作流和工件描述仅对当时的提交有效。

手动升级器同步更新打包器和 Windows 策略回归中的 Codex 固定值。兼容检查只接受统一开发流程。Windows 写入探针给启动器传入带监测的模拟宿主目录，同时观察真实用户目录与 ProgramData 的产品相关路径。首次离线验证、版本、未登录状态、拒绝更新后复核两个核心摘要。此观察没有全盘进程归因能力，也不覆盖真实账号授权完成后的凭据写入。

### 辅助入口与包体

- 仅保留统一 AI 启动器。旧的整包写入选项直接拒绝。用户 MCP 和插件仍由配置及本次明确选择共同控制，保留旧配置迁移。两个模式的启动器副本仅留在源码，打包时验证逐字节一致后省略，配置模板仍随包提供。
- Google 核心只使用已提交的 LFS 输入，`tool/antigravity-core.ps1` 仅做离线检查。维护者导入流程独立，启动用户无需重新下载。
- `ci/ai-windows/auxiliary.py` 在搬迁后的解压包执行两个 BAT。校验两个核心、包内与显式宿主扫描、预览与清理，并以合成文件验证会话和浏览器资料保留。联合回归另测占用锁及清理部分失败。扫描结果只反映已知位置，不代表进程没有其他写入。

### 开发包验证

在 Git LFS 已完整检出的源码目录运行下列命令。ZIP 内根目录为 `AI-Portable`，清单单独记录两个核心版本、便携修订和每个成员的摘要。

```powershell
git lfs fsck --objects HEAD
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File tool/antigravity-core.ps1 -Offline
python tool/package-release.py --ai-development --version r1 --check
python tool/package-release.py --ai-development --version r1
```

仓库所有者可在具备相应存储及分发许可时，从 Actions 手动运行「手动入库 Antigravity CLI」，选择 main 并勾选确认。公开仓库的 LFS 原文件也可公开下载。任务只暂存 cores/antigravity/agy.exe，校验固定摘要与指针，普通推送后从独立 LFS 缓存回读。相同版本重复执行不增加提交。若回读失败，提交可能已经推送，请检查任务日志。此任务不会发版。机器人推送不会自动触发后续集成工作流，可单独运行 AI Portable Windows integration。

Windows 集成工作流在 main 修改工作流、ci/ai-windows、cores、辅助入口、打包器及相关测试后运行。两个核心必须已入库。构建机离线校验 Google CLI，打包器核对 Git LFS 指针、文件大小、SHA-256 和官方 SHA-512。清单 google_input 固定为 git-lfs。打包器仅将精确匹配的 cores/antigravity/agy.exe 纳入 ZIP，回读时复核 SHA-512。运行入口只用离线模式。公开仓库仅上传清单和摘要，完整 ZIP 留在构建环境自测。公开再分发前须核实 [Antigravity 条款](https://antigravity.google/terms/) 及 [Google 软件条款](https://policies.google.com/terms)。检查同一 SHA 的 ZIP 回读、解压、官方程序版本、并行和授权观测各步骤。仅在临时 Runner 中执行登录观察，禁止持久化授权链接或原始客户端输出。

首次整包 [160dbe6 的 Windows 运行](https://github.com/rileyaaa/AI-Portable/actions/runs/48984781636) 与 Linux 按同一提交重建的 SHA-256 均为 `2dc070c4c1fbbadfb20a95a252e4ce1448148caaaa7845f787c17cef1416d8e2`，9,153 个文件，564,157,245 字节。该轮在解压后遇到 WinPS 读取无 BOM 中文命令的问题。第二轮发现干净目录的 Codex 版本查询依赖未配置的 API Key。以上为历史开发证据，不代表之后提交的工件。

## 正式发布索引

### v0.172.0-portable.4（2026-12-06 重发）

- [正式下载](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.172.0-portable.4)，源码 `786c0402434137a72cdfff9409870521fbf23d1a`，正式 Actions 运行编号 `47632130137`；该成品替换同名旧版。
- 新版验证了干净 Windows PowerShell 5.1 启动（含执行策略不向 Codex 子进程传递）、包内工具与配置隔离和清理保护，以及搬迁后的原生工具执行。

| 附件 | ID | SHA-256 |
| --- | ---: | --- |
| `Codex-Portable-v0.172.0-portable.4-windows-x64.zip` | 840372789 | `43192b884dbfd8a808070bba18bf85d1c52a2819bd494a90ee55bc730ae172b3` |
| `release-manifest.json` | 840373899 | `97c5a0bd4aa83e0c6f784d40350223a6148a876cdb8e83a73e016eae571d4f24` |
| `SHA256SUMS` | 840373946 | `e548315596d4176e3f30df02e6fe37841c6fdd28ab001ace1e245e0a60d76e12` |

### v0.172.0-portable.3

- [正式下载](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.172.0-portable.3)，源码 `70807cb328bdf3173c1441c9f9cc62a55fa18688`，正式 Actions 运行编号 `47034240691`。

| 附件 | ID | SHA-256 |
| --- | ---: | --- |
| `Codex-Portable-v0.172.0-portable.3-windows-x64.zip` | 825598589 | `3fd804feecc7ad92f1d9053f04458793b8b54a536aa3e85bd3a08f6690e7d25c` |
| `release-manifest.json` | 825599774 | `0fbbc3cd34cd7e353b95ee428435a877b3de8894d7fdc7b5ca2e8a72a7c9beed` |
| `SHA256SUMS` | 825599814 | `ecad15f10164ace88893570650893423efdf2e78ea0cea0d3a2f56f250b78847` |

`.4` 正式 Windows x64 验收已通过来源与 LFS、原生搬迁隔离、包内 TEMP、`-WhatIf` 输入不变、ZIP 9,143 个成员与发布草稿按附件 ID 的回读校验；独立重打包的 ZIP 与清单一致。默认 PowerShell 7 模块隔离、原生 ADB、交互式 Node REPL 与真实账号不视为已验。

以下为历史开发记录，标题与结论保留当时状态，不代表当前发布状态。旧 Actions 日志和临时工件不作为长期下载入口；历史跑次清理后，相关链接可能失效，成品请使用上方 Release。

## 2026-12-03：整合候选单亲更正，保留真实失败证据

- [46932563353](https://github.com/rileyaaa/AI-Portable/actions/runs/46932563353) attempt 1 固定旧整合源码 e926205abda20ef9a38bbd2610cfbafe408bd8fd；143645182385 source success、143645283955 Windows failure、143649814154 publish skipped。L318–330 两种 LFS fsck 与完整实物来源审计通过，L430 --check、L442–445 三份 env 原子性与缺 draft ID/授权 guard 通过，L471 真 ZIP SHA-256 d9ad97c8e53521a14f995b5ce9e1759b60c779b897099845cf9fccc6f9d90cb7（9142 成员/580439436 bytes）；L513–516 四工具真实执行与摘要通过。L520–845 实际 npm/SSH/课件/HTTPX/launcher/Browser MCP 等均通过，独立 browser smoke exit 0 且宿主完整采样零变化；L846 的唯一综合拒绝来自对照独有的两个 60-byte __PSScriptPolicyTest_* .ps1/.psm1 完整 add/remove 对，使目录分类为 false。实际根 mtime 4/对照 5，AppData 与 Roaming 各 1/1，wrapper_only/excess_observations 均空，phase_trace_complete=true；L851 原始解压成员复验仍通过。旧 ZIP 不是新源码签收。
- 仅更正现有 owned-smoke 比较的控制侧目录分类：只识别控制独有、位于已验证独立 fixture 根、60-byte 精确成对的短暂 policy-probe add/remove；无最终文件差异、无无法解释的控制文件计数。原 control_only/raw reports 完整保留；实际侧仍只能是目录 metadata，任何实际探针（即使同签名）、额外同签名或窗口后的超额、非根目录 wrapper 重叠、截断或不完整仍拒绝。未改外层宿主基线、采样、窗口、原逐签名计数、cleanup/执行入口；没有新增追踪或 writer attribution。合成回放保持 L799/L842 观测次数与窗口关系，并加反向及不完整等负控。
- 精确开发内容基线是 3d1c9b1b70944e7e5b13a15d9ba3efde60af3f95；0fb47c01abcba420214b71862be21b75c6194822 只是回执，二者之间仅 .ac-trigger 和 ci/r3-receipt.json 变化。保留 tests/check_r3_course.py、tests/check_browser_isolation.py、tests/r3_native_argv.py、tests/ocr_synthetic_glyphs.json；不恢复 ci/、门铃或 r3 专属入库/验证控制。以同一 main 基底单亲更正，不叠加旧整合祖先，不合回。README 常规维护链接指 main，开发与旧整合证据绑定固定 SHA/跑次。新真 LFS/ZIP Windows 预检尚待同源结果，未建立 Tag、Release 或草稿。

## 2026-12-03：r3 单亲整合候选（未合回、未发布）

- main 基底 4c4b221fa0151ec37d7ed1a8c0e0216a70f0928b，正式 .2 标签 5a884575089e5a730abe229cd2588020bb948802。保留 main 的 d6d2a465（退役 round12 导入）、ddd0941c（一次性历史清理）、8c528c25（退役清理 workflow）、4c4b221f（合并维护文档、退役脚本/过时依赖文件）四个提交及其实际结果；不引入 dev 祖先。完整开发过程见[固定 dev 记录](https://github.com/rileyaaa/AI-Portable/blob/0fb47c01abcba420214b71862be21b75c6194822/DEVELOPMENT.md)。
- [46921096882](https://github.com/rileyaaa/AI-Portable/actions/runs/46921096882) attempt 1 三 job 143602449862/143602684692/143617578295 全绿；source 3d1c9b1b70944e7e5b13a15d9ba3efde60af3f95，trigger ddb213e2af4f968ed075d151fdefa5c2e18716ba，回执 0fb47c01abcba420214b71862be21b75c6194822。ZIP SHA-256 95343f635f729d221ecbce8e9e50406ddf6f74f9bef671753e9cf4a56a40603a（9142 成员/580438711 bytes），manifest 6820e7708962d39534a3eca45699dbc56be46469b5d08477532f16bece58fd2c。L338/340 LFS pointers/objects fsck、L481–483 两官方 ZIP 摘要与实际候选归档、L691 原生 cwd、L700–705 三辅助 BAT 正负例、L821/881–885 独立浏览器 31 自测、实际入口 exit 0 及同 ZIP 全绿。仅是 dev 实证，不冒充整合预检。
- 固定 Git/LFS：tool/bin/rg.exe canonical pointer blob 391714d2a8658f6bc5edddc36c55347fce41b580，oid a140ac0ec5346e6aa59e13bdb09f001237632bafcede54c13b885e08efcecf64 / 4074496 bytes；Node pointer 9bc2b5ab4c033292c1c418d727cdd186163a7eac，oid 14c768f33959dd5678c37be4d8c31784f6821dedd3b7fe49831858d6d1345623 / 99791176 bytes。Codex 自带 rg blob 752f2a6f41267511d635499c69e3a081eee674d2 / SHA-256 14231169855ec5205cf5a1b6f1db358ff4aed4247c86b69ce8aae647c77f6680，runtime manifest blob c3677d5962ec02f0c6d755d775052d0d907c2a06 原样。旧中间普通 blob 943d57b05f8d913382ff094300d8d59bb15d8493 必须不在整合可达历史中。
- 整合净树只剥离精确开发门铃/入库记录/专属 CI 及 r3 batch 驱动；保留真实浏览器独立验收、r3_native_argv、课件 OCR、SSH、现有测试与有效运行源。正式 packager 明传 --version，独立归档拒绝开发控制；移除退役预检，清理异常不覆盖构建原错。三份 env importer 整份解析后再应用并保留原白名单，真实 parser 负控。
- 正式 .3 预检在 integrate/r3-clean push 上只读运行，无发布 job；正式发布仅另行明确授权后在 main 手动指定已批准单亲源码 SHA 和 publish，前一步验证 draft ID 后按 ID 写入；只读预检执行生产纯 guard 的合成缺 ID/错误授权负控及两个发布步骤 AST 解析，不执行真实写入。正式预检需独立取得同源真 LFS、ZIP/manifest、完整实际运行/成员复验、四工具执行路径及摘要回执。此提交不预签尚未取得的整合结果。不建立 Release 或 Tag，不合回，不动 FingMi。原生 ADB NOT_RUN、默认 PS7 UNRESOLVED、Node REPL NOT_RUN_INTERACTIVE_TTY、真实用户账号/设备及其他未证项边界不扩大；采样不是完整写入追踪。

## 2026-12-01：正式 r2 与源码收尾

正式发行已完成，当前 main 只做源码清理和文档合并，不生成或替换客户 ZIP。两份核心文档之外，保留发布流程读取的 release notes、历史 release requests、技能/插件说明及参考资源、第三方原始文档与许可。历史试错记录和原三处说明通过固定提交查阅，不重写历史。

- [发布前完整开发记录](https://github.com/rileyaaa/AI-Portable/blob/5a884575089e5a730abe229cd2588020bb948802/DEVELOPMENT.md)；[原工具说明](https://github.com/rileyaaa/AI-Portable/blob/5a884575089e5a730abe229cd2588020bb948802/tool/%E5%B7%A5%E5%85%B7%E6%9B%B4%E6%96%B0%E8%AF%B4%E6%98%8E.md)；[原转换器说明](https://github.com/rileyaaa/AI-Portable/blob/5a884575089e5a730abe229cd2588020bb948802/Version_History/AI%20account%20format%20conversion/README.md)。
- [历史 Windows 候选开发记录](https://github.com/rileyaaa/AI-Portable/blob/1fb25369e55a524b31a189516498a51725ee8299/DEVELOPMENT.md)；历史跑次依用户授权已清理，不承诺旧 Actions 日志仍可下载。正式发布和历史清理两条跑次继续保留。
- 已审查 main 的第一方脚本/测试/维护文档。退休固定 round-12 导入器、旧 0.166 多轮审计包装器、已被正式 Python 依赖清单和 wheel 锁取代的 SSH 初始候选输入。保留实际回归、合成登录/转换夹具、运行时适配、四份模式模板、通用手工升级/兼容/CLI 校验入口；同步浏览器浅目录、正式 Playwright 内置 MCP 与文档消费点。旧 release requests 与 notes 是不可改的历史发布输入。

## 正式发布与版本记录

| 已发布版本 | 固定提交 | 正式 ZIP SHA-256 |
| --- | --- | --- |
| [v0.164.0-portable.1](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.164.0-portable.1) | `f4c0c4706fd052bdddc8b33207c6f2ea0145c4d1` | `bd3971f7d7633fd1260dedafa1e9a1aa88c6f0ddfaddca38d7406353a3409a5b` |
| [v0.166.0-portable.1](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.166.0-portable.1) | `8520dcb5f2fbe060d95e711685a88fcf6869537f` | `4f24e3696e5e9d16c586b608dc7b5d831f39fbc80671b4d19893c4f414a4133f` |
| [v0.170.0-portable.2](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.170.0-portable.2) | `9350ad7fa5856595ff07af4469afae6a3251ebbd` | `c0724cf2a32f3f77ce1bf0eae39e851ddeeb4c5440242ac7c4cfcc8f5759f98a` |
| [v0.172.0-portable.1](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.172.0-portable.1) | `4fb0b50228057cd0be41fbb191e15e065e64e368` | `a406e4487bde19057491b6515f7abcab74faf2e3437366b0b23f9940af5760dc` |
| [v0.172.0-portable.2](https://github.com/rileyaaa/AI-Portable/releases/tag/v0.172.0-portable.2) | `5a884575089e5a730abe229cd2588020bb948802` | `0cd82e7fbd8cd0f4673d42b0c4423491e9fed5f1ee96da69537b8d2078b57159` |

另保留归档标签 `archive/release-prep-v0.172.0-portable.1` 指向 `c19978a0c6ce2a0f3d1496b4fc7de66f19996fca`。五份 Release 共 16 个现有附件（0.166.0 r1 有独立 BAT），版本对象及其发布记录一律只读。上述为读取的正式发布身份，不是重新构建结果。

### r2 实际终验

[46611853150](https://github.com/rileyaaa/AI-Portable/actions/runs/46611853150) 三个 job 均 success：
- [142518844112](https://github.com/rileyaaa/AI-Portable/actions/runs/46611853150/job/142518844112)：固定源码、版本和发布授权门禁。
- [142519136230](https://github.com/rileyaaa/AI-Portable/actions/runs/46611853150/job/142519136230)：Windows x64 构建、ZIP 解压及搬迁 smoke；真实 BAT/配置、正常与当时的维护模式（现已移除）、HTTPX help/回环 GET/download/404、Chromium screenshot/cookie、账号转换器 Unicode ZIP/vault 与包装数组、stdio MCP、HTTP/SOCKS 与 native Codex 本地 Responses 工具调用通过。
- [142526203657](https://github.com/rileyaaa/AI-Portable/actions/runs/46611853150/job/142526203657)：独立重建 ZIP，上传草稿三附件，从 GitHub 下载回读，逐成员清单、大小、SHA-256、CRC 校验，复核发布身份后发布。实际 EXACT_ZIP / REPRODUCIBLE_ZIP / PUBLISHED_RELEASE 证据均对应 r2，不是候选包。

| 附件 | bytes | SHA-256 |
| --- | ---: | --- |
| 正式 Windows x64 ZIP | 580530300 | `0cd82e7fbd8cd0f4673d42b0c4423491e9fed5f1ee96da69537b8d2078b57159` |
| release-manifest.json | 1774591 | `42c59833a3595f494c24694ff26aee6156889ffba9364a6bc562e7e76356a400` |
| SHA256SUMS | 207 | `90abe557ff84eb2d0369a74e7b81dda516a7951b4b4680539ea47c44032f5155` |

真实 ZIP 9,143 个成员。发布 job 实际回读的 ZIP 由 .github/scripts/release-172.py 与 tool/package-release.py 对照固定 Git/LFS 清单和 wheel 覆盖规则审计；verify_zip 读取中央目录成员名、顺序、大小、实际字节 SHA-256 与 CRC。第一方 tests、CI、Git 配置、开发说明和构建专用文件排除；私人配置、认证、缓存、工作内容和锁文件不得混入，必要空目录占位与技能、完整第三方文件例外。源码树投影为 9,211 个文件、87 个开发排除项、9,124 个待打包输入，经 wheel 覆盖净增 19，和实际成员总数相符。这是源码交叉核对，不是新的 ZIP 实测。当前连接器无法独立下载二进制 ZIP，manifest/SHA256SUMS 浏览下载地址返回 404，因此本次未重新计算 ZIP SHA-256 或独立读取其中央目录；以上以正式发布原始真实回读和现有附件 API 摘要为证。

## 固定组件与来源

以下锁定发布 r2 的实物来源，源码维护清单与客户 ZIP 有明确区别。版本、工件 SHA-256、文件 SHA-256、许可及排除规则以相应 JSON/lock 为准。不要照搬上游最新版本、宿主工具或缺失文件。保留 Git LFS 实体及所有第三方原始授权。

| 组件 | 固定版本 / 来源与文件 |
| --- | --- |
| Codex 与 Code Mode Host | 0.172.0；[官方 rust-v0.172.0](https://github.com/openai/codex/releases/tag/rust-v0.172.0)，x86_64-pc-windows-msvc；[runtime-manifest.json](../cores/codex/runtime-manifest.json) 含六个文件及省略组件、官方工件摘要；tar.gz SHA-256 `b723674d7caf26a3f55121a02d6cad8f3ac8ddf5860747a6edde1c904cf593af`。保留 [LICENSE](../tool/licenses/codex/LICENSE)、[NOTICE](../tool/licenses/codex/NOTICE)。 |
| Python | Windows embeddable 3.14.10，[官方 Windows 发行](https://www.python.org/downloads/windows/)；tool/python/python314._pth 保留隔离与本地 site-packages。实际 Windows 版本已在正式发布日志验证。 |
| Node.js / npm / Corepack | 26.13.1 / 11.20.0 / 0.35.0；[Node 官方发行](https://nodejs.org/dist/v26.13.1/)，包内 npm、Corepack package.json 和固定 Git/LFS 字节；不运行系统安装器。 |
| fd / ripgrep / jq | 10.5.2 / 15.2.0 / 1.8.2；[cli-versions.json](../tool/cli-versions.json) 含官方 Windows 资产及 EXE 摘要，也记录独立 Linux 资产。 |
| 7-Zip | 7z.exe 的 PE 文件/产品版本 26.6.0.0，固定 Git blob f0da834451915c0462850125cd89b1d4cbf9dc5f；7z.dll 固定 blob ac20fe57bb25341f25bb8e613a88c398e19ebd95；[上游](https://www.7-zip.org/download.html)。当前只独立读出 EXE PE 版本，DLL 原始资产摘要未单独复核，不另造版本。 |
| Playwright / MCP | Playwright、playwright-core 1.65.1，内建 MCP；[versions](../tool/automation/versions.json)、[依赖锁](../tool/automation/playwright/package-lock.json)、[文件清单](../tool/automation/dependency-manifest.json)；无独立 alpha MCP。 |
| Chromium | Chrome for Testing Stable 158.0.8127.88 / r1727472；b01/chrome.exe，[固定浏览器工件](../tool/automation/browser-manifest.json) 含官方下载地址和摘要；305 文件。Playwright 自带推荐 159.0.8154.6 / r1255 不是本包实物，无 ChromeDriver。 |
| Android Platform Tools / SQLite CLI | 37.0.1，[source.properties](../tool/android/platform-tools/source.properties)，[Google 官方来源](https://developer.android.com/tools/releases/platform-tools)；adb.exe 与 sqlite3.exe 保留固定发布 Git 字节，SQLite 单独版本未从当前接口验证，不把 SDK revision 当 SQLite version。 |
| 课件 OCR | Tesseract 5.5.4 / chi_sim；[ocr-native-lock](../tool/automation/course/ocr-native-lock.json)、[许可与实物清单](../tool/licenses/course-ocr/manifest.json)；distributionQualified=true，来源和实际链接对象闭包保留。 |
| Office / PDF | defusedxml 0.7.1、PyMuPDF 1.26.6、pymupdf4llm 0.2.9、tabulate 0.9.0；[optional-python-manifest](../tool/optional-python-manifest.json)；官方 payload 与许可证不改，PyMuPDF 系列适用 AGPL / 商业许可。 |
| Python EXE 构建 | PyInstaller 6.21.0、hooks 2026.6 等历史依赖；[python-build-manifest](../tool/python-build-manifest.json) 固定源 fcaf45e5dfe4c97f096475f211a423b6d882c4ae 及 Git 对象。 |
| SSH / SFTP | Paramiko 5.1.0；七项依赖见 Python 清单、wheel 锁和原始 dist-info/许可。 |
| 插件与技能资源 | 已有 android-apk-lab 0.6.0、openai-templates 0.1.1，保留各自 plugin.json / SKILL.md / 参考资源和许可。不因名称删除、不新增或启用功能。 |

### Python 全量固定发行包依赖

源码 [python-packages.in.txt](../tool/python-packages.in.txt) 和 [python-packages.lock.txt](../tool/python-packages.lock.txt) 固定 49 项；构建时从官方固定 wheel 将 HTTPX 0.28.1 -> 0.29.0、Rich 15.0.0 -> 14.3.4，并新增 Click 8.5.1；实际客户包 50 项。三份 wheel 的 URL、原始摘要和覆盖范围由 [httpx-build-inputs.json](../tool/httpx-build-inputs.json)、release-httpx-inputs.py 约束，客户 ZIP 内生成真实新清单、锁、httpx-cli-manifest.json；不修改冻结源 Python 字节。发行版本如下：

`pip==26.1.2`、`requests==2.34.2`、`httpx==0.29.0`、`beautifulsoup4==4.15.0`、`lxml==6.1.1`
`pandas==3.0.3`、`numpy==2.4.6`、`openpyxl==3.1.5`、`python-dateutil==2.9.0.post0`、`six==1.17.0`
`pyyaml==6.0.3`、`rich==14.3.4`、`python-docx==1.2.0`、`python-pptx==1.0.2`、`pillow==12.2.0`
`XlsxWriter==3.2.9`、`typing-extensions==4.15.0`、`PySocks==1.7.1`、`defusedxml==0.7.1`、`PyMuPDF==1.26.6`
`pymupdf4llm==0.2.9`、`tabulate==0.9.0`、`packaging==26.2`、`anyio==4.13.0`、`certifi==2026.5.20`
`charset-normalizer==3.4.7`、`et_xmlfile==2.0.0`、`h11==0.16.0`、`httpcore==1.0.9`、`idna==3.18`
`markdown-it-py==4.2.0`、`mdurl==0.1.2`、`Pygments==2.20.0`、`soupsieve==2.8.4`、`tzdata==2026.2`
`urllib3==2.7.0`、`pyinstaller==6.21.0`、`pyinstaller-hooks-contrib==2026.6`、`altgraph==0.17.5`、`pefile==2024.8.26`
`pywin32-ctypes==0.2.3`、`setuptools==82.0.1`、`bcrypt==5.0.0`、`cffi==2.1.1`、`cryptography==50.0.2`
`invoke==3.0.3`、`paramiko==5.1.0`、`pycparser==3.12`、`PyNaCl==1.6.2`、`click==8.5.1`

Python wheel 来源统一以实际 PyPI URL/hash 锁、运行时 manifest、历史 Git 对象为准；元数据 RECORD 安装后可能重写的明确例外见 optional-python-manifest。Go、uv、完整 SDK/JDK、Git、Office 渲染、通用 OCR 等可选工具未预置，按实际授权任务选择；不通过下载脚本自动扩展默认集。

## 维护与下一次发行

当前 .github/workflows/release.yml 是历史 0.172.0 .4（r4）一次性 workflow：on 仅配置 workflow_dispatch，固定 v0.172.0-portable.4 标签；手动调用只接受 main，approved_source、main 和固定 dev/portable-0.172.0-r4-repack6 引用必须同 SHA，并继续通过历史源码门禁。publish 默认为 false；源码门禁虽保留历史 push 的 NO_PUBLISH_R4_INTEGRATION 分支，当前并未配置 push 触发。不得将该历史门禁放宽来接受当前 main 或重发 .4。下一次发行须先取得用户对新版本的授权，审查新的固定运行组件、源码/依赖/许可和完整测试范围，再明确更新一次性门禁、版本及新的 notes 资源（保留旧 notes 和 release requests 原样）。已有 Release、Tag、附件不覆盖、不删除、不重发。

保留 .github/maintenance/01-upgrade-runtime.py、02-compatibility.py、03-verify-cli-versions.py 作为人工源码准备、兼容检查和 CLI 工件审核，不是自动发布入口。升级时成对更新 Codex/Host 和必要资源、固定清单、摘要、版本映射及四份模式模板；版本变更须真实核对上游查找顺序、schema 和运行行为，不能直接复用旧豁免。使用包内 Python 与完整正常 Git 索引、实际水合 LFS 工件；源码构建仅在明确授权后按新标签运行 tool/package-release.py --check，再正常打包、逐成员审计和实际 Windows 解压 smoke，上传草稿并下载回读三附件验证后才发布。旧 r2 的复现应从其固定发布 SHA 检出，使用相应固定 wheel 输入，不能在当前 main 覆盖旧发布。

### 人工升级 Codex 运行时（隔离暂存）

1. 从已核对的干净基线开始，确认 Git LFS 工件已水合，记录 `git rev-parse HEAD`。先用包内 Python 运行 `01-upgrade-runtime.py --metadata --repo <原检出目录> --plan <全新外部计划文件>`；按计划取得对应的官方原始压缩档。计划、压缩档和暂存目录均放在检出目录与 Git 存储之外。计划文件的父目录须已存在；若目标已有文件或中断后留下部分计划，改用新路径，不覆盖原文件。查询期间不要移动计划目录或改变其指向；检测到目录改变时会停止写入。
2. 使用 `--apply --repo <原检出目录> --version <计划版本> --plan <计划文件> --archive <官方压缩档> --candidate-dir <全新绝对路径>`。此命令只写隔离暂存；旧版不带 `--candidate-dir` 的调用会拒绝。看到 `UPGRADE_CANDIDATE=SEALED_OVERLAY` 才继续。中途失败就停用原暂存目录，下次换全新路径；不要手填 `READY.*`，也不要拿部分文件补写原检出目录。
3. 此手工升级流程须使用单独的推广检出目录：从记录的同一基线另作干净 worktree 或独立检出，并保持相同 Git 属性与换行设置。核对 `candidate.json` 的基线、版本和文件清单，只把对应 `payload/` 中的原始字节逐个复制到该检出目录的同名路径；不得重编码或转换换行。只将这些路径加入该检出目录的索引，不加入暂存目录、回执或其他文件。原检出目录的文件、索引及分支不做升级。两个检出目录及其共同 Git 存储均不得与暂存目录重叠。
4. 在独立检出目录执行 `--check-index --repo <独立检出目录> --candidate-dir <已封存的绝对路径>`。看到 `STAGED_EXACT_ALLOWLIST=PASS` 与 `STAGED_LFS_OID_SIZE_AND_MANIFEST_HASHES=PASS` 才进入人工差异审阅和正式验证。Git 规范化后对象未变的文本（例如内容相同的许可证）不会有 staged diff，但工作副本仍必须与暂存文件逐字节相同。验证失败不得提交；此流程不会自动提交、推送、触发 Actions 或发布。

维护脚本回归：`python tests/test_runtime_upgrade_overlay.py`（Python 3.10+、Git 与 Git LFS）。使用本机临时合成检出目录、真实 Git/LFS 索引与假发行资料，不下载或执行 Codex、不证明 Windows 运行兼容性。

统一构建默认读取 .github/build-inputs/httpx 中的三份固定官方 wheel，逐件核对 tool/httpx-build-inputs.json 中的摘要并离线重建。哈希或覆盖失败立即停止，不伪造 wheel 或新锁。客户 ZIP 不携带发布工具或构建输入文件。

依赖同版修复仅在源码保留 tool/setup-tools.ps1、python-lock.py 与 refresh-python-cli-shims.py，开发 ZIP 不包含这些脚本：退出活动进程，已初始化的 Windows 终端内取得包独占锁，先核验清单与已安装元数据，wheel-only/--require-hashes，包内缓存和临时目录，安装/入口刷新/导入验证后才发布锁；不擅自升级、清除旧锁或使用宿主 pip。PyInstaller 使用包内 python.exe -m PyInstaller，工作与 spec 目录在任务 tmp、产物在 work、PYINSTALLER_CONFIG_DIR 在 cache/pyinstaller；只运行可信 spec/hook。Node npm/npx 保留受管入口，显式包内 --prefix，维护 Playwright 时用包内 npm ci --ignore-scripts --bin-links=false，并同步包锁、实际 b01 工件和摘要。浏览器下载限定固定来源，检查不启动浏览器。可选工具在独立包内暂存，明确授权、来源、架构、许可、摘要和实际验证后才进入默认集。

## 历史开发验证与仍需本地验收的边界

46590380274 候选 ZIP `5c8127523b04f4f5f8903ead43db0b7e76b01633939d51339d8ad3905c76f362`：原 68 项 58 通过/0 失败分类/10 未运行（整体仍未通过门禁），新增十项继承变量行为 7/0/3，与原 68 项不可相加。候选原日志 1208–1228 记录 SSH/SFTP 308 个依赖文件、Ed25519、主机固定指纹、回环真实命令及 SFTP 不覆盖/超时边界；2103–2129 记录双 owner、独立重连、课件简中原生备援 OCR 与清理；1262/1267 记录受控 PS7 入口自动加载与异常清理。原 PDF/Office/PyInstaller/原生文档证据见固定开发记录；不扩大为任意真实服务或所有 Office 渲染、系统 OCR/外部站点验证。

- 官方 PowerShell 7.6.10 默认 normal/unknown 启动实测 engine/package/builtin/other=1/1/1/2（要求 1/1/1/0），共享模块路径会被原生 GetModulePath 前插。-NoProfile 不是 pre-init 隔离开关；官方 Codex rust-v0.172.0 stock shell 也无项目自定义 pre-init 配置参数。受控入口 tool/automation/start-powershell7.ps1 从正常 WinPS5.1 选定包内 work 脚本，限制首命令和 Job 生命周期，子任务重新走该入口；历史受控正负控通过不等于 stock PS7 默认入口通过。详见 [微软 PSModulePath 说明](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_psmodulepath)。
- 三项受控变量保持 NOT_RUN：CODEX_STARTUP_INTERACTIVE（真实交互终端、菜单/重绘/resume）、CODEX_ACCOUNT_JSON_AUTH（用户提供获授权的独立一次性账号）、CODEX_ALLOW_HOST_SYSTEM_CONFIG（已配置且获授权的独立组织策略环境）。本地只在前提满足时验证；不开启宿主策略作为云端代替。七项继承值检查不是七项正向功能：D、DT、M、Y、NAME 清理；旧 CODEX_PORTABLE_ALLOW_CUSTOM_MANUAL_URL、CODEX_PORTABLE_ALLOW_HOST_PATH 不恢复。
- Android 原生 ADB：固定 37.0.1 Windows home API 会取 CSIDL_PROFILE，曾有宿主 .android 写入风险。云端只通过包内守卫和限定 I/O，原生 BLOCKED_PROFILE / NOT_RUN；即使 profile 匹配仍有 BLOCKED_NATIVE_UNVALIDATED，不调用 adb version/server/device 验收假装通过。须另在用户批准的真实本机隔离环境，以固定字节验证实际 profile、keys、server、设备、进程及文件清理，不回退宿主或解除 guard。[固定上游 home 实现](https://android.googlesource.com/platform/packages/modules/adb/+/1641648f2186930ee28107686e75591cd47c1cee/adb_utils.cpp)。
- LocalLow 长路径浏览器曾观测空 Temp、父目录 mtime 变化，零新增文件但创建者未归属；unknown 退出 WAL 仍缺证明。真实外部 SSH、真实账号、在线模型、宿主组织策略及本地原生设备依旧分别验收；成功 r2 的范围不消除这些限制。
- SQLite 中文路径兼容使用包内普通数据库的 Path.as_uri() 与 mode=ro，并保留 -readonly、任务内 ASCII 空 init 文件，历史只读成功和拒写 exit 8；不将其扩展到读写场景，不通过短路径或主机工具绕过。

## 合并后的维护约定
开始维护前阅读本节及 [README](../README.md)。这里统一记录项目限制；使用方法在 README，来源和维护在本文件，不在多处复制整套说明。

1. **只维护两份项目核心文档。** 根 `README.md` 负责用户使用，本文件负责维护、来源、测试及发布记录。技能、插件引用、第三方许可和正式 release notes 仍保留其原始路径；每次变更同步受影响文档及回归，不新增重复说明。
2. **记录原因和结果。** 本文件开头维护稳定规则，下面按日期记录变更原因、最终结果、验证和必要的遗留问题。同一天同一事项可合并更正；不记录逐次尝试、排查对话、无效假设或临时命令输出。已解决事项应更新状态，不长期保留为待办。
3. **目标平台。** 以 Windows x86-64（x64）、本地 NTFS、Windows PowerShell 5.1 为准；x64 不等于 32 位 x86。保留 BAT 的 ASCII/CRLF、PowerShell 的 PS5.1 语法和既有编码兼容。Linux 或 PowerShell 7 的检查不能代替 Windows 验收。
4. **任意解压位置。** `D:\Codex` 仅为常用示例。包根从当前脚本位置派生，不依赖固定盘符、工作目录或继承的旧 `CODEX_INSTALL_DIR`；工具、配置、缓存、状态和临时路径跟随当前包根。不得把机器绝对路径写入默认设置。搬迁回归须覆盖旧包仍存在、无关工作目录、空格和中文目录。
5. **目录边界。** 默认只处理当前包内任务文件，不主动扫描、读写或清理宿主用户目录、其他目录及旧包。包外任务文件按用户已授权的具体范围访问；Windows 必需程序、系统依赖和固定系统策略存在性检查属于明确的系统访问。`workspace-write` 不能保证阻止全部包外读取。
6. **先验证路径，再访问。** 先检查词法边界，再检查完整祖先及目标的 reparse/junction/symlink、输入硬链接和适用的 ACL；检查应早于创建目录、读取内容或执行程序。保留工作区写入限制、受保护变量和 CLI 覆盖限制，不通过关闭身份校验、放开路径或关闭 Code Mode 掩盖故障。MCP/插件的外部命令及绝对路径需另行核对。
7. **每次升级复核变量。** 更新 Codex、Host 或任何工具后，核对对应变量的声明、默认值、加载/覆盖、生成配置、子进程最终值和新版实际消费点，并查看上游 schema/发行说明。区分启动器私有接口、原生变量、兼容别名和仅预留路径；确认失效时移除或替换并同步文档、回归。变量存在或程序安装成功都不等于功能生效。
8. **保持工件与工具来源。** Codex/Host 使用同一官方稳定 release 的 Windows x64 工件，校验来源和摘要，更新固定身份、登录版本映射及 `cores/codex/runtime-manifest.json`；保留所需配套资源与许可证，不修改官方 EXE/DLL 字节。本包明确只做文字与 Agent 工作，省略语音组件并关闭仍有效的语音开关；无开关的上游入口如实说明不支持，不能保留失效配置冒充禁用。今后升级也保留文字/Agent 范围。其他工具按 [固定组件清单](#固定组件与来源) 在包内安装/更新，工具缺失时明确报告，不静默调用宿主或全局包管理器，不永久修改系统/用户 PATH，不运行 Node 随附的系统安装脚本。
9. **保护状态与清理边界。** 不读取、记录或提交真实账号 JSON、API Key、认证快照、会话、机器私密配置及其内容/哈希。测试使用合成数据，临时文件放包内 `tmp` 的独立目录，创建前检查链接；只清理本次创建的文件和启动的进程。认证 snapshot、transition/logout/recovery 标记及 installation identity 不当作缓存删除，既有用户数据和进程应保留。配套浏览器资料固定在 `cache/browser`，任务退出只关闭进程，默认保留资料；Antigravity 使用独立的 corepack 和 pnpm-store 目录。默认清理只匹配包内已知结构的 pip HTTP、npm 下载缓存（含浏览器 runtime/npm-cache）、CPython 字节码、Google Node 编译缓存和共享 Chromium 磁盘缓存记录，不删除本地对话、认证、配置、工作内容或浏览器资料，不重写配置；额外工作/技能/插件按明确开关才进入逐路径预览；默认和这些单项选择仅处理冻结清单中的文件与空目录。完整重置预览只给出类别摘要；只有显式完整重置按原规则清除浏览器资料并重建配置，仍保留 ADB 配对密钥和 npm 配置；由专用锁拒绝清理活动会话。
10. **单一维护来源与模式副本同步。** Android 完整流程统一维护在 `home/plugins/android-apk-lab/skills`，外层只保留精简 `apk-test-router`，保留用户编写的 `mumu-adb`。Office 的 docx/pptx/xlsx 共用 helper 副本保持一致。根 `env.ps1` / `run-codex.ps1` 更新时，必须同步 `Version_History` 下的四份常用/YOLO 模式文件：常用两份与根文件逐字节相同；YOLO 启动脚本与根相同，env 基于根生成，保持 `CODEX_PORTABLE_PROFILE=strict`，仅将 approval 改为 `never`、sandbox 改为 `danger-full-access`，并保留原 YOLO 的 `CODEX_SANDBOX_NETWORK_ACCESS=true`。Fast、扩展默认值及其他修复全部同步，不另维护旧版客户端身份。用回归验证差异仅为这三项赋值。其他真正历史资料不批量替换；账号格式转换器代码与测试仍独立维护，用户说明在根 README。
11. **验证与交付。** 运行与变更相关的回归，明确区分通过、失败、跳过和未运行；不能用假输出或空程序冒充工具可用。保留用户改动，使用现有 checkout，不另建 worktree，除非用户要求。提交/推送前核对差异、引用、Git LFS 工件及私密/临时文件排除；没有执行的 Windows、真实账号或设备流程不得写成已通过。正式包从干净提交的文件清单生成，包含实际 LFS 工件，逐项验证 ZIP，并附来源提交与 SHA-256；不递归打包整个工作目录。
12. **按任务启用，默认关闭 Fast。** `CODEX_FAST_MODE=false`；Plugins、用户 MCP 默认关闭。扩展配置须同时满足对应开关和本次 `--portable-extensions`。发现、读取技能不代表授权运行其工具；只有用户明确提出相关任务，才检查依赖、启动服务、连接设备或操作目标。包内安装不等于授权控制整台电脑或模拟器；实际任务仍限已选目标。
13. **GitHub Actions 只手动运行。** main 只留 `release.yml`；禁止自动触发。已存在 Release、Tag、附件、发布请求和正式 notes 保持只读；不得清理已发布对象或删除分支。新版本必须另获用户授权，所有新输入、版本标签和源码提交均重新审查固定。
14. **及时提交并推送。** 每完成一批可独立验证、文档已同步的修改就提交并推送到用户指定仓库，不将大量已完成改动或多个提交长期堆在本地。推送前检查差异和测试，推送后核对远端提交；未完成的功能留待下一批，不能为赶进度发布已知损坏入口。
15. **控制体积与重复能力。** 默认面向 DBA、Python 爬虫/数据处理和偶尔开发调试；保留常用运行依赖，低频 Go 编译仍优先放独立项目的手动 GitHub Actions，不自动补回 Go 编译工具；Python EXE 打包已于 2026-10-25 获用户明确授权恢复历史 PyInstaller 及必要依赖，仅在明确打包任务中由 AI 直接调用包内 Python 原生模块，不额外维护打包封装。同一用途优先复用已装依赖；浏览器统一为一套 Playwright 和一份配套 Chromium，不并装 ChromeDriver、第二套浏览器或 Chrome DevTools MCP。先检查现有 API/CDP 是否能完成任务，再考虑新增工具并说明收益与体积。精简前核对上游查找路径、共享依赖和实际功能；不因文件名相似就删除官方助手或资源，不为体积牺牲已保留功能。所有可配置的 profile、下载、缓存、临时文件随包根移动；不能以“便携”名义隐藏系统权限或工具自身的限制。
16. **客户发行内容。** 先在源码检出中完成验证，再从干净提交构建发行 ZIP。第一方测试、CI、Git 配置和开发打包器留在仓库，不进入客户包；临时文件、缓存、账号和本机配置不发布。保留运行依赖、许可证、根 README 及技能所需资源，逐项验证 ZIP 与来源清单。
17. **按风险选择验证范围。** 小改动也可能阻断启动或改变请求协议，不能只按行数判断。客户端/Host、依赖工件、权限与路径边界有变化时执行完整 Windows 门禁。已授权维护范围内、工件未变的脚本补丁，可依据已通过的全量基线、差异核对、定向回归与必要的真机反馈重打包；记录未重跑的范围，逐项校验 ZIP 与上传回读。已知问题未解决时不得以旧测试通过覆盖它，也不将旧测试记成本次新测试。
18. **Release naming and language.** Use `Codex Portable <CodexVersion> - Portable r<N>` for the title, `v<CodexVersion>-portable.<N>` for the tag, and `Codex-Portable-v<CodexVersion>-portable.<N>-windows-x64.zip` for the package. Titles, tags and asset names must be ASCII; release notes must be English. Increment the portable revision when the downloadable package changes; restart at 1 after a Codex upgrade. Documentation-only commits do not require a new package revision. Never overwrite published tags or assets; keep dates in release metadata and maintenance records.

19. **终端偏好由启动器显式生成。** `CODEX_TUI_FULLSCREEN_TRANSCRIPT=false` 为默认值；`env.local.ps1` 仅通过受支持变量白名单覆盖，复用严格布尔解析并写入 `tui.fullscreen_transcript`。根脚本和四份模式副本同步；`--no-alt-screen` 的原生限制和 `--no-daemon` 的隔离策略保持不变。升级时核对该字段的定义、默认值及真正渲染消费点，不能把配置成功解析当作 Windows 滚动重绘验收。

### 升级必须检查的项目
- **来源与配套文件：** 官方固定 release、架构、摘要、许可证、Host/搜索/沙箱助手及实际查找顺序；同步 manifest、版本映射与四份模式模板。
- **真实交互入口：** 在真实终端覆盖双击、提示文本、resume/fork；检查共享后台服务的默认行为、安装路径及本包 `--no-daemon` 策略，不能为启动将 CODEX_HOME 移到包外。版本输出、模型导出和配置读取成功不代表交互启动成功。
- **认证与会话：** API、账号 JSON、官方设备码分别确认认证选择与实际请求路由；检查切换、刷新、退出及失败恢复的 snapshot/标记归属。`last` 不能替代显式认证模式诊断。没有实际验证的流程如实列为待验，不索取或记录真实 Key/账号文件。
- **模型与请求协议：** 核对模型 slug、元数据/schema、默认推理档位、上下文、工具声明及变量实际消费点；特别检查 `use_responses_lite` 等内部协议字段。不能仅看 `wire_api=responses` 就假定协议不变；对照实际请求路径、模型、头和消息/工具结构。自定义 API 保持配置原模型名并使用标准 Responses；官方账号单独验证。Fast 默认仍关闭。
- **代理与网络条件：** 沿用用户实际 HTTP/SOCKS 类型、主机、端口、桥接与 NO_PROXY 条件；覆盖明确开启、默认开启/回车、模型绕过及本地命令代理。模型 API 联网与 shell 沙箱联网分开检查；不能用跳过菜单的直连测试代替用户的代理流程。
- **便携路径与状态：** 正常/维护/YOLO、旧包仍存在、换盘符、中文/空格路径；确认配置、数据库、下载、缓存、编译临时文件随当前根移动，链接拒绝先于访问，清缓存不删除认证。系统依赖访问与“系统层面零包外写入”不能混为一谈；未做文件访问跟踪不能宣称后者已证实。
- **实际功能：** 覆盖模型回复与包内一项 Agent/Host 工具调用，确认功能没有因精简或兼容开关被关闭。假接口用于隔离协议/代理回归，不能单独算真实账号、模型或设备验收；不可用的测试环境要明确说明。
- **交付与编码：** Windows PowerShell 5.1、ASCII/CRLF BAT、单个 UTF-8 BOM、受保护变量及模式副本。下载脚本原文件，避免复制网页引入重复 BOM。按风险选择检查后，从干净提交打包，排除测试/临时/用户状态，上传回读后才发布；不删改现有发行包，保留 Git 历史追溯。

## 账号格式转换器开发与测试

保留 Version_History/AI account format conversion/app 的实际代码、index.html、test/smoke.js、test/static-audit.js 和合成 multi-array-sample.json。用户说明移至 README 的 AI 账号格式转换器段；static-audit 只审计该段及原代码资源，继续检查语法、页面结构、网络/存储约束和无效输入，实际测试只使用合成输入。不要将真实账号文件放入测试目录。

在完整源码的转换器目录以包内 Node 执行 test/smoke.js、test/static-audit.js。实际浏览器的 Windows 发行 smoke 与 Node 离线静态审计是不同证据；客户 ZIP 不带第一方 test 目录。

## 文档与验收范围

清场前 main 共 338 份 Markdown：4 份项目级说明、1 份正式 notes、85 份技能/插件文档、247 份第三方文档、1 份上游许可来源文档。合并后仅根 README 和 DEVELOPMENT 是项目核心文档；其余资料按真实消费和版权边界保留。正文以本轮只读核对及历史发布记录为依据。本轮不触发 CI、重新构建或发布；清理后的 Windows/真实设备回归没有重新运行。
