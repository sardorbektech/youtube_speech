/**
 * Inglizça ovoz şu kompyuterda, videodan sekinroq tayyorlanadi: qaysi gap tayyorligi va
 * video boşlanişi uçun yana qança kutiş kerakligi serverdan söralib turadi.
 */
const LOCAL_VOICE_POLL_MS = 1000;
const LOCAL_VOICE_LOST_MS = 10000;

/**
 * @param deps request(path, options) → Promise<Response>, getPosition(), getRate(),
 *   onLines(lines), onFailed(reason), onRecovered(), onLost(), onTakenOver()
 */
function createLocalVoice(deps) {
  let session = null;

  function start(videoId) {
    if (session?.videoId === videoId) return;
    stop();
    session = { videoId, wait: null, status: "loading", error: null, answeredAt: Date.now(), timer: 0, isBusy: false, turn: 0 };
    session.timer = setInterval(poll, LOCAL_VOICE_POLL_MS);
    poll();
  }

  function stop() {
    if (!session) return;
    clearInterval(session.timer);
    const wasFailed = session.status === "failed";
    session = null;
    if (wasFailed) deps.onRecovered();
  }

  async function poll() {
    const own = session;
    if (!own || own.isBusy) return;
    own.isBusy = true;
    const turn = own.turn;
    try {
      const params = new URLSearchParams({
        video_id: own.videoId, position: String(deps.getPosition()), rate: String(deps.getRate())
      });
      const response = await deps.request(`/api/emotive?${params}`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const state = await response.json();
      // Javob kelguniça video almaşgan yoki boşqa joyga ötilgan böliş mumkin
      if (own === session && turn === own.turn) apply(own, state);
    } catch (error) {
      console.debug("[Dub] Inglizça ovoz holati kelmadi:", error);
      if (own === session && Date.now() - own.answeredAt > LOCAL_VOICE_LOST_MS) {
        stop();
        deps.onLost();
      }
    } finally {
      own.isBusy = false;
    }
  }

  function apply(own, state) {
    own.answeredAt = Date.now();
    const previous = own.status;
    Object.assign(own, { status: state.status, wait: state.wait, error: state.error });
    if (state.status === "off") {
      stop();
      deps.onTakenOver();
      return;
    }
    deps.onLines(state.lines);
    if (state.status === "failed") deps.onFailed(state.error);
    else if (previous === "failed") deps.onRecovered();
  }

  /** Boşqa joyga ötildi: eski joy uçun hisob yaroqsiz. */
  function moved() {
    if (!session) return;
    session.turn++;
    session.wait = null;
  }

  /** Foydalanuvçi qarorini yuboradi: "retry" yoki "edge". Yetib bormasa false. */
  async function decide(action) {
    if (!session) return false;
    try {
      const response = await deps.request("/api/emotive/decision", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ video_id: session.videoId, action })
      });
      return response.ok;
    } catch (error) {
      console.debug("[Dub] Qaror serverga yetmadi:", error);
      return false;
    }
  }

  return {
    start, stop, poll, moved, decide,
    isActive: () => session !== null,
    getStatus: () => session?.status || "off",
    getWait: () => session?.wait ?? null,
    /** Zaxira yetarli: video uzilmasdan keta oladi. */
    canStart: () => session !== null && session.status !== "failed" && session.wait !== null && session.wait <= 0
  };
}

if (typeof module !== "undefined") {
  module.exports = { createLocalVoice };
}
