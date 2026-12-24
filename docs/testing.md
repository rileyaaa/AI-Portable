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

最终真实跨两套 NTFS 卷、最新共享运行时整包、清理后自定义工作目录、Google TOML 留空时 G 保存的工作目录／模型／显示偏好、保留和还原的取消／确认及连续重开、合成凭据完整性均由一次私库所有者手动 R3 runtime adoption 工作者验收。原目录会被移开，另一个卷上的同一候选必须照常工作，盘符映射或同卷搬移不能代替。Windows 成功收据之前不写入新共享运行时，不创建 Release、Tag 或上传 ZIP。
