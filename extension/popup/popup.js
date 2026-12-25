const BACKEND_URL = "http://127.0.0.1:8000";

const AUTO_VOICE = { value: "auto", label: "🎭 Avto (erkak/ayol) Standart" };

const VOICES_BY_LANG = {
  uz: [
    AUTO_VOICE,
    { value: "uz-UZ-SardorNeural", label: "🌐 Sardor (Edge TTS - Erkak)" },
    { value: "uz-UZ-MadinaNeural", label: "🌐 Madina (Edge TTS - Ayol)" }
  ],
  kaa: [
    AUTO_VOICE,
    { value: "uz-UZ-SardorNeural", label: "🌐 Sardor (Edge TTS - Erkak)" },
    { value: "uz-UZ-MadinaNeural", label: "🌐 Madina (Edge TTS - Ayol)" }
  ],
  ru: [
    AUTO_VOICE,
    { value: "ru-RU-DmitryNeural", label: "🌐 Дмитрий (Мужской)" },
    { value: "ru-RU-SvetlanaNeural", label: "🌐 Светлана (Женский)" }
  ],
  en: [
    AUTO_VOICE,
    { value: "en-US-GuyNeural", label: "🌐 Guy (Male)" },
    { value: "en-US-JennyNeural", label: "🌐 Jenny (Female)" }
  ]
};

const LANG_FLAGS = {
  uz: "🇺🇿",
  kaa: "🇺🇿",
  ru: "🇷🇺",
  en: "🇬🇧"
};

document.addEventListener("DOMContentLoaded", async () => {
  const headerFlag = document.getElementById("header-flag");
  const dubToggle = document.getElementById("dub-toggle");
  const toggleDesc = document.getElementById("toggle-desc");
  const targetLangSelect = document.getElementById("target-lang-select");
  const voiceSelect = document.getElementById("voice-select");

  const dubVolumeSlider = document.getElementById("dub-volume-slider");
  const duckLevelSlider = document.getElementById("duck-level-slider");
  const duckLevelVal = document.getElementById("duck-level-val");
  const voiceHint = document.getElementById("voice-hint");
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
  const videoTitleText = document.getElementById("video-title-text");
  const liveDot = document.getElementById("live-indicator-dot");
  const soundwave = document.getElementById("popup-soundwave");
  const progressMetaLeft = document.getElementById("progress-meta-left");
  const progressMetaRight = document.getElementById("progress-meta-right");
  const progressBar = document.getElementById("dub-progress-bar");
  const nextSpeechRow = document.getElementById("next-speech-row");
  const nextSpeechTime = document.getElementById("next-speech-time");
  const refreshBtn = document.getElementById("refresh-btn");

  const diagnosticsToggle = document.getElementById("diagnostics-toggle");
  const diagnosticsContent = document.getElementById("diagnostics-content");
  const diagnosticsArrow = document.getElementById("diagnostics-arrow");
  const diagnosticsLogBox = document.getElementById("diagnostics-log-box");
  const copyLogsBtn = document.getElementById("copy-logs-btn");
  const clearLogsBtn = document.getElementById("clear-logs-btn");

  const appVersion = document.getElementById("app-version");
  if (appVersion) appVersion.textContent = `v${chrome.runtime.getManifest().version}`;

  // Content script javob bermasa, uni popup oçiq turgan vaqtda faqat bir marta qayta ulaymiz
  // (har 700 ms da qayta inject qiliş sahifada takroriy skriptlar va xatolarga olib kelardi)
  let injectAttempted = false;

  function updateVoiceList(lang, preferredVoice = null) {
    const voices = VOICES_BY_LANG[lang] || VOICES_BY_LANG["uz"];
    voiceSelect.innerHTML = "";
    let matched = false;

    const groups = {};
    voices.forEach(v => {
      const g = v.group || "";
      if (!groups[g]) groups[g] = [];
      groups[g].push(v);
    });

    Object.keys(groups).forEach(g => {
      let parent = voiceSelect;
      if (g) {
        const optGroup = document.createElement("optgroup");
        optGroup.label = g;
        voiceSelect.appendChild(optGroup);
        parent = optGroup;
      }
      groups[g].forEach(v => {
        const opt = document.createElement("option");
        opt.value = v.value;
        opt.textContent = v.label;
        if (preferredVoice && v.value === preferredVoice) {
          opt.selected = true;
          matched = true;
        }
        parent.appendChild(opt);
      });
    });

    if (!matched && voices.length > 0) {
      voiceSelect.value = voices[0].value;
    }
  }

  function updateVoiceHint(voice, status, speakers) {
    if (voice !== "auto") {
      voiceHint.textContent = "Butun video şu ovozda öqiladi.";
    } else if (status === "running") {
      voiceHint.textContent = "Suxandonlar aniqlanmoqda...";
    } else if (status === "done") {
      voiceHint.textContent = `${speakers} ta suxandon topildi.`;
    } else {
      voiceHint.textContent = "Avto rejim videodagi erkak va ayolni özi ajratadi.";
    }
  }

  // 1. Saqlangan sozlamalarni yuklaş
  const settings = await chrome.storage.local.get({
    dubEnabled: false,
    targetLang: "uz",
    voice: "auto",
    dubVolume: 100,
    duckLevel: 35,
    showSubtitles: false,
    translationEngine: "google",
    openrouterModel: "google",
    customModelName: ""
  });

  const currentLang = settings.targetLang || "uz";
  if (targetLangSelect) {
    targetLangSelect.value = currentLang;
  }
  if (headerFlag) {
    headerFlag.textContent = LANG_FLAGS[currentLang] || "🇺🇿";
  }
  updateVoiceList(currentLang, settings.voice);

  dubToggle.checked = settings.dubEnabled;
  toggleDesc.textContent = settings.dubEnabled ? "Faol (Yoqilgan)" : "Öçirilgan";
  dubVolumeSlider.value = settings.dubVolume !== undefined ? settings.dubVolume : 100;
  dubVolumeVal.textContent = `${dubVolumeSlider.value}%`;
  duckLevelSlider.value = settings.duckLevel;
  duckLevelVal.textContent = `${duckLevelSlider.value}%`;
  subtitlesToggle.checked = settings.showSubtitles || false;
  customModelInput.value = settings.customModelName || "";

  if (targetLangSelect) {
    targetLangSelect.addEventListener("change", () => {
      const selectedLang = targetLangSelect.value;
      if (headerFlag) {
        headerFlag.textContent = LANG_FLAGS[selectedLang] || "🇺🇿";
      }
      updateVoiceList(selectedLang);
      sendSettingsToTab();
    });
  }

  voiceSelect.addEventListener("change", () => {
    sendSettingsToTab();
  });

  // Model tanlaş holati (Standart: "google")
  let savedModel = settings.openrouterModel || "google";
  if (savedModel.includes("nllb") || savedModel.includes("ovozify")) {
    savedModel = "hf:OvozifyLabs/nllb-200-uz-en-v1";
  }

  const knownModels = [
    "google",
    "openai:gpt-5.6-luna",
    "openai:gpt-4o",
    "openai:gpt-4o-mini",
    "hf:OvozifyLabs/nllb-200-uz-en-v1",
    "openrouter/free"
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
    if (val.startsWith("openai:") || val === "openai") return "openai";
    if (val.startsWith("hf:") || val === "huggingface") return "huggingface";
    if (val === "google") return "google";
    if (val === "custom") {
      const cVal = customModelInput.value.trim().toLowerCase();
      if (cVal.startsWith("openai:") || cVal.startsWith("gpt-") || cVal === "openai") {
        return "openai";
      }
      if (cVal.startsWith("hf:") || cVal.includes("nllb") || cVal.includes("ovozify") || cVal.includes("dilmash") || cVal.includes("tahrirchi")) {
        return "huggingface";
      }
    }
    return "openrouter";
  }

  function getEffectiveModel() {
    if (modelSelect.value.startsWith("openai:")) {
      return modelSelect.value.substring(7);
    }
    if (modelSelect.value === "openai") {
      return "gpt-5.6-luna";
    }
    if (modelSelect.value.startsWith("hf:")) {
      return modelSelect.value.substring(3);
    }
    if (modelSelect.value === "custom") {
      const cVal = customModelInput.value.trim();
      if (cVal.startsWith("openai:")) return cVal.substring(7);
      if (cVal.startsWith("hf:")) return cVal.substring(3);
      return cVal || "openrouter/free";
    }
    return modelSelect.value;
  }

  function updateSourceDisplay(engine = null, model = null, aiCount = null, googleCount = null, isPending = false, targetModel = null) {
    if (isPending) {
      sourceBadge.className = "source-badge pending";
      const targetName = targetModel ? (targetModel.includes('/') ? targetModel.split('/')[1] : targetModel) : "AI";
      sourceName.textContent = `⚡ Google (0.8s) ➔ ⏳ ${targetName}...`;
      sourceBadge.title = "Ovoz Google orqali darhol boşlandi, fonida tanlangan AI modeli tarjima qilmoqda";
    } else {
      const effEngine = engine || getEffectiveEngine();
      const effModel = model || getEffectiveModel();

      if (effEngine === "original") {
        sourceBadge.className = "source-badge original";
        sourceName.textContent = "🌐 Asl Til (Tarjimasiz)";
        sourceBadge.title = "Subtitrlar tanlangan til bilan bir xil, tarjima qilinmaydi";
      } else if (effEngine === "openai") {
        sourceBadge.className = "source-badge openai";
        sourceName.textContent = `🟢 OpenAI (${effModel})`;
        sourceBadge.title = `OpenAI modeli: ${effModel}`;
      } else if (effEngine === "huggingface") {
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
        sourceBadge.title = "Google Translate (Semantik) 0.2s tezlikda işlaydi";
      }
    }

    if (aiCount !== null && statAiCount) {
      statAiCount.textContent = aiCount;
    }
    if (googleCount !== null && statGoogleCount) {
      statGoogleCount.textContent = googleCount;
    }
  }

  // 2. Server holatini tekşiriş
  async function checkServer() {
    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 800);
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
    statusDot.title = "Serverga ulanmadi (run_backend.bat işga tuşiring)";
    serverWarning.classList.remove("hidden");
    return false;
  }

  // 3. Faol YouTube sahifasini tekşiriş
  async function checkActiveTab() {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab || !tab.url) {
        if (videoTitleText) videoTitleText.textContent = "Sahifa oçilmagan";
        if (liveDot) liveDot.className = "live-indicator-dot idle";
        if (soundwave) soundwave.classList.add("hidden");
        processStatus.textContent = "Kutilmoqda";
        if (progressBar) progressBar.style.width = "0%";
        if (progressMetaLeft) progressMetaLeft.textContent = "Dublyaj faol emas";
        if (progressMetaRight) progressMetaRight.textContent = "";
        if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
        return;
      }

      if (!tab.url.includes("youtube.com/watch")) {
        if (videoTitleText) videoTitleText.textContent = "YouTube video sahifasi emas";
        if (liveDot) liveDot.className = "live-indicator-dot idle";
        if (soundwave) soundwave.classList.add("hidden");
        processStatus.textContent = "Videoni oçing";
        if (progressBar) progressBar.style.width = "0%";
        if (progressMetaLeft) progressMetaLeft.textContent = "YouTube sahifasi emas";
        if (progressMetaRight) progressMetaRight.textContent = "";
        if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
        return;
      }

      const urlObj = new URL(tab.url);
      const videoId = urlObj.searchParams.get("v");
      if (videoId && (!videoTitleText || !videoTitleText.textContent || videoTitleText.textContent === "YouTube sahifasi oçilmagan")) {
        videoTitleText.textContent = `Video ID: ${videoId}`;
      }

      chrome.tabs.sendMessage(tab.id, { action: "GET_STATUS" }, async (response) => {
        if (chrome.runtime.lastError || !response) {
          if (injectAttempted) {
            processStatus.textContent = "Sahifani yangilang (F5)";
            return;
          }
          injectAttempted = true;
          try {
            await chrome.scripting.insertCSS({
              target: { tabId: tab.id },
              files: ["content/content.css"]
            });
            await chrome.scripting.executeScript({
              target: { tabId: tab.id },
              files: ["content/speech_sync.js", "content/background_sound.js", "content/content.js"]
            });
            processStatus.textContent = "Ulandi (Tayyor)";
          } catch (injectErr) {
            processStatus.textContent = "Sahifani yangilang (F5)";
          }
        } else {
          // Video nomi
          if (response.videoTitle && response.videoTitle.trim()) {
            if (videoTitleText) videoTitleText.textContent = response.videoTitle.trim();
            if (videoInfo) videoInfo.title = response.videoTitle.trim();
          } else if (videoId) {
            if (videoTitleText) videoTitleText.textContent = `Video ID: ${videoId}`;
          }

          const isEnabled = !!response.dubEnabled;
          if (response.dubEnabled !== undefined) {
            dubToggle.checked = response.dubEnabled;
            toggleDesc.textContent = response.dubEnabled ? "Faol (Yoqilgan)" : "Öçirilgan";
          }

          // Activity, Soundwave va Progress Bar holatlari
          if (!isEnabled) {
            if (liveDot) {
              liveDot.className = "live-indicator-dot idle";
              liveDot.classList.remove("hidden");
            }
            if (soundwave) soundwave.classList.add("hidden");
            processStatus.textContent = "Dublyaj öçirilgan";
            if (progressBar) {
              progressBar.style.width = "0%";
              progressBar.classList.remove("preparing");
            }
            if (progressMetaLeft) progressMetaLeft.textContent = "Dublyaj öçirilgan";
            if (progressMetaRight) progressMetaRight.textContent = "";
            if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
          } else if (response.isLoading) {
            if (liveDot) {
              liveDot.className = "live-indicator-dot preparing";
              liveDot.classList.remove("hidden");
            }
            if (soundwave) soundwave.classList.add("hidden");
            processStatus.textContent = "⏳ Dublyaj tayyorlanmoqda...";
            if (progressBar) {
              progressBar.style.width = "80%";
              progressBar.classList.add("preparing");
            }
            if (progressMetaLeft) progressMetaLeft.textContent = "Tarjima va audio yuklanmoqda...";
            if (progressMetaRight) progressMetaRight.textContent = "⏳";
            if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
          } else if (response.isSpeaking) {
            if (liveDot) liveDot.classList.add("hidden");
            if (soundwave) soundwave.classList.remove("hidden");
            const curIdx = (response.activeSegmentIndex >= 0 ? response.activeSegmentIndex + 1 : 1);
            const tot = response.totalSegments || 1;
            processStatus.textContent = "🎙️ Suxandon gapirmoqda";
            const pct = Math.min(100, Math.round((curIdx / tot) * 100));
            if (progressBar) {
              progressBar.style.width = `${pct}%`;
              progressBar.classList.remove("preparing");
            }
            if (progressMetaLeft) progressMetaLeft.textContent = `Ijro: ${curIdx} / ${tot} ta gap`;
            if (progressMetaRight) progressMetaRight.textContent = `${pct}%`;
            if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
          } else if (response.isVideoPaused) {
            if (liveDot) {
              liveDot.className = "live-indicator-dot paused";
              liveDot.classList.remove("hidden");
            }
            if (soundwave) soundwave.classList.add("hidden");
            processStatus.textContent = "⏸️ Video töxtatilgan";
            if (progressBar) progressBar.classList.remove("preparing");
            if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
          } else {
            // Tayyor, navbatdagi gapni kutmoqda
            if (liveDot) {
              liveDot.className = "live-indicator-dot waiting";
              liveDot.classList.remove("hidden");
            }
            if (soundwave) soundwave.classList.add("hidden");
            const tot = response.totalSegments || 0;
            const curIdx = Math.max(0, response.activeSegmentIndex + 1);
            const pct = tot > 0 ? Math.min(100, Math.round((curIdx / tot) * 100)) : 0;
            if (progressBar) {
              progressBar.style.width = `${pct}%`;
              progressBar.classList.remove("preparing");
            }
            if (response.nextSpeechTime) {
              const m = Math.floor(response.nextSpeechTime / 60);
              const s = Math.floor(response.nextSpeechTime % 60).toString().padStart(2, "0");
              processStatus.textContent = `🎙️ Dublyaj tayyor • Nutq ${m}:${s} da`;
              if (nextSpeechRow) nextSpeechRow.classList.remove("hidden");
              if (nextSpeechTime) nextSpeechTime.textContent = `${m}:${s}`;
            } else {
              processStatus.textContent = response.statusText || "✅ Dublyaj tayyor";
              if (nextSpeechRow) nextSpeechRow.classList.add("hidden");
            }
            if (progressMetaLeft) progressMetaLeft.textContent = tot > 0 ? `Tayyorlangan: ${tot} ta gap` : "Tayyor";
            if (progressMetaRight) progressMetaRight.textContent = tot > 0 ? `${pct}%` : "";
          }

          const isPending = !!response.isAiUpgradePending;
          const eng = response.translationEngine || getEffectiveEngine();
          const mod = response.translationModel || getEffectiveModel();
          updateSourceDisplay(eng, mod, response.aiCount, response.googleCount, isPending, response.targetModel);

          if (response.targetLang && targetLangSelect && response.targetLang !== targetLangSelect.value) {
            targetLangSelect.value = response.targetLang;
            if (headerFlag) headerFlag.textContent = LANG_FLAGS[response.targetLang] || "🇺🇿";
            updateVoiceList(response.targetLang, response.voice);
          }

          updateVoiceHint(response.voice, response.voiceStatus, response.speakerCount);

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
    const targetLang = targetLangSelect ? targetLangSelect.value : "uz";
    const voice = voiceSelect.value;
    const volume = parseInt(dubVolumeSlider.value, 10);
    const showSubs = subtitlesToggle.checked;
    const eng = getEffectiveEngine();
    const orModel = getEffectiveModel();
    const rawSavedModel = modelSelect.value === "custom" ? customModelInput.value.trim() : modelSelect.value;

    await chrome.storage.local.set({
      dubEnabled: isEnabled,
      targetLang: targetLang,
      voice: voice,
      dubVolume: volume,
      duckLevel: parseInt(duckLevelSlider.value, 10),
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
        targetLang: targetLang,
        voice: voice,
        dubVolume: volume,
        duckLevel: parseInt(duckLevelSlider.value, 10),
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

  // 4. Diagnostika jurnalini yuklaş
  async function loadDiagnostics() {
    const { diagnosticLogs = [] } = await chrome.storage.local.get("diagnosticLogs");
    if (diagnosticLogs.length === 0) {
      diagnosticsLogBox.textContent = "Hozirça xatoliklar yoki hodisalar yöq";
      return;
    }
    // Log matnlari (xato xabarlari, model nomlari) HTML sifatida emas, oddiy matn sifatida çiqariladi
    diagnosticsLogBox.replaceChildren(...diagnosticLogs.map(l => {
      const row = document.createElement("div");
      row.className = `log-entry ${l.level === "error" ? "log-err" : (l.level === "user" ? "log-user" : "log-sys")}`;
      row.textContent = `[${l.timestamp}] ${l.message}`;
      return row;
    }));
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
    await navigator.clipboard.writeText(text || "Jurnal böş");
    const origText = copyLogsBtn.textContent;
    copyLogsBtn.textContent = "Nusxalandi! ✅";
    setTimeout(() => { copyLogsBtn.textContent = origText; }, 1800);
  });

  clearLogsBtn.addEventListener("click", async () => {
    await chrome.storage.local.set({ diagnosticLogs: [] });
    diagnosticsLogBox.textContent = "Jurnal tozalandi";
  });

  dubToggle.addEventListener("change", () => {
    toggleDesc.textContent = dubToggle.checked ? "Faol (Yoqilgan)" : "Öçirilgan";
    sendSettingsToTab();
  });

  duckLevelSlider.addEventListener("input", () => {
    duckLevelVal.textContent = `${duckLevelSlider.value}%`;
  });

  duckLevelSlider.addEventListener("change", () => {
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

  customModelInput.addEventListener("input", () => {
    updateSourceDisplay();
    sendSettingsToTab();
  });

  customModelInput.addEventListener("change", () => {
    updateSourceDisplay();
    sendSettingsToTab();
  });

  refreshBtn.addEventListener("click", () => {
    processStatus.textContent = "Tekşirilmoqda...";
    modelWarningBox.classList.add("hidden");
    checkServer();
    checkActiveTab();
    loadDiagnostics();
  });

  // Parallel fonda zudlik bilan işga tuşiriş (UI ni aslo keçiktirmaslik)
  checkServer();
  checkActiveTab();

  // Jonli avtomatik yangilaş sikli (Popup oçiq bölganda har 700 ms)
  setInterval(() => {
    checkActiveTab();
  }, 700);
});
