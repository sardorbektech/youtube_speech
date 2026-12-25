"""
FastAPI backend serveri v7.3 (Ishonchli Mahsulot):
- Windows asyncio Proactor ConnectionResetError [WinError 10054] to'liq bartaraf etilgan.
- LRU avtomatik kesh tozalash siyosati (disk to'lib ketishini oldini oladi, max 1.5 GB).
- Xavfsizlik: Origin va CSRF tekshiruvi (faqat Chrome Extension, YouTube va lokal manbalar).
- So'rovlar deduplikatsiyasi va fon vazifalarining xavfsiz boshqaruvi.
- Faqat http://127.0.0.1:8000 da ishlaydi.
"""
import asyncio
import json
import os
import re
import sys
import time
from contextlib import asynccontextmanager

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

from .logger import get_logger
from .transcriber import TRANSCRIPT_CACHE_DIR, clean_and_semantic_group, get_video_subtitles
from .translator import are_same_languages, translator
from .tts_engine import AUDIO_CACHE_DIR, VOICES, create_silent_mp3, tts_engine

logger = get_logger("server")

ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv(ENV_PATH, override=True)

os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

ACTIVE_JOBS: set[str] = set()
AUDIO_TEXT_MAP: dict[str, dict] = {}
CURRENT_ACTIVE_VIDEO_ID: str | None = None
ACTIVE_AI_TASKS: dict[str, asyncio.Task] = {}

# Audio fayl nomlari faqat tts_engine.get_audio_filename() formatida bo'ladi: <md5>.mp3
# (yo'l bo'laklari orqali kesh papkasidan tashqariga chiqishni — path traversal — bloklaydi)
AUDIO_FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.mp3$")


def record_audio_text(filename: str, text: str, voice: str, duration: float):
    """Xotira to'lib ketishini oldini oluvchi xavfsiz audio matn xaritasi."""
    if len(AUDIO_TEXT_MAP) > 3000:
        for k in list(AUDIO_TEXT_MAP.keys())[:1000]:
            AUDIO_TEXT_MAP.pop(k, None)
    AUDIO_TEXT_MAP[filename] = {
        "text": text,
        "voice": voice,
        "duration": duration
    }


def cleanup_cache_lru(max_size_gb: float = 1.5, max_age_days: int = 14):
    """
    Diskni to'lib ketishini oldini oluvchi avtomatik LRU (Least Recently Used) kesh tozalovchisi.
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
                # Buzilgan 0 baytli yoki temp fayllarni darhol tozalash
                if fname.startswith("temp_") or st.st_size < 500:
                    os.remove(fpath)
                    continue
                # 14 kundan oshgan eski fayllarni tozalash
                if (now - st.st_atime) > max_age_seconds:
                    os.remove(fpath)
                    continue

                total_size += st.st_size
                files.append((st.st_atime, st.st_size, fpath))
            except Exception as e:
                logger.debug("Fayl statistikasini olishda xatolik (%s): %s", fpath, e)

        # Agar hajm belgilangan limitdan (1.5 GB) oshib ketsa, eng eski fayllarni tozalash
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
                    logger.debug("Kesh faylini o'chirishda xatolik (%s): %s", fpath, e)
    except Exception as e:
        logger.warning("[LRU Cache Cleaner] Ogohlantirish: %s", e)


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


app = FastAPI(
    title="YouTube Uzbek Speaker API",
    description="YouTube videolarini o'zbekcha dublyaj qilish uchun barqaror va xavfsiz API",
    version="8.1.0",
    lifespan=lifespan
)

# Ruxsat etilgan xavfsiz manbalar (Origin tekshiruvi)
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
    Zararli saytlar orqali localhost CSRF / DNS rebinding hujumlaridan himoya qiluvchi
    va Chrome Private Network Access (PNA) ni to'liq qo'llab-quvvatlovchi sof ASGI middleware.

    MUHIM: BaseHTTPMiddleware ishlatilmaydi, chunki u audio oqimlari (range requests / partial content)
    va mijoz aloqani uzganda (masalan videoni almashtirganda yoki seeking qilganda)
    Starlette'da 'RuntimeError: No response returned' xatosini keltirib chiqaradi.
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

        # 1. CORS Preflight (OPTIONS) va Chrome Private Network Access (PNA) so'rovlari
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

        # 2. Begona / zararli saytlarni (origin) tekshirish va bloklash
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

        # 3. Javob sarlavhalariga PNA va CORS ruxsatlarini xavfsiz qo'shish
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
            # Agar mijoz aloqani uzgan bo'lsa va javob hali boshlanmagan bo'lsa,
            # Uvicorn 500 yoki traceback chiqarmasligi uchun 204 yuborib yopamiz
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


@app.get("/api/status")
def get_status():
    load_dotenv(ENV_PATH, override=True)
    has_openrouter = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())

    return {
        "status": "online",
        "service": "YouTube Speaker Backend v9.0 (Ko'p Tilli Dublyaj)",
        "default_engine": "google",
        "default_lang": "uz",
        "target_languages": [
            {"id": "uz", "code": "uz", "name": "O'zbekcha", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
            {"id": "kaa", "code": "kaa", "name": "Qoraqalpoqcha", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
            {"id": "ru", "code": "ru", "name": "Русский", "flag": "🇷🇺", "default_voice": "ru-RU-DmitryNeural"},
            {"id": "en", "code": "en", "name": "English", "flag": "🇬🇧", "default_voice": "en-US-GuyNeural"}
        ],
        "has_openrouter": has_openrouter,
        "has_openai": has_openai,
        "voices": VOICES,
        "default_models": [
            {"id": "google", "name": "Google Translate (Semantik) Standart & Tezkor", "is_default": True},
            {"id": "openai:gpt-5.6-luna", "name": "🟢 OpenAI (GPT-5.6 Luna) ⚡ Standart", "is_default": False},
            {"id": "openai:gpt-4o", "name": "🟢 OpenAI (GPT-4o) 🧠 Yuqori aniqlik", "is_default": False},
            {"id": "openai:gpt-4o-mini", "name": "🟢 OpenAI (GPT-4o mini)", "is_default": False},
            {"id": "hf:OvozifyLabs/nllb-200-uz-en-v1", "name": "🤗 HF (nllb-200-uz-en-v1)", "is_default": False},
            {"id": "openrouter/free", "name": "OpenRouter Free Model (AI)", "is_default": False},
            {"id": "custom", "name": "Boshqa model nomini kiritish...", "is_default": False}
        ]
    }


@app.get("/api/voices")
def get_voices(lang: str | None = None):
    if lang:
        return [v for v in VOICES if v.get("lang") == lang.lower()]
    return VOICES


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
                        voice=meta["voice"],
                        target_duration=meta.get("duration")
                    ),
                    timeout=15.0
                )
                if res and os.path.exists(res["path"]) and os.path.getsize(res["path"]) > 1000:
                    return FileResponse(res["path"], media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
            except Exception as e:
                err_msg = type(e).__name__ if not str(e) else str(e)
                logger.warning("[Audio API] On-demand sintez (%s): %s", filename, err_msg)

        # Agar fayl fondagi tts_queue tomonidan generatsiya qilinayotgan bo'lsa, kutib turamiz
        for _ in range(30):
            if os.path.exists(file_path) and os.path.getsize(file_path) > 1000:
                return FileResponse(file_path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
            await asyncio.sleep(0.1)

        # Agar audio yaratilmagan bo'lsa, fayl keshini ZARARLAMASLIK uchun
        # alohida vaqtinchalik sukunatli fayl qaytaramiz (file_path ustiga yozilmaydi)
        fallback_silent = os.path.join(AUDIO_CACHE_DIR, "_temp_silent_fallback.mp3")
        try:
            if not os.path.exists(fallback_silent) or os.path.getsize(fallback_silent) < 500:
                await asyncio.to_thread(create_silent_mp3, fallback_silent, 0.5)
            if os.path.exists(fallback_silent):
                return FileResponse(fallback_silent, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
        except Exception as e:
            logger.warning("[Audio API] Silent fallback xatolik: %s", e)

        raise HTTPException(status_code=404, detail="Audio hali tayyor emas")
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        return Response(status_code=204)


AI_UPGRADES: dict[str, dict[str, any]] = {}

TTS_QUEUE: asyncio.Queue = asyncio.Queue()
TTS_WORKER_TASK = None
ENQUEUED_AUDIO_KEYS: set[str] = set()


async def tts_queue_worker():
    """Fonda barcha gaplarni ketma-ket sintezlovchi mustaqil ishchi."""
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
                        voice=item["voice"],
                        target_duration=item.get("duration")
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


def enqueue_segments_for_tts(video_id: str, segments: list[dict], voice: str):
    """Segmentlarni fonda sintezlash navbatiga qo'shish."""
    global TTS_WORKER_TASK
    if TTS_WORKER_TASK is None or TTS_WORKER_TASK.done():
        TTS_WORKER_TASK = asyncio.create_task(tts_queue_worker())

    for seg in segments:
        text = seg.get("uzbek_text", "").strip()
        if not text:
            continue
        max_win = seg.get("max_window", seg.get("duration", 3.0))
        filename = tts_engine.get_audio_filename(text, voice, max_win)
        key = f"{video_id}_{filename}"
        if key not in ENQUEUED_AUDIO_KEYS:
            ENQUEUED_AUDIO_KEYS.add(key)
            filepath = os.path.join(AUDIO_CACHE_DIR, filename)
            if not os.path.exists(filepath) or os.path.getsize(filepath) < 1000:
                TTS_QUEUE.put_nowait({
                    "video_id": video_id,
                    "filename": filename,
                    "text": text,
                    "voice": voice,
                    "duration": max_win
                })


async def background_synthesize_remaining(video_id: str, timeline_segments: list[dict], voice: str, start_index: int = 0):
    """Qolgan barcha gaplarning audiosini navbat orqali to'liq sintezlash."""
    segs = timeline_segments[start_index:] if start_index > 0 else timeline_segments
    enqueue_segments_for_tts(video_id, segs, voice)


ACTIVE_AI_WORKERS: set[str] = set()


async def background_continuous_ai_worker(
    video_id: str,
    all_segments: list[dict],
    start_time: float,
    voice: str,
    target_engine: str,
    target_model: str,
    openrouter_key: str,
    openai_key: str | None = None,
    source_lang: str = "auto",
    target_lang: str = "uz",
    video_title: str = ""
):
    """
    Fonda tanlangan AI (Lokal Hugging Face, OpenAI yoki OpenRouter) orqali butun videoni
    uzluksiz partiyalarda tarjima qilib boradi.
    1-partiya 5 ta gap bo'lib (2-3s ichida AI ga o'tadi), keyingilari 8-12 tadan boradi.
    Natijada video davomida hech qachon Google Translate ga qaytib ketilmaydi!
    """
    t_lang = (target_lang or "uz").strip().lower()
    if are_same_languages(source_lang, t_lang):
        return

    worker_key = f"{video_id}_{voice}_{target_engine}_{target_model}_{t_lang}"
    if worker_key in ACTIVE_AI_WORKERS:
        return
    ACTIVE_AI_WORKERS.add(worker_key)

    upgrade_key = f"{video_id}_{voice}_{t_lang}"
    if upgrade_key not in AI_UPGRADES:
        AI_UPGRADES[upgrade_key] = {
            "timeline": [],
            "engine": target_engine,
            "model": target_model,
            "target_lang": t_lang,
            "timestamp": time.time()
        }

    try:
        # Hozirgi ijro vaqtidan boshlab kelgusi barcha segmentlarni olamiz
        future_segments = [s for s in all_segments if s["end"] >= start_time]
        if not future_segments:
            future_segments = all_segments

        curr_idx = 0
        batch_num = 0
        total_segs = len(future_segments)
        logger.info("[Continuous AI] %s (%s) uchun uzluksiz tarjima boshlandi (%d ta gap)", video_id, t_lang, total_segs)

        while curr_idx < total_segs:
            # Agar foydalanuvchi boshqa videoga o'tgan bo'lsa, zudlik bilan to'xtatamiz!
            if CURRENT_ACTIVE_VIDEO_ID and CURRENT_ACTIVE_VIDEO_ID != video_id:
                logger.info("[Continuous AI] %s to'xtatildi, yangi video: %s", video_id, CURRENT_ACTIVE_VIDEO_ID)
                break

            # Partiya o'lchami: Hugging Face CPU uchun 6 ta gap (tez va yengil), OpenAI/OpenRouter uchun 10 ta gap
            batch_size = 10 if target_engine in ["openai", "openrouter"] else (6 if target_engine == "huggingface" else 12)
            batch = future_segments[curr_idx:curr_idx + batch_size]

            try:
                trans_res = await asyncio.to_thread(
                    translator.translate_segments,
                    batch,
                    source_lang=source_lang,
                    engine=target_engine,
                    openrouter_key=openrouter_key,
                    openai_key=openai_key,
                    model_name=target_model,
                    target_lang=t_lang,
                    video_title=video_title
                )
            except Exception as batch_err:
                logger.warning("[Continuous AI] Partiya tarjimasida xatolik: %s. 2.5s dan so'ng qayta uriniladi", batch_err)
                await asyncio.sleep(2.5)
                continue

            curr_idx += len(batch)
            batch_num += 1

            upgraded_batch = []
            for seg in trans_res.get("segments", []):
                uz_text = seg.get("uzbek_text", "")
                if not uz_text:
                    continue
                src = seg.get("source", target_engine)
                mod = seg.get("model", target_model)

                uz_max_window = seg.get("max_window", seg.get("duration", 3.0))
                filename = tts_engine.get_audio_filename(uz_text, voice, uz_max_window)
                audio_url = f"/api/audio/{filename}"

                record_audio_text(filename, uz_text, voice, uz_max_window)

                upgraded_batch.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "duration": seg["duration"],
                    "pause_after": seg.get("pause_after", 0.0),
                    "max_window": uz_max_window,
                    "original_text": seg.get("original_text", ""),
                    "uzbek_text": uz_text,
                    "source": src,
                    "model": mod,
                    "audio_url": audio_url
                })

            # Dastlabki 2 ta audio faylni tezkor sintezlash
            tts_count = min(2, len(upgraded_batch))
            tts_tasks = [
                tts_engine.generate_speech_async(
                    text=upgraded_batch[j]["uzbek_text"],
                    voice=voice,
                    target_duration=upgraded_batch[j].get("max_window", upgraded_batch[j]["duration"])
                )
                for j in range(tts_count)
            ]
            if tts_tasks:
                await asyncio.gather(*tts_tasks, return_exceptions=True)

            # AI_UPGRADES ga birlashtiramiz (mavjud gaplarni takrorlamasdan)
            cur_timeline = AI_UPGRADES[upgrade_key]["timeline"]
            existing_starts = {round(s["start"], 2) for s in cur_timeline}
            for ub in upgraded_batch:
                if round(ub["start"], 2) not in existing_starts:
                    cur_timeline.append(ub)
            cur_timeline.sort(key=lambda s: s["start"])
            # Ketma-ket gaplar orasidagi so'z takrorini tozalash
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
                                m_win = cur_timeline[ci + 1].get("max_window", cur_timeline[ci + 1].get("duration", 3.0))
                                fn = tts_engine.get_audio_filename(trim_text, voice, m_win)
                                cur_timeline[ci + 1]["audio_url"] = f"/api/audio/{fn}"
                                record_audio_text(fn, trim_text, voice, m_win)
                            break
            for idx, s in enumerate(cur_timeline):
                s["index"] = idx

            AI_UPGRADES[upgrade_key]["timeline"] = cur_timeline
            AI_UPGRADES[upgrade_key]["engine"] = target_engine
            AI_UPGRADES[upgrade_key]["model"] = target_model
            AI_UPGRADES[upgrade_key]["target_lang"] = t_lang
            AI_UPGRADES[upgrade_key]["timestamp"] = time.time()
            logger.info(
                "[Continuous AI] %s %d-partiya (%d ta gap) tayyor. Jami %d ta AI gap keshda",
                video_id, batch_num, len(upgraded_batch), len(cur_timeline)
            )

            # Barcha audio fayllarni navbat orqali fonda to'liq sintezlash
            enqueue_segments_for_tts(video_id, upgraded_batch, voice)

            # Pacing: OpenRouter bepul limitiga tushmaslik uchun 1.8s kutish
            sleep_time = 1.8 if target_engine == "openrouter" else 0.1
            await asyncio.sleep(sleep_time)

        logger.info("[Continuous AI] %s uchun barcha %d ta gap AI orqali tayyor", video_id, total_segs)
    except asyncio.CancelledError:
        logger.info("[Continuous AI] %s fon vazifasi bekor qilindi (boshqa video ochildi)", video_id)
        return
    except Exception as e:
        logger.error("[Continuous AI] Xatolik: %s", e)
    finally:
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
    Kengaytma uchun tayyor bo'lgan AI tarjimalarni qaytarish.

    `since` — mijoz oxirgi marta olgan yangilanish vaqti (timestamp). Shundan beri yangi
    partiya tayyor bo'lmagan bo'lsa, butun timeline qayta yuborilmaydi (uzun videolarda
    har 2.5 soniyada yuzlab gaplarni qayta jo'natishning oldini oladi).
    """
    t_lang = (target_lang or "uz").strip().lower()
    upgrade_key = f"{video_id.strip()}_{voice.strip()}_{t_lang}"
    data = AI_UPGRADES.get(upgrade_key) or AI_UPGRADES.get(f"{video_id.strip()}_{voice.strip()}")
    if data and data.get("timeline") and since and data["timestamp"] <= since:
        return {"has_upgrade": False, "unchanged": True, "timeline": [], "timestamp": data["timestamp"]}
    if data and data.get("timeline"):
        return {
            "has_upgrade": True,
            "timeline": data["timeline"],
            "engine": data["engine"],
            "model": data["model"],
            "target_lang": data.get("target_lang", t_lang),
            "timestamp": data["timestamp"]
        }
    return {"has_upgrade": False, "timeline": []}


@app.post("/api/dub")
async def process_video_dub(req: DubRequest):
    load_dotenv(ENV_PATH, override=True)

    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip() or req.openrouter_key
    openai_key = os.getenv("OPENAI_API_KEY", "").strip() or req.openai_key
    engine_choice = req.engine or "google"
    model_name = req.openrouter_model or "openrouter/free"
    target_lang = (req.target_lang or "uz").strip().lower()
    video_title = (req.video_title or "").strip()

    # Smart-detection: OpenAI
    if (
        engine_choice in ["openai", "oa"]
        or engine_choice.startswith("openai:")
        or model_name.startswith("openai:")
        or (model_name.lower().startswith("gpt-") and "/" not in model_name)
    ):
        engine_choice = "openai"
        if model_name.startswith("openai:"):
            model_name = model_name[7:]
        elif model_name.startswith("openai/"):
            model_name = model_name[7:]
        if not model_name or model_name in ["openai", "oa", "openrouter/free", "google"]:
            model_name = req.openai_model or "gpt-5.6-luna"
    # Smart-detection: Hugging Face modelini OpenRouter ga aslo yubormaslik
    elif (
        "ovozify" in model_name.lower()
        or "nllb" in model_name.lower()
        or "dilmash" in model_name.lower()
        or "tahrirchi" in model_name.lower()
        or engine_choice.startswith("hf:")
        or engine_choice in ["huggingface", "hf"]
        or model_name.startswith("hf:")
    ):
        engine_choice = "huggingface"
        if model_name.startswith("hf:"):
            model_name = model_name[3:]
        if "dilmash" in model_name.lower() or "tahrirchi" in model_name.lower():
            if "raw" in model_name.lower():
                model_name = "tahrirchi/dilmash-raw"
            elif "til" in model_name.lower():
                model_name = "tahrirchi/dilmash-TIL"
            else:
                model_name = "tahrirchi/dilmash"
        elif not model_name or "openrouter" in model_name.lower():
            model_name = "OvozifyLabs/nllb-200-uz-en-v1"

    global CURRENT_ACTIVE_VIDEO_ID, ACTIVE_AI_TASKS
    video_id = req.video_id.strip()

    # Boshqa videoga o'tilganda avvalgi videoning barcha AI jarayonlarini darhol to'xtatish
    if CURRENT_ACTIVE_VIDEO_ID and CURRENT_ACTIVE_VIDEO_ID != video_id:
        logger.info("[Server] Yangi video ochildi (%s). Avvalgi video (%s) AI vazifalari to'xtatilmoqda...", video_id, CURRENT_ACTIVE_VIDEO_ID)
        for _old_vid, old_task in list(ACTIVE_AI_TASKS.items()):
            if not old_task.done():
                old_task.cancel()
        ACTIVE_AI_TASKS.clear()
        ACTIVE_AI_WORKERS.clear()

    CURRENT_ACTIVE_VIDEO_ID = video_id

    voice = req.voice or (
        "uz-UZ-SardorNeural" if target_lang in ["uz", "kaa"] else (
            "ru-RU-DmitryNeural" if target_lang == "ru" else "en-US-GuyNeural"
        )
    )
    c_time = max(0.0, float(req.current_time or 0.0))
    # Tezkor (0.3s) boshlash uchun dastlabki oyna 45-60 sekund (8-15 ta gap) bo'ladi
    w_secs = max(35.0, min(90.0, float(req.window_seconds or 45.0)))

    # 1. Subtitrlarni olish (agar extension yuborgan bo'lsa yoki server keshi/API orqali)
    if req.client_subtitles and isinstance(req.client_subtitles, list) and len(req.client_subtitles) > 0:
        logger.info("Brauzer kengaytmasidan %d ta subtitr qabul qilindi", len(req.client_subtitles))
        all_subtitles = clean_and_semantic_group(req.client_subtitles)
        if all_subtitles:
            c_lang = req.client_subtitles[0].get("source_lang", "auto")
            for s in all_subtitles:
                s["source_lang"] = c_lang
            try:
                cache_file = os.path.join(TRANSCRIPT_CACHE_DIR, f"{video_id}.json")
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(all_subtitles, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.debug("Mijoz subtitrlarini keshga yozib bo'lmadi (%s): %s", video_id, e)
    else:
        all_subtitles = await asyncio.to_thread(get_video_subtitles, video_id, target_lang)

    if not all_subtitles:
        return {
            "success": False,
            "error": "Ushbu videoda subtitrlar topilmadi. Videoda subtitr mavjudligini tekshiring.",
            "video_id": video_id,
            "timeline": []
        }

        # 2. Oynadagi qismlarni ajratish
    window_end = c_time + w_secs
    window_segments = [
        s for s in all_subtitles
        if s["end"] >= c_time and s["start"] <= window_end
    ]

    # 3. TEKSHIRUV: Ushbu oyna uchun AI segmentlari allaqachon tayyormi?
    needs_ai_upgrade = engine_choice in ["openai", "openrouter", "huggingface"]
    upgrade_key = f"{video_id}_{voice}_{target_lang}"
    existing_ai_data = AI_UPGRADES.get(upgrade_key) or AI_UPGRADES.get(f"{video_id}_{voice}")

    ready_ai_segments = []
    if needs_ai_upgrade and existing_ai_data:
        ready_ai_timeline = existing_ai_data.get("timeline", [])
        ready_ai_segments = [
            s for s in ready_ai_timeline
            if s["end"] >= c_time and s["start"] <= window_end and s.get("source") in ["openai", "openrouter", "huggingface"]
        ]

    # Agar bu oynadagi barcha gaplar allaqachon AI da tayyor bo'lsa:
    # TO'G'RIDAN-TO'G'RI 100% AI TIMELINE QAYTARAMIZ!
    if needs_ai_upgrade and len(ready_ai_segments) == len(window_segments) and len(window_segments) > 0:
        timeline = ready_ai_segments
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
            "tts_model": voice,
            "ai_upgrade_pending": False,
            "target_engine": engine_choice,
            "target_model": model_name,
            "warnings": [],
            "timeline": timeline
        }
        enqueue_segments_for_tts(video_id, timeline, voice)
        return result

    # Manba tilini aniqlash (har qanday til: ingliz, rus, turk, nemis, ispan, arab va b.)
    effective_source_lang = req.source_lang or "auto"
    if all_subtitles and all_subtitles[0].get("source_lang") and all_subtitles[0]["source_lang"] != "auto":
        effective_source_lang = all_subtitles[0]["source_lang"]

    is_same_lang = are_same_languages(effective_source_lang, target_lang)
    if is_same_lang:
        needs_ai_upgrade = False
        engine_choice = "original"
        model_name = "Asl matn (tarjimasiz)"

    # 4. 1-BOSQICH:
    # Agar foydalanuvchi AI (OpenAI / OpenRouter / Hugging Face) tanlagan bo'lsa, to'g'ridan-to'g'ri o'sha dvijok bilan boshlaymiz!
    # Shunda dastlabki gaplar ham, keyingilar ham bir xil modelda bo'ladi va tarjimalar aslo almashib ketmaydi.
    init_engine = engine_choice if needs_ai_upgrade else ("original" if is_same_lang else "google")
    init_model = model_name if needs_ai_upgrade else ("Asl matn (tarjimasiz)" if is_same_lang else "Google Translate")

    trans_res = await asyncio.to_thread(
        translator.translate_segments,
        window_segments,
        source_lang=effective_source_lang,
        engine=init_engine,
        openrouter_key=openrouter_key,
        openai_key=openai_key,
        model_name=init_model,
        target_lang=target_lang,
        video_title=video_title
    )

    warnings = []
    if trans_res.get("warning"):
        warnings.append(trans_res["warning"])

    timeline = []
    translated_segs = trans_res["segments"]

    for i, seg in enumerate(translated_segs):
        # Agar ushbu gap AI_UPGRADES da allaqachon tayyor bo'lsa, uni AI da qoldiramiz (aslo Google ga qaytarmaymiz!)
        match_ai = next((ai_s for ai_s in ready_ai_segments if abs(ai_s["start"] - seg["start"]) < 0.55), None)
        if match_ai:
            timeline.append(match_ai)
            continue

        uz_text = seg.get("uzbek_text", "")
        source_engine = seg.get("source", init_engine)
        used_model = seg.get("model", init_model)
        uz_max_window = seg.get("max_window", seg.get("duration", 3.0))

        filename = tts_engine.get_audio_filename(uz_text, voice, uz_max_window)
        audio_url = f"/api/audio/{filename}"

        record_audio_text(filename, uz_text, voice, uz_max_window)

        timeline.append({
            "index": i,
            "start": seg["start"],
            "end": seg["end"],
            "duration": seg["duration"],
            "pause_after": seg.get("pause_after", 0.0),
            "max_window": uz_max_window,
            "original_text": seg["original_text"],
            "uzbek_text": uz_text,
            "source": source_engine,
            "model": used_model,
            "audio_url": audio_url
        })

    # Backend darajasida timeline dublikatlarini qat'iy tozalash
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
            if s.get("source") in ["openai", "openrouter", "huggingface"] and prev.get("source") == "google":
                deduped_timeline[-1] = s
            continue

        # Ketma-ket gaplar orasidagi so'z takrorini (tail-to-head overlap) tozalash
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
                        max_win = s.get("max_window", s.get("duration", 3.0))
                        fname = tts_engine.get_audio_filename(s["uzbek_text"], voice, max_win)
                        s["audio_url"] = f"/api/audio/{fname}"
                        record_audio_text(fname, s["uzbek_text"], voice, max_win)
                    break

        deduped_timeline.append(s)
    for idx, s in enumerate(deduped_timeline):
        s["index"] = idx
    timeline = deduped_timeline

    # Dastlabki 1-ta audio bo'lakni tezkor sintezlash (0.5s da tayyor bo'ladi)
    first_synthesized = False
    if timeline and timeline[0].get("uzbek_text"):
        try:
            await asyncio.wait_for(
                tts_engine.generate_speech_async(
                    text=timeline[0]["uzbek_text"],
                    voice=voice,
                    target_duration=timeline[0].get("max_window", timeline[0]["duration"])
                ),
                timeout=3.5
            )
            first_synthesized = True
        except Exception as e:
            err = type(e).__name__ if not str(e) else str(e)
            logger.warning("[TTS Initial Fast-Path] Ogohlantirish: %s", err)

    # Qolgan barcha gaplarning audiosini fonda to'liq va ketma-ket sintezlab borish
    next_start_idx = 1 if first_synthesized else 0
    if len(timeline) > next_start_idx:
        enqueue_segments_for_tts(video_id, timeline[next_start_idx:], voice)

    # 5. 2-BOSQICH: Agar AI tanlangan bo'lsa (va bir xil til bo'lmasa!), butun videoni uzluksiz fonda AI ga tarjima qilamiz!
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
                source_lang=effective_source_lang,
                target_lang=target_lang,
                video_title=video_title
            )
        )
        ACTIVE_AI_TASKS[video_id] = task

    ai_count = sum(1 for t in timeline if t.get("source") in ["openai", "openrouter", "huggingface"])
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
        "tts_model": voice,
        "ai_upgrade_pending": needs_ai_upgrade and not is_same_lang and (google_count > 0),
        "target_engine": engine_choice if needs_ai_upgrade else ("original" if is_same_lang else "google"),
        "target_model": model_name if needs_ai_upgrade else ("Asl matn (tarjimasiz)" if is_same_lang else "Google Translate"),
        "warnings": warnings,
        "timeline": timeline
    }
    return result
