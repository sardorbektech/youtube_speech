const BACKEND_URL = "http://127.0.0.1:8000";

document.addEventListener("DOMContentLoaded", async () => {
  const dubToggle = document.getElementById("dub-toggle");
  const toggleDesc = document.getElementById("toggle-desc");
  const voiceSelect = document.getElementById("voice-select");

  const dubVolumeSlider = document.getElementById("dub-volume-slider");
  const dubVolumeVal = document.getElementById("dub-volume-val");
  const subtitlesToggle = document.getElementById("subtitles-toggle");

  const modelSelect = document.getElementById("model-select");
  const customModelBox = document.getElementById("custom-model-box");
  const customModelInput = document.getElementById("custom-model-input");

  const sourceBadge = document.getElementById("source-badge");
  const sourceName = document.getElementById("source-name");
  const statAiCount = document.getElementById("stat-ai-count");
  const statGoogleCount = document.getElementById("stat-google-count");
  const modelWarningBox = document.getElementById("model-warning-box");

  const statusDot = document.getElementById("server-status-dot");
  const serverWarning = document.getElementById("server-warning");
  const processStatus = document.getElementById("process-status");
  const videoInfo = document.getElementById("video-info");
  const refreshBtn = document.getElementById("refresh-btn");

  const diagnosticsToggle = document.getElementById("diagnostics-toggle");
  const diagnosticsContent = document.getElementById("diagnostics-content");
  const diagnosticsArrow = document.getElementById("diagnostics-arrow");
  const diagnosticsLogBox = document.getElementById("diagnostics-log-box");
  const copyLogsBtn = document.getElementById("copy-logs-btn");
  const clearLogsBtn = document.getElementById("clear-logs-btn");

  // 1. Saqlangan sozlamalarni yuklash
  const settings = await chrome.storage.local.get({
    dubEnabled: false,
    voice: "uz-UZ-SardorNeural",
    dubVolume: 100,
    showSubtitles: false,
    translationEngine: "google",
    openrouterModel: "google",
    customModelName: ""
  });

  dubToggle.checked = settings.dubEnabled;
  toggleDesc.textContent = settings.dubEnabled ? "Faol (Yoqilgan)" : "O'chirilgan";
  voiceSelect.value = settings.voice || "uz-UZ-SardorNeural";
  dubVolumeSlider.value = settings.dubVolume !== undefined ? settings.dubVolume : 100;
  dubVolumeVal.textContent = `${dubVolumeSlider.value}%`;
  subtitlesToggle.checked = settings.showSubtitles || false;
  customModelInput.value = settings.customModelName || "";

  voiceSelect.addEventListener("change", () => {
    sendSettingsToTab();
  });

  // Model tanlash holati (Standart: "google")
  let savedModel = settings.openrouterModel || "google";
  if (savedModel.includes("nllb") || savedModel.includes("ovozify")) {
    savedModel = "hf:OvozifyLabs/nllb-200-uz-en-v1";
  }

  const knownModels = [
    "google",
    "hf:OvozifyLabs/nllb-200-uz-en-v1",
    "openrouter/free",
    "minimax/minimax-m3:free"
  ];

  if (knownModels.includes(savedModel)) {
    modelSelect.value = savedModel;
    customModelBox.classList.add("hidden");
  } else if (savedModel && savedModel !== "google") {
    modelSelect.value = "custom";
    customModelInput.value = savedModel;
    customModelBox.classList.remove("hidden");
  } else {
    modelSelect.value = "google";
  }

  modelSelect.addEventListener("change", () => {
    if (modelSelect.value === "custom") {
      customModelBox.classList.remove("hidden");
      customModelInput.focus();
    } else {
      customModelBox.classList.add("hidden");
    }
    modelWarningBox.classList.add("hidden");
    updateSourceDisplay();
    sendSettingsToTab();
  });

  function getEffectiveEngine() {
    const val = modelSelect.value;
    if (val.startsWith("hf:") || val === "huggingface") return "huggingface";
    if (val === "google") return "google";
    if (val === "custom") {
      const cVal = customModelInput.value.trim().toLowerCase();
      if (cVal.startsWith("hf:") || cVal.includes("nllb") || cVal.includes("ovozify")) {
        return "huggingface";
      }
    }
    return "openrouter";
  }

  function getEffectiveModel() {
    if (modelSelect.value.startsWith("hf:")) {
      return modelSelect.value.substring(3);
    }
    if (modelSelect.value === "custom") {
      const cVal = customModelInput.value.trim();
      return cVal.startsWith("hf:") ? cVal.substring(3) : (cVal || "openrouter/free");
    }
    return modelSelect.value;
  }

  function updateSourceDisplay(engine = null, model = null, aiCount = null, googleCount = null, isPending = false, targetModel = null) {
    if (isPending) {
      sourceBadge.className = "source-badge pending";
      const targetName = targetModel ? (targetModel.includes('/') ? targetModel.split('/')[1] : targetModel) : "AI";
      sourceName.textContent = `⚡ Google (0.8s) ➔ ⏳ ${targetName}...`;
      sourceBadge.title = "Ovoz Google orqali darhol boshlandi, fonida tanlangan AI modeli tarjima qilmoqda";
    } else {
      const effEngine = engine || getEffectiveEngine();
      const effModel = model || getEffectiveModel();

      if (effEngine === "huggingface") {
        sourceBadge.className = "source-badge ai";
        const shortName = effModel.includes('/') ? effModel.split('/')[1] : effModel;
        sourceName.textContent = `🤗 HF (${shortName})`;
        sourceBadge.title = `Hugging Face modeli: ${effModel}`;
      } else if (effEngine === "openrouter") {
        sourceBadge.className = "source-badge ai";
        const shortName = effModel.includes('/') ? effModel.split('/')[1] : effModel;
        sourceName.textContent = `🤖 AI (${shortName})`;
        sourceBadge.title = "Matn OpenRouter AI orqali mazmuniy tarjima qilinadi";
      } else {
        sourceBadge.className = "source-badge google";
        sourceName.textContent = "🌐 Google Translate";
        sourceBadge.title = "Google Translate (Semantik) 0.2s tezlikda ishlaydi";
      }
    }

    if (aiCount !== null && statAiCount) {
      statAiCount.textContent = aiCount;
    }
    if (googleCount !== null && statGoogleCount) {
      statGoogleCount.textContent = googleCount;
    }
  }

  // 2. Server holatini tekshirish
  async function checkServer() {
    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 3500);
      const res = await fetch(`${BACKEND_URL}/api/status`, {
        cache: "no-store",
        signal: controller.signal
      });
      clearTimeout(timeoutId);

      if (res.ok) {
        statusDot.className = "status-dot online";
        statusDot.title = "Server faol (127.0.0.1:8000)";
        serverWarning.classList.add("hidden");
        return true;
      }
    } catch (e) {}

    statusDot.className = "status-dot offline";
    statusDot.title = "Serverga ulanmadi (run_backend.bat ishga tushiring)";
    serverWarning.classList.remove("hidden");
    return false;
  }

  // 3. Faol YouTube sahifasini tekshirish
  async function checkActiveTab() {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.url) {
        videoInfo.textContent = "Sahifa ochilmagan";
        processStatus.textContent = "Kutilmoqda";
        return;
      }

      if (!tab.url.includes("youtube.com/watch")) {
        videoInfo.textContent = "YouTube video sahifasi emas";
        processStatus.textContent = "Videoni oching";
        return;
      }

      const urlObj = new URL(tab.url);
      const videoId = urlObj.searchParams.get("v");
      if (videoId) {
        videoInfo.textContent = `Video ID: ${videoId}`;
      }

      chrome.tabs.sendMessage(tab.id, { action: "GET_STATUS" }, async (response) => {
        if (chrome.runtime.lastError || !response) {
          try {
            await chrome.scripting.insertCSS({
              target: { tabId: tab.id },
              files: ["content/content.css"]
            });
            await chrome.scripting.executeScript({
              target: { tabId: tab.id },
              files: ["content/content.js"]
            });
            processStatus.textContent = "Ulandi (Tayyor)";
          } catch (injectErr) {
            processStatus.textContent = "Sahifani yangilang (F5)";
          }
        } else {
          processStatus.textContent = response.statusText || "Tayyor";
          if (response.dubEnabled !== undefined) {
            dubToggle.checked = response.dubEnabled;
            toggleDesc.textContent = response.dubEnabled ? "Faol (Yoqilgan)" : "O'chirilgan";
          }
          const isPending = !!response.isAiUpgradePending;
          const eng = response.translationEngine || getEffectiveEngine();
          const mod = response.translationModel || getEffectiveModel();
          updateSourceDisplay(eng, mod, response.aiCount, response.googleCount, isPending, response.targetModel);

          if (response.warnings && response.warnings.length > 0) {
            modelWarningBox.textContent = `⚠️ ${response.warnings[0]}`;
            modelWarningBox.classList.remove("hidden");
          } else {
            modelWarningBox.classList.add("hidden");
          }
        }
      });
    } catch (err) {
      console.warn("checkActiveTab:", err);
    }
  }

  async function sendSettingsToTab() {
    const isEnabled = dubToggle.checked;
    const voice = voiceSelect.value;
    const volume = parseInt(dubVolumeSlider.value, 10);
    const showSubs = subtitlesToggle.checked;
    const eng = getEffectiveEngine();
    const orModel = getEffectiveModel();
    const rawSavedModel = modelSelect.value === "custom" ? customModelInput.value.trim() : modelSelect.value;

    await chrome.storage.local.set({
      dubEnabled: isEnabled,
      voice: voice,
      dubVolume: volume,
      showSubtitles: showSubs,
      translationEngine: eng,
      openrouterModel: rawSavedModel,
      customModelName: customModelInput.value.trim()
    });

    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab && tab.id) {
      chrome.tabs.sendMessage(tab.id, {
        action: "UPDATE_CONFIG",
        dubEnabled: isEnabled,
        voice: voice,
        dubVolume: volume,
        showSubtitles: showSubs,
        translationEngine: eng,
        openrouterModel: orModel
      }, () => {
        if (chrome.runtime.lastError) {
          processStatus.textContent = "Sahifani yangilang (F5)";
        }
      });
    }
  }

  // 4. Diagnostika jurnalini yuklash
  async function loadDiagnostics() {
    const { diagnosticLogs = [] } = await chrome.storage.local.get("diagnosticLogs");
    if (diagnosticLogs.length === 0) {
      diagnosticsLogBox.textContent = "Hozircha xatoliklar yoki hodisalar yo'q";
      return;
    }
    diagnosticsLogBox.innerHTML = diagnosticLogs.map(l => {
      const cls = l.level === "error" ? "log-err" : (l.level === "user" ? "log-user" : "log-sys");
      return `<div class="log-entry ${cls}">[${l.timestamp}] ${l.message}</div>`;
    }).join("");
  }

  diagnosticsToggle.addEventListener("click", () => {
    const isHidden = diagnosticsContent.classList.contains("hidden");
    if (isHidden) {
      diagnosticsContent.classList.remove("hidden");
      diagnosticsArrow.textContent = "▲";
      loadDiagnostics();
    } else {
      diagnosticsContent.classList.add("hidden");
      diagnosticsArrow.textContent = "▼";
    }
  });

  copyLogsBtn.addEventListener("click", async () => {
    const { diagnosticLogs = [] } = await chrome.storage.local.get("diagnosticLogs");
    const text = diagnosticLogs.map(l => `[${l.timestamp}] [${l.level.toUpperCase()}] ${l.message}`).join("\n");
    await navigator.clipboard.writeText(text || "Jurnal bo'sh");
    const origText = copyLogsBtn.textContent;
    copyLogsBtn.textContent = "Nusxalandi! ✅";
    setTimeout(() => { copyLogsBtn.textContent = origText; }, 1800);
  });

  clearLogsBtn.addEventListener("click", async () => {
    await chrome.storage.local.set({ diagnosticLogs: [] });
    diagnosticsLogBox.textContent = "Jurnal tozalandi";
  });

  dubToggle.addEventListener("change", () => {
    toggleDesc.textContent = dubToggle.checked ? "Faol (Yoqilgan)" : "O'chirilgan";
    sendSettingsToTab();
  });

  dubVolumeSlider.addEventListener("input", () => {
    dubVolumeVal.textContent = `${dubVolumeSlider.value}%`;
  });

  dubVolumeSlider.addEventListener("change", () => {
    sendSettingsToTab();
  });

  subtitlesToggle.addEventListener("change", () => {
    sendSettingsToTab();
  });

  customModelInput.addEventListener("change", () => {
    updateSourceDisplay();
    sendSettingsToTab();
  });

  refreshBtn.addEventListener("click", async () => {
    processStatus.textContent = "Tekshirilmoqda...";
    modelWarningBox.classList.add("hidden");
    await checkServer();
    await checkActiveTab();
    loadDiagnostics();
  });

  await checkServer();
  await checkActiveTab();
  loadDiagnostics();
});
