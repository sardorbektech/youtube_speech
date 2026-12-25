/**
 * Dasturning öz fon tovuşi: server tayyorlagan nutqsiz musiqa, kulgi va muhit tovuşlarini
 * video bilan sinxron çaladi. YouTube pleyerining ovoziga heç qaçon tegmaydi.
 */
const BACKGROUND_POLL_MS = 3000;
const BACKGROUND_VOLUME_STEP = 0.12;
const BACKGROUND_PRELOAD_SECONDS = 15;
const BACKGROUND_SEEK_DRIFT = 0.15;
// Sakraşning özi ham vaqt oladi: ketma-ket sakrayverib, tovuş uzilib qolmasligi kerak
const BACKGROUND_SEEK_PAUSE_MS = 2000;
const BACKGROUND_NUDGE_DRIFT = 0.04;

/** Video vaqtiga mos bölik raqami va uning içidagi joy. */
function backgroundChunkAt(videoTime, chunkSeconds) {
  const index = Math.floor(videoTime / chunkSeconds);
  return { index, offset: videoTime - index * chunkSeconds };
}

/** Kiçik siljişni seziladigan sakraşsiz, tezlikni 4% özgartirib yöqotadi. */
function backgroundRate(videoRate, drift) {
  if (Math.abs(drift) <= BACKGROUND_NUDGE_DRIFT) return videoRate;
  return videoRate * (drift > 0 ? 0.96 : 1.04);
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
    nextPollAt = Date.now() + BACKGROUND_POLL_MS;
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
    audio.playbackRate = backgroundRate(video.playbackRate, drift);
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

  return { sync, stop, setVolume, getError: () => error };
}

if (typeof module !== "undefined") {
  module.exports = { backgroundChunkAt, backgroundRate, isPlayerAudible, stepVolume };
}
