/**
 * YouTube Uzbek Speaker - Content Script v8
 * 1. Faqat http://127.0.0.1:8000 da işlaydi.
 * Pleyer tugmasi CC tugmasidan keyin turadi; holat xabarlari yuqori öng HUD'da, subtitr pastki panelda.
 * 2. Standart: Google Translate (Semantik) - 0.2s ultra-tezkor.
 * 3. Qöşiqlar va instrumental oraliqlarni uzluksiz qöllab-quvvatlaydi.
 * 4. Windows soket uzilişi (WinError 10054) xatosini oldini oladi (xavfsiz audio töxtatiş).
 */

const BACKEND_URL = "http://127.0.0.1:8000";
const LANG_LABELS = { uz: "Özbekça", kaa: "Qoraqalpoqça", ru: "Rusça", en: "Inglizça" };
const LANG_SHORT = { uz: "UZ", kaa: "KAA", ru: "RU", en: "EN" };
const AI_SOURCES = new Set(["gemini", "openai", "openrouter", "huggingface"]);

let isDubEnabled = false;
let currentTargetLang = "uz";
let currentVoice = "auto";
let similarVoice = false;
// Inglizça ovoz darajasi: fast, medium yoki high
let voiceQuality = "fast";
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
let nextAppendAt = 0;
// Keyingi oynani tayyorlab bölmadi: sababi aytilgan, video endi kutdirilmaydi
let isAppendFailed = false;
let lastSyncedTime = null;
// Sahifa yangilanmay boşqa videoga ötildi, <video> esa hali eskisini körsatyapti
let oldStreamUntil = 0;
let staleTitles = null;
const OLD_STREAM_MAX_MS = 4000;
const REQUEST_TIMEOUT_MS = 75000;

let lastTranslationEngine = "google_semantic";
let lastTranslationModel = "Google Translate";
let lastAiCount = 0;
let lastGoogleCount = 0;
let lastWarnings = [];
let voiceFailure = "";

let activeSegmentIndex = -1;
let currentAudio = null;
let statusMessage = "Tayyor";

const audioPool = new Map();
let activeFetchController = null;
let isAiUpgradePending = false;
let aiUpgradeAnnounced = false;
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
let isOrphaned = false;

// Sozlamalarni yuklaş
chrome.storage.local.get({
  dubEnabled: false,
  targetLang: "uz",
  voice: "auto",
  similarVoice: false,
  voiceQuality: "fast",
  dubVolume: 100,
  showSubtitles: false,
  translationEngine: "google",
  openrouterModel: "openrouter/free",
  prepareSeconds: {}
}).then(settings => {
  readyGate.setLearned(settings.prepareSeconds);
  isDubEnabled = settings.dubEnabled;
  currentTargetLang = settings.targetLang || "uz";
  currentVoice = settings.voice || "auto";
  similarVoice = !!settings.similarVoice;
  voiceQuality = settings.voiceQuality;
  dubVolume = settings.dubVolume !== undefined ? settings.dubVolume : 100;
  showSubtitles = settings.showSubtitles || false;
  currentEngine = settings.translationEngine || "google";
  userOpenRouterModel = plainModelName(settings.openrouterModel) || "openrouter/free";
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

function readTitles() {
  const heading = document.querySelector("h1.ytd-watch-metadata yt-formatted-string, #title h1 yt-formatted-string, #container > h1 > yt-formatted-string");
  return [
    document.querySelector("meta[name='title']")?.content,
    heading?.textContent,
    document.title.replace(/^\(\d+\)\s*/, "").replace(/\s*-\s*YouTube$/i, "")
  ].map(title => (title || "").trim()).filter(Boolean);
}

/** Video nomi; boşqa videoga endi ötilgan bölsa eski nom örniga böş matn (tarjimaga notöğri mavzu bermaslik uçun). */
function getVideoTitle() {
  return readTitles().find(title => !staleTitles?.has(title)) || "";
}

function init() {
  installBackgroundPlaybackKeepalive();
  bindVideoElement();
  injectPlayerControls();
  createFloatingBox();

  // YouTube SPA hodisalari (Video almaştirişni 100% işonçli uşlaş)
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

  // Uzluksiz video va tugma tekşiruvi (har 500 ms)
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

// Yangi videoga ötiş boşlanganda (faqat video ID özgargandagina töxtatiş)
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

  // Bir xil video uçun qayta-qayta kelgan hodisalarni filtrlaş (sörovni behuda uzmaslik uçun)
  if (newVideoId === currentVideoId && (isLoadingWindow || windowEnd > 0)) {
    return;
  }

  if (activeFetchController) {
    try { activeFetchController.abort(); } catch (e) {}
    activeFetchController = null;
  }
  const isNavigation = currentVideoId !== null && currentVideoId !== newVideoId;
  if (isNavigation) {
    staleTitles = new Set(readTitles());
    oldStreamUntil = Date.now() + OLD_STREAM_MAX_MS;
  }
  currentVideoId = newVideoId;
  resetAudioState();
  windowRequestId++;
  isLoadingWindow = false;

  bindVideoElement();
  injectPlayerControls();
  updateButtonState();

  if (isDubEnabled && currentVideoId) {
    // Eski videoning vaqti yangi videoga tegişli emas
    const curTime = isNavigation ? startTimeFromUrl(window.location.href) : (videoElement?.currentTime || 0);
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
    videoElement.removeEventListener("emptied", onStreamChanged);

    videoElement.addEventListener("play", onPlay);
    videoElement.addEventListener("pause", onPause);
    videoElement.addEventListener("seeking", onSeeking);
    videoElement.addEventListener("seeked", onSeeked);
    videoElement.addEventListener("timeupdate", onTimeUpdate);
    videoElement.addEventListener("ratechange", onRateChange);
    videoElement.addEventListener("emptied", onStreamChanged);
  }
}

function onStreamChanged() {
  oldStreamUntil = 0;
  lastSyncedTime = null;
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
      // Eşitilmas darajada past signal (0.00001) - brauzerga tab audio öynayotganini bildiradi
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

  // 1. YouTube fon rejimida (boşqa tab/dasturda) töxtatişiga qarşi visibility hodisalarini neytrallaş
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

  // 2. Foydalanuvçi ataylab töxtatganini aniqlaş (Play / Pause gesture tracking)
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
  // "Video paused. Continue watching?" dialogi MAIN world skriptida (keepalive_main.js) boşqariladi.
}

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

function getMoviePlayer() {
  return document.getElementById("movie_player") || document.querySelector(".html5-video-player");
}

// Pleyer tugmasi ikonkasi: logotipdagi nutq pufakçasi + ovoz tölqini (YouTube uslubidagi oq kontur)
function buildPlayerIcon() {
  const svg = svgEl("svg", { viewBox: "0 0 36 36", width: "100%", height: "100%", "aria-hidden": "true" });
  svg.appendChild(svgEl("path", {
    class: "ys-bubble",
    d: "M11.5 9.5h13a3.5 3.5 0 0 1 3.5 3.5v8a3.5 3.5 0 0 1-3.5 3.5H17.5l-4.5 3.8v-3.8h-1.5A3.5 3.5 0 0 1 8 21v-8a3.5 3.5 0 0 1 3.5-3.5z"
  }));
  const bars = [[12.6, 3.6], [15.7, 7.2], [18.8, 9.2], [21.9, 5.4]];
  bars.forEach(([x, h], i) => {
    svg.appendChild(svgEl("rect", {
      class: `ys-bar ys-bar-${i + 1}`,
      x: String(x - 0.95), y: String(17 - h / 2), width: "1.9", height: String(h), rx: "0.95"
    }));
  });
  return svg;
}

// Tugma YouTube'ning CC (subtitr) tugmasidan keyin, u bilan bir xil konteynerda turadi.
// Yangi YouTube pleyerida öng boşqaruv paneli içki guruhlarga bölingan, şuning uçun
// konteyner sifatida .ytp-right-controls emas, balki qöşni tugmaning öz ota-elementi olinadi.
function getButtonAnchor(rightControls) {
  const subtitlesBtn = rightControls.querySelector(".ytp-subtitles-button");
  if (subtitlesBtn && subtitlesBtn.parentNode) {
    return { parent: subtitlesBtn.parentNode, before: subtitlesBtn.nextSibling };
  }
  const settingsBtn = rightControls.querySelector(".ytp-settings-button");
  if (settingsBtn && settingsBtn.parentNode) {
    return { parent: settingsBtn.parentNode, before: settingsBtn };
  }
  return { parent: rightControls, before: rightControls.firstChild };
}

function ensureButtonPosition() {
  try {
    const rightControls = document.querySelector(".ytp-right-controls");
    if (!rightControls || !playerButton || !playerButton.isConnected) return;
    const { parent, before } = getButtonAnchor(rightControls);
    if (before === playerButton) return;
    if (playerButton.parentNode !== parent || playerButton.nextSibling !== before) {
      parent.insertBefore(playerButton, before);
    }
  } catch (e) {
    console.debug("[Dub] Tugma joylaşuvi:", e);
  }
}

function toggleDubbingFromUi(viaShortcut = false) {
  isDubEnabled = !isDubEnabled;
  chrome.storage.local.set({ dubEnabled: isDubEnabled });
  updateButtonState();

  if (isDubEnabled) {
    const curTime = videoElement ? videoElement.currentTime : 0;
    loadDubbingWindow(currentVideoId || getVideoIdFromUrl(), curTime, false);
  } else {
    disableDubbing();
    showTemporaryNotice(`Dublyaj o'chirildi${viaShortcut ? " (Alt+U)" : ""}`, 1500);
  }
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
  playerButton.type = "button";
  playerButton.setAttribute("aria-pressed", "false");
  playerButton.appendChild(buildPlayerIcon());

  const badge = document.createElement("span");
  badge.className = "ys-lang-badge";
  playerButton.appendChild(badge);

  playerButton.addEventListener("click", () => toggleDubbingFromUi(false));

  const { parent, before } = getButtonAnchor(rightControls);
  parent.insertBefore(playerButton, before);
  updateButtonState();
}

function updateButtonState() {
  if (!playerButton) return;
  const lang = LANG_SHORT[currentTargetLang] || "UZ";
  playerButton.classList.toggle("active", isDubEnabled);
  if (!isDubEnabled) {
    playerButton.classList.remove("preparing", "speaking");
  }
  playerButton.setAttribute("aria-pressed", String(isDubEnabled));
  const label = isDubEnabled ? `Dublyajni o'chirish (Alt+U)` : `${LANG_LABELS[currentTargetLang] || LANG_LABELS.uz} dublyaj (Alt+U)`;
  playerButton.setAttribute("aria-label", label);
  playerButton.title = label;
  const badge = playerButton.querySelector(".ys-lang-badge");
  if (badge) badge.textContent = lang;
}

// Ovoz eşitilayotganini pleyer tugmasida körsatiş (faqat holat özgarganda DOM ga tegadi)
let lastSpeakingState = false;
function syncSpeakingIndicator() {
  const speaking = !!(isDubEnabled && currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded);
  if (speaking === lastSpeakingState) return;
  lastSpeakingState = speaking;
  if (playerButton) playerButton.classList.toggle("speaking", speaking);
}

// ====================================================
// Holat HUD'i (pleyerning yuqori öng burçagidagi ixçam "pill")
// Barça bildirişnomalar şu yerda çiqadi; pastki panel faqat subtitr uçun.
// ====================================================
let statusPill = null;
let statusPillTimer = null;
let pillNoticeUntil = 0;

function ensureStatusPillAttached() {
  if (!statusPill) {
    statusPill = document.querySelector(".yt-uzbek-status-pill") || createStatusPill();
  }
  const moviePlayer = getMoviePlayer();
  const host = moviePlayer || document.body;
  if (statusPill.parentElement !== host) {
    host.appendChild(statusPill);
  }
}

function createStatusPill() {
  const pill = document.createElement("div");
  pill.className = "yt-uzbek-status-pill";
  pill.setAttribute("role", "status");
  pill.setAttribute("aria-live", "polite");

  const iconBox = document.createElement("span");
  iconBox.className = "uz-pill-icon-box";
  const text = document.createElement("span");
  text.className = "uz-pill-text";

  pill.append(iconBox, text);
  return pill;
}

function setPillIcon(iconBox, state) {
  iconBox.replaceChildren();
  if (state === "preparing") {
    const spinner = document.createElement("span");
    spinner.className = "uz-spinner";
    iconBox.appendChild(spinner);
  } else if (state === "speaking") {
    const wave = document.createElement("span");
    wave.className = "uz-soundwave";
    for (let i = 0; i < 4; i++) wave.appendChild(document.createElement("span"));
    iconBox.appendChild(wave);
  } else {
    const dot = document.createElement("span");
    dot.className = "uz-status-dot";
    iconBox.appendChild(dot);
  }
}

function renderPill(state, message, autoHideMs) {
  ensureStatusPillAttached();
  if (statusPillTimer) {
    clearTimeout(statusPillTimer);
    statusPillTimer = null;
  }

  statusPill.className = `yt-uzbek-status-pill visible state-${state}`;
  statusPill.querySelector(".uz-pill-text").textContent = message;
  setPillIcon(statusPill.querySelector(".uz-pill-icon-box"), state);

  if (autoHideMs > 0) {
    statusPillTimer = setTimeout(() => {
      if (statusPill) statusPill.classList.remove("visible");
    }, autoHideMs);
  }
}

function hideStatusPill() {
  if (statusPillTimer) {
    clearTimeout(statusPillTimer);
    statusPillTimer = null;
  }
  if (statusPill) statusPill.classList.remove("visible");
}

// Qisqa bildirişnoma. tone: info | ready | warn | error | ai
function showTemporaryNotice(text, timeout = 2500, tone = "info") {
  pillNoticeUntil = Date.now() + timeout;
  renderPill(tone, text, timeout);
}

function setPlayerStatus(state, message, autoHideMs = 0) {
  if (state === "off" || !isDubEnabled) {
    if (playerButton) playerButton.classList.remove("preparing", "speaking");
    lastSpeakingState = false;
    // Hozirgina körsatilgan xato/ogohlantirish xabarini darhol yaşirib yubormaslik
    if (Date.now() >= pillNoticeUntil) hideStatusPill();
    return;
  }

  if (playerButton) {
    playerButton.classList.add("active");
    playerButton.classList.toggle("preparing", state === "preparing");
  }
  renderPill(state, message, autoHideMs);
}

// ====================================================
// Subtitr paneli (pleyerning pastki qismida)
// ====================================================
function ensureFloatingBoxAttached() {
  if (!floatingBox) {
    floatingBox = document.querySelector(".yt-uzbek-floating-box") || buildFloatingBox();
  }
  const host = getMoviePlayer() || document.body;
  if (floatingBox.parentElement !== host) {
    host.appendChild(floatingBox);
  }
}

function getBadgeInfo(source = currentEngine, model = userOpenRouterModel) {
  const m = (model || "").toLowerCase();
  if (source === "original") {
    return { className: "original", text: "Asl til" };
  }
  if (source === "openai" || m.startsWith("gpt-") || m.startsWith("openai:")) {
    return { className: "openai", text: `OpenAI · ${model ? model.replace(/^openai:/, "") : "gpt-5.6-luna"}` };
  }
  if (source === "gemini" || m.startsWith("gemini")) {
    return { className: "ai", text: `Gemini · ${(model || "").replace(/^gemini[:-]/, "").replace(/^gemini-/, "")}` };
  }
  if (source === "huggingface" || source === "hf" || m.includes("nllb")) {
    const shortName = model && model.includes("/") ? model.split("/")[1] : (model || "NLLB");
    return { className: "ai", text: `HF · ${shortName}` };
  }
  if (source === "openrouter" || (model && model.includes("/"))) {
    const shortName = model && model.includes("/") ? model.split("/")[1] : (model || "AI");
    return { className: "ai", text: `AI · ${shortName}` };
  }
  return { className: "google", text: "Google Translate" };
}

function updateFloatingBadge(source = currentEngine, model = userOpenRouterModel) {
  ensureFloatingBoxAttached();

  const flagSpan = floatingBox.querySelector(".yt-lang-pill");
  if (flagSpan) flagSpan.textContent = LANG_SHORT[currentTargetLang] || "UZ";

  const badge = floatingBox.querySelector(".yt-uz-source-badge");
  const badgeText = floatingBox.querySelector(".yt-uz-source-text");
  if (badge && badgeText) {
    const info = getBadgeInfo(source, model);
    badge.className = `yt-uz-source-badge ${info.className}`;
    badgeText.textContent = info.text;
  }
}

function buildFloatingBox() {
  const box = document.createElement("div");
  box.className = "yt-uzbek-floating-box";

  const header = document.createElement("div");
  header.className = "yt-uz-header-row";

  const langPill = document.createElement("span");
  langPill.className = "yt-lang-pill";

  const badge = document.createElement("span");
  badge.className = "yt-uz-source-badge";
  const dot = document.createElement("span");
  dot.className = "badge-pulse-dot";
  const badgeText = document.createElement("span");
  badgeText.className = "yt-uz-source-text";
  badge.append(dot, badgeText);

  header.append(langPill, badge);

  const text = document.createElement("div");
  text.className = "uz-text";

  box.append(header, text);
  return box;
}

function createFloatingBox() {
  ensureFloatingBoxAttached();
  updateFloatingBadge(currentEngine, userOpenRouterModel);
}

function updateSubtitleDisplay(text, source = currentEngine, model = userOpenRouterModel) {
  if (!showSubtitles) {
    hideSubtitleDisplay();
    return;
  }
  ensureFloatingBoxAttached();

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
  let inFlight = false;
  // Server faqat şu vaqtdan keyin yangilangan ma'lumotni qaytaradi (butun timeline'ni har 2.5s da qayta yubormaydi)
  let lastUpgradeTimestamp = 0;
  aiWatcherInterval = setInterval(async () => {
    attempts++;
    if (attempts > 120 || currentVideoId !== videoId || !isDubEnabled) {
      stopAiUpgradeWatcher();
      return;
    }
    if (inFlight) return;
    inFlight = true;
    try {
      const params = new URLSearchParams({
        video_id: videoId,
        voice,
        target_lang: currentTargetLang || "uz",
        since: String(lastUpgradeTimestamp)
      });
      const res = await fetch(`${BACKEND_URL}/api/dub/upgrades?${params}`);
      if (!res.ok) return;
      if (currentVideoId !== videoId || !isDubEnabled) return;
      const upData = await res.json();
      if (currentVideoId !== videoId || !isDubEnabled) return;
      if (upData.has_upgrade && upData.timeline && upData.timeline.length > 0) {
        lastUpgradeTimestamp = upData.timestamp || lastUpgradeTimestamp;
        applyAiUpgrade(upData);

        // Agar timelinedagi barça gaplar AI ga ötib bölgan bölsa va 5 ta sörov ötgan bölsa
        const hasGoogle = timeline.some(s => s.source === "google");
        if (!hasGoogle && attempts > 5) {
          isAiUpgradePending = false;
        }
      }
    } catch (e) {
      console.debug("[Dub] AI yangilanişini olişda xatolik:", e);
    } finally {
      inFlight = false;
    }
  }, 2500);
}

let voiceWatcherInterval = null;
let voiceState = { status: "off", error: null, speakers: 0 };

function stopVoiceWatcher() {
  if (voiceWatcherInterval) {
    clearInterval(voiceWatcherInterval);
    voiceWatcherInterval = null;
  }
}

/** Avto rejimda suxandonlar aniqlangani sari kelgusi gaplarning ovozini yangilab boradi. */
function startVoiceWatcher(videoId) {
  stopVoiceWatcher();
  voiceState = { status: "off", error: null, speakers: 0 };
  if (currentVoice !== "auto") return;
  let inFlight = false;
  let version = -1;
  voiceWatcherInterval = setInterval(async () => {
    if (currentVideoId !== videoId || !isDubEnabled || currentVoice !== "auto") {
      stopVoiceWatcher();
      return;
    }
    if (inFlight || !videoElement) return;
    inFlight = true;
    try {
      const params = new URLSearchParams({
        video_id: videoId,
        target_lang: currentTargetLang || "uz",
        position: String(videoElement.currentTime),
        since: String(version)
      });
      const res = await fetch(`${BACKEND_URL}/api/dub/voices?${params}`);
      if (!res.ok) return;
      const data = await res.json();
      if (currentVideoId !== videoId || !isDubEnabled || currentVoice !== "auto") return;
      if (data.status === "failed" && voiceState.status !== "failed") {
        logDiagnostic("WARNING", data.error);
      }
      voiceState = data;
      version = data.version;
      // Inglizça gaplarning manzilini localVoice beradi: u faqat tayyor audioni körsatadi
      if (!localVoice.isActive()) applySegmentVoices(data.segments);
      // Aktyor izi suxandonlar aniqlangandan keyin tayyor böladi, şuning uçun kuzatiş davom etadi
      if ((data.status === "done" || data.status === "failed") && !data.timbre?.enabled) stopVoiceWatcher();
    } catch (e) {
      console.debug("[Dub] Suxandon ovozlarini olişda xatolik:", e);
    } finally {
      inFlight = false;
    }
  }, 2500);
}

// Yangi ovoz 2–4 soniyada tayyor böladi: bundan yaqin gap jim qolgandan köra eski ovozda aytilgani yaxşi
const IMMINENT_SECONDS = 5;

/** Faqat hali boşlanmagan gaplarning audiosini almaştiradi, çalinayotganiga tegmaydi. */
function applySegmentVoices(segments) {
  for (const voiced of segments) {
    const index = timeline.findIndex(s => Math.abs(s.start - voiced.start) < 0.02 && s.uzbek_text === voiced.uzbek_text);
    if (index === -1 || index === activeSegmentIndex || timeline[index].audio_url === voiced.audio_url) continue;
    // Boşlanişiga oz qolgan gap allaqaçon yuklangan: almaştirilsa keçikadi
    const lead = timeline[index].start - (videoElement?.currentTime ?? 0);
    if (audioPool.has(index) && lead < IMMINENT_SECONDS) continue;
    timeline[index].audio_url = voiced.audio_url;
    timeline[index]._failed = false;
    discardPooledAudio(index);
  }
}

function discardPooledAudio(index) {
  const audio = audioPool.get(index);
  if (!audio) return;
  audioPool.delete(index);
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  audio.remove();
}

// Dublyaj gapirayotganda fon biroz pasayadi, gap aniq eşitilsin
const BACKGROUND_UNDER_SPEECH = 0.6;
const backgroundSound = createBackgroundSound(BACKEND_URL);

/** Dasturning fon tovuşi; balandligi dublyaj kabi faqat popup'dan sozlanadi. */
function syncBackgroundSound() {
  if (!isDubEnabled || !videoElement || !currentVideoId || windowEnd === 0 || document.querySelector(".ad-showing")) {
    backgroundSound.stop();
    return;
  }
  backgroundSound.sync(videoElement, currentVideoId);
  const speaking = currentAudio && !currentAudio.paused && !currentAudio._hasEnded;
  backgroundSound.setVolume((dubVolume / 100) * (speaking ? BACKGROUND_UNDER_SPEECH : 1));
}

const GATE_AUDIO_SEGMENTS = 2;
const GATE_AUDIO_AHEAD_SECONDS = 15;

const readyGate = createReadyGate({
  getVideo: () => videoElement,
  isAdShowing: () => !!document.querySelector(".ad-showing"),
  getState: () => {
    const loaded = Date.now() >= oldStreamUntil && isDubbedAt(videoElement.currentTime);
    const hasReserve = !localVoice.isActive() || (localVoice.canStart() && nearbySegments().every(i => isVoiced(timeline[i])));
    return {
      loaded, complete: loaded && hasReserve && isSoundReady(),
      patient: loaded && !hasReserve, remaining: localVoice.getWait()
    };
  },
  showMessage: showPreparingMessage,
  onReady: () => {
    if (Date.now() >= pillNoticeUntil) setPlayerStatus("ready", `${LANG_LABELS[currentTargetLang] || LANG_LABELS.uz} dublyaj tayyor`, 2500);
  },
  onPlayBlocked: () => showTemporaryNotice("Dublyaj tayyor. Play tugmasini bosing", 6000, "ready"),
  saveLearned: (prepareSeconds) => chrome.storage.local.set({ prepareSeconds })
});

const voiceDialog = createVoiceDialog({
  getHost: () => getMoviePlayer() || document.body,
  onChoice: chooseVoice
});

const localVoice = createLocalVoice({
  request: (path, options) => fetch(`${BACKEND_URL}${path}`, { cache: "no-store", signal: AbortSignal.timeout(5000), ...options }),
  getPosition: () => videoElement?.currentTime ?? 0,
  getRate: () => videoElement?.playbackRate ?? 1,
  onLines: applyReadyLines,
  onFailed: askForEdge,
  onRecovered: () => voiceDialog.hide(),
  onLost: () => continueUndubbed("Serverga ulanmadi, run_backend.bat ni işga tuşiring"),
  // Server bitta videoga işlaydi: boşqa oynadagi video uni band qilgan bölsa, köz oldidagisi qaytarib oladi
  onTakenOver: () => {
    if (!isLoadingWindow && !document.hidden) loadDubbingWindow(currentVideoId, videoElement?.currentTime ?? 0, false);
  }
});

function isVoiced(seg) {
  return !localVoice.isActive() || seg._voicedUrl === seg.audio_url;
}

/** Tayyor bölgan inglizça gaplarning audiosini biriktiradi. */
function applyReadyLines(lines) {
  for (const line of lines) {
    const index = timeline.findIndex(s => Math.abs(s.start - line.start) < 0.02 && s.uzbek_text === line.text);
    if (index === -1 || timeline[index]._voicedUrl === line.audio_url) continue;
    const seg = timeline[index];
    if (seg.audio_url !== line.audio_url && index !== activeSegmentIndex) discardPooledAudio(index);
    seg.audio_url = line.audio_url;
    seg._voicedUrl = line.audio_url;
    seg._failed = false;
  }
}

/** Inglizça ovoz işlamadi: video töxtaydi va Edge'ga ötişga ruxsat söraladi. */
function askForEdge(reason) {
  if (!voiceDialog.isOpen()) logDiagnostic("WARNING", reason);
  if (!readyGate.isHolding()) holdUntilReady(currentVideoId);
  voiceDialog.show(reason);
}

async function chooseVoice(action) {
  if (action === "off") {
    if (isDubEnabled) toggleDubbingFromUi();
    return true;
  }
  if (!await localVoice.decide(action)) return false;
  // Ruxsat berildi: butun oyna Edge ovozida qaytadan olinadi
  if (action === "edge") loadDubbingWindow(currentVideoId, videoElement?.currentTime ?? 0, false);
  else localVoice.poll();
  return true;
}

function isInsideWindow(time) {
  return time >= windowStart - 5 && time <= windowEnd + 5;
}

function isDubbedAt(time) {
  return windowEnd > 0 && time >= windowStart - 5 && time < windowEnd;
}

/** Tayyor qism tugayapti: keyingisi kerak bölsa söraladi, ulgurmasa video şu yerda kutadi. */
function continueDubbing(currentTime) {
  if (windowEnd === 0 || Date.now() < oldStreamUntil || !isInsideWindow(currentTime)) return;
  if (currentTime >= windowEnd - 30 && !isLoadingWindow && Date.now() >= nextAppendAt) {
    // Video oxirida yoki matn hali tayyor bölmaganda server har 40 ms da söralmasligi kerak
    nextAppendAt = Date.now() + 4000;
    loadDubbingWindow(currentVideoId, windowEnd, true);
  }
  if (currentTime >= windowEnd && !isAppendFailed && !readyGate.isHolding()) holdUntilReady(currentVideoId);
}

/** Dublyaj bölmaydi: sababi pleyerda va popup'da aytiladi, video asl holatida davom etadi. */
function continueUndubbed(message) {
  const muted = videoElement && !isPlayerAudible(videoElement) ? ". YouTube ovozi öçiq, uni yoqing" : "";
  statusMessage = `${message}. Video asl holatida davom etadi${muted}`;
  lastWarnings = [statusMessage];
  logDiagnostic("WARNING", statusMessage);
  showTemporaryNotice(statusMessage, 8000, "error");
  disableDubbing();
}

const VOICE_FAILED = "Ovoz xizmati ulgurmayapti, ayrim gaplar ovozsiz qoldi";

/** Gapning ovozi kelmadi yoki keçikdi: jim ötkazib yuborilmaydi, birinçi marta sababi aytiladi. */
function reportVoiceFailure(seg) {
  seg._failed = true;
  if (voiceFailure) return;
  voiceFailure = currentVoice === "auto" ? VOICE_FAILED : `${VOICE_FAILED}. "Avto" ovozni tanlab köring`;
  logDiagnostic("WARNING", voiceFailure);
  showTemporaryNotice(voiceFailure, 8000, "error");
}

/** Keyingi qism tayyor bölmadi: sababi körsatiladi va video qöyib yuboriladi. */
function reportAppendFailure(message) {
  lastWarnings = [message];
  logDiagnostic("WARNING", message);
  if (!isAppendFailed) showTemporaryNotice(message, 5000, "error");
  isAppendFailed = true;
  readyGate.release();
}

function holdUntilReady(videoId) {
  // Subtitri yöq video kutdirilmaydi: nutq tanilguniça asl holatida ketadi
  if (speechWaitVideoId === videoId && !localVoice.isActive()) return;
  // Musiqa ham kutilsa, tayyorlaş uzoqroq çöziladi: vaqti alohida örganiladi
  const needsMusic = videoElement && !isPlayerAudible(videoElement);
  readyGate.begin(videoId, currentEngine, needsMusic ? `${userOpenRouterModel}+music` : userOpenRouterModel);
}

/** Sakralgan joy uçun dublyaj hali yöq bölsa, video şu yerda kutadi. */
function holdIfNotReady() {
  const time = videoElement.currentTime;
  localVoice.moved();
  if (windowEnd === 0 || (isDubbedAt(time) && !localVoice.isActive() && isSoundReady())) return;
  holdUntilReady(currentVideoId);
}

/** Kutiş paytida yana sakralsa, yuklangan oyna yangi joyni qoplamay qolişi mumkin. */
function reloadIfMovedAway() {
  if (isLoadingWindow || windowEnd === 0 || !videoElement || videoElement.seeking || Date.now() < oldStreamUntil) return;
  if (!isInsideWindow(videoElement.currentTime)) loadDubbingWindow(currentVideoId, videoElement.currentTime, false);
}

/** Yaqin gaplarning ovozi va (YouTube ovozi öçiq bölsa) musiqa yuklanganmi. */
function isSoundReady() {
  const voicesReady = nearbySegments().every(i => timeline[i]._failed || getOrCreateAudio(i)?.readyState >= 3);
  return voicesReady && (isPlayerAudible(videoElement) || backgroundSound.isReady(videoElement.currentTime));
}

/** Hozir va yaqin soniyalarda aytiladigan gaplar. */
function nearbySegments() {
  const now = videoElement.currentTime;
  const nearby = [];
  for (let i = 0; i < timeline.length && nearby.length < GATE_AUDIO_SEGMENTS; i++) {
    const seg = timeline[i];
    if (seg.end > now && seg.start < now + GATE_AUDIO_AHEAD_SECONDS && seg.uzbek_text) nearby.push(i);
  }
  return nearby;
}

/** Qolgan vaqt har soniyada özgaradi: aylanma belgi qayta boşlanmasligi uçun faqat matn almaşadi. */
function showPreparingMessage(message) {
  if (Date.now() < pillNoticeUntil) return;
  if (voiceDialog.isOpen()) message = "Ruxsatingiz kutilmoqda";
  if (statusPill?.isConnected && statusPill.classList.contains("visible") && statusPill.classList.contains("state-preparing")) {
    const text = statusPill.querySelector(".uz-pill-text");
    if (text.textContent !== message) text.textContent = message;
    return;
  }
  setPlayerStatus("preparing", message);
}

function segmentKey(seg) {
  return `${Math.round(seg.start * 10)}_${Math.round(seg.end * 10)}`;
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
      // Aks holda ikkinçi takroriy nusxani taşlab yuboramiz (qayta aytilmaydi)
      continue;
    }

    // Ketma-ket gaplar orasidagi söz takrorini (tail-to-head overlap) tozalaş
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

// Faqat joriy çalinayotgan audioni töxtatiş (audioPool dagi preloaded fayllarni saqlab qoladi)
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

// Barça çalayotgan va yuklanayotgan audiolarni zudlik bilan yöq qiliş (Total Teardown)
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

  // Audio container'dagi har qanday qolib ketgan audio elementlarni töliq tozalaş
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
      // Agar mavjud gap Google bölsa, uni yuqori sifatli AI ga ötkazamiz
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

  // Agar timelinedagi barça gaplar AI bölsa, kutiş holatini öçiramiz
  const remainingGoogle = timeline.filter(s => s.source === "google").length;
  if (remainingGoogle === 0 && timeline.length > 0) {
    isAiUpgradePending = false;
  }

  lastTranslationEngine = upData.engine;
  lastTranslationModel = upData.model;
  lastAiCount = timeline.filter(s => AI_SOURCES.has(s.source)).length;
  lastGoogleCount = remainingGoogle;
  statusMessage = `Faol (${timeline.length} ta gap • AI: ${lastAiCount} ta)`;

  updateFloatingBadge(lastTranslationEngine, lastTranslationModel);

  if (upgradedCount > 0 && lastAiCount >= 3) {
    // Bildirişnoma faqat bir marta: Google'dan AI ga birinçi ötişda
    if (!aiUpgradeAnnounced) {
      aiUpgradeAnnounced = true;
      showTemporaryNotice(`Tarjima AI ga o'tdi · ${getBadgeInfo(upData.engine, upData.model).text}`, 3000, "ai");
    }
    logDiagnostic("INFO", `Timeline AI ga muvaffaqiyatli almashtirildi: ${upgradedCount} ta gap`);
  }
}

// Xavfsiz audio töxtatiş va xotirani tozalaş
function resetAudioState() {
  stopAiUpgradeWatcher();
  stopVoiceWatcher();
  localVoice.stop();
  voiceDialog.hide();
  backgroundSound.stop();
  isAiUpgradePending = false;
  aiUpgradeAnnounced = false;
  timeline = [];
  windowStart = 0;
  windowEnd = 0;
  isAppendFailed = false;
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

// Pleyerning joriy subtitr treklarini MAIN world skriptidan (keepalive_main.js) söraş.
// Content script izolyatsiyalangan muhitda işlaydi va movie_player.getPlayerResponse() ni körmaydi;
// sahifadagi <script> teglari esa SPA navigatsiyadan keyin eski (birinçi oçilgan) videoga tegişli böladi.
function requestCaptionTracksFromPage(videoId, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const requestId = `${Date.now()}_${Math.random().toString(36).slice(2)}`;
    const onMessage = (event) => {
      if (event.source !== window || !event.data || event.data.type !== "YS_CAPTION_TRACKS" || event.data.requestId !== requestId) return;
      cleanup();
      resolve(Array.isArray(event.data.tracks) ? event.data.tracks : []);
    };
    const timer = setTimeout(() => { cleanup(); resolve([]); }, timeoutMs);
    const cleanup = () => {
      clearTimeout(timer);
      window.removeEventListener("message", onMessage);
    };
    window.addEventListener("message", onMessage);
    window.postMessage({ type: "YS_GET_CAPTION_TRACKS", requestId, videoId }, window.location.origin);
  });
}

async function extractYouTubePlayerCaptions(videoId) {
  try {
    const captionTracks = await requestCaptionTracksFromPage(videoId);
    if (!captionTracks.length) return null;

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
    voiceFailure = "";
    // Subtitrsiz videoda qayta söraşlar tomoşabinga körinmaydi
    if (speechWaitVideoId !== videoId) {
      lastWarnings = [];
      pillNoticeUntil = 0;
    }
    if (isDubEnabled) holdUntilReady(videoId);
    readyGate.tick();
  }

  if (isAppend) activeFetchController = new AbortController();
  const controller = activeFetchController;
  // Subtitrni yuklaş va modelning özi (serverda 38 soniyagaça) birga şu vaqtga siğişi kerak
  const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const fetchSignal = controller.signal;

  try {
    const res = await fetch(`${BACKEND_URL}/api/dub`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: fetchSignal,
      body: JSON.stringify({
        video_id: videoId,
        voice: currentVoice,
        similar_voice: similarVoice,
        voice_quality: voiceQuality,
        current_time: startTime,
        window_seconds: isAppend ? 90 : 45,
        engine: currentEngine,
        openrouter_model: userOpenRouterModel || undefined,
        openai_model: (currentEngine === "openai" ? (userOpenRouterModel ? userOpenRouterModel.replace(/^openai:/, '') : "gpt-5.6-luna") : "gpt-5.6-luna"),
        target_lang: currentTargetLang || "uz",
        video_title: getVideoTitle(),
        client_subtitles: customSubtitles || undefined,
        can_wait: true
      })
    });

    clearTimeout(timeoutId);

    // Agar boşqa videoga ötilgan bölsa, bu natijani taşlaymiz
    if (videoId !== currentVideoId) return;

    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }

    const data = await res.json();
    if (videoId !== currentVideoId) return;

    // Böş oyna xato emas: şu oraliqda heç kim gapirmaydi, dublyaj keyingi gapgaça davom etadi
    if (data && data.success && data.timeline && (data.timeline.length > 0 || data.total_video_segments > 0)) {
      if (!isAppend) windowStart = data.window_start || startTime;
      isAppendFailed = false;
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
          } else if (timeline[matchIdx].source === "google" && AI_SOURCES.has(seg.source)) {
            // Faqat Google bölsa AI ga kötaramiz, AI bölsa Google ga aslo qaytarmaymiz!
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

        if (AI_SOURCES.has(currentEngine) && lastTranslationEngine !== "original") {
          startAiUpgradeWatcher(videoId, currentVoice);
        }
      } else {
        if (videoId !== currentVideoId) return;
        timeline = deduplicateTimeline(data.timeline);

        startVoiceWatcher(videoId);
        if (data.local_voice) {
          localVoice.start(videoId);
          holdUntilReady(videoId);
        }

        // Boşlanğiç 4 ta audio faylni darhol xotiraga yuklaş (0.0s keçikiş kafolati)
        for (let i = 0; i < Math.min(4, timeline.length); i++) {
          getOrCreateAudio(i);
        }

        const lLabel = LANG_LABELS[currentTargetLang] || LANG_LABELS.uz;
        if (lastWarnings.length > 0) {
          showTemporaryNotice(lastWarnings[0], 4000, "warn");
        } else if (lastTranslationEngine === "original") {
          setPlayerStatus("ready", `${lLabel} dublyaj tayyor · asl til`, 2500);
        } else {
          setPlayerStatus("ready", `${lLabel} dublyaj tayyor`, 2500);
        }
        if (data.ai_upgrade_pending && lastTranslationEngine !== "original") {
          isAiUpgradePending = true;
          startAiUpgradeWatcher(videoId, currentVoice);
        } else {
          isAiUpgradePending = false;
          stopAiUpgradeWatcher();
        }
        checkFastSync();
      }

      const engLabel = lastTranslationEngine === "original" 
        ? "Asl til"
        : (lastAiCount > 0 ? `AI (${lastAiCount})` : `Google (${lastGoogleCount})`);
      statusMessage = `Faol (${timeline.length} ta gap • ${engLabel})`;
    } else {
      if (isAppend) {
        if (data?.pending) readyGate.setSpeechProgress(data.ready_until, data.needed_until);
        else reportAppendFailure(data?.error || "Keyingi qismni dublyaj qilib bölmadi");
      }
      if (!isAppend && videoId === currentVideoId) {
        // Nutq tanilayotgan bölsa pleyer subtitri faqat birinçi marta söraladi
        if (!customSubtitles && speechWaitVideoId !== videoId && !data?.translation_failed) {
          const playerCaptions = await extractYouTubePlayerCaptions(videoId);
          if (playerCaptions && playerCaptions.length > 0) {
            logDiagnostic("INFO", `YouTube pleyeridan ${playerCaptions.length} ta subtitr olindi, qayta yuborilmoqda...`);
            return await loadDubbingWindow(videoId, startTime, false, playerCaptions);
          }
        }
        if (data && data.pending) {
          waitForSpeechRecognition(videoId);
          return;
        }
        continueUndubbed(data?.error || "Dublyaj yaratib bölmadi");
      }
    }
  } catch (err) {
    clearTimeout(timeoutId);
    if (err.name === "AbortError" && (videoId !== currentVideoId || fetchSignal !== activeFetchController?.signal)) {
      return; // Yangi video yoki yangi sörov (model almaşdi) sababli bekor qilingan
    }
    if (videoId === currentVideoId && !isAppend) {
      if (err.name === "AbortError") {
        continueUndubbed("Server javob beriş vaqti tugadi");
      } else {
        continueUndubbed("Serverga ulanmadi, run_backend.bat ni işga tuşiring");
      }
    } else if (videoId === currentVideoId) {
      reportAppendFailure(err.name === "AbortError" ? "Server javob beriş vaqti tugadi" : "Serverga ulanmadi — run_backend.bat ni işga tuşiring");
    }
  } finally {
    clearTimeout(timeoutId);
    if (reqId === windowRequestId) {
      isLoadingWindow = false;
    }
  }
}

let speechWaitVideoId = null;

/** Subtitrsiz video asl holatida ketadi; nutq tanilsa, dublyaj öşa yerdan qöşiladi. */
function waitForSpeechRecognition(videoId) {
  if (speechWaitVideoId !== videoId) {
    speechWaitVideoId = videoId;
    continueUndubbed("Bu videoda subtitr yöq, nutqi tanilsa dublyaj qöşiladi");
  }
  setTimeout(() => {
    if (currentVideoId !== videoId || !isDubEnabled) return;
    loadDubbingWindow(videoId, videoElement ? videoElement.currentTime : 0, false);
  }, 4000);
}

function disableDubbing() {
  userExplicitPause = false;
  if (keepaliveAudioCtx && keepaliveAudioCtx.state === 'running') {
    try { keepaliveAudioCtx.suspend(); } catch (e) {}
  }
  resetAudioState();
  updateButtonState();
  setPlayerStatus("off", "");
  readyGate.release();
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
  if (!isVoiced(seg)) return null;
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
    // Almaştirilgan yoki tozalangan audio ham "error" beradi, u xato emas
    if (audioPool.get(index) !== audio) return;
    audioPool.delete(index);
    if (timeline[index] === seg) reportVoiceFailure(seg);
  }, { once: true });

  audioPool.set(index, audio);
  return audio;
}

function pruneAudioPool(currentIndex) {
  if (audioPool.size > 25) {
    for (const [idx, aud] of audioPool.entries()) {
      // Joriy segmentdan 10 tadan ortiq orqada qolgan yoki 30 tadan ortiq oldindagi audio obyektlarini xotiradan tozalaş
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

/** Gapning qolgan oynasiga (keyingi gapgaça bölgan vaqt) qarab ijro tezligini tanlaydi. */
function computeSegmentTargetRate(seg, audioDuration, currentVideoTime) {
  const window = seg.max_window || (seg.duration + (seg.pause_after || 0));
  const audioSeconds = audioDuration > 0.1 ? audioDuration : seg.duration;
  return rateForRemaining(audioSeconds, window - Math.max(0, currentVideoTime - seg.start));
}

/**
 * Kengaytma yangilansa, sahifadagi eski nusxa popup bilan aloqani yöqotadi, lekin gapiraveradi.
 * Yangi nusxa bilan ikki ovoz bölib qolmasligi uçun eskisi özini öçiradi.
 */
function stopIfOrphaned() {
  if (chrome.runtime?.id) return false;
  if (isOrphaned) return true;
  isOrphaned = true;
  clearInterval(syncInterval);
  isDubEnabled = false;
  disableDubbing();
  return true;
}

function checkFastSync() {
  if (stopIfOrphaned()) return;
  syncSpeakingIndicator();
  syncBackgroundSound();
  const activeId = getVideoIdFromUrl();
  if (activeId !== currentVideoId) {
    onNavigateStart();
    if (activeId) {
      handleVideoChange(activeId);
    } else {
      readyGate.drop();
    }
    return;
  }

  if (isDubEnabled && videoElement && !videoElement.seeking) {
    lastSyncedTime = videoElement.currentTime;
    continueDubbing(lastSyncedTime);
  }
  if (readyGate.tick()) {
    reloadIfMovedAway();
    return;
  }
  if (!isDubEnabled || !timeline || timeline.length === 0 || !videoElement || videoElement.paused) return;

  const currentTime = videoElement.currentTime;

  // Agar video boşidan qayta boşlangan bölsa (loop yoki restart)
  if (currentTime < 1.5 && lastPlayedVideoTime > 6.0) {
    playedSegmentKeys.clear();
    lastPlayedSegIndex = -1;
    lastPlayedText = "";
    lastPlayedWallTime = 0;
    lastPlayedVideoTime = 0;
  }

  const baseVideoRate = videoElement ? videoElement.playbackRate : 1.0;

  // 1. Jonli Drift Korreksiyasi (Har 40ms da tekşiriladi)
  // Ovoz balandligi (pitch) mutlaqo buzilmasligi uçun preservesPitch = true
  if (currentAudio && !currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded && currentAudio.duration > 0 && activeSegmentIndex >= 0) {
    currentAudio.preservesPitch = true;
    currentAudio.mozPreservesPitch = true;
    currentAudio.webkitPreservesPitch = true;

    const curSeg = timeline[activeSegmentIndex];
    if (curSeg) {
      const segRate = curSeg._calibratedRate || 1.0;
      // Keç boşlangan gap "ortda qolgan" hisoblanmaydi: siljiş haqiqiy boşlangan paytdan ölçanadi
      const expectedAudioTime = Math.max(0, currentTime - curSeg._startedAt) * segRate;
      const drift = expectedAudioTime - currentAudio.currentTime;
      currentAudio.playbackRate = rateWithDrift(segRate, drift) * baseVideoRate;
    }
  }

  const syncTime = currentTime + 0.05;

  // Segmentni aniqlaş
  const segIndex = timeline.findIndex(seg => {
    return syncTime >= seg.start && syncTime < (seg.start + (seg.max_window || seg.duration));
  });

  if (segIndex !== -1) {
    const curSeg = timeline[segIndex];
    const segKey = segmentKey(curSeg);

    if (segIndex !== activeSegmentIndex) {
      // Bir marta ijro etilgan gap normal oqimda heç qaçon qayta boşlanmaydi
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

        // Gap oxirigaça aytiladi; keçikiş oşib ketsagina tezlaşadi
        const curSegBaseRate = timeline[activeSegmentIndex]._calibratedRate || 1.0;
        const lagRate = remainSecs > MAX_LAG_SECONDS ? URGENT_MAX_RATE : NATURAL_MAX_RATE;
        currentAudio.playbackRate = Math.max(curSegBaseRate, lagRate) * baseVideoRate;
        pendingHandoffIndex = segIndex;
        return;
      }

      pendingHandoffIndex = -1;
      playSegment(segIndex, 0);
    } else if (currentAudio && currentAudio.paused && !currentAudio._isLoading && !currentAudio.ended && !currentAudio._hasEnded && !videoElement.paused) {
      currentAudio.play().catch(() => {});
    }
  } else {
    // Gaplar oraliğida (musiqa, nafas oliş yoki sukunat)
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

  const segKey = segmentKey(seg);
  if (playedSegmentKeys.has(segKey)) {
    return;
  }
  // Zaxira tugadi: gap taşlab ketilmaydi, video uni kutadi
  if (!isVoiced(seg)) {
    if (videoElement.currentTime < seg.end && !readyGate.isHolding()) holdUntilReady(currentVideoId);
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
  const previous = timeline[activeSegmentIndex];
  if (previous && previous !== seg && currentAudio?._isLoading) reportVoiceFailure(previous);
  activeSegmentIndex = index;
  pendingHandoffIndex = -1;

  // Avvalgi çalinayotgan audioni töxtatamiz (audioPool dagi preloaded fayllarni saqlab qolgan holda)
  stopCurrentAudio();
  const thisAudioId = activeAudioId;

  updateSubtitleDisplay(seg.uzbek_text, seg.source || "google", seg.model || "");

  const audio = getOrCreateAudio(index);
  if (!audio) return;

  audio._hasEnded = false;
  // Yuklanguniça faqat doPlay boşlaydi, aks holda gap ikki marta işga tuşardi
  audio._isLoading = true;
  audio.preservesPitch = true;
  audio.mozPreservesPitch = true;
  audio.webkitPreservesPitch = true;
  audio.volume = dubVolume / 100.0;

  audio.onended = () => {
    audio._hasEnded = true;
    if (activeAudioId !== thisAudioId || currentVideoId !== thisVideoId) return;
    pendingHandoffIndex = -1;
    const videoTime = videoElement ? videoElement.currentTime : 0;
    const nextIndex = nextUnplayedIndex(timeline, index, videoTime, s => playedSegmentKeys.has(segmentKey(s)));
    if (nextIndex !== -1) playSegment(nextIndex, 0);
  };

  currentAudio = audio;

  const doPlay = () => {
    audio._isLoading = false;
    // Agar şu orada boşqa segment boşlangan bölsa, audio öçirilgan bölsa yoki boşqa videoga ötilgan bölsa, ASLO çalmaymiz!
    if (activeAudioId !== thisAudioId || currentVideoId !== thisVideoId || !isDubEnabled || (videoElement && videoElement.paused)) {
      return;
    }
    const baseVideoRate = videoElement ? videoElement.playbackRate : 1.0;
    const curPlaybackTime = videoElement ? videoElement.currentTime : seg.start;
    const audioDur = (audio.duration && !isNaN(audio.duration) && audio.duration > 0.1) ? audio.duration : seg.duration;

    // Speech Alignment: Original speaker timeline'iga moslaşgan kalibrlangan tezlik
    const calibratedRate = computeSegmentTargetRate(seg, audioDur, curPlaybackTime);
    seg._calibratedRate = calibratedRate;
    seg._startedAt = curPlaybackTime;

    audio.preservesPitch = true;
    audio.mozPreservesPitch = true;
    audio.webkitPreservesPitch = true;
    audio.playbackRate = calibratedRate * baseVideoRate;

    // Har doim audio boşidan (0 dan) çaliş orqali birinçi sözlar yutilişining oldini olamiz
    // Faqatgina foydalanuvçi timeline böyiça katta sakraş (scrubbing > 2.5s) qilgandagina seek qilamiz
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
    reportVoiceFailure(seg);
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
  if (readyGate.isHolding()) {
    readyGate.onPlay(Date.now() - lastUserInteractionTime < 1000);
    return;
  }
  ensureWebAudioKeepalive();
  if (isDubEnabled) {
    if (currentAudio && currentAudio.paused && !currentAudio._isLoading && !currentAudio.ended && !currentAudio._hasEnded) {
      currentAudio.play().catch(() => {});
    } else {
      checkFastSync();
    }
  }
}

function onPause() {
  if (isDubEnabled && !userExplicitPause && !readyGate.isHolding()) {
    // Agar foydalanuvçi özi ataylab pauza bosmagan bölsa
    // (masalan, boşqa dasturga ötilganida Chrome/YouTube avtomatik töxtatişga urinsa):
    const timeSinceInteraction = Date.now() - lastUserInteractionTime;
    if (timeSinceInteraction > 650 || document.hidden) {
      setTimeout(() => {
        if (isDubEnabled && !userExplicitPause && !readyGate.isHolding() && videoElement && videoElement.paused) {
          videoElement.play().catch(() => {});
        }
      }, 40);
      return;
    }
  }

  if (currentAudio && !currentAudio.paused) {
    currentAudio.pause();
  }
  syncSpeakingIndicator();
}

function onTimeUpdate() {
  if (isDubEnabled) {
    checkFastSync();
  }
}

let isOwnSeek = false;

function onSeeking() {
  if (isDubEnabled) {
    isOwnSeek = isSelfSeek(lastSyncedTime, videoElement.currentTime);
    if (isOwnSeek) return;
    lastPlayedSegIndex = -1;
    lastPlayedText = "";
    lastPlayedWallTime = 0;
    lastPlayedVideoTime = 0;
    playedSegmentKeys.clear();
    stopAudio();
    holdIfNotReady();
  }
}

function onSeeked() {
  if (!isDubEnabled || !videoElement || isOwnSeek) return;

  const curTime = videoElement.currentTime;

  if (!isInsideWindow(curTime)) {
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
    toggleDubbingFromUi(true);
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
      warnings: [...lastWarnings, voiceFailure, voiceState.error, voiceState.timbre?.error, backgroundSound.getError()].filter(Boolean),
      musicStatus: backgroundSound.getStatus(videoElement),
      isHolding: readyGate.isHolding(),
      localVoice: localVoice.getStatus(),
      voiceStatus: voiceState.status,
      speakerCount: voiceState.speakers,
      similarVoice,
      similarReady: voiceState.timbre?.ready || 0,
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
    const requestedQuality = request.voiceQuality || "fast";
    const qualityChanged = voiceQuality !== requestedQuality && request.targetLang === "en";
    const voiceChanged = currentVoice !== request.voice || similarVoice !== !!request.similarVoice || qualityChanged;
    const engineChanged = currentEngine !== request.translationEngine;
    const requestedModel = plainModelName(request.openrouterModel) || "openrouter/free";
    const modelChanged = userOpenRouterModel !== requestedModel;

    isDubEnabled = request.dubEnabled;
    if (request.targetLang) {
      currentTargetLang = request.targetLang;
    }
    currentVoice = request.voice || "auto";
    similarVoice = !!request.similarVoice;
    voiceQuality = requestedQuality;
    dubVolume = request.dubVolume !== undefined ? request.dubVolume : 100;
    showSubtitles = request.showSubtitles || false;
    currentEngine = request.translationEngine || "google";
    userOpenRouterModel = requestedModel;

    // Tarjima modeli yoki tizimi özgarganda darhol veb dizayn va holatni yangilaş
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
      showTemporaryNotice(`Model: ${getBadgeInfo(currentEngine, userOpenRouterModel).text}`, 2500, "info");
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
