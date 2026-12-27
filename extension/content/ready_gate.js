/**
 * Dublyaj tayyor bölguniça videoni pauzada uşlab turadi va qolgan vaqtni aytib turadi.
 * Dublyaj öçirilsa yoki xato bersa, video darhol qöyib yuboriladi: tomoşabin qamalib qolmaydi.
 */
const GATE_CHECK_MS = 250;
const GATE_HINT_MS = 5000;
// Matn tayyor, lekin ovoz yoki musiqa kelmayapti: şundan ortiq kutilmaydi
const GATE_MAX_SOUND_WAIT_MS = 30000;
const GATE_LEARN_FROM_SECONDS = 3;
const GATE_DEFAULT_SECONDS = { google: 10, gemini: 14, openai: 14, openrouter: 22, huggingface: 40 };

/** Birinçi marta uçun taxmin, keyin esa şu modelning oldingi natijalari işlatiladi. */
function expectedSeconds(learned, engine, model) {
  return learned[`${engine}|${model}`] || GATE_DEFAULT_SECONDS[engine] || GATE_DEFAULT_SECONDS.google;
}

/** Yangi ölçovni eski taxmin bilan ötaçalaştiradi; keşdan kelgan tez javob taxminni buzmaydi. */
function learnSeconds(previous, measured) {
  if (measured < GATE_LEARN_FROM_SECONDS) return previous;
  return Math.round((previous ? (previous + measured) / 2 : measured) * 10) / 10;
}

/** Nutq taniş tezligiga qarab qolgan soniya; tezlik hali noma'lum bölsa null. */
function speechRemaining(first, last) {
  const speed = (last.ready - first.ready) / (last.at - first.at);
  return speed > 0 ? Math.max(0, last.needed - last.ready) / speed : null;
}

function formatSeconds(seconds) {
  const total = Math.ceil(seconds);
  return total < 60 ? `${total} soniya` : `${Math.floor(total / 60)} daqiqa ${total % 60} soniya`;
}

/** Pleyerdagi xabar: remaining null — vaqti noma'lum, 0 yoki kam — taxmindan oşib ketdi. */
function gateMessage(remaining, withHint) {
  const time = remaining === null
    ? "vaqti hisoblanmoqda"
    : remaining > 0 ? `taxminan ${formatSeconds(remaining)} qoldi` : "deyarli tayyor";
  return `Dublyaj tayyorlanmoqda · ${time}${withHint ? " · Dublyajsiz köriş: Alt+U" : ""}`;
}

/**
 * @param deps getVideo, isAdShowing, getState ({loaded, complete, patient, remaining}), showMessage(text),
 *   patient — ovoz hali yasalmoqda: çegarasiz kutiladi, qolgan vaqt esa `remaining` da keladi;
 *   onReady(), onPlayBlocked(), saveLearned(learned)
 */
function createReadyGate(deps) {
  let hold = null;
  let learned = {};

  function isHolding() {
    return hold !== null;
  }

  /** Kutişni boşlaydi; nutq taniş paytidagi takroriy sörov hisobni nolga tuşirmaydi. */
  function begin(videoId, engine, model) {
    const same = hold?.videoId === videoId;
    if (same && hold.speech) return;
    hold = {
      videoId, key: `${engine}|${model}`,
      expected: expectedSeconds(learned, engine, model),
      startedAt: Date.now(), loadedAt: 0, nextCheckAt: 0, hintUntil: 0, speech: null, wasPatient: false,
      wantsPlay: same && hold.wantsPlay,
    };
    keepPaused();
  }

  function keepPaused() {
    const video = deps.getVideo();
    if (!hold || !video || video.paused || deps.isAdShowing()) return;
    hold.wantsPlay = true;
    video.pause();
  }

  /** Play bosildi yoki YouTube videoni özi boşladi. */
  function onPlay(byUser) {
    if (byUser && hold) {
      hold.hintUntil = Date.now() + GATE_HINT_MS;
      hold.nextCheckAt = 0;
    }
    keepPaused();
  }

  function setSpeechProgress(ready, needed) {
    if (!hold) return;
    const sample = { at: Date.now() / 1000, ready, needed };
    hold.speech = { first: hold.speech?.first || sample, last: sample };
  }

  function remaining(now) {
    if (!hold.speech || hold.loadedAt) return hold.expected - (now - hold.startedAt) / 1000;
    const { first, last } = hold.speech;
    const speech = last.at > first.at ? speechRemaining(first, last) : null;
    return speech === null ? null : speech - (now / 1000 - last.at) + hold.expected;
  }

  /** Har siklda çaqiriladi; video hali uşlab turilgan bölsa true. */
  function tick() {
    if (!hold) return false;
    keepPaused();
    const now = Date.now();
    if (now < hold.nextCheckAt) return true;
    hold.nextCheckAt = now + GATE_CHECK_MS;
    const { loaded, complete, patient = false, remaining: known = null } = deps.getState();
    if (patient) hold.wasPatient = true;
    if (loaded && !patient && !hold.loadedAt) hold.loadedAt = now;
    if (loaded && !patient && (complete || now - hold.loadedAt > GATE_MAX_SOUND_WAIT_MS)) {
      finish(now);
      return false;
    }
    deps.showMessage(gateMessage(patient ? known : remaining(now), now < hold.hintUntil));
    return true;
  }

  function finish(now) {
    // Ovoz zaxirasini kutiş tarjimon tezligiga aloqador emas
    if (!hold.speech && !hold.wasPatient) {
      learned = { ...learned, [hold.key]: learnSeconds(learned[hold.key], (now - hold.startedAt) / 1000) };
      deps.saveLearned(learned);
    }
    release();
    deps.onReady();
  }

  /** Videoni qöyib yuboradi; faqat biz töxtatgan video davom ettiriladi. */
  function release() {
    const shouldPlay = hold?.wantsPlay;
    hold = null;
    const video = deps.getVideo();
    if (shouldPlay && video?.paused) video.play().catch(error => {
      // Bekor qilingan play (masalan, sahifa almaşdi) xabar talab qilmaydi
      if (error.name === "NotAllowedError") deps.onPlayBlocked();
    });
  }

  function drop() {
    hold = null;
  }

  return { begin, tick, onPlay, setSpeechProgress, release, drop, isHolding, setLearned: value => { learned = value || {}; } };
}

if (typeof module !== "undefined") {
  module.exports = { createReadyGate, expectedSeconds, learnSeconds, speechRemaining, gateMessage };
}
