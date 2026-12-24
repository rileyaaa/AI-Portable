# AI Portable：客户包技能来源与适配

核对基线：Portable `cbcf4dd91de1e4623110c1f84815ebaf26284c46` 原开发包有 57 份 `SKILL.md`。以下只适用于新客户包的文件选择，不会清理存量安装、修改用户技能或自动安装插件。

## 随包交付

- 项目维护的 6 项：`home/skills/{browser-debug,course-assistant,mumu-adb,pdf-library,portable-ssh,windows-desktop}`。浏览器与桌面指引区分人工授权和任务自动化；四个共享工具说明各自的启动器根目录。课件的 Codex MCP 示例不适用于 Google。MuMu 仅保留包内预检说明，原生使用仍未验收。PDF 手册库独立执行包内路径检查，不载入其他技能的 Python 代码。
- 项目新写的 4 项：`docs/package/skills/{docx,pdf,pptx,xlsx}/SKILL.md` 仅映射到同名 `home/skills` 入口。使用现有 Python 依赖（python-docx 1.2.0、PyMuPDF 1.26.6、python-pptx 1.0.2、openpyxl 3.1.5、XlsxWriter 3.2.9），无第三方技能提示、脚本或模板。不宣称复现旧套件的批注、转档、渲染、表单或公式重算辅助工具。依赖许可按对应的安装包与来源清单保留，尤其 PyMuPDF/PyMuPDF4LLM 不是 Apache 组件，须遵守 AGPL 或适用的商业许可。
- 以上 10 项中，Google 可发现 9 项；MuMu 预检指引仅限 Codex。仅在全新包中按白名单选取；用户新增或编辑的文件不能作为发行源。
- 另 3 项是 [Microsoft Playwright Core 1.65.1 固定版](https://github.com/microsoft/playwright/tree/bbd948344ea9a60bf1e6f125c02ca99b2b51593b/packages/playwright-core/src/tools/skills) 随依赖提供的 CLI、组件测试与跟踪说明，未安装为 AI 公共技能。三个入口的 Git blob 均与官方一致。保持完整原生依赖、LICENSE、NOTICE、ThirdPartyNotices 和内嵌依赖许可，不单独更新或启动这些工具。原始 npm 包 SHA-256 `6f5a60be62a4fddfbe7d10c448d8fbd54547da3358f2f8a04211440471ee863e`，逐文件固定值见 `tool/automation/dependency-manifest.json`。

## 不复制到客户包

- 原 4 项 Office/PDF 共 195 档的本地快照带旧限制性许可。[Anthropic 上游固定版](https://github.com/anthropics/skills/tree/c82f95bc9d46711013adb11f692bcd915f559ce0/skills) 这四项目录的 LICENSE.txt 已为 Apache-2.0（同一 Git blob `7a4a3ea2424c09fbe48d455aed1eaa94d9124835`）；[第三方声明](https://github.com/anthropics/skills/blob/c82f95bc9d46711013adb11f692bcd915f559ce0/THIRD_PARTY_NOTICES.md) 另列 imageio、FFmpeg、Pillow 及字体，不等于每项均为四技能依赖。按相对路径和 Git blob 对照，184 个上游文件中 124 相同、56 同名不同、4 仅在上游；另 15 个仅在本地。新版依赖的 npm docx/pptxgenjs、Pandoc、LibreOffice、Poppler、pypdf、ReportLab、markitdown 等并未打包。故不套用新版许可到历史改写文件、不把上游的安装指令或未验证脚本引入包内。
- 历史基线的 6 项 Codex 系统技能属于 [Codex 0.177.3 内嵌缓存](https://github.com/openai/codex/blob/58a34cdec07973026e933ce8ee6d436df11d22b9/codex-rs/skills/src/lib.rs)，由 CLI 自行维护，不复制 `.system` 旧版本或标记。核对该版官方样本目录，4 项入口换行标准化后相同，openai-docs 不同，plugin-creator 没有确认同版文件。
- OpenAI Templates 0.1.1 的 20 项模板来自插件缓存，插件自报 Proprietary，没有核实独立分发许可。Android APK Lab 0.6.0 的 17 项插件技能混合外部内容与敏感工具，没有确认整组分发资格；不随包导出插件或另一个仅转发到该插件的 apk-test-router。未下载、执行或增强分析工具。
