# R3 组件清单与升级证据

下表记录比对时的版本，后续入库见[下方记录](#r3-已入库版本)。当前核心以 [Codex 清单](../cores/codex/runtime-manifest.json)和 [Antigravity 清单](../cores/antigravity/antigravity-core.json)为准。

比对基线为源码 **7f3e749**、已发布 ZIP **v0.180.0-portable.2-rc.1**。在 2026-12-24 重新从发布页读回 640,098,687 字节的 ZIP，核对资产 SHA-256 **0160005f713b06269b6bed490ef4bbc9e568cda8560ce1b36ad5216d2b70a8f9**，并逐一读取 **8,726** 个文件、重算清单中的大小和 SHA-256。源码共有 **9,446** 个跟踪文件，**313** 个 LFS 载荷均与旧发布包同名文件的大小、SHA-256 一致。源码与旧包的配置和内部脚本并非相同版本。2026-12-24 复查 14 个正常官方工具元数据来源均有结果；双核心稳定版本再次从 [Codex 官方最新发行](https://github.com/openai/codex/releases/latest) 与 [Google 官方更新记录](https://antigravity.google/docs/changelog/?tab=cli) 确认仍为 0.180.0／1.6.3；本机直接重读下载元数据遇 DNS 失败，真正 01 候选仍须重新核对官方资产摘要。

- 清单程序：[asset-audit.py](../ci/ai-release/asset-audit.py)。它读 Git 提交和已取得的发布资产，不扫描本地用户目录，也不运行包内程序。用系统 Python 3.11+ 运行：python -I -B -X utf8 ci/ai-release/asset-audit.py --members。比较已有发布时传 --manifest，读回 ZIP 时同时加 --archive 与发布页的 --archive-sha256。
- 原生与模拟证据分开：[Windows 开发基线 #51406141304](https://github.com/rileyaaa/AI-Portable/actions/runs/51406141304)通过本地开发 ZIP、中文目录、原生 BAT、Loopback、双开、部分环境实效及清理。它不是下面尚未装入的新版工具验收，也不是用户真账号测试。
- 后续按原版工具域分别更新和回退。不要直接改受审核的发行清单，或用更新候选替换已发布资产。

| 组件/包内位置 | 基线 | 已查官方稳定版及处理 |
|---|---|---|
| Codex 与 Host、搜索、沙箱辅助 / cores/codex | 0.180.0，Windows x64 | [官方 Release](https://github.com/openai/codex/releases/latest)仍 0.180.0。用 runtime-manifest 逐项核对，不混合旧 Host。 |
| Antigravity / cores/antigravity | 1.6.3，Windows x64 | [Google Windows 稳定通道](https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/windows_amd64.json)现已验证并入库 1.6.4（2026-12-25）。验证源 SHA-512；不要以别站下载代替。 |
| 浏览器、Playwright Core、内部浏览器 MCP / b01、tool/automation | 158.0.8127.88、1.65.1 | [Chrome for Testing](https://googlechromelabs.github.io/chrome-for-testing/) 159.0.8154.112；[Playwright Core](https://www.npmjs.com/package/playwright-core) 1.66.1。新配对已有真实 CDP/MCP 结果，但不推定可再分发 Chrome 159，也未验证 1.66.1 搭配当前 158。R3 保留已经通过整包的 158／1.65.1 配对；不另加浏览器。 |
| Node、npm、Corepack / tool/node | Node 26.15.1 / npm 11.21.3 / Corepack 0.37.0 | [Node](https://nodejs.org/dist/index.json) 26 LTS 26.15.1。拒绝 27 alpha；Node 26.15.1 官方仍带 npm 11.21.3。Corepack 官方稳定版 0.37.0 已用 Linux 真 Node 验现有入口的本地缓存及外部合成数据保护。已采用 26.15.1／0.37.0；原 npm 的 1,927 个文件与新 Node 官方包逐一比对不变。另有 npm 12.2.3 新主版本，不拆开 Node 官方配对贸然升级。 |
| CPython 与 Python 直接／间接库 / tool/python | 3.14.11；49 个顶层已装分发另有其自带组件 | [Python Windows](https://www.python.org/downloads/windows/) 同 ABI 稳定修补 3.14.11；3.15.3 系列另验所有原生 wheel，不直接替。按 [PyPI](https://pypi.org/) 查齐 49 个已安装分发，28 个有较新稳定的 3.14 x64 wheel。已采用 3.14.11 的原版嵌入运行时，包的隔离路径、Microsoft DLL 以及现用 wheel 保持不变。存在 wheel 不代表 OCR、文档或间接依赖相容。 |
| PyMuPDF、PyMuPDF4LLM、OCR | 1.26.6／0.2.9；包内 Tesseract | 上述两个库均有 2.3 候选；须独立查许可证、PDF API 与 OCR。保留原冻版直至同一测试通过。Tesseract 官方 5.5.6 的 Windows 安装器 SPDX 有 49 个组件，不能替换当前有独立源和许可证凭据的便携静态 5.5.4；要先建立相同范围的新构建并实测中文识别。 |
| Android / tool/android、portable-adb | Platform Tools 37.0.1 | [Platform Tools](https://developer.android.com/tools/releases/platform-tools) 稳定 37.0.3（37.0.4 是预览通道）。官方 Windows 原件仍是 Win32。其 [SDK 条款](https://developer.android.com/studio/terms) 对再散布有要求，未核清新原件授权只供候选检查。物理配对另验。 |
| 7-Zip、rg、fd、jq / tool/bin | 26.06 / 16.0.0 / 10.5.2 / 1.8.2 | [7-Zip](https://github.com/ip7z/7zip/releases/latest)、[rg](https://github.com/BurntSushi/ripgrep/releases/latest)、[fd](https://github.com/sharkdp/fd/releases/latest)、[jq](https://github.com/jqlang/jq/releases/latest) 此轮没有需更换的版本。现有锁档也记录各自官方工件摘要。 |
| Git、uv 与额外工具 | 清包内仅有包内指引／目录初始化，不把主机安装说成已捆绑 | [Git for Windows](https://github.com/git-for-windows/git/releases/latest) 2.56.1.windows.2、[uv](https://github.com/astral-sh/uv/releases/latest) 0.14.0；不扩大默认包、不自动安装。 |
| 技能、插件和 MCP | 10 个随包技能，另有 3 个指南/脚本；源码额外插件与技能不自动装入 | [模板](package/)及 [技能来源](package/sources.md)；保留有用途的文档、版本与许可。只用同版本原生调用验通过的能力。 |

实际字节以 [共享工具锁](../tool/cli-versions.json)、[浏览器锁](../tool/automation/browser-manifest.json)、[Python 依赖锁](../tool/python-packages.lock.txt) 和各组件原版锁为准。第三方版权与声明在 [tool/licenses](../tool/licenses) 及原版内置 LICENSE/NOTICE，必要的上游声明不随文档精简删除。本文不替代许可证，也不自动批准再分发或改变仓库可见性。

## 共享工具候选

本轮收集并校验了 Node.js 26.15.1 LTS、CPython 3.14.11、Android SDK Platform-Tools 37.0.3、Chrome for Testing 159.0.8154.112、Playwright 和 Playwright Core 1.66.1 的官方 Windows 资产或注册表原件。Node/Python 使用上游校验；ADB 同时核对稳定通道的原始校验，官方仍是和旧版一样的 Win32 程序；Chrome 同时核对官方对象元数据，Playwright 核对 npm 公开 SHA-512。候选不把 PyPI 的较新 wheel、浏览器默认自动下载或 Playwright 带来的 Chromium 161 塞进运行包。

[官方稳定版检查](../ci/ai-upgrade/tool-sources.py)只读元数据，不下载可执行文件。[定向校验器](../ci/ai-upgrade/qualify-tools.py)只在已经校验过的开发 ZIP 的临时解包副本中比较与试跑；不会改当前核心、用用户账号、提交 LFS、上架或换包。会保留包自有的 Python 隔离路径、工具入口、现装 wheel 和 Corepack。待真 Windows 验运行、浏览器渲染、MCP 和入口通过后，再决定是否采用相应升级；ADB 实体设备不在这组试验内。

单独核查的 Python 49 项固定轮子报告通过 Windows amd64 / CPython 3.14.11 版本与公开哈希检查；按 Windows 生效的 44 条依赖元数据无缺口。22 个更新候选（约 42.3 MB）读回封装、摘要与许可证文件；不等于真 Windows 导入、处理文档、SSH 或分发资格。保持现用版本，不能用候选锁覆盖当前依赖。

## R3 已入库版本

[01 maintain #51699525165](https://github.com/rileyaaa/AI-Portable/actions/runs/51699525165) 已正式入库 Codex 0.180.0／Antigravity 1.6.4，提交 [d6ec902](https://github.com/rileyaaa/AI-Portable/commit/d6ec9023dea70474d1a82386c35ae80f3f4fa8fd)。本轮工具来源全部取得；发行实际 50 个 Python 分发中，22 个同版、28 个暂缓升级。新核心及模型目录的整包真实 Windows 验收通过，未创建 R3 Release。新 ZIP 8,732 件，641,334,974 字节；独立同摘要重建见[验收](testing.md)。

只采用已审原件的 Node 26.15.1、CPython 3.14.11、Corepack 0.37.0。数字摘要、旧／新文件映射与构建条件见 [审核表](../ci/ai-upgrade/r3-runtime-adoption.json)；完整第三方通知保留 Node 上游 LICENSE、Python PSF LICENSE、Corepack MIT LICENSE。Node 继续使用 Git LFS，本方案不会改发布标签、旧资产或权限。[入库归档](actions-history.md) 记录实际 Windows 15/15 和入库 7/7。后续适配修复须用新候选重验。

新版工具与扩展可分别通过 02 检查；现行双核心允许 01 自动发现和候选验证。共享运行库、浏览器配对、原生 wheel、技能或插件的大改与再分发权不能自动批准，应按官方来源、兼容和许可另审固定输入后重新走整包验证。02 不暗中入库或发版。


## 独立复核（R3 最后整改）

[逐组件四态及来源/锁定/证据清单](../ci/ai-upgrade/noncore-review.json) 使用本轮实际官方查询，不把候选称为已升级。

| 状态 | 本次结论 |
| --- | --- |
| 已升级 | Node 26.15.1 LTS、Python 3.14.11、Corepack 0.37.0，沿用真实 Windows 入库收据。 |
| 无需升级 | 7-Zip 26.06、rg 16.0.0、fd 10.5.2、jq 1.8.2 已是查到的稳定版本；49 个锁定 Python wheel 中 21 个同版，10 份项目自研技能按自身功能维护。Git/uv 不是默认随包工具，不增加工具链。 |
| 暂缓升级 | Chrome 159／Playwright 1.66.1 与 ADB 37.0.3 分别用官方原件真实解包覆盖、检查差异、再恢复原全部 8,732 个文件哈希：ADB 14 改、浏览器配对 24 增/15 删/129 改、两组回退均过。保留当前 158／1.65.1、37.0.1：新增版的再分发条件、实体设备或配对限制不能由离线覆盖推定。Python 3.15.3 是新 ABI；npm 12.2.3 是新的独立大版，不拆开已验 Node 配对。Tesseract 5.5.6 上游标签不等于新的合法 Windows 二进位/模型闭包。 |
| 无法验证 | 真人 Google/Codex 服务权限、物理 ADB/MuMu、任意用户远端 MCP/私有插件的许可或行为。不能由原生 help 或本地模拟证明。 |

**发包口径**　源码锁记录 49 项。打包器按 `tool/httpx-build-inputs.json` 把 HTTPX 替换为 0.29.0、Rich 替换为 14.3.4，再加入 Click 8.5.1。最终 ZIP 共 50 项。`02 / versions` 按这 50 项查询，`02 / full` 另行验证实际解压内容。仓库的 `tool/python-lock.py` 仅供维护，不随包分发。

**源码核查记录**　49/49 个 Windows CPython 3.14 wheel 的现版官方 SHA 和兼容稳定版本实际查询。28 个有更新候选，逐项在清单中写明原因：ABI/PDF/Office/SSH/CA/TLS/固定 HTTPX 构建输入/解析及依赖关系，非自动全量升级。

Anthropic 官方当前源码 `719bc4d7` 四项 Office/PDF 指引仍引用未随包的 LibreOffice、Pandoc、Poppler、pypdf、ReportLab、pptxgenjs、MarkItDown 或公式工具；最新 docx 的指定许可文件本轮未能取得，不推定授权。OpenAI 外部技能库当前 `49f948fa`，不复制 CLI 自维护的系统缓存；Playwright 内嵌三技能跟随成对运行库。保留现用 10 个便携技能以及真实本机功能，不新增外部工具链。
