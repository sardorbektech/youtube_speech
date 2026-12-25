/**
 * Dublyaj tezligi va navbati qoidalari (DOM'siz, sof funksiyalar).
 * Asosiy qoida: tabiiy tezlikdan köp uzoqlaşmaslik. Siğmagan gap avval pauzadan,
 * keyin MAX_LAG_SECONDS gaça keçikişdan foydalanadi, şundan keyingina tezlaşadi.
 */
const NATURAL_MAX_RATE = 1.08;
const URGENT_MAX_RATE = 1.25;
const NATURAL_MIN_RATE = 0.96;
const MAX_LAG_SECONDS = 1.5;
const DRIFT_TOLERANCE_SECONDS = 0.25;


/** Audio qolgan vaqtga nisbatan qanday tezlikda öqilişini tanlaydi. */
function rateForRemaining(audioSeconds, remainingSeconds) {
  const remaining = Math.max(0.05, remainingSeconds);
  if (audioSeconds <= remaining) return 1.0;
  if (audioSeconds / NATURAL_MAX_RATE <= remaining + MAX_LAG_SECONDS) {
    return Math.min(NATURAL_MAX_RATE, audioSeconds / remaining);
  }
  return Math.min(URGENT_MAX_RATE, audioSeconds / (remaining + MAX_LAG_SECONDS));
}

/** Ijro paytida audio videodan uzoqlaşsa, tezlikni sezilmas darajada tuzatadi. */
function rateWithDrift(baseRate, driftSeconds) {
  if (driftSeconds > DRIFT_TOLERANCE_SECONDS) {
    return Math.max(baseRate, NATURAL_MAX_RATE);
  }
  if (driftSeconds < -DRIFT_TOLERANCE_SECONDS) {
    return baseRate * NATURAL_MIN_RATE;
  }
  return baseRate;
}

/** Gap tugagaç navbatdagi, hali aytilmagan va vaqti ötib ketmagan gapni topadi; yöq bölsa -1. */
function nextUnplayedIndex(segments, afterIndex, videoTime, isPlayed) {
  for (let i = afterIndex + 1; i < segments.length; i++) {
    const seg = segments[i];
    if (videoTime < seg.start - 0.15) return -1;
    const deadline = seg.start + (seg.max_window || seg.duration) + MAX_LAG_SECONDS;
    if (videoTime < deadline && !isPlayed(seg)) return i;
  }
  return -1;
}

/** Popup modelni "gemini:nom" deb saqlaydi, xabarda esa "nom" yuboradi: taqqoslaşdan oldin bir xil qilinadi. */
function plainModelName(model) {
  return (model || "").replace(/^(gemini|openai|hf):/, "");
}

const SELF_SEEK_SECONDS = 1;

/** YouTube yuklaniş tiqilsa videoni özi bir oz suradi: bu tomoşabin sakraşi emas, gap qayta aytilmasligi kerak. */
function isSelfSeek(fromTime, toTime) {
  return fromTime !== null && Math.abs(toTime - fromTime) < SELF_SEEK_SECONDS;
}

/** Havoladagi boşlaniş vaqti (`t=90`, `t=1m30s`), bölmasa 0. */
function startTimeFromUrl(url) {
  const value = new URL(url).searchParams.get("t") || "";
  const match = value.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$/);
  if (!match) return 0;
  const [hours, minutes, seconds] = match.slice(1).map(part => Number(part || 0));
  return hours * 3600 + minutes * 60 + seconds;
}

if (typeof module !== "undefined") {
  module.exports = { rateForRemaining, rateWithDrift, nextUnplayedIndex, plainModelName, isSelfSeek, startTimeFromUrl };
}
