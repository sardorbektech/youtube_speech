/**
 * Dasturning öz fon tovuşi: server tayyorlagan nutqsiz musiqa, kulgi va muhit tovuşlarini
 * video bilan sinxron çaladi. YouTube pleyerining ovoziga heç qaçon tegmaydi.
 */
const BACKGROUND_POLL_MS = 3000;
// Birinçi bölik tayyor bölguniça tezroq söraladi, musiqa kepçikmasin
const BACKGROUND_FIRST_POLL_MS = 1000;
const BACKGROUND_VOLUME_STEP = 0.12;
const BACKGROUND_PRELOAD_SECONDS = 15;
const BACKGROUND_SEEK_DRIFT = 0.15;
// Sakraşning özi ham vaqt oladi: ketma-ket sakrayverib, tovuş uzilib qolmasligi kerak
const BACKGROUND_SEEK_PAUSE_MS = 2000;
const BACKGROUND_NUDGE_DRIFT = 0.06;
const BACKGROUND_SETTLED_DRIFT = 0.015;

/** Video vaqtiga mos bölik raqami va uning içidagi joy. */
function backgroundChunkAt(videoTime, chunkSeconds) {
  const index = Math.floor(videoTime / chunkSeconds);
  return { index, offset: videoTime - index * chunkSeconds };
}

/**
 * Kiçik siljişni tezlikni 2% özgartirib yöqotadi. Tuzatiş boşlangaç siljiş deyarli yöqolguniça
 * davom etadi, aks holda tezlik çegarada u yoqdan-bu yoqqa sakrab, tovuşni buzardi.
 */
function backgroundRate(videoRate, drift, correcting = false) {
  if (Math.abs(drift) <= (correcting ? BACKGROUND_SETTLED_DRIFT : BACKGROUND_NUDGE_DRIFT)) return videoRate;
  return videoRate * (drift > 0 ? 0.98 : 1.02);
}

/** YouTube ovozi eşitilyaptimi: eşitilsa, unda musiqa allaqaçon bor va ikkinçi nusxa aks-sado berardi. */
function isPlayerAudible(video) {
  return !video.muted && video.volume > 0;
}

/** Balandlikni keskin sakraşsiz bir qadam yaqinlaştiradi. */
function stepVolume(current, target) {
  if (Math.abs(target - current) <= BACKGROUND_VOLUME_STEP) return target;
  return current + Math.sign(target - current) * BACKGROUND_VOLUME_STEP;
}

function createBackgroundSound(backendUrl) {
  let videoId = null;
  let chunkSeconds = 60;
  let ready = new Set();
  let error = null;
  let current = null;
  let upcoming = null;
  let nextPollAt = 0;
  let nextSeekAt = 0;
  let inFlight = false;

  function load(index) {
    const audio = new Audio(`${backendUrl}/api/background/${videoId}_${index}.mp3`);
    audio.preload = "auto";
    audio.volume = 0;
    // Vaqtni çözuvçi algoritm musiqaga ğordagidek aks-sado qöşadi, 2% ohang farqi esa sezilmaydi
    audio.preservesPitch = false;
    return { index, audio };
  }

  function release(item) {
    if (!item) return;
    item.audio.pause();
    item.audio.removeAttribute("src");
    item.audio.load();
  }

  function stop() {
    release(current);
    release(upcoming);
    current = upcoming = null;
  }

  function reset(newVideoId) {
    stop();
    videoId = newVideoId;
    ready = new Set();
    error = null;
    nextPollAt = 0;
  }

  async function poll(position) {
    if (inFlight || Date.now() < nextPollAt) return;
    inFlight = true;
    nextPollAt = Date.now() + (ready.size ? BACKGROUND_POLL_MS : BACKGROUND_FIRST_POLL_MS);
    const requestedId = videoId;
    try {
      const params = new URLSearchParams({ video_id: requestedId, position: String(position) });
      const res = await fetch(`${backendUrl}/api/background?${params}`);
      if (!res.ok || requestedId !== videoId) return;
      const data = await res.json();
      chunkSeconds = data.chunk_seconds;
      data.ready.forEach(index => ready.add(index));
      error = data.error;
    } catch (e) {
      console.debug("[Dub] Fon holatini olişda xatolik:", e);
    } finally {
      inFlight = false;
    }
  }

  function select(index, offset) {
    if (current?.index !== index) {
      release(current);
      current = upcoming?.index === index ? upcoming : load(index);
      if (upcoming !== current) release(upcoming);
      upcoming = null;
    }
    if (!upcoming && chunkSeconds - offset < BACKGROUND_PRELOAD_SECONDS && ready.has(index + 1)) {
      upcoming = load(index + 1);
    }
  }

  /** Fonni video holatiga moslaydi; YouTube ovozi eşitilayotganda faqat tayyorlab turadi. */
  function sync(video, activeVideoId) {
    if (activeVideoId !== videoId) reset(activeVideoId);
    poll(video.currentTime);
    if (isPlayerAudible(video)) {
      stop();
      return false;
    }
    const { index, offset } = backgroundChunkAt(video.currentTime, chunkSeconds);
    if (!ready.has(index)) {
      stop();
      return false;
    }
    select(index, offset);
    const audio = current.audio;
    if (audio.error) {
      ready.delete(index);
      stop();
      return false;
    }
    if (video.paused || video.seeking || video.readyState < 3) {
      audio.pause();
      return audio.readyState >= 3;
    }
    if (audio.readyState < 1 || offset >= audio.duration) return false;
    const drift = audio.currentTime - offset;
    audio.preservesPitch = video.playbackRate !== 1;
    audio.playbackRate = backgroundRate(video.playbackRate, drift, audio.playbackRate !== video.playbackRate);
    if (Math.abs(drift) > BACKGROUND_SEEK_DRIFT && !audio.seeking && (Date.now() >= nextSeekAt || Math.abs(drift) > 1)) {
      audio.currentTime = offset;
      nextSeekAt = Date.now() + BACKGROUND_SEEK_PAUSE_MS;
    }
    if (audio.paused) audio.play().catch(e => console.debug("[Dub] Fon çalinmadi:", e));
    return audio.readyState >= 3 && !audio.paused;
  }

  function setVolume(target) {
    if (current) current.audio.volume = Math.max(0, Math.min(1, stepVolume(current.audio.volume, target)));
  }

  /** Şu joyning foni tayyor; tayyorlab bölmasligi aniq bölsa ham kutişga hojat yöq. */
  function isReady(position) {
    return error !== null || ready.has(backgroundChunkAt(position, chunkSeconds).index);
  }

  /** Popup uçun: tovuş çalinyaptimi, çalinmasa nega. */
  function getStatus(video) {
    if (video && isPlayerAudible(video)) return "youtube";
    if (current && !current.audio.paused) return "playing";
    if (video && ready.has(backgroundChunkAt(video.currentTime, chunkSeconds).index)) return "playing";
    return error ? "failed" : "preparing";
  }

  return { sync, stop, setVolume, isReady, getStatus, getError: () => error };
}

if (typeof module !== "undefined") {
  module.exports = { backgroundChunkAt, backgroundRate, isPlayerAudible, stepVolume };
}
