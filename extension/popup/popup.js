const BACKEND_URL = "http://127.0.0.1:8000";
const PAGE_POLL_MS = 700;
const SERVER_POLL_MS = 3000;
const SERVER_TIMEOUT_MS = 2000;
const CONTENT_SCRIPTS = [
  "content/speech_sync.js", "content/background_sound.js", "content/ready_gate.js",
  "content/local_voice.js", "content/voice_dialog.js", "content/content.js"
];
const DEFAULTS = {
  dubEnabled: false, targetLang: "uz", voice: "auto", voiceQuality: "fast", similarVoice: false, dubVolume: 100,
  showSubtitles: false, openrouterModel: "google", customModelName: ""
};

const $ = id => document.getElementById(id);

let targetLang = DEFAULTS.targetLang;
let voice = DEFAULTS.voice;
let voiceQuality = DEFAULTS.voiceQuality;
let isServerOnline = true;
let pageWarning = "";
// Sahifa javob bermasa, skriptlar popup oçiq turganda faqat bir marta ulanadi
let isInjected = false;

function renderSegments(container, name, options, selected, onSelect) {
  container.replaceChildren(...options.map(([value, text]) => {
    const input = document.createElement("input");
    Object.assign(input, { type: "radio", name, value, checked: value === selected });
    input.addEventListener("change", () => onSelect(value));
    const caption = document.createElement("span");
    caption.textContent = text;
    const label = document.createElement("label");
    label.append(input, caption);
    return label;
  }));
}

function renderVoices(preferred) {
  const options = VOICES[targetLang] || VOICES.uz;
  voice = options.some(([value]) => value === preferred) ? preferred : "auto";
  renderSegments($("voice-options"), "voice", options, voice, value => {
    voice = value;
    $("voice-hint").textContent = describeVoice(voice);
    renderSimilar();
    saveSettings();
  });
  $("voice-hint").textContent = describeVoice(voice);
  renderSimilar();
}

function renderQuality() {
  $("quality-field").hidden = targetLang !== "en";
  renderSegments($("quality-options"), "quality", QUALITIES, voiceQuality, value => {
    voiceQuality = value;
    $("quality-hint").textContent = QUALITY_HINTS[value];
    saveSettings();
  });
  $("quality-hint").textContent = QUALITY_HINTS[voiceQuality];
}

function renderSimilar(state) {
  $("similar").disabled = voice !== "auto" || targetLang === "en";
  $("similar-hint").textContent = describeSimilar(voice, $("similar").checked, state, targetLang);
}

function renderLanguages() {
  renderSegments($("lang-options"), "lang", LANGUAGES, targetLang, value => {
    targetLang = value;
    renderVoices("auto");
    renderQuality();
    saveSettings();
  });
}

function renderNotice() {
  const text = isServerOnline
    ? pageWarning
    : "Dastur serveri işlamayapti. Loyiha papkasidagi run_backend.bat faylini oçing.";
  $("notice").textContent = text;
  $("notice").hidden = !text;
}

function renderStatus(text, percent = 0) {
  $("status-text").textContent = text;
  const bar = $("progress-bar");
  bar.parentElement.classList.toggle("busy", percent === null);
  bar.style.width = percent === null ? "" : `${percent}%`;
}

function renderPage(state) {
  const { text, percent } = describeStatus(state);
  renderStatus(text, percent);
  $("video-title").textContent = state.videoTitle || "";
  $("video-title").title = state.videoTitle || "";
  $("dub-toggle").checked = !!state.dubEnabled;
  $("voice-hint").textContent = describeVoice(voice, state.voiceStatus, state.speakerCount, state.localVoice);
  renderSimilar(state);
  $("music-hint").textContent = describeMusic(state);
  $("model-hint").textContent = describeTranslation(state);
  pageWarning = state.warnings?.[0] || "";
  renderNotice();
}

function renderNoVideo(text) {
  renderStatus(text);
  $("video-title").textContent = "Sozlamalar keyingi video uçun saqlanadi.";
  pageWarning = "";
  renderNotice();
}

async function checkServer() {
  try {
    const response = await fetch(`${BACKEND_URL}/api/status`, {
      cache: "no-store", signal: AbortSignal.timeout(SERVER_TIMEOUT_MS)
    });
    isServerOnline = response.ok;
  } catch (e) {
    console.debug("[Popup] Server javob bermadi:", e);
    isServerOnline = false;
  }
  $("server-state").className = `server ${isServerOnline ? "online" : "offline"}`;
  $("server-state").textContent = isServerOnline ? "Server işlayapti" : "Server öçiq";
  renderNotice();
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function connectPage(tabId) {
  if (isInjected) {
    renderStatus("Sahifani yangilang (F5)");
    return;
  }
  isInjected = true;
  try {
    await chrome.scripting.insertCSS({ target: { tabId }, files: ["content/content.css"] });
    await chrome.scripting.executeScript({ target: { tabId }, files: CONTENT_SCRIPTS });
  } catch (e) {
    console.warn("[Popup] Sahifaga ulanib bölmadi:", e);
    renderStatus("Sahifani yangilang (F5)");
  }
}

async function checkPage() {
  const tab = await activeTab();
  if (!tab?.url?.includes("youtube.com/watch")) {
    renderNoVideo("YouTube videosini oçing");
    return;
  }
  let state = null;
  try {
    state = await chrome.tabs.sendMessage(tab.id, { action: "GET_STATUS" });
  } catch (e) {
    console.debug("[Popup] Sahifa javob bermadi:", e);
  }
  if (state) renderPage(state);
  else await connectPage(tab.id);
}

function selectedModel() {
  return $("model").value === "custom" ? $("custom-model").value.trim() : $("model").value;
}

async function saveSettings() {
  const { engine, model } = parseModel(selectedModel());
  const settings = {
    dubEnabled: $("dub-toggle").checked,
    targetLang,
    voice,
    voiceQuality,
    similarVoice: $("similar").checked,
    dubVolume: Number($("volume").value),
    showSubtitles: $("subtitles").checked,
    translationEngine: engine
  };
  await chrome.storage.local.set({
    ...settings, openrouterModel: selectedModel(), customModelName: $("custom-model").value.trim()
  });
  const tab = await activeTab();
  if (!tab?.url?.includes("youtube.com/watch")) return;
  try {
    await chrome.tabs.sendMessage(tab.id, { action: "UPDATE_CONFIG", ...settings, openrouterModel: model });
  } catch (e) {
    console.debug("[Popup] Sozlama sahifaga yetmadi:", e);
    renderStatus("Sahifani yangilang (F5)");
  }
}

function showModel(saved, customName) {
  const select = $("model");
  const isListed = [...select.options].some(option => option.value === saved && saved !== "custom");
  select.value = isListed ? saved : "custom";
  $("custom-model").value = isListed ? customName : saved;
  $("custom-model").hidden = isListed;
}

async function renderJournal() {
  const { diagnosticLogs = [] } = await chrome.storage.local.get("diagnosticLogs");
  const lines = diagnosticLogs.length ? diagnosticLogs : [{ message: "Hozirça hodisa yöq" }];
  $("journal-entries").replaceChildren(...lines.map(({ level, timestamp, message }) => {
    const row = document.createElement("p");
    row.className = level === "error" ? "error" : "";
    row.textContent = timestamp ? `${timestamp}  ${message}` : message;
    return row;
  }));
}

function bindJournal() {
  $("journal").addEventListener("toggle", renderJournal);
  $("journal-clear").addEventListener("click", async () => {
    await chrome.storage.local.set({ diagnosticLogs: [] });
    renderJournal();
  });
  $("journal-copy").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("journal-entries").innerText);
    $("journal-copy").textContent = "Nusxalandi";
    setTimeout(() => { $("journal-copy").textContent = "Nusxalaş"; }, 1500);
  });
}

function bindSettings() {
  $("dub-toggle").addEventListener("change", saveSettings);
  $("subtitles").addEventListener("change", saveSettings);
  $("similar").addEventListener("change", () => {
    renderSimilar();
    saveSettings();
  });
  $("custom-model").addEventListener("change", saveSettings);
  $("volume").addEventListener("input", () => {
    $("volume-value").textContent = `${$("volume").value}%`;
    saveSettings();
  });
  $("model").addEventListener("change", () => {
    const isCustom = $("model").value === "custom";
    $("custom-model").hidden = !isCustom;
    // Nom hali yozilmagan bölsa, avvalgi model işlab turadi
    if (isCustom && !$("custom-model").value) $("custom-model").focus();
    else saveSettings();
  });
}

async function start() {
  const settings = await chrome.storage.local.get(DEFAULTS);
  targetLang = settings.targetLang;
  $("similar").checked = settings.similarVoice;
  renderLanguages();
  if (QUALITY_HINTS[settings.voiceQuality]) voiceQuality = settings.voiceQuality;
  renderVoices(settings.voice);
  renderQuality();
  showModel(settings.openrouterModel, settings.customModelName);
  $("dub-toggle").checked = settings.dubEnabled;
  $("subtitles").checked = settings.showSubtitles;
  $("volume").value = settings.dubVolume;
  $("volume-value").textContent = `${settings.dubVolume}%`;
  $("version").textContent = chrome.runtime.getManifest().version;
  bindSettings();
  bindJournal();
  checkServer();
  checkPage();
  setInterval(checkServer, SERVER_POLL_MS);
  setInterval(checkPage, PAGE_POLL_MS);
}

start();
