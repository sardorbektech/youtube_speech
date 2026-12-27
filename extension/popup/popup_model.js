/** Popup'ning DOM'siz qismi: model nomini ajratiş va holatni odam tuşunadigan matnga aylantiriş. */

const VOICES = {
  uz: [["auto", "Avto"], ["uz-UZ-SardorNeural", "Sardor"], ["uz-UZ-MadinaNeural", "Madina"]],
  kaa: [["auto", "Avto"], ["uz-UZ-SardorNeural", "Sardor"], ["uz-UZ-MadinaNeural", "Madina"]],
  ru: [["auto", "Avto"], ["ru-RU-DmitryNeural", "Dmitriy"], ["ru-RU-SvetlanaNeural", "Svetlana"]],
  en: [["auto", "Avto"], ["en-US-GuyNeural", "Erkak"], ["en-US-JennyNeural", "Ayol"]]
};

const LANGUAGES = [["uz", "Özbek"], ["kaa", "Qoraqalpoq"], ["ru", "Rus"], ["en", "Ingliz"]];

const QUALITIES = [["fast", "Yaxşi"], ["medium", "Örtaça"], ["high", "Sifatli"]];

const QUALITY_HINTS = {
  fast: "Eng tezi: video 1–2 daqiqada boşlanadi, hissiyoti kamroq.",
  medium: "Hissiyotliroq: boşida bir neça daqiqa kutadi, uzun videoda yana töxtaşi mumkin.",
  high: "Eng tabiiy va eng sekin: uzoq kutadi, uzun videoda tez-tez töxtaydi."
};

const ENGINE_PREFIXES = { "gemini:": "gemini", "openai:": "openai", "hf:": "huggingface" };

/** Tanlangan qiymatni tarjimon va model nomiga ajratadi. */
function parseModel(value) {
  const name = value.trim();
  if (name === "google") return { engine: "google", model: "google" };
  for (const [prefix, engine] of Object.entries(ENGINE_PREFIXES)) {
    if (name.toLowerCase().startsWith(prefix)) return { engine, model: name.slice(prefix.length) };
  }
  if (/^gemini-/i.test(name)) return { engine: "gemini", model: name };
  if (/^gpt-/i.test(name)) return { engine: "openai", model: name };
  if (/nllb|ovozify|dilmash|tahrirchi/i.test(name)) return { engine: "huggingface", model: name };
  return { engine: "openrouter", model: name || "openrouter/free" };
}

function clock(seconds) {
  return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
}

/** Sahifa javobidan sarlavha matni va jarayon çiziğini tanlaydi: percent null — vaqti noma'lum. */
function describeStatus(state) {
  if (!state.dubEnabled) return { text: "Dublyaj öçirilgan", percent: 0 };
  if (state.isHolding || state.isLoading) return { text: "Dublyaj tayyorlanmoqda", percent: null };
  const total = state.totalSegments || 0;
  const percent = total ? Math.min(100, Math.round(((state.activeSegmentIndex + 1) / total) * 100)) : 0;
  if (state.isSpeaking) return { text: "Dublyaj ketmoqda", percent };
  if (state.isVideoPaused) return { text: "Video pauzada", percent };
  if (state.nextSpeechTime) return { text: `Keyingi gap ${clock(state.nextSpeechTime)} da`, percent };
  return { text: "Dublyaj yoqilgan", percent };
}

const LOCAL_VOICE_HINTS = {
  failed: "Inglizça ovoz işlamayapti: videoda ruxsatingiz kutilmoqda.",
  loading: "Inglizça ovoz modeli tayyorlanmoqda.",
  working: "Inglizça ovoz kelgusi gaplarni tayyorlamoqda."
};

/** Avto rejimda neçta odam topilganini aytadi; inglizçada ovozning holati muhimroq. */
function describeVoice(voice, status, speakers, localVoice) {
  if (LOCAL_VOICE_HINTS[localVoice]) return LOCAL_VOICE_HINTS[localVoice];
  if (voice !== "auto") return "Butun video şu ovozda öqiladi.";
  if (status === "running") return "Kim gapirayotgani aniqlanmoqda.";
  if (status === "done") return `Videoda ${speakers} xil ovoz topildi.`;
  return "Erkak va ayolni dastur özi ajratadi.";
}

/** Aktyorga öxşatiş holati: nega hali oddiy ovoz eşitilayotgani şu yerda körinadi. */
function describeSimilar(voice, enabled, state = {}, targetLang = "") {
  if (targetLang === "en") return "Ingliz tilida işlamaydi: inglizça modelning öz ovozlari bor.";
  if (voice !== "auto") return "Faqat Avto ovozda işlaydi.";
  if (!enabled) return "Ovoz rangini yaqinlaştiradi, kompyuterni köproq band qiladi.";
  if (!state.dubEnabled) return "Dublyaj yoqilganda işlaydi.";
  if (!state.similarReady) return "Aktyorlar ovozi örganilmoqda, hozirça oddiy ovoz.";
  return `${state.similarReady} ta odamning ovozi örganildi.`;
}

const MUSIC_HINTS = {
  playing: "Musiqa va fon tovuşlari ham çalinyapti.",
  preparing: "Musiqa va fon tovuşlari tayyorlanmoqda.",
  youtube: "YouTube ovozi yoqiq: musiqa öşa yerdan eşitiladi.",
  failed: "Musiqa tayyorlanmadi, faqat dublyaj eşitiladi."
};

/** Musiqa holati: tovuş yöq bölsa, sababi şu yerda körinadi. */
function describeMusic(state) {
  return state.dubEnabled ? MUSIC_HINTS[state.musicStatus] || "" : "";
}

/** Qaysi tarjimon neçta gapni tarjima qilganini aytadi. */
function describeTranslation(state) {
  if (!state.dubEnabled || !state.totalSegments) return "";
  if (state.translationEngine === "original") return "Video şu tilda, tarjima kerak emas.";
  if (state.isAiUpgradePending) return "Tanlangan model hali tarjima qilmoqda.";
  const count = state.translationEngine === "google" ? state.googleCount : state.aiCount;
  return count ? `${count} ta gap tarjima qilindi.` : "";
}

if (typeof module !== "undefined") {
  module.exports = {
    VOICES, LANGUAGES, QUALITIES, QUALITY_HINTS,
    parseModel, describeStatus, describeVoice, describeSimilar, describeMusic, describeTranslation
  };
}
