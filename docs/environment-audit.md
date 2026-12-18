# AI Portable 環境變數核驗

核驗對象：Codex 0.179.0、Google Antigravity 1.6.0、Chromium 158.0.8127.88、Node 26.14.0、CPython 3.14.10 的 Windows x64 暫存完整包。這是私有測試，不是發版批准。

- 檢查的候選來源 SHA：`5072c01879bb18cd3301c51a718e03d15c4a87ec`；8,725 個 ZIP 成員，逐檔路徑／大小／SHA 表：`da0b924958cd032d17419b11f49447702e3f3ff3488f5af59722216ae59fdcc0`。
- 該來源的測試 ZIP SHA-256：`91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f`。若測試源 SHA 改變，ZIP 本身可因包裝識別不同而改變；對相同產品的比較以實際成員表為準。
- 初盤以實際 ZIP 成員為範圍，90 份由專案管理或會設定環境的入口／工具檔，89 份對齊初始組包收據；第 90 份是組包時產生的清理器。後續修補的兩支產品腳本及衍生清理器另用正式 packager 重算。沒有把 GitHub Runner 環境或每個第三方套件宣告的全部變數當作產品介面。

## 如何看證據

- `接收／應缺席` 是在可拋棄的 Windows 包觀察到準確值、正確的包內路徑，或應不存在；不等於原生核心、瀏覽器或選配工具真的用了它。主程式改出 TOML／模型目錄也與原生請求、終端繪製分開。
- 臨時 Windows 流程只在現有私有庫，repo、owner、分支、觸發標記都要吻合；只讀權限、沒有 Release、Tag、上傳成品或上傳憑證。可拋棄資料只用了合成帳號記號與本機 Responses fixture。
- 一般 Codex 選一份包內 `env.ps1`（或明示版本預設），再套 `env.local.ps1`。重名最後一筆、空值依各選項的預設邏輯；只接資料，受保護值不能在本地覆寫。正確可用的顯式 CLI／選單優先，最後才產生受控子環境；不是任意把 Windows 的變數送給原生核心。
- Google 起程時重建獨立會話，不讀 Codex 的帳號或偏好。Google 代理由自己的 G 設定控制；Codex 瀏覽器／子工具代理需包根、包內 home 與三個開關吻合。瀏覽器與工具各自重建允許的環境，正常 Chromium 路徑是明確的包內程式，不靠環境偷偷回退到系統 Chrome。

## 驗證收據

- [Windows 變數載入與獨立登入檢查](https://github.com/rileyaaa/AI-Portable/actions/runs/50222631355)：43 個 Codex 本地設定逐項讀回，另外驗重名、空值、HTTP 模式與 timeout/file/credential 上限；其中讀回不等於上游效果。
- [Windows Codex/Google 子程序與 CPython](https://github.com/rileyaaa/AI-Portable/actions/runs/50224719909)：Codex 76 個核對項（含作業系統基準與受控缺席）、Google 真 BAT 80 項、agy 代理關／開各 11 項。三個 CPython startup 環境開關都有單獨正／反控制。這輪裸 browser 測具污染自己的 process execution policy，沒把該步算過。
- [Windows 瀏覽器、Node、OCR 與原版 IPv6](https://github.com/rileyaaa/AI-Portable/actions/runs/50225822307)：瀏覽器子環境 3×39 個固定值／缺席，加 3×4 個代理負例。真 Node 產生編譯快取，真 Tesseract 依路徑呈現中文模型；真 Codex 經 IPv6 loopback 成功、拒絕、換模型再成功，並行瀏覽器其他來源證據見完整 QA。
- [Windows 原生環境實效](https://github.com/rileyaaa/AI-Portable/actions/runs/50226620229)：獨立檢查器 117 條具名宿主剔除收據；真 Codex 到封閉 HTTP 的模型、Auth、固定／環境 header、URL 參數、low 思考度，切換成免 Key 本地模式及空值後無殘留。部分設定只看到原生啟動前的生成結果，表中明記。
- [整體 Windows 功能](https://github.com/rileyaaa/AI-Portable/actions/runs/50218194385) 及 [原生 offline check 補驗](https://github.com/rileyaaa/AI-Portable/actions/runs/50220680127) 可支援未改元件的共同瀏覽器、隔離、雙開、CP936、工具和清理等；第一輪 BAT 檢核的一個預期標記過舊，已以後者補驗。
- [實際 Windows 清理 BAT 與瀏覽器互斥](https://github.com/rileyaaa/AI-Portable/actions/runs/50226943303)：開著瀏覽器時 rc=2／LOCK_BROWSER；關閉後 rc=0／CLEANUP_PREVIEW，沒有清掉 work 或登入；legacy `-Yes` rc=0／CLEANUP_CANCELLED、不強制重置。先前以裸 PowerShell 假入口的檢核不能算產品結果。

## 實際修補、保留限制

1. `login-json.ps1`：獨立入口在載入包內項目前也剔除宿主的 `CODEX_LOGIN_JSON_ALLOW_DIRECT`。包內明示的備用開關仍有效，但只有 `CODEX_LOGIN_JSON_PROXY_MODE` 空白時才使用；例如明設 `auto` 本來就不會被舊布林蓋掉。
2. `run-codex.ps1`：WinPS 對合法 `http://[::1]:端口` 的 IPv6 字串會展開，舊檢查因此誤拒。現在對已解析有效的 URL 核原始 loopback 字面值，仍拒一般明文 HTTP、帶使用者資訊或不允許的 URL 部件；沒有把非 loopback 放行。
3. npm、Python、Corepack、OCR 及 Chromium 的設定有各自作用範圍。沒有可確認的包內消費者、已退役或只為外加工具保留者照實列，不為了把欄位勾成通過而佯稱有效或悄悄刪掉。安裝期變數不等同日常執行期有同樣效果。

## 未證實，不能當通過

- Google 真人成功授權後確實落盤、重開 [2] 沿用、以及真聊天最大化後輸入普通字／斜杠重影，均不在無帳號 Windows 證據內。沒有實際觸發 Google 自動更新拒絕；傳到原版的旗標不算完整消費驗證。
- 無實體 ADB 裝置；Go、完整 Android SDK/JDK、Maven、Gradle、uv、Git CLI、額外 Yarn/pnpm、PS7 與 .NET CLI 不在乾淨包的一般運行範圍。尾端「來源已定位；未有獨立實效證據」也不是通過。
- 真供應商快速排程、插件分享、真官方 WebSocket、真遠端連線、不同帳號授權條件，不拿 loopback 或生成設定代替。真人與選配缺口未用繞過或不知情憑證補測。

第一手契約：[Codex 0.179.0 設定 schema](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/config.schema.json)、[Codex 0.179.0 原生指令片段](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/src/context/base_instructions.rs)、[Antigravity CLI 疑難排解](https://antigravity.google/docs/cli-troubleshooting)、[Playwright browser registry](https://playwright.dev/docs/browsers)、[Node 26.14 CLI](https://nodejs.org/download/release/v26.14.0/docs/api/cli.html#node_compile_cachedir)。

## 逐項清單

同一變數在不同流程可同時被讀、清空、重新設定與下傳。Windows 大小寫別名合併；額外標出受限前綴／動態參照。共 371 個具名條目與受限族（包含包內臨時工作資料、Windows 基準及宿主剔除；並非 371 個使用者設定或原生實效）。`ERRORLEVEL`、`RANDOM`、`CD`、`__APPDIR__` 是 CMD 自動值；`ANTIGRAVITY_OFFLINE_CHECK` 是輸出，沒有當成可配置變數。

| 名稱 | 角色 | 實際觀察／界線 | 核對源 |
|---|---|---|---|
| `_CODEX_BOOTSTRAP_CODE1` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:10](../tool/bin/idna.cmd#L10) |
| `_CODEX_BOOTSTRAP_CODE2` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:11](../tool/bin/idna.cmd#L11) |
| `_CODEX_BOOTSTRAP_ENTRYDIR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:9](../tool/bin/idna.cmd#L9) |
| `_CODEX_BOOTSTRAP_PS` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:23](../%E5%90%AF%E5%8A%A8AI.bat#L23) |
| `_CODEX_BOOTSTRAP_ROOT` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:8](../tool/bin/idna.cmd#L8) |
| `_CODEX_CLEANUP_PAUSE` | 設定 | 入口或子程序內部工作資料，不是使用者配置。 | [清理缓存.bat:104](../%E6%B8%85%E7%90%86%E7%BC%93%E5%AD%98.bat#L104) |
| `_CODEX_CLEANUP_STARTUP` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [清理缓存.bat:84](../%E6%B8%85%E7%90%86%E7%BC%93%E5%AD%98.bat#L84) |
| `_CODEX_CMD_DIR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:15](../%E5%90%AF%E5%8A%A8AI.bat#L15) |
| `_CODEX_ENGINE_ATTR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:29](../%E5%90%AF%E5%8A%A8AI.bat#L29) |
| `_CODEX_ENGINE_CHECK` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:13](../%E5%90%AF%E5%8A%A8AI.bat#L13) |
| `_CODEX_PACKAGE_ROOT` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:6](../%E5%90%AF%E5%8A%A8AI.bat#L6) |
| `_CODEX_STARTUP_ATTR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [清理缓存.bat:213](../%E6%B8%85%E7%90%86%E7%BC%93%E5%AD%98.bat#L213) |
| `_CODEX_WINDOWS_ROOT` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:22](../%E5%90%AF%E5%8A%A8AI.bat#L22) |
| `_JAVA_OPTIONS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `_PYCLI_ATTR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:22](../tool/bin/idna.cmd#L22) |
| `_PYCLI_TMP` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/bin/idna.cmd:17](../tool/bin/idna.cmd#L17) |
| `ADB_SERVER_SOCKET` | 前置拒絕 | 來源已定位；未有獨立實效證據。 | [tool/portable-adb.py:17](../tool/portable-adb.py#L17) |
| `ADB_TRACE` | 前置拒絕 | 來源已定位；未有獨立實效證據。 | [tool/portable-adb.py:17](../tool/portable-adb.py#L17) |
| `ADB_VENDOR_KEYS` | 子程序白名單、引用、設定、shell TOML | 包內 ADB 前置會檢查檔路徑；沒有實際配對裝置。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:187](../env.ps1#L187) |
| `AGY_CLI_DISABLE_AUTO_UPDATE` | 動態環境表、引用、設定 | 官方 CLI 有此契約，未以真帳號主動觸發更新網路對照。 接收／應缺席: antigravity-bat-python、agy-no-proxy、agy-configured-proxy。 | [tool/antigravity/menu.py:1034](../tool/antigravity/menu.py#L1034)；[run-antigravity.ps1:109](../run-antigravity.ps1#L109) |
| `AGY_CLI_FORCE_FILE_TOKEN_STORAGE` | 動態環境表、引用、設定 | 原生子環境有值；未用真人完成 Google OAuth，未見原版真正選用／寫入票證檔。 接收／應缺席: antigravity-bat-python、agy-no-proxy、agy-configured-proxy。 | [tool/antigravity/menu.py:1033](../tool/antigravity/menu.py#L1033)；[run-antigravity.ps1:110](../run-antigravity.ps1#L110) |
| `AI_MODELS_B64` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:45](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L45) |
| `AI_MODELS_CREATED_TMP` | 設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:15](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L15) |
| `AI_MODELS_OUTDIR` | 設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:6](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L6) |
| `AI_MODELS_PS1` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:46](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L46) |
| `AI_MODELS_RC` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:2073](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L2073) |
| `AI_MODELS_ROOT` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:8](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L8) |
| `AI_MODELS_SCRATCH` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:28](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L28) |
| `AI_MODELS_TMP` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:14](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L14) |
| `ALL_PROXY` | 子程序白名單、動態環境表、移除／禁止從宿主繼承、引用、設定、shell TOML | 受包內代理控制，真 Google proxy 模式前置實測；不推稱 agy 或 Chromium 各自獨立用它決策。 真 WinPS 逐項移除合成值。 接收／應缺席: codex-helper、agy-no-proxy、agy-configured-proxy、browser-direct、browser-disabled-CODEX_PROXY_FOR_SUBPROCESS、browser-disabled-CODEX_SANDBOX_NETWORK_ACCESS、browser-disabled-CODEX_PROXY_ENABLED、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/antigravity/menu.py:1036](../tool/antigravity/menu.py#L1036) |
| `ALLUSERSPROFILE` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:39](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L39) |
| `ANDROID_ADB_LOG_PATH` | 引用、設定 | 包內 ADB 前置會檢查同一 session 路徑；沒啟動 ADB 去寫實際日誌。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:137](../run-antigravity.ps1#L137) |
| `ANDROID_ADB_SERVER_ADDRESS` | 前置拒絕 | 來源已定位；未有獨立實效證據。 | [tool/portable-adb.py:18](../tool/portable-adb.py#L18) |
| `ANDROID_ADB_SERVER_PORT` | 前置拒絕 | 來源已定位；未有獨立實效證據。 | [tool/portable-adb.py:18](../tool/portable-adb.py#L18) |
| `ANDROID_HOME` | 子程序白名單、清空、引用、設定、shell TOML | 完整 SDK 未附，原生 ADB 是獨立平台工具；無所需檔案時清空。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:178](../env.ps1#L178) |
| `ANDROID_SDK_HOME` | 子程序白名單、引用、設定、shell TOML | ADB 相容路徑；未跨全套 SDK 工具驗。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:181](../env.ps1#L181) |
| `ANDROID_SDK_ROOT` | 子程序白名單、引用、設定、shell TOML | 同 ANDROID_HOME；不能把 platform-tools 當完整 SDK。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:179](../env.ps1#L179) |
| `ANDROID_SERIAL` | 前置拒絕 | 來源已定位；未有獨立實效證據。 | [tool/portable-adb.py:17](../tool/portable-adb.py#L17) |
| `ANDROID_USER_HOME` | 子程序白名單、引用、設定、shell TOML | 包內 ADB 前置檢查；未驗實體裝置登入與配對。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:180](../env.ps1#L180) |
| `ANONYMIZED_TELEMETRY` | 引用、設定 | 瀏覽器 helper 會傳，沒有證據指出這個打包版 Playwright/Chromium 消費它。不要當作關閉瀏覽器遙測的證據。 接收／應缺席: browser-direct、browser-codex-proxy、browser-agy-proxy。 | [tool/automation/portable-automation.ps1:241](../tool/automation/portable-automation.ps1#L241) |
| `ANTHROPIC_API_KEY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `ANTIGRAVITY_PORTABLE_ANDROID_TOOLS` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:134](../run-antigravity.ps1#L134) |
| `ANTIGRAVITY_PORTABLE_CHROME` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:115](../run-antigravity.ps1#L115) |
| `ANTIGRAVITY_PORTABLE_HOME` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:113](../run-antigravity.ps1#L113) |
| `ANTIGRAVITY_PORTABLE_PLAYWRIGHT` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:116](../run-antigravity.ps1#L116) |
| `ANTIGRAVITY_PORTABLE_PROXY_ENABLED` | 動態環境表、移除／禁止從宿主繼承、引用 | 接收／應缺席: agy-no-proxy、agy-configured-proxy。 | [tool/antigravity/menu.py:1036](../tool/antigravity/menu.py#L1036)；[tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `ANTIGRAVITY_PORTABLE_ROOT` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:111](../run-antigravity.ps1#L111) |
| `ANTIGRAVITY_PORTABLE_SKILLS` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:114](../run-antigravity.ps1#L114) |
| `ANTIGRAVITY_PORTABLE_WORK` | 動態環境表、引用、設定 | 接收／應缺席: antigravity-bat-python、agy-no-proxy、agy-configured-proxy。 | [tool/antigravity/menu.py:1032](../tool/antigravity/menu.py#L1032)；[run-antigravity.ps1:112](../run-antigravity.ps1#L112) |
| `APK_LAB_CACHE_DIR` | 子程序白名單、引用、設定、shell TOML | 共用選配工作流使用，非 Codex/agy 核心選項。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:192](../env.ps1#L192) |
| `APK_LAB_JOBS_DIR` | 子程序白名單、引用、設定、shell TOML | 共用選配工作流使用。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:194](../env.ps1#L194) |
| `APK_LAB_TMP_DIR` | 子程序白名單、引用、設定、shell TOML | 共用選配工作流使用。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:193](../env.ps1#L193) |
| `APKTOOL_FRAMEWORK_DIR` | 子程序白名單、引用、設定、shell TOML | 沒有 APKTool／JDK 的原生組合。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:188](../env.ps1#L188) |
| `APPDATA` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:36](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L36) |
| `APPIUM_HOME` | 子程序白名單、引用、設定、shell TOML | 未覆蓋 Appium server。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:191](../env.ps1#L191) |
| `AWS_ACCESS_KEY_ID` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AWS_PROFILE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [login-json.ps1:57](../login-json.ps1#L57) |
| `AWS_SECRET_ACCESS_KEY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AWS_SECURITY_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AWS_SESSION_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AWS_WEB_IDENTITY_TOKEN_FILE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AZURE_CLIENT_ID` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AZURE_CLIENT_SECRET` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AZURE_FEDERATED_TOKEN_FILE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `AZURE_SUBSCRIPTION_ID` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [login-json.ps1:57](../login-json.ps1#L57) |
| `AZURE_TENANT_ID` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `BASH_ENV` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CARGO_ENCODED_RUSTFLAGS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CDPATH` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CLOUDFLARE_API_TOKEN` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CLOUDSDK_AUTH_ACCESS_TOKEN` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `CLOUDSDK_CONFIG` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [login-json.ps1:57](../login-json.ps1#L57) |
| `CODEX_*` | 移除／禁止從宿主繼承、只允許明列變數 | 來源已定位；未有獨立實效證據。 | [run-codex.ps1:1329](../run-codex.ps1#L1329) |
| `CODEX_ACCOUNT_JSON_AUTH` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [run-codex.ps1:1560](../run-codex.ps1#L1560) |
| `CODEX_ALLOW_HOST_SYSTEM_CONFIG` | env.local 可設、引用、設定 | 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[run-codex.ps1:1529](../run-codex.ps1#L1529) |
| `CODEX_APPROVAL_POLICY` | 引用、設定 | 改測件預設後，原版啟動得到 never；未讓模型呼叫工具。 | [env.ps1:19](../env.ps1#L19) |
| `CODEX_AUTH_MODE` | env.local 可設、引用、設定 | API 測合成憑證下無帳號登入提示；官方 Browser 與 JSON 槽依其原本授權流程，非本次真人驗收。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:33](../env.ps1#L33) |
| `CODEX_BASE_URL` | env.local 可設、引用、設定 | 真 Windows BAT、Codex 與合成 Responses 走 IPv6 loopback 成功；非 HTTPS 真站台用戶憑證驗收。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[run-codex.ps1:2905](../run-codex.ps1#L2905) |
| `CODEX_BROWSER_LOGIN_FLOW` | env.local 可設、引用、設定 | 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:38](../env.ps1#L38) |
| `CODEX_DISABLE_APPS` | env.local 可設、引用、設定 | 真啟動的預設 apps=false；未連線啟用外部 Apps。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:76](../env.ps1#L76) |
| `CODEX_DISABLE_WEBSOCKET` | env.local 可設、引用、設定 | 生成設定禁止 WebSocket，真 Codex 收 HTTP 串流；未測官方帳號 WebSocket。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:58](../env.ps1#L58) |
| `CODEX_ENABLE_PLUGIN_SHARING` | env.local 可設、引用、設定、shell TOML | 真原版讀到預設 false；只有已啟用插件後才可能開分享，未送外部。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:84](../env.ps1#L84) |
| `CODEX_ENABLE_PLUGINS` | env.local 可設、引用、設定、shell TOML | 真原版讀到預設 false；啟用另需明示 --portable-extensions，未啟動第三方插件。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:81](../env.ps1#L81) |
| `CODEX_ENV_HTTP_HEADERS_TOML` | env.local 可設、引用、設定 | 真 Codex HTTP 對照看見值由包內宣告的普通變數取得，非宿主同名值。 真 WinPS 資料載入通過；消費須另有證據。 接收／應缺席: codex-helper。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:289](../env.ps1#L289) |
| `CODEX_EXIT_CODE` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [启动AI.bat:144](../%E5%90%AF%E5%8A%A8AI.bat#L144) |
| `CODEX_FAST_MODE` | 引用、設定 | 改測件預設後取得 priority 與 fast_mode；未驗外部服務排程。 | [env.ps1:48](../env.ps1#L48) |
| `CODEX_HOME` | 子程序白名單、引用、設定、shell TOML | 真 Codex API 成功後設定與狀態出現在包內，沒有寫合成宿主；Google 子程序不承接它。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:311](../login-json.ps1#L311) |
| `CODEX_HTTP_HEADERS_TOML` | env.local 可設、引用、設定 | 真 Codex HTTP 對照看見設定的靜態 header。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:283](../env.ps1#L283) |
| `CODEX_INSTALL_DIR` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:167](../env.ps1#L167) |
| `CODEX_LOGIN_JSON_ALLOW_DIRECT` | env.local 可設、引用 | 真 Windows 原本宿主值被隔離；另選包內值且模式空白時取得 direct。 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332) |
| `CODEX_LOGIN_JSON_ALLOW_DIRECT_PARALLEL` | 移除／禁止從宿主繼承、env.local 可設、引用 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_LOGIN_JSON_CONNECT_TIMEOUT_SEC` | env.local 可設、引用、設定 | 真 Windows 實測上限 30 秒；來源約定空／無效才選預設 8；非遠端連續測。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:127](../env.ps1#L127) |
| `CODEX_LOGIN_JSON_HTTP_BACKEND` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_LOGIN_JSON_JOB_TIMEOUT_SEC` | env.local 可設、引用、設定 | 真 Windows 過小值採 420 秒；非斷線重試測試。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:130](../env.ps1#L130) |
| `CODEX_LOGIN_JSON_MAX_CREDENTIALS` | 清空、env.local 可設、引用、設定 | 真 Windows 單獨限制憑證筆數，與掃描檔數不同，參數優先。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:3168](../login-json.ps1#L3168)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_LOGIN_JSON_MAX_FILES` | env.local 可設、引用、設定 | 真 Windows 限量與明確參數優先；未讀真人登入資料。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:132](../env.ps1#L132) |
| `CODEX_LOGIN_JSON_PROXY_MODE` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 Windows 包內 explicit proxy 截斷 legacy 布林；非遠端可用率測試。 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_LOGIN_JSON_PROXY_MODE_OVERRIDE` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [检查login_json.bat:6](../%E6%A3%80%E6%9F%A5login_json.bat#L6) |
| `CODEX_LOGIN_JSON_THROTTLE` | env.local 可設、引用、設定 | 包內 login-json 函式能切換節流上限、CLI 優先、空值預設。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:131](../env.ps1#L131) |
| `CODEX_MODEL` | env.local 可設、引用、設定 | 本次真 Codex 確實採用配置 model 完成合成 Responses；清單與 UI 每個帳號動態，不據此推定。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:218](../env.ps1#L218) |
| `CODEX_MODEL_CATALOG_JSON` | env.local 可設、引用、設定 | 真啟動讀到的 catalog 綁到指定包內檔；官方渠道改走內建。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:251](../env.ps1#L251) |
| `CODEX_MODEL_CONTEXT_WINDOW` | env.local 可設、引用、設定 | 生成 TOML 與模型目錄都顯示指定窗格；未送大型請求去填滿視窗。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:255](../env.ps1#L255) |
| `CODEX_MODEL_INSTRUCTIONS_FILE` | env.local 可設、引用、設定 | 真 Codex 產生了含合成文字的包內檔；初次 wire 測具只看頂層 instructions。0.179.0 原版從設定讀取此檔，並把 base instructions 序列化成 input 內的 developer 片段；沒有回溯聲稱實際請求該片段已被捕捉。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:225](../env.ps1#L225) |
| `CODEX_MODEL_MODALITIES` | env.local 可設、引用、設定 | 生成的自訂模型條目正確只允許文字；未遠端測圖片。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:68](../env.ps1#L68) |
| `CODEX_OSS_BASE_URL` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CODEX_OSS_PORT` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CODEX_PORTABLE_ALLOW_CUSTOM_MANUAL_URL` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CODEX_PORTABLE_ALLOW_HOST_PATH` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [login-json.ps1:57](../login-json.ps1#L57) |
| `CODEX_PORTABLE_ALLOW_USER_MCP` | env.local 可設、引用、設定 | 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:89](../env.ps1#L89) |
| `CODEX_PORTABLE_MAINTENANCE_LAUNCHER` | 清空、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [run-codex.ps1:26](../run-codex.ps1#L26)；[启动AI.bat:52](../%E5%90%AF%E5%8A%A8AI.bat#L52) |
| `CODEX_PORTABLE_PROFILE` | 引用、設定 | 真啟動顯示 strict 路徑；其他名稱不作支援，拒絕值分支僅看來源。 | [env.ps1:11](../env.ps1#L11) |
| `CODEX_PROVIDER_ID` | env.local 可設、引用、設定 | 真程式啟動成功且 TOML 選了自訂 provider id。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:278](../env.ps1#L278) |
| `CODEX_PROVIDER_MODE` | env.local 可設、引用、設定 | 真 Codex 測 custom provider 與 keyless local_ollama，後者不帶之前的 Key、表頭或查詢值；官方付費登入不冒報。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:203](../env.ps1#L203) |
| `CODEX_PROVIDER_NAME` | env.local 可設、引用、設定 | 真程式啟動生成指定 display name；未檢查 UI。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:279](../env.ps1#L279) |
| `CODEX_PROXY_BRIDGE_HOST` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_BRIDGE_PORT` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_BYPASS_MODEL` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_ENABLED` | 移除／禁止從宿主繼承、env.local 可設、引用、設定、shell TOML | 真 Node 瀏覽器子程序：假值時拒傳代理；三項條件真且屬正確包時才下傳。真假代理 HTTP 網路測試範圍另列。 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_FOR_SUBPROCESS` | 移除／禁止從宿主繼承、env.local 可設、引用、設定、shell TOML | 真 Node 瀏覽器子程序：假值時拒傳代理；三項條件真且屬正確包時才下傳。 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_HOST` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_HTTP_BRIDGE` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_PORT` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PROXY_PROTOCOL` | 移除／禁止從宿主繼承、env.local 可設、引用、設定 | 真 WinPS 逐項移除合成值。 真 WinPS 資料載入通過；消費須另有證據。 | [login-json.ps1:57](../login-json.ps1#L57)；[env.ps1:332](../env.ps1#L332) |
| `CODEX_PYTHON` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:168](../env.ps1#L168) |
| `CODEX_QUERY_PARAMS_TOML` | env.local 可設、引用、設定 | 真 Codex HTTP 查詢參數抵達 loopback。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:293](../env.ps1#L293) |
| `CODEX_REASONING_EFFORT` | env.local 可設、引用、設定 | 真 Codex 請求出現所選 low；非上游帳號供應或最終推理品質。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:261](../env.ps1#L261) |
| `CODEX_REPARSE_ATTR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:2104](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L2104) |
| `CODEX_REPARSE_CURSOR` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:2099](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L2099) |
| `CODEX_REPARSE_LEAF` | 設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:2102](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L2102) |
| `CODEX_REPARSE_PARENT` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:2110](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L2110) |
| `CODEX_REPARSE_TARGET` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [Version_History/AI_API_Get_Models_Cherry_Rules.bat:9](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L9) |
| `CODEX_SANDBOX_MODE` | 引用、設定 | 改測件預設後，原版啟動得到 read-only；未測執行 shell。 | [env.ps1:24](../env.ps1#L24) |
| `CODEX_SANDBOX_NETWORK_ACCESS` | 引用、設定、shell TOML | 真 Codex 預設寫入 false；它在真 Node 瀏覽器任務為 false 時不下傳代理，非全網封鎖實驗。 | [env.ps1:43](../env.ps1#L43)；[run-codex.ps1:4232](../run-codex.ps1#L4232) |
| `CODEX_SQLITE_HOME` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:312](../login-json.ps1#L312) |
| `CODEX_STARTUP_INTERACTIVE` | env.local 可設、引用、設定 | 合成 API 模式、真 BAT 使用關閉值無登入選單；正常互動使用其他既有真 Windows BAT 證據。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:28](../env.ps1#L28) |
| `CODEX_STATUS_LINE_DIR_ITEM` | env.local 可設、引用、設定 | 真啟動生成了 current-dir 狀態欄，未核實互動 TUI 繪製。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:268](../env.ps1#L268) |
| `CODEX_TUI_FULLSCREEN_TRANSCRIPT` | env.local 可設、引用、設定 | 真啟動生成了所選 TUI 值，未把非互動回執當真畫面。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:273](../env.ps1#L273) |
| `CODEX_WIRE_API` | env.local 可設、引用、設定 | 真 Codex 傳 Responses 串流；預期不接受其他協議值。 真 WinPS 資料載入通過；消費須另有證據。 | [env.ps1:332](../env.ps1#L332)；[env.ps1:246](../env.ps1#L246) |
| `COLORTERM` | 系統白名單 | Windows/終端基準，不當作包設定實效。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `COMPUTERNAME` | 子程序白名單、系統白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `COMSPEC` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `CONDA_DEFAULT_ENV` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CONDA_PREFIX` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `CONDA_PROMPT_MODIFIER` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `COR_ENABLE_PROFILING` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_ENABLE_PROFILING_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_PATH_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `COR_PROFILER_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:138](../%E5%90%AF%E5%8A%A8AI.bat#L138) |
| `CORECLR_ENABLE_PROFILING` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_ENABLE_PROFILING_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_ARM32` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_ARM64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_PATH_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_X64` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `CORECLR_PROFILER_X86` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [启动AI.bat:139](../%E5%90%AF%E5%8A%A8AI.bat#L139) |
| `COREPACK_ENABLE_UNSAFE_CUSTOM_URLS` | 設定 | Corepack wrapper 固定為 0，非下載/使用許可；本輪不嘗試接外部 URL。 | [tool/node/portable-npm.js:182](../tool/node/portable-npm.js#L182) |
| `COREPACK_ENV_FILE` | 引用、設定 | Corepack wrapper 固定為 0；讀取 project env 禁用。單獨測其發現流程未完成。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:140](../run-antigravity.ps1#L140) |
| `COREPACK_HOME` | 子程序白名單、引用、設定、shell TOML | Corepack 設定前由 npm wrapper 改寫為已檢核的包內位置；未下載額外套件管理器。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1043](../run-codex.ps1#L1043) |
| `COREPACK_INTEGRITY_KEYS` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/node/portable-npm.js:177](../tool/node/portable-npm.js#L177) |
| `CURL_CA_BUNDLE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `DOCKER_CONTEXT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `DOCKER_HOST` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `DOTNET_CLI_HOME` | 動態環境表 | 沒有 dotnet CLI；僅路徑影響。 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `DOTNET_CLI_TELEMETRY_OPTOUT` | 引用、設定 | 沒有 dotnet CLI；不等同關閉 Windows 遙測。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:141](../run-antigravity.ps1#L141) |
| `ENV` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `FRIDA_CACHE_DIR` | 子程序白名單、引用、設定、shell TOML | 未覆蓋選配 Frida 裝置流程。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:189](../env.ps1#L189) |
| `GEMINI_API_KEY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 接收／應缺席: antigravity-bat-python。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GEMINI_HOME` | 動態環境表、引用 | 接收／應缺席: antigravity-bat-python、agy-no-proxy、agy-configured-proxy。 | [tool/antigravity/menu.py:1032](../tool/antigravity/menu.py#L1032) |
| `GH_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_*` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [run-codex.ps1:1322](../run-codex.ps1#L1322) |
| `GIT_ASKPASS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_CEILING_DIRECTORIES` | 引用、設定 | 乾淨包沒有 Git CLI；保留選配流程。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:150](../run-antigravity.ps1#L150) |
| `GIT_CONFIG_COUNT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_CONFIG_GLOBAL` | 移除／禁止從宿主繼承、引用、設定 | 乾淨包沒有獨立 Git CLI；不能據此判核心 libgit2 行為。 真 WinPS 逐項移除合成值。 接收／應缺席: antigravity-bat-python。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[run-antigravity.ps1:149](../run-antigravity.ps1#L149) |
| `GIT_CONFIG_KEY_{n}` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [login-json.ps1:84](../login-json.ps1#L84) |
| `GIT_CONFIG_NOSYSTEM` | 子程序白名單、引用、設定、shell TOML | 原生 Git 影響不等於 Codex 內部 Git 相容層。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:148](../run-antigravity.ps1#L148) |
| `GIT_CONFIG_SYSTEM` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_CONFIG_VALUE_{n}` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [login-json.ps1:84](../login-json.ps1#L84) |
| `GIT_SSH` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_SSH_COMMAND` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GIT_TERMINAL_PROMPT` | 引用、設定 | 乾淨包沒有 Git CLI；保留選配流程。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:142](../run-antigravity.ps1#L142) |
| `GITHUB_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GOCACHE` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:120](../%E5%90%AF%E5%8A%A8AI.bat#L120) |
| `GOMODCACHE` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:121](../%E5%90%AF%E5%8A%A8AI.bat#L121) |
| `GOOGLE_API_KEY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 接收／應缺席: antigravity-bat-python。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GOOGLE_APPLICATION_CREDENTIALS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GOOGLE_CLOUD_LOCATION` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `GOOGLE_CLOUD_PROJECT` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `GOOGLE_GEMINI_BASE_URL` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `GOOGLE_GENAI_USE_VERTEXAI` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `GOPATH` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:119](../%E5%90%AF%E5%8A%A8AI.bat#L119) |
| `GOROOT` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:122](../%E5%90%AF%E5%8A%A8AI.bat#L122) |
| `GOTOOLCHAIN` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:123](../%E5%90%AF%E5%8A%A8AI.bat#L123) |
| `GPG_AGENT_INFO` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `GRADLE_USER_HOME` | 子程序白名單、引用、設定、shell TOML | 沒有 Gradle 二進位；僅定位預留快取。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1064](../run-codex.ps1#L1064) |
| `HF_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `HOME` | 子程序白名單、動態環境表、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、agy-no-proxy、agy-configured-proxy、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/antigravity/menu.py:1032](../tool/antigravity/menu.py#L1032) |
| `HOMEDRIVE` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:106](../run-antigravity.ps1#L106) |
| `HOMEPATH` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:107](../run-antigravity.ps1#L107) |
| `HTTP_PROXY` | 子程序白名單、動態環境表、移除／禁止從宿主繼承、引用、設定、shell TOML | 真 agy 登入前支持 HTTP/HTTPS/SOCKS5 本機拒絕 proxy 的既有觀察；Chromium 前置需另看 receipt。 真 WinPS 逐項移除合成值。 接收／應缺席: codex-helper、agy-no-proxy、agy-configured-proxy、browser-direct、browser-disabled-CODEX_PROXY_FOR_SUBPROCESS、browser-disabled-CODEX_SANDBOX_NETWORK_ACCESS、browser-disabled-CODEX_PROXY_ENABLED、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/antigravity/menu.py:1036](../tool/antigravity/menu.py#L1036) |
| `HTTPS_PROXY` | 子程序白名單、動態環境表、移除／禁止從宿主繼承、引用、設定、shell TOML | 和 HTTP_PROXY 同一路由組；真 Google 前置連本機 proxy，瀏覽器實際接收另列。 真 WinPS 逐項移除合成值。 接收／應缺席: codex-helper、agy-no-proxy、agy-configured-proxy、browser-direct、browser-disabled-CODEX_PROXY_FOR_SUBPROCESS、browser-disabled-CODEX_SANDBOX_NETWORK_ACCESS、browser-disabled-CODEX_PROXY_ENABLED、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/antigravity/menu.py:1036](../tool/antigravity/menu.py#L1036) |
| `HUGGINGFACEHUB_API_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `JAVA_HOME` | 子程序白名單、清空、引用、設定、shell TOML | 乾淨包未附 JDK；缺 java/javac 時清空。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:185](../env.ps1#L185) |
| `JAVA_TOOL_OPTIONS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `KUBECONFIG` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `LANG` | 系統白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `LATEST_MODEL_BASE_URL` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `LATEST_MODEL_URL` | 移除／禁止從宿主繼承 | 不再接受舊的宿主路徑／模型覆寫接口；移除是預期行為。 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `LC_ALL` | 系統白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `LOCALAPPDATA` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:37](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L37) |
| `LOGIN_JSON_PROXY_CHOICE` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [检查login_json.bat:145](../%E6%A3%80%E6%9F%A5login_json.bat#L145) |
| `MAVEN_OPTS` | 子程序白名單、引用、設定、shell TOML | 沒有 Maven/JDK；無實際 Maven 消費測試。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1065](../run-codex.ps1#L1065) |
| `MITMPROXY_HOME` | 子程序白名單、引用、設定、shell TOML | 未覆蓋選配 mitmproxy 使用流程。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[env.ps1:190](../env.ps1#L190) |
| `MPLCONFIGDIR` | 動態環境表 | 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `NO_COLOR` | 動態環境表、系統白名單 | 接收／應缺席: antigravity-bat-python。 | [tool/antigravity/menu.py:1267](../tool/antigravity/menu.py#L1267)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `NO_PROXY` | 子程序白名單、移除／禁止從宿主繼承、引用、設定、shell TOML | 代理關/開的真包內 Node/Python 有與無值對照；本機原版 Codex 請求正常，未對每個 bypass 範圍做網路封鎖實驗。 真 WinPS 逐項移除合成值。 接收／應缺席: codex-helper、agy-no-proxy、agy-configured-proxy、browser-direct、browser-disabled-CODEX_PROXY_FOR_SUBPROCESS、browser-disabled-CODEX_SANDBOX_NETWORK_ACCESS、browser-disabled-CODEX_PROXY_ENABLED、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NODE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NODE_AUTH_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NODE_COMPILE_CACHE` | 設定 | 真包內 Node 單獨環境變數會寫快取；npm 包裝會刻意清除此值，不能推成 npm 使用此快取。 接收／應缺席: antigravity-bat-python。 | [tool/node/corepack.cmd:17](../tool/node/corepack.cmd#L17) |
| `NODE_EXTRA_CA_CERTS` | 移除／禁止從宿主繼承、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[tool/node/corepack.cmd:16](../tool/node/corepack.cmd#L16) |
| `NODE_OPTIONS` | 移除／禁止從宿主繼承、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[tool/node/corepack.cmd:14](../tool/node/corepack.cmd#L14) |
| `NODE_PATH` | 移除／禁止從宿主繼承、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[tool/node/corepack.cmd:15](../tool/node/corepack.cmd#L15) |
| `NODE_REDIRECT_WARNINGS` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/node/corepack.cmd:19](../tool/node/corepack.cmd#L19) |
| `NODE_REPL_HISTORY` | 子程序白名單、引用、設定、shell TOML | 對應互動 Node REPL；正常兩家主程式不會執行 Node REPL。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:147](../run-antigravity.ps1#L147) |
| `NODE_V8_COVERAGE` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/node/corepack.cmd:18](../tool/node/corepack.cmd#L18) |
| `NODEFAULTCURRENTDIRECTORYINEXEPATH` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:102](../run-antigravity.ps1#L102) |
| `NPM_CONFIG_CACHE` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1054](../run-codex.ps1#L1054) |
| `NPM_CONFIG_CAFILE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_CERT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_GLOBALCONFIG` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:145](../run-antigravity.ps1#L145) |
| `NPM_CONFIG_HTTPS_PROXY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_KEY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_NODE_OPTIONS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_PREFIX` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1055](../run-codex.ps1#L1055) |
| `NPM_CONFIG_PROXY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_REGISTRY` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_SCRIPT_SHELL` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NPM_CONFIG_STORE_DIR` | 子程序白名單、引用、設定、shell TOML | 路徑由包內 wrapper 管理；乾淨包只有 Corepack，不下載／實跑額外 Yarn 或 pnpm。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1062](../run-codex.ps1#L1062) |
| `NPM_CONFIG_UPDATE_NOTIFIER` | 引用、設定 | 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:146](../run-antigravity.ps1#L146) |
| `NPM_CONFIG_USERCONFIG` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:144](../run-antigravity.ps1#L144) |
| `NPM_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `NUGET_HTTP_CACHE_PATH` | 動態環境表 | 沒有 NuGet CLI。 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `NUGET_PACKAGES` | 動態環境表 | 沒有 NuGet CLI。 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `NUGET_PLUGINS_CACHE_PATH` | 動態環境表 | 沒有 NuGet CLI。 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `NUMBER_OF_PROCESSORS` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `OPENAI_*` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [run-codex.ps1:1329](../run-codex.ps1#L1329) |
| `OPENAI_API_KEY` | 清空、移除／禁止從宿主繼承、引用、設定 | 本次真 Codex 收合成包內設定並送正確 Bearer 到 loopback；包外設定被忽略，沒用真金鑰。 真 WinPS 逐項移除合成值。 接收／應缺席: antigravity-bat-python。 | [run-codex.ps1:3013](../run-codex.ps1#L3013)；[login-json.ps1:57](../login-json.ps1#L57) |
| `OPENAI_BASE_URL` | 清空、移除／禁止從宿主繼承、引用、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:4029](../run-codex.ps1#L4029)；[run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `OPENAI_ORGANIZATION` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `OPENAI_PROJECT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `OPENSSL_CONF` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/node/corepack.cmd:20](../tool/node/corepack.cmd#L20) |
| `OS` | 子程序白名單、系統白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `PATH` | 子程序白名單、動態環境表、引用、設定 | 真 Google BAT 路徑解析先命中包內 Python；其他工具有各自絕對路徑與包內 PATH。 接收／應缺席: codex-helper、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/bin/portable-python-cli.py:147](../tool/bin/portable-python-cli.py#L147) |
| `PATHEXT` | 子程序白名單、引用、設定 | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:101](../run-antigravity.ps1#L101) |
| `PERL5LIB` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PERL5OPT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PIP_CACHE_DIR` | 子程序白名單、引用、設定、shell TOML | 真包內 pip 顯示合成輸入 cache 路徑；Windows 路徑大小寫正規化比較。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1050](../run-codex.ps1#L1050) |
| `PIP_CERT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PIP_CLIENT_CERT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PIP_CONFIG_FILE` | 子程序白名單、動態環境表、移除／禁止從宿主繼承、引用、設定、shell TOML | 真 WinPS 逐項移除合成值。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/bin/portable-python-cli.py:147](../tool/bin/portable-python-cli.py#L147) |
| `PIP_DISABLE_PIP_VERSION_CHECK` | 引用、設定 | 傳至 pip；未做外部網路更新行為，非安裝結果。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:139](../run-antigravity.ps1#L139) |
| `PIP_EXTRA_INDEX_URL` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PIP_INDEX_URL` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PIP_TRUSTED_HOST` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PLAYWRIGHT_BROWSERS_PATH` | 引用、設定 | 包有直接驗證的 Chrome 絕對路徑；此值另控制 Playwright registry；不是改變 Google Chrome 安裝位置。 接收／應缺席: antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [tool/automation/portable-automation.ps1:233](../tool/automation/portable-automation.ps1#L233) |
| `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD` | 引用、設定 | 註明只影響上游安裝；日常使用釘住包內 Chromium，未打外部下載。 接收／應缺席: antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-antigravity.ps1:117](../run-antigravity.ps1#L117) |
| `PLAYWRIGHT_SKIP_BROWSER_GC` | 引用、設定 | 只在上游瀏覽器 registry 清理作用；日常 Chromium 啟動未測安裝器 GC。 接收／應缺席: browser-direct、browser-codex-proxy、browser-agy-proxy。 | [tool/automation/portable-automation.ps1:234](../tool/automation/portable-automation.ps1#L234) |
| `PNPM_CONFIG_STORE_DIR` | 子程序白名單、引用、設定、shell TOML | 路徑由包內 wrapper 管理；乾淨包只有 Corepack，不下載／實跑額外 Yarn 或 pnpm。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1063](../run-codex.ps1#L1063) |
| `PNPM_HOME` | 子程序白名單、引用、設定、shell TOML | 路徑由包內 wrapper 管理；乾淨包只有 Corepack，不下載／實跑額外 Yarn 或 pnpm。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1060](../run-codex.ps1#L1060) |
| `PNPM_STORE_DIR` | 子程序白名單、引用、設定、shell TOML | 路徑由包內 wrapper 管理；乾淨包只有 Corepack，不下載／實跑額外 Yarn 或 pnpm。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1061](../run-codex.ps1#L1061) |
| `PORTABLE_PS7_ENGINE` | 引用、設定 | 使用者明確啟動、已裝穩定 PowerShell 7 的條件入口，乾淨包不附 PS7。 | [tool/automation/start-powershell7.ps1:120](../tool/automation/start-powershell7.ps1#L120) |
| `PORTABLE_PS7_MODULES` | 引用、設定 | 須明確啟動已安裝 PS7；合理的包內模組路徑。 | [tool/automation/start-powershell7.ps1:121](../tool/automation/start-powershell7.ps1#L121) |
| `PORTABLE_PS7_TASK` | 引用、設定 | 須明確 PS7 任務入口，非通用外部覆寫。 | [tool/automation/start-powershell7.ps1:122](../tool/automation/start-powershell7.ps1#L122) |
| `POWERSHELL_TELEMETRY_OPTOUT` | 子程序白名單、引用、設定、shell TOML | WinPS 5.1 到達不等於 PS7 或系統遙測實效。 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:44](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L44) |
| `PRINT_VERSION` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/node/nodevars.bat:10](../tool/node/nodevars.bat#L10) |
| `PROCESSOR_ARCHITECTURE` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `PROCESSOR_IDENTIFIER` | 子程序白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330) |
| `PROGRAMDATA` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:38](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L38) |
| `PS_EXECUTIONPOLICYPREFERENCE` | 移除／禁止從宿主繼承 | 來源已定位；未有獨立實效證據。 | [tool/antigravity/menu.py:1027](../tool/antigravity/menu.py#L1027) |
| `PSEXECUTIONPOLICYPREFERENCE` | 系統白名單、引用 | 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `PSMODULEANALYSISCACHEPATH` | 子程序白名單、系統白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `PSMODULEPATH` | 子程序白名單、系統白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `PUBLIC` | 引用、設定 | 接收／應缺席: browser-direct、browser-codex-proxy、browser-agy-proxy。 | [tool/automation/portable-automation.ps1:244](../tool/automation/portable-automation.ps1#L244) |
| `PYINSTALLER_CONFIG_DIR` | 動態環境表 | 影響選配 PyInstaller；通常啟動不用它。 接收／應缺席: antigravity-bat-python。 | Windows child receipt |
| `PYPI_TOKEN` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONBREAKPOINT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONDONTWRITEBYTECODE` | 子程序白名單、清空、動態環境表、引用、設定、shell TOML | 真包內 CPython，移除環境值／放回的實際 flags 對照；受 -B 另行控制。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:1072](../login-json.ps1#L1072) |
| `PYTHONHOME` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONINSPECT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONNOUSERSITE` | 子程序白名單、動態環境表、引用、設定、shell TOML | 真包內 CPython，移除環境值／放回的實際 flags 對照；-I 可另行強制。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/bin/portable-python-cli.py:147](../tool/bin/portable-python-cli.py#L147) |
| `PYTHONPATH` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONPYCACHEPREFIX` | 子程序白名單、引用、設定、shell TOML | 只影響允許寫 bytecode 的流程；使用 -B / PYTHONDONTWRITEBYTECODE 時沒有寫入。 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1082](../run-codex.ps1#L1082) |
| `PYTHONSTARTUP` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `PYTHONUSERBASE` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1051](../run-codex.ps1#L1051) |
| `PYTHONUTF8` | 引用、設定 | 真包內 CPython，移除環境值／放回的真 flags 對照；不拿它當原生 agy TUI 重影修復。 接收／應缺席: antigravity-bat-python。 | [run-antigravity.ps1:143](../run-antigravity.ps1#L143) |
| `PYTHONWARNINGS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `REQUESTS_CA_BUNDLE` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `ROLLOUT_PATH` | 設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/codex-repair-resume.py:209](../tool/codex-repair-resume.py#L209) |
| `RUBYLIB` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `RUBYOPT` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `RUSTC_WORKSPACE_WRAPPER` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `RUSTC_WRAPPER` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `RUSTFLAGS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `SETUPTOOLS_USE_DISTUTILS` | 引用、設定 | 清理器用固定 Python -I -B -S 且不匯入 setuptools；正常清理沒有獨立消費，不把此項當清理成功條件。 | [清理缓存.ps1:72](../%E6%B8%85%E7%90%86%E7%BC%93%E5%AD%98.ps1#L72) |
| `SSH_AGENT_PID` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `SSH_ASKPASS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `SSH_AUTH_SOCK` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `SSL_CERT_DIR` | 移除／禁止從宿主繼承、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[tool/node/corepack.cmd:22](../tool/node/corepack.cmd#L22) |
| `SSL_CERT_FILE` | 移除／禁止從宿主繼承、設定 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294)；[tool/node/corepack.cmd:21](../tool/node/corepack.cmd#L21) |
| `SYSTEMDRIVE` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `SYSTEMROOT` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `TEMP` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:40](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L40) |
| `TERM` | 動態環境表、系統白名單 | 接收／應缺席: antigravity-bat-python。 | [tool/antigravity/menu.py:1267](../tool/antigravity/menu.py#L1267)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `TERM_PROGRAM` | 系統白名單 | Windows/終端基準，不當作包設定實效。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `TESSDATA_PREFIX` | 設定 | 真包內 Tesseract 在空路徑及鎖定模型路徑的語言清單不同；正式 OCR 同時用 --tessdata-dir 固定，不是開放覆寫欄。 | [tool/automation/course/ocr-local.js:130](../tool/automation/course/ocr-local.js#L130) |
| `TMP` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:41](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L41) |
| `TMPDIR` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[Version_History/AI_API_Get_Models_Cherry_Rules.bat:42](../Version_History/AI_API_Get_Models_Cherry_Rules.bat#L42) |
| `TWINE_PASSWORD` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `USERNAME` | 子程序白名單、系統白名單 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `USERPROFILE` | 子程序白名單、動態環境表、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、agy-no-proxy、agy-configured-proxy、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[tool/antigravity/menu.py:1032](../tool/antigravity/menu.py#L1032) |
| `UV_CACHE_DIR` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:126](../%E5%90%AF%E5%8A%A8AI.bat#L126) |
| `UV_DEFAULT_INDEX` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_EXTRA_INDEX_URL` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_FIND_LINKS` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_INDEX` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_INDEX_URL` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_NO_INDEX` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `UV_PYTHON_INSTALL_DIR` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:127](../%E5%90%AF%E5%8A%A8AI.bat#L127) |
| `UV_TOOL_BIN_DIR` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:129](../%E5%90%AF%E5%8A%A8AI.bat#L129) |
| `UV_TOOL_DIR` | 設定 | 乾淨包沒有對應 Go/uv 工具；正常啟動清除此舊值，不回退到宿主。 | [启动AI.bat:128](../%E5%90%AF%E5%8A%A8AI.bat#L128) |
| `VERSION` | 引用、設定 | 入口或子程序內部工作資料，不是使用者配置。 | [tool/node/nodevars.bat:11](../tool/node/nodevars.bat#L11) |
| `VIRTUAL_ENV` | 移除／禁止從宿主繼承 | 真 WinPS 逐項移除合成值。 | [run-codex.ps1:1294](../run-codex.ps1#L1294) |
| `WINDIR` | 子程序白名單、系統白名單、引用、設定 | Windows/終端基準，不當作包設定實效。 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `WT_SESSION` | 系統白名單 | Windows/終端基準，不當作包設定實效。 | [run-antigravity.ps1:91](../run-antigravity.ps1#L91) |
| `XDG_CACHE_HOME` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:329](../login-json.ps1#L329) |
| `XDG_CONFIG_HOME` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:330](../login-json.ps1#L330) |
| `XDG_DATA_HOME` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:331](../login-json.ps1#L331) |
| `XDG_STATE_HOME` | 子程序白名單、引用、設定、shell TOML | 接收／應缺席: codex-helper、antigravity-bat-python、browser-direct、browser-codex-proxy、browser-agy-proxy。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[login-json.ps1:332](../login-json.ps1#L332) |
| `YARN_CACHE_FOLDER` | 子程序白名單、引用、設定、shell TOML | 路徑由包內 wrapper 管理；乾淨包只有 Corepack，不下載／實跑額外 Yarn 或 pnpm。 接收／應缺席: codex-helper。 | [run-codex.ps1:1330](../run-codex.ps1#L1330)；[run-codex.ps1:1059](../run-codex.ps1#L1059) |
| `自訂 header 的變數名` | env.local 可設、子程序白名單 | 真 Windows 子程序與真 Codex HTTP 皆驗過由明列 header 映射取包內合成值，不取同名宿主值；不允許任意環境跨界傳遞。 | [run-codex.ps1:2459](../run-codex.ps1#L2459) |
