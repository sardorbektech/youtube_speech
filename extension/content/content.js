/**
 * YouTube Uzbek Speaker - Content Script v7.1
 * 1. Faqat http://127.0.0.1:8000 da ishlaydi.
 * 2. Standart: Google Translate (Semantik) - 0.2s ultra-tezkor.
 * 3. Qo'shiqlar va instrumental oraliqlarni uzluksiz qo'llab-quvvatlaydi.
 * 4. Windows soket uzilishi (WinError 10054) xatosini oldini oladi (xavfsiz audio to'xtatish).
 */

const BACKEND_URL = "http://127.0.0.1:8000";

let isDubEnabled = false;
let currentTargetLang = "uz";
let currentVoice = "uz-UZ-SardorNeural";
let dubVolume = 100;
let showSubtitles = false;
let currentEngine = "google";
let userOpenRouterModel = "openrouter/free";

let currentVideoId = null;
let timeline = [];
let windowStart = 0;
let windowEnd = 0;
let isLoadingWindow = false;
let windowRequestId = 0;

let lastTranslationEngine = "google_semantic";
let lastTranslationModel = "Google Translate";
let lastAiCount = 0;
let lastGoogleCount = 0;
let lastWarnings = [];

let activeSegmentIndex = -1;
let currentAudio = null;
let statusMessage = "Tayyor";

const audioPool = new Map();
let activeFetchController = null;
let isAiUpgradePending = false;
let pendingHandoffIndex = -1;
let activeAudioId = 0;
let lastPlayedSegIndex = -1;
let lastPlayedText = "";
let lastPlayedWallTime = 0;
let lastPlayedVideoTime = 0;
const playedSegmentKeys = new Set();

let videoElement = null;
let playerButton = null;
let floatingBox = null;
let syncInterval = null;

// Sozlamalarni yuklash
chrome.storage.local.get({
  dubEnabled: false,
  targetLang: "uz",
  voice: "uz-UZ-SardorNeural",
  dubVolume: 100,
  showSubtitles: false,
  translationEngine: "google",
  openrouterModel: "openrouter/free"
}).then(settings => {
  isDubEnabled = settings.dubEnabled;
  currentTargetLang = settings.targetLang || "uz";
  currentVoice = settings.voice || (currentTargetLang === "ru" ? "ru-RU-DmitryNeural" : (currentTargetLang === "en" ? "en-US-GuyNeural" : "uz-UZ-SardorNeural"));
  dubVolume = settings.dubVolume !== undefined ? settings.dubVolume : 100;
  showSubtitles = settings.showSubtitles || false;
  currentEngine = settings.translationEngine || "google";
  userOpenRouterModel = settings.openrouterModel || "openrouter/free";
  lastTranslationEngine = currentEngine;
  lastTranslationModel = userOpenRouterModel;
  init();
});

function getVideoIdFromUrl() {
  const url = window.location.href;
  const vMatch = url.match(/[?&]v=([^&#]+)/);
  if (vMatch) return vMatch[1];
  const shortsMatch = url.match(/\/shorts\/([^/?&#]+)/);
  if (shortsMatch) return shortsMatch[1];
  const embedMatch = url.match(/\/embed\/([^/?&#]+)/);
  if (embedMatch) return embedMatch[1];
  return null;
}

function getVideoTitle() {
  try {
    const metaTitle = document.querySelector("meta[name='title']")?.content;
    if (metaTitle && metaTitle.trim()) return metaTitle.trim();

    const h1Title = document.querySelector("h1.ytd-watch-metadata yt-formatted-string, #title h1 yt-formatted-string, #container > h1 > yt-formatted-string")?.textContent;
    if (h1Title && h1Title.trim()) return h1Title.trim();

    if (document.title) {
      return document.title.replace(/\s*-\s*YouTube$/i, "").trim();
    }
  } catch (e) {}
  return "";
}

function init() {
  installBackgroundPlaybackKeepalive();
  bindVideoElement();
  injectPlayerControls();
  createFloatingBox();

  // YouTube SPA hodisalari (Video almashtirishni 100% ishonchli ushlash)
  document.addEventListener("yt-navigate-start", onNavigateStart, true);
  document.addEventListener("yt-navigate-finish", onNavigateFinish, true);
  document.addEventListener("yt-page-data-updated", onNavigateFinish, true);
  document.addEventListener("yt-action", (e) => {
    const activeId = getVideoIdFromUrl();
    if (activeId && activeId !== currentVideoId) {
      onNavigateStart();
      handleVideoChange(activeId);
    }
  }, true);
  window.addEventListener("yt-navigate-start", onNavigateStart, true);
  window.addEventListener("yt-navigate-finish", onNavigateFinish, true);
  window.addEventListener("popstate", onNavigateFinish, true);

  // Sinxronizatsiya sikli (har 40 ms)
  if (syncInterval) clearInterval(syncInterval);
  syncInterval = setInterval(checkFastSync, 40);

  // Uzluksiz video va tugma tekshiruvi (har 500 ms)
  setInterval(() => {
    const activeId = getVideoIdFromUrl();
    if (activeId && activeId !== currentVideoId) {
      handleVideoChange(activeId);
    }

    if (!videoElement || !videoElement.isConnected) {
      bindVideoElement();
    }
    if (!playerButton || !playerButton.isConnected) {
      injectPlayerControls();
    } else {
      ensureButtonPosition();
    }
    ensureFloatingBoxAttached();
  }, 500);

  const initialId = getVideoIdFromUrl();
  if (initialId) {
    handleVideoChange(initialId);
  }
}

// Yangi videoga o'tish boshlanganda (faqat video ID o'zgargandagina to'xtatish)
function onNavigateStart() {
  const activeId = getVideoIdFromUrl();
  if (activeId && activeId !== currentVideoId) {
    if (activeFetchController) {
      try { activeFetchController.abort(); } catch (e) {}
      activeFetchController = null;
    }
    windowRequestId++;
    isLoadingWindow = false;
    resetAudioState();
    hideSubtitleDisplay();
  }
}

function onNavigateFinish() {
  const newId = getVideoIdFromUrl();
  if (newId) {
    handleVideoChange(newId);
  }
}

function handleVideoChange(newVideoId) {
  if (!newVideoId) return;

  // Bir xil video uchun qayta-qayta kelgan hodisalarni filtrlash (so'rovni behuda uzmaslik uchun)
  if (newVideoId === currentVideoId && (isLoadingWindow || timeline.length > 0)) {
    return;
  }

  if (activeFetchController) {
    try { activeFetchController.abort(); } catch (e) {}
    activeFetchController = null;
  }
  currentVideoId = newVideoId;
  resetAudioState();
  windowRequestId++;
  isLoadingWindow = false;

  bindVideoElement();
  injectPlayerControls();
  updateButtonState();

  if (isDubEnabled && currentVideoId) {
    showTemporaryNotice("🔄 Yangi videoga ulandi...", 1200);
    const curTime = videoElement ? (videoElement.currentTime || 0) : 0;
    loadDubbingWindow(currentVideoId, curTime, false);
  }
}

function bindVideoElement() {
  const v = document.querySelector("video.html5-main-video");
  if (v && v !== videoElement) {
    videoElement = v;
    videoElement.removeEventListener("play", onPlay);
    videoElement.removeEventListener("pause", onPause);
    videoElement.removeEventListener("seeking", onSeeking);
    videoElement.removeEventListener("seeked", onSeeked);
    videoElement.removeEventListener("timeupdate", onTimeUpdate);
    videoElement.removeEventListener("ratechange", onRateChange);

    videoElement.addEventListener("play", onPlay);
    videoElement.addEventListener("pause", onPause);
    videoElement.addEventListener("seeking", onSeeking);
    videoElement.addEventListener("seeked", onSeeked);
    videoElement.addEventListener("timeupdate", onTimeUpdate);
    videoElement.addEventListener("ratechange", onRateChange);
  }
}

let keepaliveAudioCtx = null;
let userExplicitPause = false;
let lastUserInteractionTime = 0;

function ensureWebAudioKeepalive() {
  if (!isDubEnabled) {
    if (keepaliveAudioCtx && keepaliveAudioCtx.state === 'running') {
      try { keepaliveAudioCtx.suspend(); } catch (e) {}
    }
    return;
  }

  try {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;

    if (!keepaliveAudioCtx) {
      keepaliveAudioCtx = new AudioContext();
      const osc = keepaliveAudioCtx.createOscillator();
      const gain = keepaliveAudioCtx.createGain();
      // Eshitilmas darajada past signal (0.00001) - brauzerga tab audio o'ynayotganini bildiradi
      gain.gain.value = 0.00001;
      osc.connect(gain);
      gain.connect(keepaliveAudioCtx.destination);
      osc.start();
    }

    if (keepaliveAudioCtx.state === 'suspended') {
      keepaliveAudioCtx.resume().catch(() => {});
    }
  } catch (e) {}
}

function installBackgroundPlaybackKeepalive() {
  if (window.__yt_uzbek_keepalive_installed__) return;
  window.__yt_uzbek_keepalive_installed__ = true;

  // 1. YouTube fon rejimida (boshqa tab/dasturda) to'xtatishiga qarshi visibility hodisalarini neytrallash
  const cancelVisibility = function(e) {
    if (e) e.stopImmediatePropagation();
  };
  window.addEventListener("visibilitychange", cancelVisibility, true);
  document.addEventListener("visibilitychange", cancelVisibility, true);
  window.addEventListener("blur", function(e) {
    if (e.target === window || e.target === document) {
      e.stopImmediatePropagation();
    }
  }, true);

  // 2. Foydalanuvchi ataylab to'xtatganini aniqlash (Play / Pause gesture tracking)
  const markInteraction = () => {
    lastUserInteractionTime = Date.now();
    ensureWebAudioKeepalive();
  };
  window.addEventListener("keydown", (e) => {
    if (e.code === "Space" || e.key === "k" || e.key === "K") {
      markInteraction();
      userExplicitPause = videoElement ? !videoElement.paused : false;
    }
  }, true);

  window.addEventListener("mousedown", (e) => {
    markInteraction();
    const playBtn = e.target && e.target.closest && (
      e.target.closest(".ytp-play-button") || 
      e.target.closest(".html5-main-video") || 
      e.target.closest(".ytp-cued-thumbnail-overlay")
    );
    if (playBtn) {
      userExplicitPause = videoElement ? !videoElement.paused : false;
    }
  }, true);

  // 3. YouTube ning "Video paused. Continue watching?" dialogini avtomatik chetlab o'tish
  setInterval(() => {
    try {
      const confirmBtn = document.querySelector('yt-confirm-dialog-renderer button#confirm-button, yt-button-renderer#confirm-button button, .yt-spec-button-shape-next--call-to-action');
      if (confirmBtn && confirmBtn.offsetParent !== null) {
        confirmBtn.click();
      }
    } catch (e) {}
  }, 2000);
}

function insertButtonAtIdealPosition(rightControls, btn) {
  try {
    const subtitlesBtn = rightControls.querySelector(".ytp-subtitles-button");
    const settingsBtn = rightControls.querySelector(".ytp-settings-button");

    if (subtitlesBtn && subtitlesBtn.parentNode === rightControls && subtitlesBtn.nextSibling && subtitlesBtn.nextSibling.parentNode === rightControls) {
      rightControls.insertBefore(btn, subtitlesBtn.nextSibling);
      return;
    }
    if (settingsBtn && settingsBtn.parentNode === rightControls) {
      rightControls.insertBefore(btn, settingsBtn);
      return;
    }
    if (subtitlesBtn && subtitlesBtn.parentNode === rightControls) {
      rightControls.appendChild(btn);
      return;
    }
    rightControls.prepend(btn);
  } catch (err) {
    try {
      rightControls.appendChild(btn);
    } catch (e) {}
  }
}

function ensureButtonPosition() {
  try {
    const rightControls = document.querySelector(".ytp-right-controls");
    if (!rightControls || !playerButton || !playerButton.isConnected) return;

    const subtitlesBtn = rightControls.querySelector(".ytp-subtitles-button");
    const settingsBtn = rightControls.querySelector(".ytp-settings-button");
    const desiredNext = (subtitlesBtn && subtitlesBtn.parentNode === rightControls) ? subtitlesBtn.nextSibling : ((settingsBtn && settingsBtn.parentNode === rightControls) ? settingsBtn : null);

    if (desiredNext && desiredNext.parentNode === rightControls && playerButton.nextSibling !== desiredNext && playerButton !== desiredNext) {
      rightControls.insertBefore(playerButton, desiredNext);
    }
  } catch (e) {}
}

function injectPlayerControls() {
  const rightControls = document.querySelector(".ytp-right-controls");
  if (!rightControls) return;

  const existingBtn = document.querySelector(".ytp-uzbek-native-btn");
  if (existingBtn && existingBtn.isConnected) {
    playerButton = existingBtn;
    ensureButtonPosition();
    return;
  }

  playerButton = document.createElement("button");
  playerButton.className = "ytp-button ytp-uzbek-native-btn";
  playerButton.title = "Dublyaj (Yoqish/O'chirish)";
  playerButton.setAttribute("aria-label", "Dublyaj");

  playerButton.innerHTML = `
    <svg height="100%" version="1.1" viewBox="0 0 36 36" width="100%">
      <path class="uz-headphone-path" d="M11 18c0-3.86 3.14-7 7-7s7 3.14 7 7v4.5c0 1.38-1.12 2.5-2.5 2.5h-1v-6h2v-1c0-3.03-2.47-5.5-5.5-5.5S12 14.97 12 18v1h2v6h-1c-1.38 0-2.5-1.12-2.5-2.5V18z"/>
      <text class="uz-text-label" x="18" y="30" text-anchor="middle">UZ</text>
      <circle class="uz-status-dot" cx="26.5" cy="11" r="2.2" />
    </svg>
  `;

  playerButton.addEventListener("click", () => {
    isDubEnabled = !isDubEnabled;
    chrome.storage.local.set({ dubEnabled: isDubEnabled });
    updateButtonState();

    if (isDubEnabled) {
      const flagMap = { uz: "🇺🇿", ru: "🇷🇺", en: "🇬🇧" };
      const langNames = { uz: "O'zbekcha", ru: "Ruscha", en: "Inglizcha" };
      const curFlag = flagMap[currentTargetLang] || "🇺🇿";
      const curLangName = langNames[currentTargetLang] || "O'zbekcha";
      showTemporaryNotice(`${curFlag} ${curLangName} dublyaj yoqilmoqda...`, 2000);
      const curTime = videoElement ? videoElement.currentTime : 0;
      loadDubbingWindow(currentVideoId || getVideoIdFromUrl(), curTime, false);
    } else {
      showTemporaryNotice("Dublyaj o'chirildi", 1500);
      disableDubbing();
    }
  });

  insertButtonAtIdealPosition(rightControls, playerButton);
  updateButtonState();
}

let statusPill = null;
let statusPillTimer = null;

function ensureStatusPillAttached() {
  const moviePlayer = document.getElementById("movie_player") || document.querySelector(".html5-video-player");
  if (!statusPill) {
    const existing = document.querySelector(".yt-uzbek-status-pill");
    if (existing) {
      statusPill = existing;
    } else {
      createStatusPill();
    }
  }
  if (moviePlayer && statusPill && statusPill.parentElement !== moviePlayer) {
    moviePlayer.appendChild(statusPill);
  }
}

function createStatusPill() {
  let existing = document.querySelector(".yt-uzbek-status-pill");
  const moviePlayer = document.getElementById("movie_player") || document.querySelector(".html5-video-player");
  if (existing) {
    statusPill = existing;
    return;
  }

  statusPill = document.createElement("div");
  statusPill.className = "yt-uzbek-status-pill";
  statusPill.innerHTML = `
    <div class="uz-pill-icon-box" id="uz-pill-icon">
      <span class="uz-status-dot-pulse"></span>
    </div>
    <span class="uz-pill-text" id="uz-pill-text">Dublyaj</span>
  `;

  if (moviePlayer) {
    moviePlayer.appendChild(statusPill);
  } else {
    document.body.appendChild(statusPill);
  }
}

function setPlayerStatus(state, message, autoHideMs = 0) {
  ensureStatusPillAttached();
  if (!statusPill) return;

  const iconBox = statusPill.querySelector("#uz-pill-icon");
  const textBox = statusPill.querySelector("#uz-pill-text");

  if (statusPillTimer) {
    clearTimeout(statusPillTimer);
    statusPillTimer = null;
  }

  if (state === "off" || !isDubEnabled) {
    statusPill.classList.remove("visible");
    if (playerButton) {
      playerButton.classList.remove("active", "preparing", "speaking");
      playerButton.title = "Dublyaj (O'chirilgan • Yoqish uchun bosing)";
    }
    return;
  }

  // Set classes
  statusPill.className = `yt-uzbek-status-pill visible ${state}`;
  if (textBox) textBox.textContent = message;

  if (iconBox) {
    if (state === "preparing") {
      iconBox.innerHTML = '<span class="uz-spinner"></span>';
    } else if (state === "speaking") {
      iconBox.innerHTML = '<div class="uz-soundwave"><span></span><span></span><span></span><span></span><span></span></div>';
    } else if (state === "ai" || state === "ai_upgrade") {
      iconBox.innerHTML = '<span class="uz-status-dot-pulse purple"></span>';
    } else if (state === "paused") {
      iconBox.innerHTML = '<span>⏸️</span>';
    } else {
      iconBox.innerHTML = '<span class="uz-status-dot-pulse"></span>';
    }
  }

  // Update native button state
  if (playerButton) {
    playerButton.classList.add("active");
    playerButton.classList.remove("preparing", "speaking");
    if (state === "preparing") {
      playerButton.classList.add("preparing");
      playerButton.title = `⏳ ${message}`;
    } else if (state === "speaking") {
      playerButton.classList.add("speaking");
      playerButton.title = `🎙️ ${message}`;
    } else {
      playerButton.title = `✅ ${message}`;
    }
    const label = playerButton.querySelector(".uz-text-label");
    if (label) {
      label.textContent = (currentTargetLang || "uz").toUpperCase();
    }
  }

  if (autoHideMs > 0) {
    statusPillTimer = setTimeout(() => {
      if (statusPill && !statusPill.classList.contains("preparing") && !statusPill.classList.contains("speaking")) {
        statusPill.classList.remove("visible");
      }
    }, autoHideMs);
  }
}

function updateButtonState() {
  if (playerButton) {
    if (isDubEnabled) {
      playerButton.classList.add("active");
    } else {
      playerButton.classList.remove("active", "preparing", "speaking");
    }
    const label = playerButton.querySelector(".uz-text-label");
    if (label) {
      label.textContent = (currentTargetLang || "uz").toUpperCase();
    }
  }
}

function ensureFloatingBoxAttached() {
  const moviePlayer = document.getElementById("movie_player") || document.querySelector(".html5-video-player");
  if (!floatingBox) {
    const existing = document.querySelector(".yt-uzbek-floating-box");
    if (existing) {
      floatingBox = existing;
    } else {
      createFloatingBox();
    }
  }
  if (moviePlayer && floatingBox && floatingBox.parentElement !== moviePlayer) {
    moviePlayer.appendChild(floatingBox);
  }
}

function getBadgeInfo(source = currentEngine, model = userOpenRouterModel) {
  if (source === "original") {
    return {
      className: "original",
      text: "🌐 Asl Til (Tarjimasiz)"
    };
  }
  if (source === "openai" || (model && (model.toLowerCase().startsWith("gpt-") || model.toLowerCase().startsWith("openai:")))) {
    const cleanMod = model ? model.replace(/^openai:/, '') : "gpt-5.6-luna";
    return {
      className: "openai",
      text: `🟢 OpenAI (${cleanMod})`
    };
  }
  if (source === "huggingface" || source === "hf" || (model && model.toLowerCase().includes("nllb"))) {
    const shortName = model && model.includes('/') ? model.split('/')[1] : (model || "NLLB");
    return {
      className: "ai",
      text: `🤗 HF (${shortName})`
    };
  }
  if (source === "openrouter" || (model && model.includes('/'))) {
    const shortName = model && model.includes('/') ? model.split('/')[1] : (model || "AI");
    return {
      className: "ai",
      text: `🤖 AI (${shortName})`
    };
  }
  return {
    className: "google",
    text: "🌐 Google Translate"
  };
}

function updateFloatingBadge(source = currentEngine, model = userOpenRouterModel) {
  ensureFloatingBoxAttached();
  if (!floatingBox) return;

  const badge = floatingBox.querySelector("#yt-uz-source-badge");
  const badgeText = floatingBox.querySelector("#yt-uz-source-text");
  const flagSpan = floatingBox.querySelector("#yt-floating-flag");

  if (flagSpan) {
    const pills = { uz: "🇺🇿 UZ", kaa: "🇺🇿 KAA", ru: "🇷🇺 RU", en: "🇬🇧 EN" };
    flagSpan.textContent = pills[currentTargetLang] || "🇺🇿 UZ";
  }

  if (badge && badgeText) {
    const info = getBadgeInfo(source, model);
    badge.className = `yt-uz-source-badge ${info.className}`;
    badgeText.textContent = info.text;
  }
}

function createFloatingBox() {
  let existing = document.querySelector(".yt-uzbek-floating-box");
  const moviePlayer = document.getElementById("movie_player") || document.querySelector(".html5-video-player");

  if (existing) {
    floatingBox = existing;
    if (moviePlayer && floatingBox.parentElement !== moviePlayer) {
      moviePlayer.appendChild(floatingBox);
    }
    return;
  }

  floatingBox = document.createElement("div");
  floatingBox.className = "yt-uzbek-floating-box";
  const info = getBadgeInfo(currentEngine, userOpenRouterModel);
  const pills = { uz: "🇺🇿 UZ", kaa: "🇺🇿 KAA", ru: "🇷🇺 RU", en: "🇬🇧 EN" };
  const flagText = pills[currentTargetLang] || "🇺🇿 UZ";

  floatingBox.innerHTML = `
    <div class="yt-uz-header-row">
      <span class="yt-lang-pill" id="yt-floating-flag">${flagText}</span>
      <span id="yt-uz-source-badge" class="yt-uz-source-badge ${info.className}">
        <span class="badge-pulse-dot"></span>
        <span id="yt-uz-source-text">${info.text}</span>
      </span>
    </div>
    <div class="uz-text" id="yt-uz-text"></div>
  `;

  if (moviePlayer) {
    moviePlayer.appendChild(floatingBox);
  } else {
    document.body.appendChild(floatingBox);
  }
}

function showTemporaryNotice(text, timeout = 2500) {
  ensureFloatingBoxAttached();
  if (!floatingBox) return;

  const textBox = floatingBox.querySelector(".uz-text");
  if (textBox) textBox.textContent = text;
  floatingBox.classList.add("visible");

  clearTimeout(floatingBox._hideTimer);
  floatingBox._hideTimer = setTimeout(() => {
    if (!showSubtitles || activeSegmentIndex === -1) {
      floatingBox.classList.remove("visible");
    }
  }, timeout);
}

function updateSubtitleDisplay(text, source = currentEngine, model = userOpenRouterModel) {
  if (!showSubtitles) {
    if (floatingBox) floatingBox.classList.remove("visible");
    return;
  }
  ensureFloatingBoxAttached();
  if (!floatingBox) return;

  const textBox = floatingBox.querySelector(".uz-text");
  if (textBox) textBox.textContent = text;

  updateFloatingBadge(source, model);
  floatingBox.classList.add("visible");
}

function hideSubtitleDisplay() {
  if (floatingBox) floatingBox.classList.remove("visible");
}

let aiWatcherInterval = null;

function stopAiUpgradeWatcher() {
  if (aiWatcherInterval) {
    clearInterval(aiWatcherInterval);
    aiWatcherInterval = null;
  }
}

function startAiUpgradeWatcher(videoId, voice) {
  stopAiUpgradeWatcher();
  let attempts = 0;
  aiWatcherInterval = setInterval(async () => {
    attempts++;
    if (attempts > 120 || currentVideoId !== videoId || !isDubEnabled) {
      stopAiUpgradeWatcher();
      return;
    }
    try {
      const res = await fetch(`${BACKEND_URL}/api/dub/upgrades?video_id=${videoId}&voice=${voice}&target_lang=${encodeURIComponent(currentTargetLang || "uz")}`);
      if (!res.ok) return;
      if (currentVideoId !== videoId || !isDubEnabled) return;
      const upData = await res.json();
      if (currentVideoId !== videoId || !isDubEnabled) return;
      if (upData.has_upgrade && upData.timeline && upData.timeline.length > 0) {
        applyAiUpgrade(upData);

        // Agar timelinedagi barcha gaplar AI ga o'tib bo'lgan bo'lsa va 5 ta so'rov o'tgan bo'lsa
        const hasGoogle = timeline.some(s => s.source === "google");
        if (!hasGoogle && attempts > 5) {
          isAiUpgradePending = false;
        }
      }
    } catch (e) {}
  }, 2500);
}

function deduplicateTimeline(list) {
  if (!list || list.length <= 1) return list;
  list.sort((a, b) => a.start - b.start);
  const result = [];
  for (const seg of list) {
    if (result.length === 0) {
      result.push(seg);
      continue;
    }
    const last = result[result.length - 1];
    const isSameText = seg.uzbek_text && last.uzbek_text && (seg.uzbek_text.trim().toLowerCase() === last.uzbek_text.trim().toLowerCase());
    const isSameOriginal = seg.original_text && last.original_text && (seg.original_text.trim().toLowerCase() === last.original_text.trim().toLowerCase());
    const isCloseTime = Math.abs(seg.start - last.start) < 0.65;

    if (isCloseTime || isSameText || isSameOriginal) {
      // Bir xil yoki dublikat gap topildi!
      if (seg.source !== "google" && last.source === "google") {
        result[result.length - 1] = seg;
      }
      // Aks holda ikkinchi takroriy nusxani tashlab yuboramiz (qayta aytilmaydi)
      continue;
    }

    // Ketma-ket gaplar orasidagi so'z takrorini (tail-to-head overlap) tozalash
    if (last.uzbek_text && seg.uzbek_text) {
      const prevWords = last.uzbek_text.trim().split(/\s+/);
      const currWords = seg.uzbek_text.trim().split(/\s+/);
      const maxCheck = Math.min(prevWords.length, currWords.length, 4);
      for (let k = maxCheck; k >= 1; k--) {
        const prevTail = prevWords.slice(-k).map(w => w.toLowerCase().replace(/[.,!?;:ʻʼ'"]/g, ''));
        const currHead = currWords.slice(0, k).map(w => w.toLowerCase().replace(/[.,!?;:ʻʼ'"]/g, ''));
        if (prevTail.join(' ') === currHead.join(' ')) {
          const trimmedWords = currWords.slice(k);
          if (trimmedWords.length > 0) {
            seg.uzbek_text = trimmedWords.join(' ');
          }
          break;
        }
      }
    }

    result.push(seg);
  }
  return result;
}

// Faqat joriy chalinayotgan audioni to'xtatish (audioPool dagi preloaded fayllarni saqlab qoladi)
function stopCurrentAudio() {
  activeAudioId++;
  pendingHandoffIndex = -1;

  if (currentAudio) {
    try {
      currentAudio.onended = null;
      currentAudio.oncanplay = null;
      currentAudio.onerror = null;
      currentAudio.pause();
      currentAudio.currentTime = 0;
      currentAudio._hasEnded = true;
    } catch (e) {}
    currentAudio = null;
  }
}

// Barcha chalayotgan va yuklanayotgan audiolarni zudlik bilan yo'q qilish (Total Teardown)
function stopAllAudios() {
  stopCurrentAudio();

  for (const [idx, audio] of audioPool.entries()) {
    try {
      audio.onended = null;
      audio.oncanplay = null;
      audio.onerror = null;
      audio.pause();
      audio.currentTime = 0;
      audio._hasEnded = true;
      audio.removeAttribute("src");
      audio.src = "";
      audio.load();
      if (audio.parentElement) {
        audio.parentElement.removeChild(audio);
      }
    } catch (e) {}
  }
  audioPool.clear();

  // Audio container'dagi har qanday qolib ketgan audio elementlarni to'liq tozalash
  const container = document.getElementById("yt-uzbek-audio-container");
  if (container) {
    const looseAudios = container.querySelectorAll("audio");
    looseAudios.forEach(aud => {
      try {
        aud.onended = null;
        aud.oncanplay = null;
        aud.onerror = null;
        aud.pause();
        aud.removeAttribute("src");
        aud.src = "";
        aud.load();
        if (aud.parentElement) aud.parentElement.removeChild(aud);
      } catch (e) {}
    });
    container.innerHTML = "";
  }
}

function applyAiUpgrade(upData) {
  if (!upData.timeline || upData.timeline.length === 0) return;

  let upgradedCount = 0;
  const currentPlayIndex = activeSegmentIndex;

  for (const upSeg of upData.timeline) {
    const matchIdx = timeline.findIndex(s => Math.abs(s.start - upSeg.start) < 0.55);
    if (matchIdx !== -1) {
      // Agar mavjud gap Google bo'lsa, uni yuqori sifatli AI ga o'tkazamiz
      if (timeline[matchIdx].source === "google") {
        if (matchIdx === currentPlayIndex) {
          timeline[matchIdx].uzbek_text = upSeg.uzbek_text;
          timeline[matchIdx].source = upSeg.source;
          timeline[matchIdx].model = upSeg.model;
          updateSubtitleDisplay(upSeg.uzbek_text, upSeg.source, upSeg.model);
          upgradedCount++;
        } else if (matchIdx > currentPlayIndex) {
          timeline[matchIdx].uzbek_text = upSeg.uzbek_text;
          timeline[matchIdx].audio_url = upSeg.audio_url;
          timeline[matchIdx].source = upSeg.source;
          timeline[matchIdx].model = upSeg.model;
          timeline[matchIdx]._failed = false;

          if (audioPool.has(matchIdx)) {
            const oldAudio = audioPool.get(matchIdx);
            try {
              oldAudio.pause();
              oldAudio.currentTime = 0;
            } catch (e) {}
            audioPool.delete(matchIdx);
          }
          upgradedCount++;
        }
      }
    }
  }

  // Qat'iy deduplikatsiya
  const currentSeg = (activeSegmentIndex >= 0 && activeSegmentIndex < timeline.length) ? timeline[activeSegmentIndex] : null;
  timeline = deduplicateTimeline(timeline);
  if (currentSeg) {
    const realIdx = timeline.findIndex(s => Math.abs(s.start - currentSeg.start) < 0.2);
    if (realIdx !== -1) {
      activeSegmentIndex = realIdx;
    }
  }

  // Agar timelinedagi barcha gaplar AI bo'lsa, kutish holatini o'chiramiz
  const remainingGoogle = timeline.filter(s => s.source === "google").length;
  if (remainingGoogle === 0 && timeline.length > 0) {
    isAiUpgradePending = false;
  }

  lastTranslationEngine = upData.engine;
  lastTranslationModel = upData.model;
  lastAiCount = timeline.filter(s => s.source === "openrouter" || s.source === "huggingface" || s.source === "openai").length;
  lastGoogleCount = timeline.filter(s => s.source === "google").length;
  const shortTarget = upData.model.includes('/') ? upData.model.split('/')[1] : upData.model;
  statusMessage = `Faol (${timeline.length} ta gap • 🤖 AI: ${lastAiCount} ta)`;

  updateFloatingBadge(lastTranslationEngine, lastTranslationModel);

  if (upgradedCount > 0 && lastAiCount >= 3) {
    let badgeName = `🤖 AI: ${shortTarget}`;
    if (upData.engine === "huggingface") {
      badgeName = `🤗 HF: ${shortTarget}`;
    } else if (upData.engine === "openai") {
      badgeName = `🟢 OpenAI: ${shortTarget}`;
    }
    showTemporaryNotice(`✨ Dublyaj yuqori sifatli AI ga o'tdi! [${badgeName}]`, 3500);
    logDiagnostic("INFO", `Timeline AI ga muvaffaqiyatli almashtirildi: ${upgradedCount} ta gap`);
  }
}

// Xavfsiz audio to'xtatish va xotirani tozalash
function resetAudioState() {
  stopAiUpgradeWatcher();
  isAiUpgradePending = false;
  timeline = [];
  activeSegmentIndex = -1;
  pendingHandoffIndex = -1;
  lastPlayedSegIndex = -1;
  lastPlayedText = "";
  lastPlayedWallTime = 0;
  lastPlayedVideoTime = 0;
  playedSegmentKeys.clear();
  stopAllAudios();
  hideSubtitleDisplay();
  isLoadingWindow = false;
}

async function extractYouTubePlayerCaptions() {
  try {
    const moviePlayer = document.getElementById("movie_player") || document.querySelector(".html5-video-player");
    let captionTracks = [];
    if (moviePlayer && typeof moviePlayer.getPlayerResponse === "function") {
      try {
        const resp = moviePlayer.getPlayerResponse();
        captionTracks = resp?.captions?.playerCaptionsTracklistRenderer?.captionTracks || [];
      } catch (e) {}
    }

    if (!captionTracks.length) {
      const scripts = document.querySelectorAll("script");
      for (const s of scripts) {
        if (s.textContent && s.textContent.includes("captionTracks")) {
          const match = s.textContent.match(/"captionTracks":\s*(\[[^\]]+\])/);
          if (match) {
            try {
              captionTracks = JSON.parse(match[1]);
              if (captionTracks.length) break;
            } catch (e) {}
          }
        }
      }
    }

    if (!captionTracks || !captionTracks.length) return null;

    let bestTrack = captionTracks.find(t => t.languageCode === "en" || (t.languageCode && t.languageCode.startsWith("en"))) || captionTracks[0];
    if (!bestTrack || !bestTrack.baseUrl) return null;

    const jsonUrl = bestTrack.baseUrl.includes("&fmt=") ? bestTrack.baseUrl : `${bestTrack.baseUrl}&fmt=json3`;
    const res = await fetch(jsonUrl);
    if (!res.ok) return null;
    const json = await res.json();
    if (!json || !json.events || !Array.isArray(json.events)) return null;

    const rawSnippets = [];
    for (const ev of json.events) {
      if (!ev.segs || !Array.isArray(ev.segs) || !ev.segs.length) continue;
      const text = ev.segs.map(s => s.utf8 || "").join("").trim();
      if (!text || text === "\n") continue;
      const start = (ev.tStartMs || 0) / 1000.0;
      const duration = (ev.dDurationMs || 2000) / 1000.0;
      rawSnippets.push({
        start: start,
        duration: duration,
        end: start + duration,
        text: text,
        source_lang: bestTrack.languageCode || "auto"
      });
    }
    return rawSnippets.length ? rawSnippets : null;
  } catch (e) {
    return null;
  }
}

async function loadDubbingWindow(videoId, startTime = 0, isAppend = false, customSubtitles = null) {
  if (!videoId) return;

  currentVideoId = videoId;
  const reqId = ++windowRequestId;
  isLoadingWindow = true;

  if (!isAppend) {
    if (activeFetchController) {
      try { activeFetchController.abort(); } catch (e) {}
    }
    activeFetchController = new AbortController();

    resetAudioState();
    isLoadingWindow = true;
    statusMessage = "Tayyorlanmoqda...";
    const langLabels = { uz: "O'zbekcha", kaa: "Qoraqalpoqcha", ru: "Ruscha", en: "Inglizcha" };
    const curLabel = langLabels[currentTargetLang] || "O'zbekcha";
    showTemporaryNotice(`⏳ ${curLabel} dublyaj yuklanmoqda...`, 2000);
    setPlayerStatus("preparing", `⏳ ${curLabel} dublyaj tayyorlanmoqda...`);
  }

  // 45 soniyalik timeout (tarjima yoki og'ir modellar javob berishini kutish uchun)
  const timeoutId = setTimeout(() => {
    if (activeFetchController && !isAppend) {
      try { activeFetchController.abort(); } catch (e) {}
    }
  }, 45000);

  const fetchSignal = activeFetchController ? activeFetchController.signal : undefined;

  try {
    const res = await fetch(`${BACKEND_URL}/api/dub`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: fetchSignal,
      body: JSON.stringify({
        video_id: videoId,
        voice: currentVoice,
        current_time: startTime,
        window_seconds: isAppend ? 90 : 45,
        engine: currentEngine,
        openrouter_model: userOpenRouterModel || undefined,
        openai_model: (currentEngine === "openai" ? (userOpenRouterModel ? userOpenRouterModel.replace(/^openai:/, '') : "gpt-5.6-luna") : "gpt-5.6-luna"),
        target_lang: currentTargetLang || "uz",
        video_title: getVideoTitle(),
        client_subtitles: customSubtitles || undefined
      })
    });

    clearTimeout(timeoutId);

    // Agar boshqa videoga o'tilgan bo'lsa, bu natijani tashlaymiz
    if (videoId !== currentVideoId) return;

    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }

    const data = await res.json();
    if (videoId !== currentVideoId) return;

    if (data && data.success && data.timeline && data.timeline.length > 0) {
      windowStart = data.window_start || startTime;
      windowEnd = data.window_end || (startTime + 90);

      lastTranslationEngine = data.translation_engine || "google_semantic";
      lastTranslationModel = data.translation_model || "Google Translate";
      lastAiCount = data.ai_count || 0;
      lastGoogleCount = data.google_count || 0;
      lastWarnings = data.warnings || [];
      updateFloatingBadge(lastTranslationEngine, lastTranslationModel);

      if (isAppend) {
        if (videoId !== currentVideoId) return;
        for (const seg of data.timeline) {
          const matchIdx = timeline.findIndex(s => Math.abs(s.start - seg.start) < 0.55);
          if (matchIdx === -1) {
            timeline.push(seg);
          } else if (timeline[matchIdx].source === "google" && (seg.source === "openai" || seg.source === "openrouter" || seg.source === "huggingface")) {
            // Faqat Google bo'lsa AI ga ko'taramiz, AI bo'lsa Google ga aslo qaytarmaymiz!
            timeline[matchIdx] = seg;
          }
        }
        const currentSeg = (activeSegmentIndex >= 0 && activeSegmentIndex < timeline.length) ? timeline[activeSegmentIndex] : null;
        timeline = deduplicateTimeline(timeline);
        if (currentSeg) {
          const realIdx = timeline.findIndex(s => Math.abs(s.start - currentSeg.start) < 0.2);
          if (realIdx !== -1) {
            activeSegmentIndex = realIdx;
          }
        }

        if ((currentEngine === "openai" || currentEngine === "huggingface" || currentEngine === "openrouter") && lastTranslationEngine !== "original") {
          startAiUpgradeWatcher(videoId, currentVoice);
        }
      } else {
        if (videoId !== currentVideoId) return;
        timeline = deduplicateTimeline(data.timeline);

        // Boshlang'ich 4 ta audio faylni darhol xotiraga yuklash (0.0s kechikish kafolati)
        for (let i = 0; i < Math.min(4, timeline.length); i++) {
          getOrCreateAudio(i);
        }

        if (data.ai_upgrade_pending && lastTranslationEngine !== "original") {
          isAiUpgradePending = true;
          startAiUpgradeWatcher(videoId, currentVoice);
          setPlayerStatus("ready", "✅ Dublyaj tayyor", 2500);
        } else if (lastWarnings.length > 0) {
          showTemporaryNotice(`⚠️ ${lastWarnings[0]}`, 3500);
          setPlayerStatus("ready", "✅ Dublyaj tayyor", 2500);
        } else {
          isAiUpgradePending = false;
          stopAiUpgradeWatcher();
          const langLabels = { uz: "O'zbekcha", kaa: "Qoraqalpoqcha", ru: "Ruscha", en: "Inglizcha" };
          const lLabel = langLabels[currentTargetLang] || "O'zbekcha";
          if (lastTranslationEngine === "original") {
            showTemporaryNotice(`🌐 ${lLabel} asl subtitr yuklandi!`, 2000);
            setPlayerStatus("ready", `✅ ${lLabel} dublyaj tayyor (Asl til)`, 2500);
          } else {
            showTemporaryNotice(`✅ ${lLabel} ovoz tayyor!`, 2000);
            setPlayerStatus("ready", `✅ ${lLabel} dublyaj tayyor`, 2500);
          }
        }
        checkFastSync();
      }

      const engLabel = lastTranslationEngine === "original" 
        ? "🌐 Asl til" 
        : (lastAiCount > 0 ? `🤖 AI (${lastAiCount})` : `🌐 Google (${lastGoogleCount})`);
      statusMessage = `Faol (${timeline.length} ta gap • ${engLabel})`;
    } else {
      if (!isAppend && videoId === currentVideoId) {
        if (!customSubtitles) {
          const playerCaptions = await extractYouTubePlayerCaptions();
          if (playerCaptions && playerCaptions.length > 0) {
            logDiagnostic("INFO", `YouTube pleyeridan ${playerCaptions.length} ta subtitr olindi, qayta yuborilmoqda...`);
            return await loadDubbingWindow(videoId, startTime, false, playerCaptions);
          }
        }
        statusMessage = (data && data.error) ? data.error : "Dublyaj yaratib bo'lmadi";
        showTemporaryNotice(`⚠️ ${statusMessage}`, 4000);
        setPlayerStatus("off", "");
        disableDubbing();
      }
    }
  } catch (err) {
    clearTimeout(timeoutId);
    if (err.name === "AbortError" && videoId !== currentVideoId) {
      return; // Yangi videoga o'tish sababli bekor qilingan
    }
    if (videoId === currentVideoId && !isAppend) {
      if (err.name === "AbortError") {
        statusMessage = "Server javob berish vaqti tugadi";
        showTemporaryNotice("⚠️ Server javob berish vaqti tugadi.", 3500);
      } else {
        statusMessage = "Serverga ulanmadi";
        showTemporaryNotice("⚠️ Serverga ulanmadi! run_backend.bat ni yoqing.", 3500);
      }
      setPlayerStatus("off", "");
      disableDubbing();
    }
  } finally {
    clearTimeout(timeoutId);
    if (reqId === windowRequestId || videoId === currentVideoId) {
      isLoadingWindow = false;
    }
  }
}

function disableDubbing() {
  userExplicitPause = false;
  if (keepaliveAudioCtx && keepaliveAudioCtx.state === 'running') {
    try { keepaliveAudioCtx.suspend(); } catch (e) {}
  }
  resetAudioState();
  updateButtonState();
  setPlayerStatus("off", "");
}

let audioContainer = null;
function ensureAudioHost() {
  if (!audioContainer || !audioContainer.isConnected) {
    audioContainer = document.getElementById("yt-uzbek-audio-container");
    if (!audioContainer) {
      audioContainer = document.createElement("div");
      audioContainer.id = "yt-uzbek-audio-container";
      audioContainer.style.display = "none";
      document.body.appendChild(audioContainer);
    }
  }
}

function getOrCreateAudio(index) {
  if (index < 0 || index >= timeline.length) return null;

  if (audioPool.has(index)) {
    const cached = audioPool.get(index);
    if (!cached.error) return cached;
    audioPool.delete(index);
  }

  const seg = timeline[index];
  const audioUrl = `${BACKEND_URL}${seg.audio_url}`;
  const audio = new Audio(audioUrl);
  audio.preload = "auto";
  audio.volume = dubVolume / 100.0;

  ensureAudioHost();
  if (audioContainer) {
    audioContainer.appendChild(audio);
  }

  audio.addEventListener("error", () => {
    try {
      if (audio.parentElement) audio.parentElement.removeChild(audio);
    } catch (e) {}
    audioPool.delete(index);
  }, { once: true });

  audioPool.set(index, audio);
  return audio;
}

function pruneAudioPool(currentIndex) {
  if (audioPool.size > 25) {
    for (const [idx, aud] of audioPool.entries()) {
      // Joriy segmentdan 10 tadan ortiq orqada qolgan yoki 30 tadan ortiq oldindagi audio obyektlarini xotiradan tozalash
      if (idx < currentIndex - 10 || idx > currentIndex + 30) {
        try {
          aud.pause();
          aud.src = "";
          aud.load();
          if (aud.parentElement) {
            aud.parentElement.removeChild(aud);
          }
        } catch (e) {}
        audioPool.delete(idx);
      }
    }
  }
}

function preloadUpcoming(index) {
  getOrCreateAudio(index + 1);
  getOrCreateAudio(index + 2);
  getOrCreateAudio(index + 3);
  pruneAudioPool(index);
}

/**
 * Speech Alignment: Har bir segment uchun uning audio davomiyligi,
 * mavjud oynasi (seg.max_window) va joriy ijro vaqtiga qarab optimal tezlikni hisoblaydi.
 */
function computeSegmentTargetRate(seg, audioDuration, currentVideoTime) {
  const baseDur = seg.duration || 3.0;
  const maxWindow = seg.max_window || (baseDur + (seg.pause_after || 0.0));
  const audioDur = (audioDuration && !isNaN(audioDuration) && audioDuration > 0.1) ? audioDuration : baseDur;
  
  const elapsedDelay = Math.max(0, currentVideoTime - seg.start);
  const remainingWindow = Math.max(0.35, maxWindow - elapsedDelay);

  // 1. Agar audio mavjud oynadan (max_window) oshib ketgan bo'lsa:
  // Keyingi so'zlovchining vaqtiga xalal bermaslik uchun vaqtiga moslab tezlashtiramiz (maksimal 1.40x)
  if (audioDur > (remainingWindow - 0.05)) {
    const neededRate = audioDur / Math.max(0.25, remainingWindow - 0.04);
    return Math.min(1.40, Math.max(1.0, neededRate));
  }

  // 2. Agar audio asl gapdan biroz uzunroq bo'lsa, ammo max_window ichiga bemalol sig'sa:
  if (audioDur > baseDur) {
    const gentleRate = audioDur / (baseDur + Math.min(0.3, (maxWindow - baseDur) * 0.4));
    return Math.min(1.12, Math.max(1.0, gentleRate));
  }

  // 3. Agar audio asl gapdan juda qisqa bo'lsa:
  if (audioDur < (baseDur * 0.72) && baseDur > 2.0) {
    const gentleCadence = audioDur / (baseDur * 0.88);
    return Math.max(0.95, Math.min(1.0, gentleCadence));
  }

  return 1.0;
}

function checkFastSync() {
  const activeId = getVideoIdFromUrl();
  if (activeId !== currentVideoId) {
    onNavigateStart();
    if (activeId) {
      handleVideoChange(activeId);
    }
    return;
  }

  if (!isDubEnabled || !timeline || timeline.length === 0 || !videoElement || videoElement.paused) return;

  const currentTime = videoElement.currentTime;

  // Agar video boshidan qayta boshlangan bo'lsa (loop yoki restart)
  if (currentTime < 1.5 && lastPlayedVideoTime > 6.0) {
    playedSegmentKeys.clear();
    lastPlayedSegIndex = -1;
    lastPlayedText = "";
    lastPlayedWallTime = 0;
    lastPlayedVideoTime = 0;
  }

  if (windowEnd > 0 && currentTime >= (windowEnd - 30) && !isLoadingWindow) {
    loadDubbingWindow(currentVideoId, windowEnd, true);
  }

  const baseVideoRate = videoElement ? videoElement.playbackRate : 1.0;

  // 1. Jonli Drift Korreksiyasi (Har 40ms da tekshiriladi)
  // Ovoz balandligi (pitch) mutlaqo buzilmasligi uchun preservesPitch = true
  if (currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded && currentAudio.duration > 0 && activeSegmentIndex >= 0) {
    currentAudio.preservesPitch = true;
    currentAudio.mozPreservesPitch = true;
    currentAudio.webkitPreservesPitch = true;

    const curSeg = timeline[activeSegmentIndex];
    if (curSeg) {
      const segRate = curSeg._calibratedRate || 1.0;
      const elapsedInSegment = Math.max(0, currentTime - curSeg.start);
      const expectedAudioTime = elapsedInSegment * segRate;
      const liveDrift = expectedAudioTime - currentAudio.currentTime;

      if (liveDrift > 0.18) {
        // Audio video ortidan qolmoqda: yetkazib olish uchun tezlashadi
        currentAudio.playbackRate = Math.min(1.25, segRate * 1.15) * baseVideoRate;
      } else if (liveDrift < -0.15) {
        // Audio oldinga o'tib ketyapti: sekinlashadi va video yetib olishini kutadi
        currentAudio.playbackRate = Math.max(0.85, segRate * 0.85) * baseVideoRate;
      } else {
        // Sinxron: mo'ljallangan kalibrlangan tezlikda davom etadi
        currentAudio.playbackRate = segRate * baseVideoRate;
      }
    }
  }

  const syncTime = currentTime + 0.05;

  // Segmentni aniqlash
  const segIndex = timeline.findIndex(seg => {
    return syncTime >= seg.start && syncTime < (seg.start + (seg.max_window || seg.duration));
  });

  if (segIndex !== -1) {
    const curSeg = timeline[segIndex];
    const segKey = `${Math.round(curSeg.start * 10)}_${Math.round(curSeg.end * 10)}`;

    if (segIndex !== activeSegmentIndex) {
      // Bir marta ijro etilgan gap normal oqimda hech qachon qayta boshlanmaydi
      if (playedSegmentKeys.has(segKey)) {
        return;
      }

      if (timeline[segIndex]._failed) {
        activeSegmentIndex = segIndex;
        updateSubtitleDisplay(timeline[segIndex].uzbek_text, timeline[segIndex].source || "google", timeline[segIndex].model || "");
        return;
      }

      const isCurrentAudioStillSpeaking = currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded && (currentAudio.duration - currentAudio.currentTime) > 0.08;

      if (isCurrentAudioStillSpeaking && segIndex > activeSegmentIndex) {
        const curSegRate = (currentAudio.playbackRate > 0) ? currentAudio.playbackRate : 1.0;
        const remainSecs = (currentAudio.duration - currentAudio.currentTime) / curSegRate;

        // Agar avvalgi suxandonning faqat oxirgi nafasi / 0.35s gacha dumi qolgan bo'lsa:
        // Keyingi odamning nutqini o'z vaqtida (lipsync buzilmasdan) boshlash uchun
        // avvalgi audioni darhol to'xtatamiz va yangi odamni 0-sekunddan to'liq boshlaymiz!
        if (remainSecs <= 0.35) {
          stopCurrentAudio();
          playSegment(segIndex, 0);
          return;
        }

        // Agar hali tugamagan bo'lsa (Gap Daxlsizligi Kafolati):
        currentAudio.preservesPitch = true;
        const catchupRate = Math.min(1.40, Math.max(1.18, 1.08 + (remainSecs * 0.25))) * baseVideoRate;
        currentAudio.playbackRate = catchupRate;
        pendingHandoffIndex = segIndex;
        return;
      }

      pendingHandoffIndex = -1;
      playSegment(segIndex, 0);
    } else if (currentAudio && currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded && !videoElement.paused) {
      currentAudio.play().catch(() => {});
    }
  } else {
    // Gaplar oralig'ida (musiqa, nafas olish yoki sukunat)
    if (activeSegmentIndex !== -1) {
      const seg = timeline[activeSegmentIndex];
      const isStillSpeaking = currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded;
      const segEndBoundary = seg ? (seg.start + (seg.max_window || seg.duration)) : 0;
      if (!isStillSpeaking && currentTime >= segEndBoundary) {
        activeSegmentIndex = -1;
        hideSubtitleDisplay();
      }
    }
  }
}

function playSegment(index, seekOffset = 0) {
  const seg = timeline[index];
  if (!seg) return;

  const segKey = `${Math.round(seg.start * 10)}_${Math.round(seg.end * 10)}`;
  if (playedSegmentKeys.has(segKey)) {
    return;
  }

  const curVTime = videoElement ? videoElement.currentTime : 0;
  const isSameText = seg.uzbek_text && lastPlayedText && (seg.uzbek_text.trim().toLowerCase() === lastPlayedText.trim().toLowerCase());
  if (isSameText && Math.abs(curVTime - lastPlayedVideoTime) < 3.0) {
    return;
  }

  playedSegmentKeys.add(segKey);
  lastPlayedSegIndex = index;
  lastPlayedText = seg.uzbek_text || "";
  lastPlayedWallTime = Date.now();
  lastPlayedVideoTime = curVTime;

  const thisVideoId = currentVideoId;
  activeSegmentIndex = index;
  pendingHandoffIndex = -1;

  // Avvalgi chalinayotgan audioni to'xtatamiz (audioPool dagi preloaded fayllarni saqlab qolgan holda)
  stopCurrentAudio();
  const thisAudioId = activeAudioId;

  updateSubtitleDisplay(seg.uzbek_text, seg.source || "google", seg.model || "");

  const audio = getOrCreateAudio(index);
  if (!audio) return;

  audio._hasEnded = false;
  audio.preservesPitch = true;
  audio.mozPreservesPitch = true;
  audio.webkitPreservesPitch = true;
  audio.volume = dubVolume / 100.0;

  audio.onended = () => {
    audio._hasEnded = true;
    if (activeAudioId !== thisAudioId || currentVideoId !== thisVideoId) return;
    if (pendingHandoffIndex !== -1 && pendingHandoffIndex > index) {
      const nextIdx = pendingHandoffIndex;
      pendingHandoffIndex = -1;
      const nextSeg = timeline[nextIdx];
      const curVT = videoElement ? videoElement.currentTime : 0;
      if (nextSeg && curVT >= (nextSeg.start - 0.15)) {
        playSegment(nextIdx, 0);
        return;
      }
    }
  };

  currentAudio = audio;

  const doPlay = () => {
    // Agar shu orada boshqa segment boshlangan bo'lsa, audio o'chirilgan bo'lsa yoki boshqa videoga o'tilgan bo'lsa, ASLO chalmaymiz!
    if (activeAudioId !== thisAudioId || currentVideoId !== thisVideoId || !isDubEnabled || (videoElement && videoElement.paused)) {
      return;
    }
    const baseVideoRate = videoElement ? videoElement.playbackRate : 1.0;
    const curPlaybackTime = videoElement ? videoElement.currentTime : seg.start;
    const audioDur = (audio.duration && !isNaN(audio.duration) && audio.duration > 0.1) ? audio.duration : seg.duration;

    // Speech Alignment: Original speaker timeline'iga moslashgan kalibrlangan tezlik
    const calibratedRate = computeSegmentTargetRate(seg, audioDur, curPlaybackTime);
    seg._calibratedRate = calibratedRate;

    audio.preservesPitch = true;
    audio.mozPreservesPitch = true;
    audio.webkitPreservesPitch = true;
    audio.playbackRate = calibratedRate * baseVideoRate;

    // Har doim audio boshidan (0 dan) chalish orqali birinchi so'zlar yutilishining oldini olamiz
    // Faqatgina foydalanuvchi timeline bo'yicha katta sakrash (scrubbing > 2.5s) qilgandagina seek qilamiz
    if (seekOffset > 2.5) {
      try { audio.currentTime = seekOffset * calibratedRate; } catch (e) {}
    } else {
      try { audio.currentTime = 0; } catch (e) {}
    }
    audio.play().catch(() => {});
  };

  let canPlayFired = false;
  let loadTimeout = null;

  const onCanPlay = () => {
    if (canPlayFired) return;
    canPlayFired = true;
    if (loadTimeout) clearTimeout(loadTimeout);
    audio.oncanplay = null;
    audio.onerror = null;
    doPlay();
  };

  const onError = () => {
    if (canPlayFired) return;
    canPlayFired = true;
    if (loadTimeout) clearTimeout(loadTimeout);
    audio.oncanplay = null;
    audio.onerror = null;
    if (activeAudioId !== thisAudioId || currentVideoId !== thisVideoId) return;
    console.warn(`[Dub] Audio yuklanmadi (${index}), keyingisiga o'tkazilmoqda:`, seg.audio_url);
    seg._failed = true;
    currentAudio = null;
  };

  audio.oncanplay = onCanPlay;
  audio.onerror = onError;

  const waitTimeoutMs = 9000;
  loadTimeout = setTimeout(() => {
    if (!canPlayFired) {
      if (audio.readyState >= 2) {
        onCanPlay();
      } else {
        console.warn(`[Dub] Audio yuklanish vaqti tugadi (${index}), o'tkazib yuborilmoqda`);
        onError();
      }
    }
  }, waitTimeoutMs);

  if (audio.readyState >= 2) {
    onCanPlay();
  } else {
    audio.load();
  }

  preloadUpcoming(index);
}

function stopAudio() {
  stopAllAudios();
  activeSegmentIndex = -1;
  hideSubtitleDisplay();
}

function onPlay() {
  userExplicitPause = false;
  ensureWebAudioKeepalive();
  if (isDubEnabled) {
    if (currentAudio && currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded) {
      currentAudio.play().catch(() => {});
    } else {
      checkFastSync();
    }
  }
}

function onPause() {
  if (isDubEnabled && !userExplicitPause) {
    // Agar foydalanuvchi o'zi ataylab pauza bosmagan bo'lsa
    // (masalan, boshqa dasturga o'tilganida Chrome/YouTube avtomatik to'xtatishga urinsa):
    const timeSinceInteraction = Date.now() - lastUserInteractionTime;
    if (timeSinceInteraction > 650 || document.hidden) {
      setTimeout(() => {
        if (isDubEnabled && !userExplicitPause && videoElement && videoElement.paused) {
          videoElement.play().catch(() => {});
        }
      }, 40);
      return;
    }
  }

  if (currentAudio && !currentAudio.paused) {
    currentAudio.pause();
  }
}

function onTimeUpdate() {
  if (isDubEnabled) {
    checkFastSync();
  }
}

function onSeeking() {
  if (isDubEnabled) {
    lastPlayedSegIndex = -1;
    lastPlayedText = "";
    lastPlayedWallTime = 0;
    lastPlayedVideoTime = 0;
    playedSegmentKeys.clear();
    stopAudio();
  }
}

function onSeeked() {
  if (!isDubEnabled || !videoElement) return;

  const curTime = videoElement.currentTime;
  const isOutsideWindow = curTime < (windowStart - 5) || curTime > (windowEnd + 5);

  if (isOutsideWindow) {
    loadDubbingWindow(currentVideoId, curTime, false);
  } else {
    stopAudio();
    checkFastSync();
  }
}

function onRateChange() {
  if (videoElement && currentAudio && activeSegmentIndex >= 0) {
    const seg = timeline[activeSegmentIndex];
    const segRate = (seg && seg._calibratedRate) ? seg._calibratedRate : 1.0;
    currentAudio.playbackRate = segRate * videoElement.playbackRate;
  }
}

function logDiagnostic(level, message) {
  try {
    chrome.runtime.sendMessage({ action: "LOG_DIAGNOSTIC", level, message }).catch(() => {});
  } catch (e) {}
}

function getNextSpeechTime() {
  if (!timeline || timeline.length === 0 || !videoElement) return null;
  const curT = videoElement.currentTime;
  const nextSeg = timeline.find(s => s.start > (curT + 0.1));
  return nextSeg ? nextSeg.start : null;
}

// Popup va Background bilan aloqa
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "TOGGLE_DUBBING") {
    isDubEnabled = !isDubEnabled;
    chrome.storage.local.set({ dubEnabled: isDubEnabled });
    updateButtonState();

    if (isDubEnabled) {
      const flagMap = { uz: "🇺🇿", ru: "🇷🇺", en: "🇬🇧" };
      const langNames = { uz: "O'zbekcha", ru: "Ruscha", en: "Inglizcha" };
      const curFlag = flagMap[currentTargetLang] || "🇺🇿";
      const curLangName = langNames[currentTargetLang] || "O'zbekcha";
      showTemporaryNotice(`${curFlag} ${curLangName} dublyaj yoqilmoqda (Alt+U)...`, 2000);
      const curTime = videoElement ? videoElement.currentTime : 0;
      loadDubbingWindow(currentVideoId || getVideoIdFromUrl(), curTime, false);
    } else {
      showTemporaryNotice("Dublyaj o'chirildi", 1500);
      disableDubbing();
    }
    sendResponse({ enabled: isDubEnabled });
    return true;
  } else if (request.action === "GET_STATUS") {
    const isSpeaking = !!(currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded);
    const nextTime = getNextSpeechTime();
    let currentSubtitleText = "";
    if (activeSegmentIndex >= 0 && activeSegmentIndex < timeline.length) {
      currentSubtitleText = timeline[activeSegmentIndex].uzbek_text || "";
    }

    sendResponse({
      dubEnabled: isDubEnabled,
      targetLang: currentTargetLang,
      voice: currentVoice,
      statusText: statusMessage,
      videoId: currentVideoId || getVideoIdFromUrl(),
      videoTitle: getVideoTitle(),
      translationEngine: lastTranslationEngine,
      translationModel: lastTranslationModel,
      isAiUpgradePending: isAiUpgradePending,
      targetEngine: currentEngine,
      targetModel: userOpenRouterModel,
      aiCount: lastAiCount,
      googleCount: lastGoogleCount,
      warnings: lastWarnings,
      isLoading: isLoadingWindow,
      isSpeaking: isSpeaking,
      activeSegmentIndex: activeSegmentIndex,
      totalSegments: timeline.length,
      nextSpeechTime: nextTime,
      currentSubtitleText: currentSubtitleText,
      isVideoPaused: !!(videoElement && videoElement.paused)
    });
  } else if (request.action === "UPDATE_CONFIG") {
    const wasEnabled = isDubEnabled;
    const langChanged = request.targetLang && currentTargetLang !== request.targetLang;
    const voiceChanged = currentVoice !== request.voice;
    const engineChanged = currentEngine !== request.translationEngine;
    const modelChanged = userOpenRouterModel !== request.openrouterModel;

    isDubEnabled = request.dubEnabled;
    if (request.targetLang) {
      currentTargetLang = request.targetLang;
    }
    currentVoice = request.voice || (currentTargetLang === "ru" ? "ru-RU-DmitryNeural" : (currentTargetLang === "en" ? "en-US-GuyNeural" : "uz-UZ-SardorNeural"));
    dubVolume = request.dubVolume !== undefined ? request.dubVolume : 100;
    showSubtitles = request.showSubtitles || false;
    currentEngine = request.translationEngine || "google";
    userOpenRouterModel = request.openrouterModel || "openrouter/free";

    // Tarjima modeli yoki tizimi o'zgarganda darhol veb dizayn va holatni yangilash
    lastTranslationEngine = currentEngine;
    lastTranslationModel = userOpenRouterModel;
    updateFloatingBadge(currentEngine, userOpenRouterModel);

    if (currentAudio) {
      currentAudio.volume = dubVolume / 100.0;
    }
    for (const [idx, audio] of audioPool.entries()) {
      audio.volume = dubVolume / 100.0;
    }

    if (!showSubtitles) {
      hideSubtitleDisplay();
    }

    updateButtonState();

    if (engineChanged || modelChanged || langChanged) {
      const badgeInfo = getBadgeInfo(currentEngine, userOpenRouterModel);
      showTemporaryNotice(`⚡ Model: ${badgeInfo.text}`, 2800);
      setPlayerStatus("preparing", `Model: ${badgeInfo.text}`, 2800);
    }

    if (isDubEnabled) {
      if (!wasEnabled || langChanged || voiceChanged || engineChanged || modelChanged) {
        if (activeFetchController) {
          try { activeFetchController.abort(); } catch (e) {}
        }
        resetAudioState();
        timeline = [];
        const curTime = videoElement ? videoElement.currentTime : 0;
        loadDubbingWindow(currentVideoId || getVideoIdFromUrl(), curTime, false);
      }
    } else {
      disableDubbing();
    }

    sendResponse({ success: true });
  }
  return true;
});
