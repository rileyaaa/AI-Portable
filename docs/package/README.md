# AI Portable R3 · Windows x64

将 ZIP 完整解压到新的本机 NTFS 目录，使用 Windows PowerShell 5.1。包内包含 Codex 0.180.0、Antigravity CLI 1.6.4 和自动化浏览器。两种 AI 可同时运行，每种限开一个实例。避免在两个窗口同时修改同一项目。技能见 [SKILLS.md](SKILLS.md)。

## 第一次使用，按手里的东西选一行

以下路径都从解压目录开始。打开 `启动AI.bat`，先选客户端，再选登录方式。第一次使用不需要手建凭证目录。

| 我手里有 | 先做什么 | 按什么 |
| --- | --- | --- |
| 官方 ChatGPT 账号 | 不用填文件 | 1 → 3 网页登录，或 1 → 4 设备码 |
| API 地址和密钥 | 用记事本打开 `config/api.env`，填最下面三行并保存 | 1 → 1 |
| 待导入的账号 JSON | 将原始 .json 文件放在 `login_json/`，不放子目录 | 1 → 2 |
| 旧版 Codex 登录快照 | 将 `auth-browser.json` 或 `auth-account-json.json` 原名复制到 `data/codex/auth/` | 网页用 1 → 3，JSON 快照供命令行 `--portable-auth=account_json` 复用。菜单 1 → 2 仍需原始 JSON |
| Google 账号 | 首次使用按提示登录。还原同机同用户备份时，把 `auth-google-antigravity.dat` 放在 `data/antigravity/auth/` | 2 登录，G → 4 → B 还原 |

**只用 API 时，不需要改其他文件。** `base_url` 填服务商给的接口根地址（例如 `https://api.example.com/v1`），`api_key` 填完整密钥，`model` 填平台的模型 ID。不要加引号、Bearer 前缀或行尾备注。三行一起生效，全空才沿用旧设置。使用支持 Responses 接口的服务。地址不通先核对接口根路径，提示未授权核对密钥，提示模型不存在核对模型 ID 和账号权限。

`api.env` 保存的是明文密钥。换包时复制到新包同一位置即可。不要分享填过的文件、账号目录或使用过的整包。旧版用 `env.local.ps1` 的用户可继续沿用，迁移后三项以新文件为准。

## R3 日常使用

从 `启动AI.bat` 按 **1** 进入 Codex，按 **2** 进入 Google。Google 第一次进入自动保存默认值。按 **G** 管理账号、备份和历史。脚本命令只使用明确传入的参数及兼容配置，不会从交互菜单继承上次选择的 YOLO。

| 模式 | Codex | Google |
| --- | --- | --- |
| 安全 | 只读沙箱，关闭内置搜索 | 规划模式，写入及命令请求审核 |
| 智能（默认） | 工作区可写，附带隔离的公开网页工具。常规命令仍受联网限制 | 工作区自动编辑，请求沙箱内执行命令。Windows 沙箱不可用时可能询问 |
| YOLO | 关闭常规审批和沙箱 | 请求跳过常规权限确认，关闭终端沙箱 |

智能模式允许在工作区内执行命令，不能保证每一次删除都有确认。使用陌生项目时选安全模式。YOLO 只对本次菜单启动生效。系统、账号和管理员策略仍有效。

### 想改变默认行为时再改这三份偏好

- `config/codex.toml` 控制默认权限、登录方式、工作目录和工具。比如总用 API，可以将 `login = "menu"` 改成 `login = "api"`。恢复 `"menu"` 即可重新选登录方式。
- `config/antigravity.toml` 控制 Google。未填模型、目录或显示方式时沿用 G 菜单保存的设置。默认不连接共享服务，不开启远程控制。
- `config/network.toml` 保存共用代理地址。本次是否启用由各自的菜单决定。首次选代理输入端口，握手成功才保存。混合端口先试 SOCKS5，再试 HTTP。Codex 使用本机认证桥转换 SOCKS5。探测会向对应服务建立连接，不发送令牌。失败后可重新选择直连。

### 网页与下载

Codex 智能模式可调用 `portable_public` 打开或关闭本次任务的独立标签、读取可见文字与控制台、查看请求路径、截图或下载。只读公开 HTTPS，使用 IPv4，单个下载上限 256 MiB，文件只能新建到选定工作区。网站登录、表单、上传、执行下载程序和个人浏览器不属于该授权。需要交互或登录的网站仍可按任务使用原有 Playwright 工具。

### 升级与账号

在新的本地 NTFS 目录解压，退出旧程序后按需复制工作项目、用户配置与凭证。不要覆盖新包的核心和脚本。

- Codex 的两个快照在 `data/codex/auth/`。旧 `home` 下的 `auth-browser.json` 和 `auth-account-json.json` 随首次启动迁移。同名冲突会停止，不会覆盖。官方活动凭证、会话、技能和插件仍使用原生目录。
- Google 在 G → 4 → B 备份或恢复。把 `data/antigravity/auth/auth-google-antigravity.dat` 放到新包相同位置。旧 `home` 下的单文件备份在进入备份操作时兼容迁移。Windows DPAPI 只保证同机同用户，跨机器请重新登录。
- 个人共享技能放在 `extensions/skills/英文小写名称/SKILL.md`，目录名可含数字和单连字符。两个客户端按需生成指引，Codex 加 `portable-` 前缀，Google 加 `antigravity-` 前缀。脚本和资源只保留一份。Google 遇到同名旧技能会沿用旧版。
- 原有 `home/portable-extensions.toml` 仍可读。可分别在 `extensions/mcp/codex.toml` 与 `extensions/plugins/codex.toml` 配置对应命名空间。不要重复定义同一服务。第三方扩展仍需开启相应开关并指定 `--portable-extensions`。
- 清理前检查预览。API 文件、三份偏好、Google 的长期 G 菜单设置（模型、思考强度、显示和工作目录等）与账号备份会保留。还原插件时也会完整保留旧版混合配置 `home/portable-extensions.toml` 和 Google 的 `antigravity/home/.gemini/config/mcp_config.json`。完整重置可删除历史会话和浏览器网站登录。

## 维护

- `检查隔离.bat` 检查包内环境。仅检查 Google 可运行 `启动AI.bat --antigravity --antigravity-check`。
- 登录时将终端的完整授权网址复制到自己的浏览器，按提示完成操作。自动化浏览器独立于个人浏览器。 代理检测按实际认证与 API 地址选择目标主机、端口，不发送凭证。明确的本机 API 直连例外保持不变；代理检测失败不会把远程 API 改为直连。
- 在两个 AI 退出后运行 `清理缓存.bat`。工作区、插件和技能默认保留，核对预览后输入 `RESET` 才执行。 明确还原工作区时，TOML 与 Google G 中已有的合法自定义工作目录会保留为空目录，不会默默改回根工作区；配置的目录不存在、G 设置无法核验或路径不安全时停止，不进行部分清理。保留工作区时，用户文件与原菜单设置不变。
- 本包供拥有相应使用权的用户个人测试。上游授权及第三方声明保留原状。部分 PDF 功能依赖系统 Microsoft Visual C++ 运行库。Windows 服务、事件日志、证书缓存和原生浏览器可能写入包外。
