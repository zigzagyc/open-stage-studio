# 劇光燈 OpenStage｜中國大陸免費託管指南（騰訊雲 EdgeOne Pages）

> **注意**：Gitee Pages 個人免費版已停止對外服務；目前最接近 GitHub Pages、且在中國大陸與微信內均可高速打開的免費方案為 **騰訊雲 EdgeOne Pages**。

---

## 一、為什麼選擇騰訊雲 EdgeOne Pages？
1. **一鍵自動同步**：可直接綁定 `zigzagyc/open-stage-studio`（或劇目倉庫），每次 `git push` 自動更新，也支援直接拖曳整個靜態資料夾／ZIP 上傳。
2. **國內高速 CDN ＋ 免費 HTTPS**：無需自備伺服器，手機端與微信內開啟流暢。
3. **免費額度充足**：提供免費基礎流量與邊緣函數（Edge Functions）額度，未來也可直接承接 OpenStage 的 Webhook 報備。
4. **雙站零分裂**：`stage-self-register` 本身無任何海外 CDN 依賴，同一份源碼同時部署到 GitHub Pages（海外）與 EdgeOne Pages（國內）。

---

## 二、將「劇光燈自助註冊台」部署到 EdgeOne Pages（3 步驟）

1. **登入騰訊雲 EdgeOne 控制台** → 進入 **Pages** → 點擊 **「建立專案（Create Project）」**。
2. **選擇來源**：
   - **方式 A（Git 自動部署）**：授權並選擇倉庫 `zigzagyc/open-stage-studio`（或您自己的 Fork / Gitee 鏡像），構建命令留空，輸出目錄填 `.`（根目錄）。
   - **方式 B（免 Git 直接上傳）**：將 `/Users/yuechengzhang/Projects/creativity/stage-self-register` 打包為 ZIP（含 `index.html`、`app.js`、`styles.css`）直接拖曳上傳。
3. **取得網址**：部署完成後即可獲得免費 HTTPS 網址（若需綁定自己的中國大陸獨立域名，依工信部規範完成域名 ICP 備案即可）。

---

## 三、各劇目（`prompter.html`）全中國化／無海外 CDN 檢查清單

`stage-self-register` 已完全無海外依賴；若要將各劇目的 **`prompter.html`** 同步部署到國內供現場零翻牆使用，建議檢查以下 3 項：

- [ ] **本機內嵌 JS 套件**：將 `prompter.html` 中的 `unpkg.com/peerjs` 與 `cdn.jsdelivr.net/npm/opencc-js` 下載至同目錄 `vendor/` 並改為相對路徑引用（`./vendor/opencc-js.full.js`、`./vendor/peerjs.min.js`）。
- [ ] **不依賴海外 PeerJS 信令**：在國內教會／劇團現場，優先使用 **單機自我練習模式**（已內建，零網路依賴）或內網 WebSocket 提詞伺服器（`prompter_server.py`）。
- [ ] **旁路密碼認證模式**：國內部署使用本機 `0600` 密鑰檔案（`.control_secret`）或國內帳號驗證，不呼叫 `oauth2.googleapis.com`。
