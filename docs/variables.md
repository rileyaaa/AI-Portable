# 配置、变量与实际生效

只使用已有入口，没有新增前端开关。参考[完整上游配置分类](configuration-audit.md)及[旧版逐项回执](environment-audit.md)。闭源内部项不能以字符串猜测，兼容变量也不等于默认启用。

| 入口或范围 | 优先级与实际作用 |
| --- | --- |
| `config/codex.toml` | `start` 分认证和工作目录；`browser`、`api`、`account_json` 不共用快照和模型；`tools` 与 `advanced` 按类型和合法值验证。明确命令或菜单选择优先于长期预设，非空覆盖才发给客户端。模型名、思考强度和 API 端点分别核对。 |
| `config/antigravity.toml` | `start`、`display`、`advanced` 属于 Google 自己。空值沿用官方或已存的 G 偏好；明确允许的单次显示设置更优先。不从另一客户端或宿主继承账号。 |
| `config/network.toml` | 两家只共享已验证的代理端口和协议，不共享本次是否启用。自动模式分别测试 SOCKS5 和 HTTP，混合端口选 SOCKS5；每种协议使用绝对期限并核完整成功响应。Codex 按所选认证和生效 API 地址探测，Google 按官方地址；不送 token，不降级远程 API 为直连。已明确豁免的本机 API 另核本机连通。明确直连不读取系统代理。没有把 API 代理偷偷传给无关子程序。 |
| `env.ps1`、`env.local.ps1` | 前者是已审查的包内兼容默认。后者只用来解析允许的本地数据，后写同键为准；被保护的路径、账号命名空间、审批和网络边界不可覆写。不要把密钥写入 TOML、核心目录、版本控制或诊断日志。 |
| Windows HOME、APPDATA、TEMP、PATH、Python/Node/Android 等 | 独立两家、固定包内路径。工具自己没有使用的选配环境变量与安装阶段设置不算生效。未安装的 SDK/JDK、Go、外部 Git、uv 和 PS7 不算随包功能。 |

## 取舍

- **A 必需**：已有包内路径与运行保护、三份纯数据配置校验、明确会话选择。保留它们的冲突处理、离线恢复与可核验证据。
- **B 建议**：新增诊断公开接口、完整 SDK、本机凭证迁移、远程服务均未作为本轮默认功能，不加菜单。
- **C 可选保留**：现有模型、终端显示、代理选择和三种已定义的权限模式；按官方支持和具体任务使用，不用虚构模型档位补满。
- **D 不引入**：自动安装宿主组件、全局环境、未经选择的扩展自动启动、公开凭证或过度后台监听、实验性的通用环境透传。

## 自动盘点

[变量审计器](../ci/ai-release/variable-audit.py)可用实际打包 manifest 按文件列出变量名称、源代码角色以及三份配置的字段。包含 Python 的 env.update、直接环境赋值、PowerShell、CMD、Node 与包内工具入口（包括有条件的设置）；不读本地密钥、不输出值。动态生成、优先级和原生效果仍要看各自测试。

配置维护命令：python -I -B -X utf8 ci/ai-release/variable-audit.py --manifest path/to/release-manifest.json

## 如何读证据

R3 [Windows 7f3e749 基线](https://github.com/rileyaaa/AI-Portable/actions/runs/51406141304)观察了 69 个既有默认、53 个覆写及 21 个受保护的输入；分类和测试分母不同，不相加。配置字节、参数交接和实际消费必须分开：本地模型网关收到请求、浏览器确实加载页面和原生工具真正读其缓存比生成字串更强。真实官方云权限、付费、账号刷新、终端真人聊天及额外工具依赖没有足够证据时仍列未测，不假设通过。

## 版本固定的参数取舍与效果层级

[机器可读决策表](../ci/ai-release/parameter-contract.json)覆盖 35 个启用的类型字段及原始默认值、官方 Codex 106 顶层键/230 schema 定义、255 FeatureSpec，Google 41 设置/30 启动选项/17 命令、Node 31/Python 50/Corepack 16 类变量和 npm 181 个配置键，以及受限工具的真实公开 MCP 参数。保留这些可审查的名字、采用理由和证据边界，而不是另开全部选项。

[最终参数审计器](../ci/ai-release/parameter-audit.py)核固定版本清单，并在最终 Windows 解包后采集实际原生帮助的参数名。帮助可证明识别、不能证明所有功能生效；环境注入与覆盖顺序另验子程序，实际代理 TCP/SOCKS5/HTTP、有界超时、原生网络工具的 HTTPS 校验证据及实际浏览器页面另验。真人账号、云端模型和物理设备依然明确未验。
