# 配置、变量与实际生效

第三方 API 只需填写随包的 `config/api.env`，长期偏好在同目录的三个 TOML 文件里。参考[完整上游配置分类](configuration-audit.md)及[旧版逐项回执](environment-audit.md)。闭源内部项不能以字符串猜测，兼容变量也不等于默认启用。

| 入口或范围 | 优先级与实际作用 |
| --- | --- |
| `config/codex.toml` | `start` 分认证和工作目录；`browser`、`api`、`account_json` 不共用快照和模型；`tools` 与 `advanced` 按类型和合法值验证。明确命令或菜单选择优先于长期预设，非空覆盖才发给客户端。模型名、思考强度和 API 端点分别核对。 |
| `config/antigravity.toml` | `start`、`display`、`advanced` 属于 Google 自己。空值沿用官方或已存的 G 偏好；明确允许的单次显示设置更优先。清理缓存不会丢失长期 G 偏好，明确还原工作区时保留这两处配置所指定的既有合法目录为空。不从另一客户端或宿主继承账号。 |
| `config/network.toml` | 两家只共享已验证的代理端口和协议，不共享本次是否启用。自动模式分别测试 SOCKS5 和 HTTP，混合端口选 SOCKS5；每种协议使用绝对期限并核完整成功响应。Codex 按所选认证和生效 API 地址探测，Google 按官方地址；不送 token，不降级远程 API 为直连。已明确豁免的本机 API 另核本机连通。明确直连不读取系统代理。没有把 API 代理偷偷传给无关子程序。 |
| `config/api.env` | 仅 Codex 自定义 API 登录读取，含 `base_url`、`api_key`、`model`。三项全空回退旧设置，部分填写停止。完整值优先于旧地址、密钥和模型，显式命令行模型参数最后生效。官方登录与 Google 不读该文件。 |
| `env.ps1`、`env.local.ps1` | 前者是已审查的包内兼容默认。后者只用来解析允许的本地数据，后写同键为准；被保护的路径、账号命名空间、审批和网络边界不可覆写。不要把密钥写入 TOML、核心目录、版本控制或诊断日志。 |
| Windows HOME、APPDATA、TEMP、PATH、Python/Node/Android 等 | 独立两家、固定包内路径。工具自己没有使用的选配环境变量与安装阶段设置不算生效。未安装的 SDK/JDK、Go、外部 Git、uv 和 PS7 不算随包功能。 |

### Codex 启动时怎么选

| 登录方式 | 每次选模型 | 思考强度 `effort` |
|---|---|---|
| 官方账号或设备码 `browser` | `model = "ask"` 使用官方模型列表 | 可用 `"ask"` 逐次选择 |
| 第三方 `api` | 默认用 `api.env` 的模型。仅当三项全空时，`model = "ask"` 从本节的 `models` 选择，`"legacy"` 沿用兼容设置 | 固定值或留空 |
| 账号文件 `account_json` | `model = "ask"` 从本节自己的 `models` 选择 | 固定值或留空 |

三种方式都能填写固定模型名。模型或思考强度留空时，启动器省略对应字段。API 或 JSON 的模型列表为空时不能选 `ask`。不确定模型是否支持思考强度时，保持空字符串。

## 取舍

- **A 必需**：已有包内路径与运行保护、三份纯数据配置校验、明确会话选择。保留它们的冲突处理、离线恢复与可核验证据。
- **B 评估后不新增**。维持现有工具范围，不另装 Git CLI、完整 SDK/JDK、独立 Playwright MCP 或诊断面板。
- **C 可选保留**：现有模型、终端显示、代理选择和三种已定义的权限模式；按官方支持和具体任务使用，不用虚构模型档位补满。
- **D 不引入**：自动安装宿主组件、全局环境、未经选择的扩展自动启动、公开凭证或过度后台监听、实验性的通用环境透传。

## 自动盘点

[变量审计器](../ci/ai-release/variable-audit.py)可用实际打包 manifest 按文件列出变量名称、源代码角色以及三份配置的字段。包含 Python 的 env.update、直接环境赋值、PowerShell、CMD、Node 与包内工具入口（包括有条件的设置）；不读本地密钥、不输出值。动态生成、优先级和原生效果仍要看各自测试。

配置维护命令：python -I -B -X utf8 ci/ai-release/variable-audit.py --manifest path/to/release-manifest.json

## 如何读证据

R3 [Windows 7f3e749 基线](https://github.com/rileyaaa/AI-Portable/actions/runs/51406141304)观察了 69 个既有默认、53 个覆写及 21 个受保护的输入；分类和测试分母不同，不相加。配置字节、参数交接和实际消费必须分开：本地模型网关收到请求、浏览器确实加载页面和原生工具真正读其缓存比生成字串更强。真实官方云权限、付费、账号刷新、终端真人聊天及额外工具依赖没有足够证据时仍列未测，不假设通过。

## 版本固定的参数取舍与效果层级

[机器可读决策表](../ci/ai-release/parameter-contract.json)覆盖 35 个配置字段的类型、枚举或范围以及原始默认值、官方 Codex 106 顶层键/230 schema 定义、255 FeatureSpec，Google 41 项设置、32 个启动参数名（包含 `--resume` 与 `-r` 等别名）和 17 个命令、Node 31/Python 50/Corepack 16 类变量和 npm 181 个配置键，以及受限工具的真实公开 MCP 参数。保留这些可审查的名字、采用理由和证据边界，而不是另开全部选项。

[最终参数审计器](../ci/ai-release/parameter-audit.py)核固定版本清单，并在最终 Windows 解包后采集实际原生帮助的参数名。帮助可证明识别、不能证明所有功能生效；环境注入与覆盖顺序另验子程序，实际代理 TCP/SOCKS5/HTTP、有界超时、原生网络工具的 HTTPS 校验证据及实际浏览器页面另验。真人账号、云端模型和物理设备依然明确未验。


### 已采用版本的官方变化

[Node v26.15.1 CLI](https://github.com/nodejs/node/blob/v26.15.1/doc/api/cli.md) 对 v26.14.0：252 个公开标题、31 个变量名称不增不减；VFS 装载说明变化与现有入口无关。[CPython v3.14.11](https://github.com/python/cpython/blob/v3.14.11/Doc/using/cmdline.rst) 对 v3.14.10：76 个参数指令、50 个变量名称不增不减；保留隔离的 `-I` 和包内路径。[Corepack v0.37.0](https://github.com/nodejs/corepack/tree/v0.37.0) 新增公开 `COREPACK_ON_UNVERIFIED_DOWNLOAD`；官方 Node 和包内 Corepack 的本地实验证明显式 `strict-error` 能在未核验下载前拒绝。保留上游默认，不新增设置，也不允许覆盖完整性密钥或不安全自定义 URL。版本相容的默认不等于功能全部已启用。

`NODE_USE_ENV_PROXY` 是 Node 运行时启动参数，不应透传宿主任意值。npm/npx 仍由自己的代理实现读取既有设置；Corepack 使用 Node 26 原生传输，仅在明确 HTTP/HTTPS/SOCKS5 代理时由包内启动器为自己的子进程设置。SOCKS5h 别名以已实测代理端解析域名的 SOCKS5 处理，不能自动改成直连；用户明确的 NO_PROXY 仍保留。实际测试用合成 HTTP 鉴权、代理端收到域名、直连和明确本机 bypass，另验 TLS 拒绝和显式严格完整性。真实 Windows 门槛和真人服务限制见[测试证据](testing.md)。同版本原生参数名称和退出状态的固定参考已保存到机器可读决策表；名称变动须复核，非功能通过证明。


### 第二轮独立复核

自动维护不再只比名称。[核心设置审计器](../ci/ai-upgrade/settings.py) 比较官方 schema 的显式默认值、类型、枚举、引用及约束；公开文义变化与真正运行行为分开记录。已接管关键字段（包括 MCP 的 `env_vars`、代理 provider、凭证、缓存和更新控制）结构或文义变化时停止待审；原生帮助声明规范化后记录摘要，避免仅字符串存在即判有效。未知内部变量依旧不可穷举。

真实 bundled npm 的 181 个原生配置定义已逐项取默认声明、类型/枚举、文义及环境导出的哈希；特别是 strict-ssl 默认开启、HTTP/HTTPS proxy 初值、registry 和 retry 类型必须与已验收定义相符。Linux 同版 Node/npm 的真实本地 `npm ping` 5/5（直连、代理、代理认证、显式 NO_PROXY、CLI registry 覆盖环境）通过；Corepack 代理 8/8、TLS 2/2 是另一实际消费者。Windows CMD/PS 和真人账户尚需各自证据。

最后整包验收还用纯 TOML 与故意冲突的环境值启动 Codex 实际原生 TUI，以本地合成模型请求观察用户选择、沙箱/审批人/模型/配置优先级和真正工具返回；安全模式拒绝默认写入，单次明确批准仅针对实验室内文件；智能工作区正常写、包外实验哨兵拒绝；YOLO 只验明确手选和包内写入，不声称它是隔离沙箱。无需真实账号，01 的 Windows 候选与 02 的 profiles、full 共用这套审批测试；Google 真账号后的审批及聊天仍未验。
