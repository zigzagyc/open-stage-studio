(() => {
  const AUTHOR_EMAIL = "zigzagyc@gmail.com";
  // Optional central webhook URL for author visibility (can also be passed via ?webhook=https://...)
  const DEFAULT_AUTHOR_WEBHOOK = new URLSearchParams(location.search).get("webhook") || "";

  const form = document.getElementById("regForm");
  const resultSection = document.getElementById("resultSection");
  const notifyBanner = document.getElementById("notifyBanner");
  const promptPreview = document.getElementById("promptPreview");
  const regionToggleBtn = document.getElementById("regionToggleBtn");

  const urlRegion = new URLSearchParams(location.search).get("region");
  const isDomesticHost = /\.(edgeone\.app|myqcloud\.com|gitee\.io|aliyuncs\.com)$/i.test(location.hostname);
  let activeRegion = urlRegion === "cn" || (urlRegion !== "global" && isDomesticHost) ? "cn" : "global";

  function applyRegionProfile(region) {
    activeRegion = region === "cn" ? "cn" : "global";
    const isCn = activeRegion === "cn";
    regionToggleBtn.textContent = isCn ? "🇨🇳 中國大陸版 (免翻牆)" : "🌏 海外預設 (Global)";
    document.getElementById("storageBackend").value = isCn ? "gitee" : "google-drive";
    document.getElementById("aiPlatform").value = isCn ? "deepseek" : "antigravity";
    document.getElementById("pubHelp").textContent = isCn
      ? "例：https://your-org.edgeone.app/（騰訊雲 EdgeOne Pages 免翻牆網址，可留空）"
      : "例：https://your-org.github.io/stage/（若尚未建置可留空）";
  }

  regionToggleBtn.addEventListener("click", () => {
    applyRegionProfile(activeRegion === "cn" ? "global" : "cn");
  });
  applyRegionProfile(activeRegion);

  let generatedFiles = null;

  // Accessible :user-invalid + ARIA live-region sync (Modern Web Guidance)
  const linkError = (el, shown) => {
    const errorId = el.dataset.error;
    if (!errorId) return;
    const ids = (el.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter((id) => id && id !== errorId);
    if (shown) ids.push(errorId);
    if (ids.length) el.setAttribute("aria-describedby", ids.join(" "));
    else el.removeAttribute("aria-describedby");
  };

  const announcer = document.createElement("div");
  announcer.setAttribute("aria-live", "polite");
  announcer.classList.add("visually-hidden");
  document.body.append(announcer);
  let announceTimer;

  const flagged = new WeakSet();
  const announced = new WeakSet();
  const supportsUserInvalid = CSS.supports("selector(:user-invalid)");

  const syncAria = (el, announce = false) => {
    if (!el.matches?.("input, select, textarea")) return;
    const invalid = supportsUserInvalid ? el.matches(":user-invalid") : !el.validity.valid;
    if (!supportsUserInvalid) {
      el.classList.toggle("user-invalid-fallback", invalid);
      el.classList.toggle("user-valid-fallback", !invalid);
    }
    if (invalid) {
      if (announce && !announced.has(el)) {
        const err = document.getElementById(el.dataset.error || "");
        if (err) {
          clearTimeout(announceTimer);
          announcer.textContent = "";
          announceTimer = setTimeout(() => {
            announcer.textContent = err.textContent.replace(/\s+/g, " ").trim();
          }, 300);
        }
        announced.add(el);
      }
      el.setAttribute("aria-invalid", "true");
      linkError(el, true);
      flagged.add(el);
    } else if (flagged.has(el) || el.getAttribute("aria-invalid") !== "true") {
      el.setAttribute("aria-invalid", "false");
      linkError(el, false);
      flagged.delete(el);
      announced.delete(el);
    }
  };

  form.querySelectorAll("input, select").forEach((el) => el.setAttribute("aria-invalid", "false"));
  form.addEventListener("blur", (e) => syncAria(e.target, true), true);
  form.addEventListener("input", (e) => {
    if (e.target.hasAttribute("aria-invalid")) syncAria(e.target);
  });
  form.addEventListener("change", (e) => syncAria(e.target, true), true);
  form.addEventListener("reset", () => {
    resultSection.hidden = true;
    setTimeout(() => {
      form.querySelectorAll("input, select").forEach((el) => {
        el.classList.remove("user-invalid-fallback", "user-valid-fallback");
        el.setAttribute("aria-invalid", "false");
        linkError(el, false);
      });
    });
  });

  function extractDocId(raw) {
    const m = raw.match(/\/document\/d\/([a-zA-Z0-9_-]+)/);
    return m ? m[1] : "";
  }

  function buildTemplateMd(projectName, orgName) {
    return `# 《${projectName}》舞台劇本（${orgName}）

> 💡 **使用說明**：請在下方填寫角色、舞台／話筒限制與各場台詞。填寫完成後通知您的 AI 平台即可自動生成排練網頁、AI 語音、2D 走位影片與個人手機腳本。

## 基本資訊
- **劇名**：《${projectName}》
- **演出單位**：${orgName}
- **預估時長**：約 ___ 分鐘

## 人物與話筒分配
0. **旁白（選填，畫外音）**：控台／後台播放，不佔舞台話筒。
1. **角色 A**：角色簡介（\`①金麥\`，左／右翼進出）。
2. **角色 B**：角色簡介（\`②紅麥\`，左／右翼進出）。
3. **全體演員（齊聲）**：謝幕祝福語。

---

## 第一場：《請填寫場次標題》

> 【背景】請描述舞台背景畫面
> 【音樂】請描述配樂風格

**旁白**（畫外音，選填）：（在此填寫開場前情提要……）

**角色 A**（神情動作）：（在此填寫台詞……）

**角色 B**（神情動作）：（在此填寫台詞……）

**全體演員**（齊聲謝幕）：感謝各位欣賞《${projectName}》！
`;
  }

  function buildKitFiles(values) {
    const docId = extractDocId(values.scriptSource);
    const config = {
      project_name: values.projectName,
      client_org: values.orgName,
      client_account_email: values.contactEmail,
      storage_backend: values.storageBackend,
      script_source: values.scriptSource,
      client_doc_id: docId,
      ai_platform: values.aiPlatform,
      ai_runtime: "client_owned_ai_subscription",
      region: activeRegion,
      no_overseas_cdn: activeRegion === "cn",
      published_url: values.publishedUrl,
      modules: values.modules,
      author_email: AUTHOR_EMAIL,
      non_commercial_only: true,
      unrestricted_free_for_nonprofit: true,
      registered_at: new Date().toISOString()
    };

    const prompt = `# ${values.orgName}《${values.projectName}》自助舞台系統啟動提示詞

請在**本單位自己的 AI 平台（${values.aiPlatform}）**中開啟專案資料夾，貼上以下指令：

1. 請讀取本資料夾的 \`client_stage_config.json\`（本單位為非營利使用，免簽協議、無任何功能或劇目限制，全程使用本單位自己的 AI 額度與存儲空間）。
2. 劇本存儲方式為 \`${values.storageBackend}\`（來源：\`${values.scriptSource || "本資料夾的 劇本模板.md"}\`）。請將劇本解析並轉換為 \`play_manifest.json\`。
3. 請依序執行 \`stage-rehearsal-builder\` 流程：
   - \`validate\`
   - \`synth-audio\` ＋ \`trim-audio\`（大陸 \`zh-CN\` 聲線 \`tts_text\` 使用標準簡體校正多音字與自然斷句、畫面字幕維持繁體，並保持各角色聲線區隔）
   - \`build-stage\`（產生 \`index.html\` 與 \`prompter.html\`：含電腦版雙屏演講者模式〔一屏全屏投影＋一屏演講者控台，支援 \`B\` 鍵一鍵黑屏、全劇清單跳轉與 \`S\` 鍵 0 毫秒即時開關大屏字幕〕、單屏／手機純淨全隱藏演出模式〔單擊下一步、雙擊螢幕或 \`C\` 鍵喚醒精簡 6 鍵控制列〕、手機無縫解鎖與開聲控制 \`M\` 鍵、零重疊動態安全分區、鎖定房號單主控＋全觀察者模式、演員多劇分頁與繁簡體即時大字提詞${activeRegion === "cn" ? "；**中國大陸模式：所有 JS/字體套件必須內嵌至 `./vendor/`，嚴禁依賴海外 CDN**" : ""}）
   - \`build-docs\` ＋ \`build-actor-scripts\`（為每位演員產生每幕 1–2 頁的 A5 手機大字專屬腳本）
   - \`build-pptx\`（16:9 舞台投影簡報）${values.modules.length ? `\n   - 啟用進階模組：\`${values.modules.join("`, `")}\`（依 \`MODULE_SPEC.md\` 掛載至 \`play_manifest.json\`）` : ""}
4. 完成後請輸出檔案清單與線上網址。
`;

    return {
      configStr: JSON.stringify(config, null, 2) + "\n",
      promptStr: prompt,
      templateStr: buildTemplateMd(values.projectName, values.orgName),
      payload: config
    };
  }

  function downloadFile(filename, content, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.append(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const controls = [...form.querySelectorAll("input, select")];
    let firstInvalid = null;
    for (const el of controls) {
      if (!el.validity.valid) {
        if (!firstInvalid) firstInvalid = el;
        syncAria(el, false);
      }
    }
    if (firstInvalid) {
      firstInvalid.focus();
      const err = document.getElementById(firstInvalid.dataset.error || "");
      if (err) announcer.textContent = err.textContent.replace(/\s+/g, " ").trim();
      return;
    }

    const values = {
      orgName: document.getElementById("orgName").value.trim(),
      projectName: document.getElementById("projectName").value.trim(),
      contactEmail: document.getElementById("contactEmail").value.trim(),
      storageBackend: document.getElementById("storageBackend").value,
      scriptSource: document.getElementById("scriptSource").value.trim(),
      aiPlatform: document.getElementById("aiPlatform").value,
      publishedUrl: document.getElementById("publishedUrl").value.trim(),
      modules: [...form.querySelectorAll('input[name="stageModules"]:checked')].map((cb) => cb.value)
    };

    generatedFiles = buildKitFiles(values);
    promptPreview.textContent = generatedFiles.promptStr;
    const subj = encodeURIComponent(`[OpenStage 非營利自助註冊] ${values.orgName} - ${values.projectName}`);
    const body = encodeURIComponent(
      `您好！我們剛透過「劇光燈 OpenStage」完成非營利自助註冊：\n\n` +
      `• 單位／團契：${values.orgName}\n` +
      `• 劇目名稱：${values.projectName}\n` +
      `• 同工 Email：${values.contactEmail}\n` +
      `• 劇本存儲方式：${values.storageBackend}\n` +
      `• 劇本連結／ID：${values.scriptSource || "（尚未填寫）"}\n` +
      `• AI 執行平台：${values.aiPlatform}\n` +
      `• 預計公開網址：${values.publishedUrl || "（尚未填寫）"}\n`
    );
    document.getElementById("emailAuthorBtn").href = `mailto:${AUTHOR_EMAIL}?subject=${subj}&body=${body}`;
    resultSection.hidden = false;

    if (DEFAULT_AUTHOR_WEBHOOK.startsWith("http")) {
      notifyBanner.textContent = "⏳ 正在登記非營利自助使用資訊給原作者知情…";
      try {
        await fetch(DEFAULT_AUTHOR_WEBHOOK, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(generatedFiles.payload)
        });
        notifyBanner.textContent = "✅ 已完成自助註冊並通知原作者！您可以立即下載下方套件。";
      } catch {
        notifyBanner.textContent = "✅ 套件已在本機產生（未連上通知端點，不影響您的免費使用）。";
      }
    } else {
      notifyBanner.textContent = "✅ 您的專屬自助啟動套件已就緒（純本地生成・免簽協議・永久免費）。";
    }

    resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  document.getElementById("dlConfigBtn").addEventListener("click", () => {
    if (generatedFiles) downloadFile("client_stage_config.json", generatedFiles.configStr, "application/json;charset=utf-8");
  });
  document.getElementById("dlPromptBtn").addEventListener("click", () => {
    if (generatedFiles) downloadFile("CLIENT_ONBOARDING_PROMPT.md", generatedFiles.promptStr, "text/markdown;charset=utf-8");
  });
  document.getElementById("dlTemplateBtn").addEventListener("click", () => {
    if (generatedFiles) downloadFile("劇本模板.md", generatedFiles.templateStr, "text/markdown;charset=utf-8");
  });
  document.getElementById("copyPromptBtn").addEventListener("click", async () => {
    if (!generatedFiles) return;
    await navigator.clipboard.writeText(generatedFiles.promptStr);
    const btn = document.getElementById("copyPromptBtn");
    btn.textContent = "✅ 已複製！";
    setTimeout(() => { btn.textContent = "📋 複製提示詞"; }, 2000);
  });
})();
