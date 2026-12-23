# AI Portable｜Windows x64 個人測試版

## 先開始

1. 關閉舊版，以 Windows x64、Windows PowerShell 5.1 將整份 ZIP 解壓到一個**新的本機 NTFS 資料夾**。不要在壓縮檔內執行，也不要覆蓋舊版、從網路磁碟啟動或混入舊程式檔。
2. 執行 `启动AI.bat`，按 1 使用 Codex 0.180.0，按 2 使用 Antigravity CLI 1.6.3。再次執行同一入口可開另一個 AI；每個 AI 各限一個實例，請避免同時修改同一個檔案。
3. 工作資料放在 `work`。Codex 狀態在 `home` 與 `sqlite`；Google 狀態在 `antigravity/home`。兩者共用 `home/skills`、工具與自動化瀏覽器。瀏覽器被占用時，等該次瀏覽器工作完成再用。10 份專案技能與適用範圍見 [SKILLS.md](SKILLS.md)。

## 登入與移機

- Antigravity 首次先按 G 儲存設定，可按 D 一次儲存全部預設。之後按 2 使用已存設定；無效或未儲存會請你回到 G。登入另外檢查，缺官方登入才引導手動授權。
- Codex 的 API 與 JSON 匯入模式沿用設定檔的模型。官方帳號及裝置碼可選擇同一設定，或從內建目錄選模型及該型號支援的思考檔位；目錄缺資訊時交由 Codex 自己決定。

- 從入口選擇官方帳號登入，將終端完整網址複製到自己選的瀏覽器，依提示完成授權。Codex 也保留 API、既有 JSON 及手動備用裝置碼；Google 僅支援官方帳號。請勿分享授權網址、授權碼或帳號檔案。
- 兩個主程式、Chrome for Testing 158.0.8127.88 和執行工具已在包內，首次使用不需另載元件；帳號登入及線上模型仍需網路。包內瀏覽器供自動化工作使用，並非授權入口。直接操作官方原生程式，含原生介面中途再次認證，仍可能叫出系統瀏覽器；可退出後從統一入口重新登入。
- 換電腦時先關閉兩個程式，保留舊包至確認新環境正常。要沿用工作檔，請只複製 `work` 中需要的檔案。自行新增的技能可逐項複製到 `home/skills`，同名先比對，不要整包覆蓋。請勿把個人資料夾或設定檔上傳至公開位置；跨機授權可能須重新登入。

## 檢查與維護

- `检查隔离.bat` 可檢查環境；`启动AI.bat --antigravity --antigravity-check` 檢查 Google 環境，不執行技能同步。檢查只核對固定的登入檔路徑類型，不讀取登入內容；暫存與日誌僅統計頂層項目，不代表包外寫入。
- 確認兩個 AI 已退出，再執行 `清理缓存.bat`。工作區、外掛與技能可各自選擇，預設保留。選清理時恢復發佈內容。其餘新增資料（含工作階段、暫存和日誌）會被移除，保留登入所需檔與所有 PS1。仔細核對預覽後才輸入 `RESET`；若不能還原，請改用全新解壓的同版包。
- 查詢模型的 `Version_History/AI_API_Get_Models_Cherry_Rules.bat` 必須留在原路徑；清理後仍可使用。
- 不更動系統層級執行原則；Windows 自身、網頁授權、原生程式與第三方工具的寫入不等於包內管理目錄。真實帳號、乾淨標準權限 Windows 電腦、跨機搬移與原生 ADB 仍待實機驗收。部分 PDF 功能依賴系統 Microsoft Visual C++ 執行階段（MSVCP140），未另外複製系統 DLL。
- 本包只供擁有使用權者依各元件條款個人測試；非公開再散布版。官方程式、第三方依賴及其授權聲明保留原狀。CLI 及工具版本見 `cores`、`tool/cli-versions.json`；Python 授權及來源見各套件及 `tool/optional-python-manifest.json`。

## 本版追加的設定

Google 進入 G → 4 → U，可依序選擇沿用官方設定、只顯示上下文、全部指標、全部指標並減少工具輸出與動畫、隱藏指標。全部指標包括上下文、模型額度及重置時間，實際顯示依帳號而定。只影響互動會話，T 仍可獨立選擇全螢幕緩衝。

Codex 可在根目錄 env.local.ps1 逐行寫入，例如 `$env:CODEX_TUI_ANIMATIONS = "false"`。新選項預設留空，依模型、服務商與原生客戶端決定效果。

| 選項 | 可用值 |
|---|---|
| CODEX_WEB_SEARCH | disabled、cached、indexed、live。控制內建搜尋，不能代替網路隔離。完整權限下 cached 可能提升為 live。 |
| CODEX_VERBOSITY | low、medium、high。部分模型忽略或拒絕。 |
| CODEX_REASONING_SUMMARY | auto、concise、detailed、none。控制模型提供的摘要。 |
| CODEX_AUTO_COMPACT_LIMIT | 正整數 token，不超過手動設定的上下文長度。 |
| CODEX_MAX_AGENT_THREADS | 正整數，限制同一會話同時開啟的子代理執行緒。 |
| CODEX_USE_MEMORIES | true、false。控制使用記憶的提示，不刪除或停用記憶寫入。 |
| CODEX_IMAGE_STORAGE | codex_home、workspace。只決定原生生圖工具的儲存位置。 |
| CODEX_TUI_ANIMATIONS | true、false。 |
| CODEX_TUI_COPY_ON_SELECT | auto、always、never。 |

常用預設把 CODEX_APPROVALS_REVIEWER 固定為 user，保留人工審批。該值只能在 env.ps1 預設調整，留空沿用官方行為。auto_review 僅可選用內建官方連線，須關閉便攜 HTTP 替代模式，實際可用性受帳號與管理政策限制。YOLO 仍採 never，不寫入審批人。啟動器不接受命令列覆寫審批人或服務級別。
