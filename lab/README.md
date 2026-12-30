# 🧪 OpenStage Lab（實驗室測試功能目錄）

> **注意**：本目錄為開發與測試用實驗室原型，尚未部署至正式演出環境。

## 包含項目
- `prompter_server.py` + `test_console.html`：全員密碼保護、觀察者唯讀與獨立多語翻譯、單機自我練習模式、硬體長條屏預設關閉（`--enable-hardware-prompter`）。
- `antigravity_control.py`：Antigravity 旁路控制會話（`0600` Unix Socket），需驗證相符的 Google 帳號方可輪換密碼或撤銷主控權。
- `template_translator.py`：多語劇本模板解析與翻譯（繁／簡／EN／ES／JA／KO）。
- `props_stagehand.py` + `modules_lab.html`（`/modules`）：道具擺放位置圖、零跨翼／零瞬移驗證、場務提前 2 句預警，以及合唱 SATB ＋ 樂隊 Click 節拍訓練器。
- `dance_pose_lab.html`（`/dance-lab`）：**🧪 測試功能** — 瀏覽器端 MediaPipe Pose 雙骨骼比對＋紅綠問題 Highlight 播放器。
- `pi_bar_renderer.py` + `bar_display_sim.html`：樹莓派長條屏原生渲染器與 `1920×515` 模擬器（預設停用）。

## 本地測試
```bash
python3 test_modules.py
python3 test_cue_api.py
python3 prompter_server.py
```
