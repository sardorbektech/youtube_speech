"""
FastAPI backend serveri v7.3 (Işonçli Mahsulot):
- Windows asyncio Proactor ConnectionResetError [WinError 10054] töliq bartaraf etilgan.
- LRU avtomatik keş tozalaş siyosati (disk tölib ketişini oldini oladi, max 1.5 GB).
- Xavfsizlik: Origin va CSRF tekşiruvi (faqat Chrome Extension, YouTube va lokal manbalar).
- Sörovlar deduplikatsiyasi va fon vazifalarining xavfsiz boşqaruvi.
- Faqat http://127.0.0.1:8000 da işlaydi.
"""
import asyncio
import json
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

# Windows asyncio Proactor [WinError 10054] patch and UTF-8 console output
if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        _orig_call_connection_lost = _ProactorBasePipeTransport._call_connection_lost

        def _safe_call_connection_lost(self, exc):
            try:
                if getattr(self, "_sock", None) is not None:
                    try:
                        self._sock.shutdown(1)
                    except (OSError, ConnectionResetError, BrokenPipeError):
                        pass
            except Exception:
                pass
            try:
                _orig_call_connection_lost(self, exc)
            except (OSError, ConnectionResetError, BrokenPipeError):
                pass

        _ProactorBasePipeTransport._call_connection_lost = _safe_call_connection_lost
    except Exception:
        pass

from .background import CHUNK_SECONDS, background_service
from .diarization import speaker_service
from .emotive import DEFAULT_QUALITY, QUALITIES, Line, VoiceChoice, cast_english, translate_ahead
from .logger import get_logger
from .speech_style import SpeechStyle, fit_to_window
from .timbre import timbre_service
from .timbre_queue import TimbreLine, timbre_queue
from .transcriber import TRANSCRIPT_CACHE_DIR, clean_and_semantic_group, get_video_subtitles
from .transcription import Transcript, transcription_service
from .translation_engines import AI_ENGINES, resolve_engine
from .translator import are_same_languages, translator
from .tts_engine import AUDIO_CACHE_DIR, VOICES, emotive_service, tts_engine
from .voice_casting import AUTO_VOICE, cast_voice, default_voice

logger = get_logger("server")

ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv(ENV_PATH, override=True)

os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

ACTIVE_JOBS: set[str] = set()
AUDIO_TEXT_MAP: dict[str, dict] = {}
CURRENT_ACTIVE_VIDEO_ID: str | None = None
ACTIVE_AI_TASKS: dict[str, asyncio.Task] = {}

# Audio fayl nomlari faqat tts_engine.get_audio_filename() formatida böladi: <md5>.mp3
# (yöl bölaklari orqali keş papkasidan taşqariga çiqişni — path traversal — bloklaydi)
AUDIO_FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.mp3$")
BACKGROUND_FILENAME_RE = re.compile(r"^([\w-]{11})_(\d{1,4})\.mp3$")
VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")

MIN_TRANSCRIPT_AHEAD_SECONDS = 30


# Avto rejimda ovozi keyinroq aniqlanadigan gaplar: (video, til) -> {boşlaniş vaqti: gap}
VOICED_SEGMENTS: dict[tuple[str, str], dict[float, dict]] = {}
# Dublyaj öqiydigan gaplar vaqti: fonda şu joylarda asl ovoz qolmasligi kerak
SUBTITLE_SPANS: dict[str, list[tuple[float, float]]] = {}
VOICE_LOOKAHEAD_SECONDS = 240


def record_audio_text(filename: str, text: str, style: SpeechStyle):
    """Xotira tölib ketişini oldini oluvçi xavfsiz audio matn xaritasi."""
    if len(AUDIO_TEXT_MAP) > 3000:
        for k in list(AUDIO_TEXT_MAP.keys())[:1000]:
            AUDIO_TEXT_MAP.pop(k, None)
    AUDIO_TEXT_MAP[filename] = {"text": text, "style": style}


def english_choice(video_id: str, voice: str, quality: str) -> VoiceChoice:
    """Navbat uçun ovoz tanlovi: gapning suxandoni aniqlanguniça (şoşilinç bölmasa) kutiladi."""
    def style_of(line: Line, is_urgent: bool) -> SpeechStyle | None:
        if voice != AUTO_VOICE:
            return cast_english(QUALITIES[quality].engine, voice, None, line.emotion)
        if not is_urgent and speaker_service.is_pending(video_id, line.start, line.end):
            return None
        spoken = speaker_service.voice_for(video_id, line.start, line.end)
        return cast_english(QUALITIES[quality].engine, voice, spoken, line.emotion)
    return VoiceChoice(voice, quality, style_of)


def style_for_segment(video_id: str, voice: str, lang: str, seg: dict) -> SpeechStyle:
    """Gap uçun ovozni tanlaydi: avto rejimda suxandonga qarab, aks holda foydalanuvçi tanlagani."""
    if emotive_service.uses_local(video_id, lang):
        line = Line(seg["start"], seg["end"], seg["uzbek_text"], seg.get("emotion", ""),
                    seg.get("max_window", seg["duration"]))
        ready = emotive_service.add(video_id, line)
        # Tayyor bölmagan gapga vaqtinçalik ovoz: pleyer faqat `/api/emotive` bergan audioni çaladi
        return ready or fit_to_window(cast_english(QUALITIES[DEFAULT_QUALITY].engine, voice, None), line.text, line.window)
    if voice == AUTO_VOICE:
        spoken = speaker_service.voice_for(video_id, seg["start"], seg["end"])
        style = cast_voice(lang, spoken)
        if spoken:
            style = replace(style, timbre=timbre_service.timbre_for(video_id, spoken.speaker))
    else:
        style = SpeechStyle(voice=voice)
    style = fit_to_window(style, seg["uzbek_text"], seg.get("max_window", seg["duration"]))
    if not style.timbre:
        return style
    return timbre_queue.ready_style(TimbreLine(seg["start"], seg["uzbek_text"], style), replace(style, timbre=""))


def attach_audio(video_id: str, voice: str, lang: str, seg: dict) -> SpeechStyle:
    """Gapga audio manzilini biriktiradi va uni sintezlaş uçun kerakli ma'lumotni eslab qoladi."""
    style = style_for_segment(video_id, voice, lang, seg)
    filename = tts_engine.get_audio_filename(seg["uzbek_text"], style)
    record_audio_text(filename, seg["uzbek_text"], style)
    seg["audio_url"] = f"/api/audio/{filename}"
    if voice == AUTO_VOICE:
        VOICED_SEGMENTS.setdefault((video_id, lang), {})[round(seg["start"], 2)] = seg
    return style


def cleanup_cache_lru(max_size_gb: float = 1.5, max_age_days: int = 14):
    """
    Diskni tölib ketişini oldini oluvçi avtomatik LRU (Least Recently Used) keş tozalovçisi.
    """
    try:
        if not os.path.exists(AUDIO_CACHE_DIR):
            return

        max_bytes = max_size_gb * 1024 * 1024 * 1024
        now = time.time()
        max_age_seconds = max_age_days * 86400

        files = []
        total_size = 0

        for fname in os.listdir(AUDIO_CACHE_DIR):
            fpath = os.path.join(AUDIO_CACHE_DIR, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                st = os.stat(fpath)
                # Buzilgan 0 baytli yoki temp fayllarni darhol tozalaş
                if fname.startswith("temp_") or st.st_size < 500:
                    os.remove(fpath)
                    continue
                # 14 kundan oşgan eski fayllarni tozalaş
                if (now - st.st_atime) > max_age_seconds:
                    os.remove(fpath)
                    continue

                total_size += st.st_size
                files.append((st.st_atime, st.st_size, fpath))
            except Exception as e:
                logger.debug("Fayl statistikasini olişda xatolik (%s): %s", fpath, e)

        # Agar hajm belgilangan limitdan (1.5 GB) oşib ketsa, eng eski fayllarni tozalaş
        if total_size > max_bytes:
            files.sort(key=lambda x: x[0])
            target_size = max_bytes * 0.7
            for _atime, fsize, fpath in files:
                try:
                    os.remove(fpath)
                    total_size -= fsize
                    if total_size <= target_size:
                        break
                except Exception as e:
                    logger.debug("Keş faylini öçirişda xatolik (%s): %s", fpath, e)
    except Exception as e:
        logger.warning("[LRU Cache Cleaner] Ogohlantiriş: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()
    orig_handler = loop.get_exception_handler()

    def custom_handler(loop_instance, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            return
        if orig_handler:
            orig_handler(loop_instance, context)
        else:
            loop_instance.default_exception_handler(context)

    loop.set_exception_handler(custom_handler)
    asyncio.create_task(asyncio.to_thread(cleanup_cache_lru))
    yield
    speaker_service.close()
    background_service.close()
    timbre_service.close()
    emotive_service.close()
    transcription_service.stop_other("")


app = FastAPI(
    title="YouTube Uzbek Speaker API",
    description="YouTube videolarini özbekça dublyaj qiliş uçun barqaror va xavfsiz API",
    version="8.1.0",
    lifespan=lifespan
)

# Ruxsat etilgan xavfsiz manbalar (Origin tekşiruvi)
ALLOWED_ORIGIN_PREFIXES = (
    "chrome-extension://",
    "https://www.youtube.com",
    "https://youtube.com",
    "https://m.youtube.com",
    "https://music.youtube.com",
    "http://127.0.0.1",
    "http://localhost"
)


class SecurityOriginMiddleware:
    """
    Zararli saytlar orqali localhost CSRF / DNS rebinding hujumlaridan himoya qiluvçi
    va Chrome Private Network Access (PNA) ni töliq qöllab-quvvatlovçi sof ASGI middleware.

    MUHIM: BaseHTTPMiddleware işlatilmaydi, çunki u audio oqimlari (range requests / partial content)
    va mijoz aloqani uzganda (masalan videoni almaştirganda yoki seeking qilganda)
    Starlette'da 'RuntimeError: No response returned' xatosini keltirib çiqaradi.
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers_dict = dict(scope.get("headers", []))
        raw_origin = headers_dict.get(b"origin")
        origin = raw_origin.decode("utf-8", errors="ignore") if raw_origin else None
        method = scope.get("method", "GET")

        # 1. CORS Preflight (OPTIONS) va Chrome Private Network Access (PNA) sörovlari
        if method == "OPTIONS":
            resp_headers = [
                (b"content-type", b"application/json"),
                (b"access-control-allow-origin", origin.encode("utf-8") if origin else b"*"),
                (b"access-control-allow-credentials", b"true"),
                (b"access-control-allow-methods", b"GET, POST, OPTIONS, PUT, DELETE"),
                (b"access-control-allow-headers", b"*"),
                (b"access-control-allow-private-network", b"true"),
                (b"content-length", b"11"),
            ]
            await send({"type": "http.response.start", "status": 200, "headers": resp_headers})
            await send({"type": "http.response.body", "body": b'{"ok":true}'})
            return

        # 2. Begona / zararli saytlarni (origin) tekşiriş va bloklaş
        if origin:
            is_allowed = any(origin.startswith(prefix) for prefix in ALLOWED_ORIGIN_PREFIXES)
            if not is_allowed:
                logger.warning("[Security] Bloklangan origin: %s", origin)
                body = json.dumps({"detail": f"Ruxsat berilmagan manba: {origin}"}).encode("utf-8")
                resp_headers = [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ]
                await send({"type": "http.response.start", "status": 403, "headers": resp_headers})
                await send({"type": "http.response.body", "body": body})
                return

        response_started = False

        # 3. Javob sarlavhalariga PNA va CORS ruxsatlarini xavfsiz qöşiş
        async def send_with_security_headers(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                if origin:
                    existing_headers = list(message.get("headers", []))
                    header_names = {h[0].lower() for h in existing_headers}
                    if b"access-control-allow-origin" not in header_names:
                        existing_headers.append((b"access-control-allow-origin", origin.encode("utf-8")))
                    if b"access-control-allow-credentials" not in header_names:
                        existing_headers.append((b"access-control-allow-credentials", b"true"))
                    if b"access-control-allow-private-network" not in header_names:
                        existing_headers.append((b"access-control-allow-private-network", b"true"))
                    message["headers"] = existing_headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_security_headers)
        except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError, OSError):
            # Agar mijoz aloqani uzgan bölsa va javob hali boşlanmagan bölsa,
            # Uvicorn 500 yoki traceback çiqarmasligi uçun 204 yuborib yopamiz
            if not response_started:
                try:
                    await send({"type": "http.response.start", "status": 204, "headers": [(b"content-length", b"0")]})
                    await send({"type": "http.response.body", "body": b""})
                except Exception:
                    pass


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityOriginMiddleware)


class DubRequest(BaseModel):
    video_id: str
    voice: str | None = "uz-UZ-SardorNeural"
    target_lang: str | None = "uz"
    source_lang: str | None = "auto"
    current_time: float | None = 0.0
    window_seconds: float | None = 360.0
    engine: str | None = "google"
    openrouter_model: str | None = "openrouter/free"
    openrouter_key: str | None = None
    openai_model: str | None = "gpt-5.6-luna"
    openai_key: str | None = None
    video_title: str | None = ""
    client_subtitles: list[dict] | None = None
    # Kengaytma pleyer subtitrini tekşirib bölgan va nutq tanilişini kuta oladi
    can_wait: bool = False
    # Gaplarni videodagi odam tembriga ötkaziş (faqat avto ovozda)
    similar_voice: bool = False
    # Inglizça ovoz darajasi: tez, örtaça yoki sifatli
    voice_quality: Literal["fast", "medium", "high"] = DEFAULT_QUALITY


@app.get("/api/status")
def get_status():
    load_dotenv(ENV_PATH, override=True)
    has_openrouter = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())

    return {
        "status": "online",
        "service": "YouTube Speaker Backend v9.0 (Köp Tilli Dublyaj)",
        "default_engine": "google",
        "default_lang": "uz",
        "target_languages": [
            {"id": "uz", "code": "uz", "name": "Özbekça", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
            {"id": "kaa", "code": "kaa", "name": "Qoraqalpoqça", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
            {"id": "ru", "code": "ru", "name": "Русский", "flag": "🇷🇺", "default_voice": "ru-RU-DmitryNeural"},
            {"id": "en", "code": "en", "name": "English", "flag": "🇬🇧", "default_voice": "en-US-GuyNeural"}
        ],
        "has_openrouter": has_openrouter,
        "has_openai": has_openai,
        "has_gemini": has_gemini,
        "voices": VOICES,
        "default_models": [
            {"id": "google", "name": "Google Translate (Semantik) Standart & Tezkor", "is_default": True},
            {"id": "gemini:gemini-3.1-flash-lite", "name": "✨ Google Gemini (3.1 Flash Lite) Bepul & Tezkor", "is_default": False},
            {"id": "gemini:gemini-3.5-flash", "name": "✨ Google Gemini (3.5 Flash) Sekinroq", "is_default": False},
            {"id": "openai:gpt-5.6-luna", "name": "🟢 OpenAI (GPT-5.6 Luna) ⚡ Standart", "is_default": False},
            {"id": "openai:gpt-4o", "name": "🟢 OpenAI (GPT-4o) 🧠 Yuqori aniqlik", "is_default": False},
            {"id": "openai:gpt-4o-mini", "name": "🟢 OpenAI (GPT-4o mini)", "is_default": False},
            {"id": "hf:OvozifyLabs/nllb-200-uz-en-v1", "name": "🤗 HF (nllb-200-uz-en-v1)", "is_default": False},
            {"id": "anthropic/claude-haiku-5.5", "name": "🟠 OpenRouter (Claude Haiku 5.5)", "is_default": False},
            {"id": "openrouter/free", "name": "OpenRouter Free Model (AI)", "is_default": False},
            {"id": "custom", "name": "Boşqa model nomini kiritiş...", "is_default": False}
        ]
    }


@app.get("/api/voices")
def get_voices(lang: str | None = None):
    if lang:
        return [v for v in VOICES if v.get("lang") == lang.lower()]
    return VOICES


# Uzilgan ulanişlar uçun qayta urinişlar ham şu vaqtga siğişi kerak
AUDIO_TIMEOUT_SECONDS = 28.0


@app.get("/api/audio/{filename}")
async def get_audio(filename: str):
    if not AUDIO_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Audio topilmadi")
    try:
        file_path = os.path.join(AUDIO_CACHE_DIR, filename)

        if os.path.exists(file_path) and os.path.getsize(file_path) > 500:
            return FileResponse(file_path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})

        if filename in AUDIO_TEXT_MAP:
            meta = AUDIO_TEXT_MAP[filename]
            try:
                res = await asyncio.wait_for(
                    tts_engine.generate_speech_async(
                        text=meta["text"],
                        style=meta["style"]
                    ),
                    timeout=AUDIO_TIMEOUT_SECONDS
                )
                if res and os.path.exists(res["path"]) and os.path.getsize(res["path"]) > 1000:
                    return FileResponse(res["path"], media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
            except Exception as e:
                err_msg = type(e).__name__ if not str(e) else str(e)
                logger.warning("[Audio API] On-demand sintez (%s): %s", filename, err_msg)

        # Agar fayl fondagi tts_queue tomonidan generatsiya qilinayotgan bölsa, kutib turamiz
        for _ in range(30):
            if os.path.exists(file_path) and os.path.getsize(file_path) > 1000:
                return FileResponse(file_path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
            await asyncio.sleep(0.1)

        # Sukunatli fayl qaytarilmaydi: kengaytma ovoz yöqligini bilib, sababini aytişi kerak
        logger.error("[Audio API] No audio for %s", filename)
        raise HTTPException(status_code=503, detail="Ovoz xizmati javob bermadi")
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        return Response(status_code=204)


AI_UPGRADES: dict[str, dict[str, any]] = {}

TTS_QUEUE: asyncio.Queue = asyncio.Queue()
TTS_WORKER_TASK = None
ENQUEUED_AUDIO_KEYS: set[str] = set()


async def tts_queue_worker():
    """Fonda barça gaplarni ketma-ket sintezlovçi mustaqil işçi."""
    while True:
        try:
            item = await TTS_QUEUE.get()
            if not item:
                TTS_QUEUE.task_done()
                continue

            video_id = item["video_id"]
            if CURRENT_ACTIVE_VIDEO_ID and CURRENT_ACTIVE_VIDEO_ID != video_id:
                TTS_QUEUE.task_done()
                continue

            filename = item["filename"]
            final_path = os.path.join(AUDIO_CACHE_DIR, filename)
            if not os.path.exists(final_path) or os.path.getsize(final_path) < 1000:
                try:
                    await tts_engine.generate_speech_async(
                        text=item["text"],
                        style=item["style"]
                    )
                except Exception as e:
                    logger.warning("[TTS Queue] Sintez xatosi (%s): %s", filename, e)

            TTS_QUEUE.task_done()
            await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error("[TTS Queue Worker] Kutilmagan xatolik: %s", e)
            await asyncio.sleep(0.1)


def enqueue_segments_for_tts(video_id: str, segments: list[dict], voice: str, lang: str):
    """Segmentlarni fonda sintezlaş navbatiga qöşiş."""
    global TTS_WORKER_TASK
    if TTS_WORKER_TASK is None or TTS_WORKER_TASK.done():
        TTS_WORKER_TASK = asyncio.create_task(tts_queue_worker())

    for seg in segments:
        text = seg.get("uzbek_text", "").strip()
        if not text:
            continue
        # Suxandoni hali aniqlanmagan gapni oldindan sintezlaş behuda: ovozi almaşişi mumkin.
        # Navbati kelib qolsa /api/audio uni talab böyiça yaratadi.
        if voice == AUTO_VOICE and speaker_service.is_pending(video_id, seg["start"], seg["end"]):
            continue
        style = attach_audio(video_id, voice, lang, seg)
        filename = seg["audio_url"].rsplit("/", 1)[-1]
        key = f"{video_id}_{filename}"
        if key not in ENQUEUED_AUDIO_KEYS:
            ENQUEUED_AUDIO_KEYS.add(key)
            filepath = os.path.join(AUDIO_CACHE_DIR, filename)
            if not os.path.exists(filepath) or os.path.getsize(filepath) < 1000:
                TTS_QUEUE.put_nowait({
                    "video_id": video_id,
                    "filename": filename,
                    "text": text,
                    "style": style
                })


ACTIVE_AI_WORKERS: set[str] = set()


AI_BATCH_PAUSE_SECONDS = {"openrouter": 1.8, "gemini": 4.0}
AI_RETRY_SECONDS = 10.0
MAX_AI_BATCH_FAILURES = 4


def is_from_model(upgrade: dict | None, engine: str, model: str) -> bool:
    """Saqlangan AI tarjima aynan şu vosita va modelga tegişlimi."""
    return bool(upgrade) and upgrade["engine"] == engine and upgrade["model"] == model


async def background_continuous_ai_worker(
    video_id: str,
    all_segments: list[dict],
    start_time: float,
    voice: str,
    target_engine: str,
    target_model: str,
    openrouter_key: str,
    openai_key: str | None = None,
    gemini_key: str | None = None,
    source_lang: str = "auto",
    target_lang: str = "uz",
    video_title: str = ""
):
    """
    Fonda tanlangan AI (Lokal Hugging Face, OpenAI yoki OpenRouter) orqali butun videoni
    uzluksiz partiyalarda tarjima qilib boradi.
    1-partiya 5 ta gap bölib (2-3s içida AI ga ötadi), keyingilari 8-12 tadan boradi.
    Natijada video davomida heç qaçon Google Translate ga qaytib ketilmaydi!
    """
    t_lang = (target_lang or "uz").strip().lower()
    if are_same_languages(source_lang, t_lang):
        return

    worker_key = f"{video_id}_{voice}_{target_engine}_{target_model}_{t_lang}"
    if worker_key in ACTIVE_AI_WORKERS:
        return
    ACTIVE_AI_WORKERS.add(worker_key)

    upgrade_key = f"{video_id}_{voice}_{t_lang}"
    if not is_from_model(AI_UPGRADES.get(upgrade_key), target_engine, target_model):
        AI_UPGRADES[upgrade_key] = {
            "timeline": [],
            "engine": target_engine,
            "model": target_model,
            "target_lang": t_lang,
            "timestamp": time.time()
        }
    entry = AI_UPGRADES[upgrade_key]
    failures = 0

    try:
        # Hozirgi ijro vaqtidan boşlab kelgusi barça segmentlarni olamiz
        future_segments = [s for s in all_segments if s["end"] >= start_time]
        if not future_segments:
            future_segments = all_segments

        curr_idx = 0
        batch_num = 0
        total_segs = len(future_segments)
        logger.info("[Continuous AI] %s (%s) uçun uzluksiz tarjima boşlandi (%d ta gap)", video_id, t_lang, total_segs)

        while curr_idx < total_segs:
            # Agar foydalanuvçi boşqa videoga ötgan bölsa, zudlik bilan töxtatamiz!
            if CURRENT_ACTIVE_VIDEO_ID and CURRENT_ACTIVE_VIDEO_ID != video_id:
                logger.info("[Continuous AI] %s töxtatildi, yangi video: %s", video_id, CURRENT_ACTIVE_VIDEO_ID)
                break
            if AI_UPGRADES.get(upgrade_key) is not entry:
                logger.info("[Continuous AI] %s stopped, another model was chosen", video_id)
                break

            # Partiya ölçami: Hugging Face CPU uçun 6 ta gap (tez va yengil), OpenAI/OpenRouter uçun 25 ta gap (bepul tarif kuniga 50 sörov)
            batch_size = 6 if target_engine == "huggingface" else 25
            batch = future_segments[curr_idx:curr_idx + batch_size]

            try:
                trans_res = await asyncio.to_thread(
                    translator.translate_segments,
                    batch,
                    source_lang=source_lang,
                    engine=target_engine,
                    openrouter_key=openrouter_key,
                    openai_key=openai_key,
                    gemini_key=gemini_key,
                    model_name=target_model,
                    target_lang=t_lang,
                    video_title=video_title
                )
            except Exception as batch_err:
                logger.warning("[Continuous AI] Partiya tarjimasida xatolik: %s. 2.5s dan söng qayta uriniladi", batch_err)
                await asyncio.sleep(2.5)
                continue

            if trans_res.get("warning"):
                failures += 1
                if failures >= MAX_AI_BATCH_FAILURES:
                    logger.warning("[Continuous AI] %s stopped after %d failed batches", video_id, failures)
                    break
                await asyncio.sleep(AI_RETRY_SECONDS * failures)
                continue
            failures = 0
            curr_idx += len(batch)
            emotive_service.mark_translated(video_id, [seg["start"] for seg in batch])
            batch_num += 1

            upgraded_batch = []
            for seg in trans_res.get("segments", []):
                uz_text = seg.get("uzbek_text", "")
                if not uz_text:
                    continue
                src = seg.get("source", target_engine)
                mod = seg.get("model", target_model)

                uz_max_window = seg.get("max_window", seg.get("duration", 3.0))
                upgraded_batch.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "duration": seg["duration"],
                    "pause_after": seg.get("pause_after", 0.0),
                    "max_window": uz_max_window,
                    "original_text": seg.get("original_text", ""),
                    "uzbek_text": uz_text,
                    "emotion": seg.get("emotion", ""),
                    "source": src,
                    "model": mod
                })
                attach_audio(video_id, voice, t_lang, upgraded_batch[-1])

            # Dastlabki 2 ta audio faylni tezkor sintezlaş
            tts_count = min(2, len(upgraded_batch))
            tts_tasks = [
                tts_engine.generate_speech_async(
                    text=upgraded_batch[j]["uzbek_text"],
                    style=style_for_segment(video_id, voice, t_lang, upgraded_batch[j])
                )
                for j in range(tts_count)
            ]
            if tts_tasks:
                await asyncio.gather(*tts_tasks, return_exceptions=True)

            # AI_UPGRADES ga birlaştiramiz (mavjud gaplarni takrorlamasdan)
            cur_timeline = entry["timeline"]
            existing_starts = {round(s["start"], 2) for s in cur_timeline}
            for ub in upgraded_batch:
                if round(ub["start"], 2) not in existing_starts:
                    cur_timeline.append(ub)
            cur_timeline.sort(key=lambda s: s["start"])
            # Ketma-ket gaplar orasidagi söz takrorini tozalaş
            for ci in range(len(cur_timeline) - 1):
                prev_u = cur_timeline[ci].get("uzbek_text", "").strip()
                curr_u = cur_timeline[ci + 1].get("uzbek_text", "").strip()
                if prev_u and curr_u:
                    pw = prev_u.split()
                    cw = curr_u.split()
                    max_c = min(len(pw), len(cw), 4)
                    for k in range(max_c, 0, -1):
                        cl_prev_tail = [re.sub(r"[^\w\u02bb\u02bc]", "", w.lower()) for w in pw[-k:]]
                        cl_curr_head = [re.sub(r"[^\w\u02bb\u02bc]", "", w.lower()) for w in cw[:k]]
                        if cl_prev_tail == cl_curr_head:
                            trim_text = " ".join(cw[k:]).strip()
                            if trim_text and re.search(r'[\w\u0400-\u04FF]', trim_text):
                                cur_timeline[ci + 1]["uzbek_text"] = trim_text
                                attach_audio(video_id, voice, t_lang, cur_timeline[ci + 1])
                            break
            for idx, s in enumerate(cur_timeline):
                s["index"] = idx

            entry["timestamp"] = time.time()
            logger.info(
                "[Continuous AI] %s %d-partiya (%d ta gap) tayyor. Jami %d ta AI gap keşda",
                video_id, batch_num, len(upgraded_batch), len(cur_timeline)
            )

            # Barça audio fayllarni navbat orqali fonda töliq sintezlaş
            enqueue_segments_for_tts(video_id, upgraded_batch, voice, t_lang)

            # Bepul tariflarda daqiqalik limit bor
            await asyncio.sleep(AI_BATCH_PAUSE_SECONDS.get(target_engine, 0.1))

        else:
            logger.info("[Continuous AI] %s uçun barça %d ta gap AI orqali tayyor", video_id, total_segs)
    except asyncio.CancelledError:
        logger.info("[Continuous AI] %s fon vazifasi bekor qilindi (boşqa video oçildi)", video_id)
        return
    except Exception as e:
        logger.error("[Continuous AI] Xatolik: %s", e)
    finally:
        emotive_service.set_translating(video_id, False)
        ACTIVE_AI_WORKERS.discard(worker_key)
        ACTIVE_AI_TASKS.pop(video_id, None)


@app.get("/api/dub/upgrades")
def get_dub_upgrades(
    video_id: str,
    voice: str | None = "uz-UZ-SardorNeural",
    target_lang: str | None = "uz",
    since: float = 0.0,
):
    """
    Kengaytma uçun tayyor bölgan AI tarjimalarni qaytariş.

    `since` — mijoz oxirgi marta olgan yangilaniş vaqti (timestamp). Şundan beri yangi
    partiya tayyor bölmagan bölsa, butun timeline qayta yuborilmaydi (uzun videolarda
    har 2.5 soniyada yuzlab gaplarni qayta jönatişning oldini oladi).
    """
    t_lang = (target_lang or "uz").strip().lower()
    upgrade_key = f"{video_id.strip()}_{voice.strip()}_{t_lang}"
    data = AI_UPGRADES.get(upgrade_key) or AI_UPGRADES.get(f"{video_id.strip()}_{voice.strip()}")
    if data and data.get("timeline") and since and data["timestamp"] <= since:
        return {"has_upgrade": False, "unchanged": True, "timeline": [], "timestamp": data["timestamp"]}
    if data and data.get("timeline"):
        if voice == AUTO_VOICE:
            for seg in data["timeline"]:
                attach_audio(video_id.strip(), voice, t_lang, seg)
        return {
            "has_upgrade": True,
            "timeline": data["timeline"],
            "engine": data["engine"],
            "model": data["model"],
            "target_lang": data.get("target_lang", t_lang),
            "timestamp": data["timestamp"]
        }
    return {"has_upgrade": False, "timeline": []}


@app.get("/api/dub/voices")
async def get_dub_voices(video_id: str, target_lang: str = "uz", position: float = 0.0, since: int = -1):
    """
    Avto rejimda suxandoni aniqlangan gaplarning yangi audio manzillari.

    `since` — mijoz oxirgi olgan versiya: özgariş bölmasa gaplar qayta yuborilmaydi.
    """
    video_id, lang = video_id.strip(), target_lang.strip().lower()
    if CURRENT_ACTIVE_VIDEO_ID == video_id:
        speaker_service.start(video_id, max(0.0, position))
        timbre_queue.move(video_id, max(0.0, position))
    state = speaker_service.status(video_id)
    timbre = timbre_service.status(video_id)
    # Uçala hisoblagiç faqat ösadi: yiğindisi istalgan özgarişda yangi böladi
    state = {**state, "version": state["version"] + timbre["version"] + timbre_queue.version, "timbre": timbre}
    if state["version"] == since:
        return {**state, "segments": []}
    ready = [
        seg for start, seg in sorted(VOICED_SEGMENTS.get((video_id, lang), {}).items())
        if position - 10 <= start <= position + VOICE_LOOKAHEAD_SECONDS
        and not speaker_service.is_pending(video_id, seg["start"], seg["end"])
    ]
    segments = []
    for seg in ready:
        style = attach_audio(video_id, AUTO_VOICE, lang, seg)
        segments.append({"start": seg["start"], "uzbek_text": seg["uzbek_text"],
                         "audio_url": seg["audio_url"], "voice": style.voice})
    enqueue_segments_for_tts(video_id, ready, AUTO_VOICE, lang)
    return {**state, "segments": segments}


def background_speech_spans(video_id: str, start: float, end: float) -> list[tuple[float, float]] | None:
    """Suxandon tahlili va subtitrdagi nutq joylari: tahlil "Woo!" kabi qisqa xitoblarni ötkazib yuboradi."""
    turns = speaker_service.speech_spans(video_id, start, end)
    if turns is None or video_id not in SUBTITLE_SPANS:
        return None
    return turns + [span for span in SUBTITLE_SPANS.get(video_id, []) if span[1] > start and span[0] < end]


@app.get("/api/background")
async def get_background_state(video_id: str, position: float = 0.0):
    """Nutqsiz fonning tayyor böliklari; sörovning özi yaqin böliklarni tayyorlaşni boşlaydi."""
    video_id = video_id.strip()
    if CURRENT_ACTIVE_VIDEO_ID != video_id:
        return {"chunk_seconds": CHUNK_SECONDS, "ready": [], "error": None}
    return await asyncio.to_thread(
        background_service.request, video_id, max(0.0, position), background_speech_spans
    )


@app.get("/api/background/{filename}")
async def get_background_chunk(filename: str):
    """Fonning bitta böligini uzatadi."""
    match = BACKGROUND_FILENAME_RE.fullmatch(filename)
    path = background_service.playable_path(match[1], int(match[2])) if match else ""
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Fon audiosi topilmadi")
    return FileResponse(path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})


def transcript_reply(transcript: Transcript, position: float, can_wait: bool) -> dict | None:
    """Matn hali tayyor bölmasa mijozga javob; tayyor bölsa None."""
    reply = {"success": False, "video_id": transcript.video_id, "timeline": []}
    if transcript.error:
        return {**reply, "error": transcript.error}
    needed_until = position + MIN_TRANSCRIPT_AHEAD_SECONDS
    # Tayyor qismda hali gap uçramagan bölsa (musiqa, kiriş), taniş davom etadi
    if transcript.complete or (transcript.snippets and transcript.ready_until >= needed_until):
        return None
    minutes, seconds = divmod(int(transcript.ready_until), 60)
    message = f"Subtitr yöq, nutq tanilmoqda ({minutes}:{seconds:02d} gaça tayyor)"
    progress = {"ready_until": transcript.ready_until, "needed_until": needed_until, "no_subtitles": True}
    return {**reply, **progress, "pending": can_wait, "error": message}


def subtitles_from_transcript(transcript: Transcript) -> list[dict]:
    """Tanilgan nutqni dublyaj segmentlariga guruhlaydi, tugaganda keşga yozadi."""
    snippets = list(transcript.snippets)
    segments = clean_and_semantic_group(snippets)
    for seg in segments:
        seg["source_lang"] = snippets[0]["source_lang"]
    if transcript.complete and VIDEO_ID_RE.fullmatch(transcript.video_id):
        with open(os.path.join(TRANSCRIPT_CACHE_DIR, f"{transcript.video_id}.json"), "w", encoding="utf-8") as f:
            json.dump(segments, f, ensure_ascii=False, indent=2)
    return segments


TRANSLATE_AHEAD_TASKS: dict[str, asyncio.Task] = {}


def start_translating_ahead(video_id: str, segments: list[dict], source_lang: str, engine: str, target_lang: str) -> None:
    """Inglizça ovoz navbati uçun videoning qolganini fonda tarjima qiladi (AI tarjimonning öz fon işçisi bor)."""
    task = TRANSLATE_AHEAD_TASKS.get(video_id)
    if task and not task.done():
        return
    TRANSLATE_AHEAD_TASKS.clear()

    def translate(batch: list[dict]) -> list[dict]:
        return translator.translate_segments(batch, source_lang=source_lang, engine=engine, target_lang=target_lang)["segments"]

    TRANSLATE_AHEAD_TASKS[video_id] = asyncio.create_task(translate_ahead(emotive_service, video_id, segments, translate))


@app.get("/api/emotive")
async def get_emotive_state(video_id: str, position: float = 0.0, rate: float = 1.0):
    """Inglizça ovoz holati: tayyor gaplar va video boşlanişigaça qolgan soniya (noma'lum bölsa null)."""
    return emotive_service.status(video_id.strip(), max(0.0, position), min(4.0, max(0.25, rate)))


class EmotiveDecision(BaseModel):
    video_id: str
    action: Literal["retry", "edge"]


@app.post("/api/emotive/decision")
async def decide_emotive(decision: EmotiveDecision):
    """Model işlamaganda foydalanuvçi qarori: qayta uriniş yoki şu videoda Edge ovozi."""
    if not emotive_service.decide(decision.video_id.strip(), decision.action == "edge"):
        raise HTTPException(status_code=409, detail="Bu video endi oçiq emas")
    return {"success": True}


@app.post("/api/dub")
async def process_video_dub(req: DubRequest):
    load_dotenv(ENV_PATH, override=True)

    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip() or req.openrouter_key
    openai_key = os.getenv("OPENAI_API_KEY", "").strip() or req.openai_key
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    engine_choice = req.engine or "google"
    model_name = req.openrouter_model or "openrouter/free"
    target_lang = (req.target_lang or "uz").strip().lower()
    video_title = (req.video_title or "").strip()

    if engine_choice.lower().startswith("openai") and model_name == "openrouter/free":
        model_name = req.openai_model or ""
    engine_choice, model_name = resolve_engine(engine_choice, model_name)

    global CURRENT_ACTIVE_VIDEO_ID, ACTIVE_AI_TASKS
    video_id = req.video_id.strip()

    # Boşqa videoga ötilganda avvalgi videoning barça AI jarayonlarini darhol töxtatiş
    if CURRENT_ACTIVE_VIDEO_ID and CURRENT_ACTIVE_VIDEO_ID != video_id:
        logger.info("[Server] Yangi video oçildi (%s). Avvalgi video (%s) AI vazifalari töxtatilmoqda...", video_id, CURRENT_ACTIVE_VIDEO_ID)
        for _old_vid, old_task in list(ACTIVE_AI_TASKS.items()):
            if not old_task.done():
                old_task.cancel()
        ACTIVE_AI_TASKS.clear()
        ACTIVE_AI_WORKERS.clear()
        VOICED_SEGMENTS.clear()
        SUBTITLE_SPANS.clear()

    CURRENT_ACTIVE_VIDEO_ID = video_id

    transcription_service.stop_other(video_id)
    voice = req.voice or default_voice(target_lang)
    c_time = max(0.0, float(req.current_time or 0.0))
    if voice == AUTO_VOICE:
        speaker_service.start(video_id, c_time)
    else:
        speaker_service.stop()
    uses_local = emotive_service.uses_local(video_id, target_lang, req.voice_quality)
    if uses_local:
        emotive_service.start(video_id, c_time, english_choice(video_id, voice, req.voice_quality))
    else:
        emotive_service.stop()
    # Ikkala model birga ulgurmaydi: inglizçada tembrga ötkazilmaydi
    if req.similar_voice and voice == AUTO_VOICE and not uses_local:
        timbre_queue.move(video_id, c_time)
        timbre_service.start(video_id, speaker_service.speaker_spans, background_service.isolate_voice)
    else:
        timbre_service.stop()
    # Fon tarjimani kutmaydi: dublyaj bilan deyarli birga boşlanişi kerak
    background_service.request(video_id, c_time, background_speech_spans)
    # Tezkor (0.3s) boşlaş uçun dastlabki oyna 45-60 sekund (8-15 ta gap) böladi
    w_secs = max(35.0, min(90.0, float(req.window_seconds or 45.0)))

    all_subtitles: list[dict] = []
    transcript: Transcript | None = None
    # 1. Subtitrlarni oliş (agar extension yuborgan bölsa yoki server keshi/API orqali)
    if req.client_subtitles and isinstance(req.client_subtitles, list) and len(req.client_subtitles) > 0:
        logger.info("Brauzer kengaytmasidan %d ta subtitr qabul qilindi", len(req.client_subtitles))
        all_subtitles = clean_and_semantic_group(req.client_subtitles)
        if all_subtitles:
            transcription_service.stop_other("")
            c_lang = req.client_subtitles[0].get("source_lang", "auto")
            for s in all_subtitles:
                s["source_lang"] = c_lang
            try:
                cache_file = os.path.join(TRANSCRIPT_CACHE_DIR, f"{video_id}.json")
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(all_subtitles, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.debug("Mijoz subtitrlarini keşga yozib bölmadi (%s): %s", video_id, e)
    elif not (transcript := transcription_service.get(video_id)):
        all_subtitles = await asyncio.to_thread(get_video_subtitles, video_id, target_lang)

    if not all_subtitles:
        transcript = transcript or transcription_service.start(video_id)
        reply = transcript_reply(transcript, c_time, req.can_wait)
        if reply:
            return reply
        all_subtitles = subtitles_from_transcript(transcript)

    SUBTITLE_SPANS[video_id] = [(s["start"], s["end"]) for s in all_subtitles]

    emotive_service.expect(video_id, SUBTITLE_SPANS[video_id])

    # 2. Oynadagi qismlarni ajratiş
    window_end = c_time + w_secs
    if transcript and not transcript.complete:
        window_end = min(window_end, transcript.ready_until)
    window_segments = [
        s for s in all_subtitles
        if s["end"] >= c_time and s["start"] <= window_end
    ]

    # 3. TEKSHIRUV: Uşbu oyna uçun AI segmentlari allaqaçon tayyormi?
    needs_ai_upgrade = engine_choice in AI_ENGINES
    upgrade_key = f"{video_id}_{voice}_{target_lang}"
    existing_ai_data = AI_UPGRADES.get(upgrade_key) or AI_UPGRADES.get(f"{video_id}_{voice}")

    if not needs_ai_upgrade:
        # Foydalanuvçi AI dan qaytdi: fondagi tarjima limitni behuda sarflamasin
        AI_UPGRADES.pop(upgrade_key, None)

    ready_ai_segments = []
    if needs_ai_upgrade and is_from_model(existing_ai_data, engine_choice, model_name):
        ready_ai_timeline = existing_ai_data.get("timeline", [])
        ready_ai_segments = [
            s for s in ready_ai_timeline
            if s["end"] >= c_time and s["start"] <= window_end and s.get("source") in AI_ENGINES
        ]

    # Agar bu oynadagi barça gaplar allaqaçon AI da tayyor bölsa:
    # TÖĞRIDAN-TÖĞRI 100% AI TIMELINE QAYTARAMIZ!
    if needs_ai_upgrade and len(ready_ai_segments) == len(window_segments) and len(window_segments) > 0:
        timeline = ready_ai_segments
        for seg in timeline:
            attach_audio(video_id, voice, target_lang, seg)
        ai_count = len(timeline)
        oa_count = sum(1 for t in timeline if t.get("source") == "openai")
        hf_count = sum(1 for t in timeline if t.get("source") == "huggingface")

        result = {
            "success": True,
            "video_id": video_id,
            "window_start": c_time,
            "window_end": window_end,
            "total_video_segments": len(all_subtitles),
            "count": len(timeline),
            "ai_count": ai_count,
            "oa_count": oa_count,
            "hf_count": hf_count,
            "google_count": 0,
            "translation_engine": engine_choice,
            "translation_model": model_name,
            "target_lang": target_lang,
            "local_voice": uses_local,
            "tts_model": voice,
            "ai_upgrade_pending": False,
            "target_engine": engine_choice,
            "target_model": model_name,
            "warnings": [],
            "timeline": timeline
        }
        enqueue_segments_for_tts(video_id, timeline, voice, target_lang)
        return result

    # Manba tilini aniqlaş (har qanday til: ingliz, rus, turk, nemis, ispan, arab va b.)
    effective_source_lang = req.source_lang or "auto"
    if all_subtitles and all_subtitles[0].get("source_lang") and all_subtitles[0]["source_lang"] != "auto":
        effective_source_lang = all_subtitles[0]["source_lang"]

    is_same_lang = are_same_languages(effective_source_lang, target_lang)
    if is_same_lang:
        needs_ai_upgrade = False
        engine_choice = "original"
        model_name = "Asl matn (tarjimasiz)"

    # 4. 1-BOSQICH:
    # Agar foydalanuvçi AI (OpenAI / OpenRouter / Hugging Face) tanlagan bölsa, töğridan-töğri ösha dvijok bilan boşlaymiz!
    # Şunda dastlabki gaplar ham, keyingilar ham bir xil modelda böladi va tarjimalar aslo almaşib ketmaydi.
    init_engine = engine_choice if needs_ai_upgrade else ("original" if is_same_lang else "google")
    init_model = model_name if needs_ai_upgrade else ("Asl matn (tarjimasiz)" if is_same_lang else "Google Translate")

    trans_res = await asyncio.to_thread(
        translator.translate_segments,
        window_segments,
        source_lang=effective_source_lang,
        engine=init_engine,
        openrouter_key=openrouter_key,
        openai_key=openai_key,
        gemini_key=gemini_key,
        model_name=init_model,
        target_lang=target_lang,
        video_title=video_title
    )

    warnings = []
    if trans_res.get("warning"):
        warnings.append(trans_res["warning"])

    timeline = []
    translated_segs = [seg for seg in trans_res["segments"] if seg.get("uzbek_text")]
    if warnings and not translated_segs and not ready_ai_segments:
        return {"success": False, "video_id": video_id, "timeline": [], "translation_failed": True, "error": warnings[0]}

    for i, seg in enumerate(translated_segs):
        # Agar uşbu gap AI_UPGRADES da allaqaçon tayyor bölsa, uni AI da qoldiramiz (aslo Google ga qaytarmaymiz!)
        match_ai = next((ai_s for ai_s in ready_ai_segments if abs(ai_s["start"] - seg["start"]) < 0.55), None)
        if match_ai:
            timeline.append(match_ai)
            continue

        uz_text = seg.get("uzbek_text", "")
        source_engine = seg.get("source", init_engine)
        used_model = seg.get("model", init_model)
        uz_max_window = seg.get("max_window", seg.get("duration", 3.0))

        timeline.append({
            "index": i,
            "start": seg["start"],
            "end": seg["end"],
            "duration": seg["duration"],
            "pause_after": seg.get("pause_after", 0.0),
            "max_window": uz_max_window,
            "original_text": seg["original_text"],
            "uzbek_text": uz_text,
            "emotion": seg.get("emotion", ""),
            "source": source_engine,
            "model": used_model
        })
        attach_audio(video_id, voice, target_lang, timeline[-1])

    # Backend darajasida timeline dublikatlarini qat'iy tozalaş
    deduped_timeline = []
    for s in timeline:
        if not deduped_timeline:
            deduped_timeline.append(s)
            continue
        prev = deduped_timeline[-1]
        is_same_text = s.get("uzbek_text", "").strip().lower() == prev.get("uzbek_text", "").strip().lower()
        is_same_orig = s.get("original_text", "").strip().lower() == prev.get("original_text", "").strip().lower()
        is_close_time = abs(s["start"] - prev["start"]) < 0.65
        if is_close_time or is_same_text or is_same_orig:
            if s.get("source") in AI_ENGINES and prev.get("source") == "google":
                deduped_timeline[-1] = s
            continue

        # Ketma-ket gaplar orasidagi söz takrorini (tail-to-head overlap) tozalaş
        prev_uz = prev.get("uzbek_text", "").strip()
        curr_uz = s.get("uzbek_text", "").strip()
        if prev_uz and curr_uz:
            prev_w = prev_uz.split()
            curr_w = curr_uz.split()
            max_check = min(len(prev_w), len(curr_w), 4)
            for k in range(max_check, 0, -1):
                clean_prev_tail = [re.sub(r"[^\w\u02bb\u02bc]", "", w.lower()) for w in prev_w[-k:]]
                clean_curr_head = [re.sub(r"[^\w\u02bb\u02bc]", "", w.lower()) for w in curr_w[:k]]
                if clean_prev_tail == clean_curr_head:
                    trimmed = " ".join(curr_w[k:]).strip()
                    if trimmed and re.search(r'[\w\u0400-\u04FF]', trimmed):
                        s["uzbek_text"] = trimmed
                        attach_audio(video_id, voice, target_lang, s)
                    break

        deduped_timeline.append(s)
    for idx, s in enumerate(deduped_timeline):
        s["index"] = idx
    timeline = deduped_timeline

    # Dastlabki 1-ta audio bölakni tezkor sintezlaş (0.5s da tayyor böladi)
    first_synthesized = False
    if timeline and timeline[0].get("uzbek_text"):
        try:
            await asyncio.wait_for(
                tts_engine.generate_speech_async(
                    text=timeline[0]["uzbek_text"],
                    style=style_for_segment(video_id, voice, target_lang, timeline[0])
                ),
                timeout=3.5
            )
            first_synthesized = True
        except Exception as e:
            err = type(e).__name__ if not str(e) else str(e)
            logger.warning("[TTS Initial Fast-Path] Ogohlantiriş: %s", err)

    # Qolgan barça gaplarning audiosini fonda töliq va ketma-ket sintezlab boriş
    next_start_idx = 1 if first_synthesized else 0
    if len(timeline) > next_start_idx:
        enqueue_segments_for_tts(video_id, timeline[next_start_idx:], voice, target_lang)

    emotive_service.mark_translated(video_id, [s["start"] for s in window_segments])
    if uses_local:
        emotive_service.set_translating(video_id, True)
        if not needs_ai_upgrade:
            start_translating_ahead(video_id, all_subtitles, effective_source_lang, init_engine, target_lang)

    # 5. 2-BOSQICH: Agar AI tanlangan bölsa (va bir xil til bölmasa!), butun videoni uzluksiz fonda AI ga tarjima qilamiz!
    if needs_ai_upgrade and not is_same_lang:
        task = asyncio.create_task(
            background_continuous_ai_worker(
                video_id=video_id,
                all_segments=all_subtitles,
                start_time=c_time,
                voice=voice,
                target_engine=engine_choice,
                target_model=model_name,
                openrouter_key=openrouter_key,
                openai_key=openai_key,
                gemini_key=gemini_key,
                source_lang=effective_source_lang,
                target_lang=target_lang,
                video_title=video_title
            )
        )
        ACTIVE_AI_TASKS[video_id] = task

    ai_count = sum(1 for t in timeline if t.get("source") in AI_ENGINES)
    oa_count = sum(1 for t in timeline if t.get("source") == "openai")
    hf_count = sum(1 for t in timeline if t.get("source") == "huggingface")
    google_count = sum(1 for t in timeline if t.get("source") == "google")

    if is_same_lang:
        ret_engine = "original"
        ret_model = "Asl matn (tarjimasiz)"
    elif ai_count > 0 and google_count > 0:
        ret_engine = "mixed"
        ret_model = model_name
    elif ai_count > 0:
        ret_engine = engine_choice
        ret_model = model_name
    else:
        ret_engine = trans_res.get("engine", "google_semantic")
        ret_model = trans_res.get("model", "Google Translate")

    result = {
        "success": True,
        "video_id": video_id,
        "window_start": c_time,
        "window_end": window_end,
        "total_video_segments": len(all_subtitles),
        "count": len(timeline),
        "ai_count": ai_count,
        "oa_count": oa_count,
        "hf_count": hf_count,
        "google_count": google_count,
        "translation_engine": ret_engine,
        "translation_model": ret_model,
        "target_lang": target_lang,
        "local_voice": uses_local,
        "tts_model": voice,
        "ai_upgrade_pending": needs_ai_upgrade and not is_same_lang and (google_count > 0),
        "target_engine": engine_choice if needs_ai_upgrade else ("original" if is_same_lang else "google"),
        "target_model": model_name if needs_ai_upgrade else ("Asl matn (tarjimasiz)" if is_same_lang else "Google Translate"),
        "warnings": warnings,
        "timeline": timeline
    }
    return result
