"""
FastAPI backend serveri v7.3 (Ishonchli Mahsulot):
- Windows asyncio Proactor ConnectionResetError [WinError 10054] to'liq bartaraf etilgan.
- LRU avtomatik kesh tozalash siyosati (disk to'lib ketishini oldini oladi, max 1.5 GB).
- Xavfsizlik: Origin va CSRF tekshiruvi (faqat Chrome Extension, YouTube va lokal manbalar).
- So'rovlar deduplikatsiyasi va fon vazifalarining xavfsiz boshqaruvi.
- Faqat http://127.0.0.1:8000 da ishlaydi.
"""

import sys
import os
import json
import asyncio
import hashlib
import time
from typing import Optional, List, Dict, Set
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

# Windows asyncio Proactor [WinError 10054] patch
if sys.platform == "win32":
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

from .transcriber import get_video_subtitles
from .translator import translator
from .tts_engine import tts_engine, AUDIO_CACHE_DIR, VOICES

ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv(ENV_PATH, override=True)

app = FastAPI(
    title="YouTube Uzbek Speaker API",
    description="YouTube videolarini o'zbekcha dublyaj qilish uchun barqaror va xavfsiz API",
    version="7.3.0"
)

# Ruxsat etilgan xavfsiz manbalar (Origin tekshiruvi)
ALLOWED_ORIGIN_PREFIXES = (
    "chrome-extension://",
    "https://www.youtube.com",
    "http://127.0.0.1",
    "http://localhost"
)


@app.middleware("http")
async def security_origin_middleware(request: Request, call_next):
    """Zararli saytlar orqali localhost CSRF / DNS rebinding hujumlaridan himoya."""
    origin = request.headers.get("origin")
    if origin:
        is_allowed = any(origin.startswith(prefix) for prefix in ALLOWED_ORIGIN_PREFIXES)
        if not is_allowed:
            return JSONResponse(
                status_code=403,
                content={"detail": "Ruxsat berilmagan manba (Untrusted Origin)."}
            )

    response = await call_next(request)
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

VIDEO_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "videos"))
os.makedirs(VIDEO_CACHE_DIR, exist_ok=True)
os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

ACTIVE_JOBS: Set[str] = set()
IN_FLIGHT_DUB_REQUESTS: Dict[str, asyncio.Future] = {}
AUDIO_TEXT_MAP: Dict[str, Dict] = {}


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
            except Exception:
                pass

        # Agar hajm belgilangan limitdan (1.5 GB) oshib ketsa, eng eski fayllarni tozalash
        if total_size > max_bytes:
            files.sort(key=lambda x: x[0])  # Eng eski atime bo'yicha saralash
            target_size = max_bytes * 0.7  # 70% gacha bo'shatish
            for atime, fsize, fpath in files:
                try:
                    os.remove(fpath)
                    total_size -= fsize
                    if total_size <= target_size:
                        break
                except Exception:
                    pass
    except Exception as e:
        print(f"[LRU Cache Cleaner] Ogohlantirish: {e}")


@app.on_event("startup")
async def on_startup():
    loop = asyncio.get_running_loop()
    orig_handler = loop.get_exception_handler()

    def custom_handler(l, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            return
        if orig_handler:
            orig_handler(l, context)
        else:
            l.default_exception_handler(context)

    loop.set_exception_handler(custom_handler)

    # Server ishga tushganda keshni tekshirish va tozalash
    asyncio.create_task(asyncio.to_thread(cleanup_cache_lru))


class DubRequest(BaseModel):
    video_id: str
    voice: Optional[str] = "uz-UZ-SardorNeural"
    source_lang: Optional[str] = "auto"
    current_time: Optional[float] = 0.0
    window_seconds: Optional[float] = 360.0
    engine: Optional[str] = "google"
    openrouter_model: Optional[str] = "openrouter/free"
    openrouter_key: Optional[str] = None


@app.get("/api/status")
def get_status():
    load_dotenv(ENV_PATH, override=True)
    has_openrouter = bool(os.getenv("OPENROUTER_API_KEY", "").strip())

    return {
        "status": "online",
        "service": "YouTube Uzbek Speaker Backend v7.3 (Mahsulot)",
        "default_engine": "google",
        "has_openrouter": has_openrouter,
        "voices": VOICES,
        "default_models": [
            {"id": "google", "name": "Google Translate (Semantik) Standart & Tezkor", "is_default": True},
            {"id": "hf:OvozifyLabs/nllb-200-uz-en-v1", "name": "Hugging Face: OvozifyLabs/nllb-200-uz-en-v1 (Maxsus)", "is_default": False},
            {"id": "openrouter/free", "name": "OpenRouter Free Router (Avtomatik Bepul AI)", "is_default": False},
            {"id": "minimax/minimax-m3:free", "name": "MiniMax M3 (AI Free)", "is_default": False}
        ]
    }


@app.get("/api/voices")
def get_voices():
    return VOICES


@app.get("/api/audio/{filename}")
async def get_audio(filename: str):
    file_path = os.path.join(AUDIO_CACHE_DIR, filename)

    if os.path.exists(file_path) and os.path.getsize(file_path) > 500:
        return FileResponse(file_path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})

    if filename in AUDIO_TEXT_MAP:
        meta = AUDIO_TEXT_MAP[filename]
        res = await tts_engine.generate_speech_async(
            text=meta["text"],
            voice=meta["voice"],
            target_duration=meta.get("duration")
        )
        if res and os.path.exists(res["path"]) and os.path.getsize(res["path"]) > 500:
            return FileResponse(res["path"], media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})

    for _ in range(25):
        if os.path.exists(file_path) and os.path.getsize(file_path) > 500:
            return FileResponse(file_path, media_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
        await asyncio.sleep(0.1)

    raise HTTPException(status_code=404, detail="Audio hali tayyor emas")


async def background_synthesize_remaining(video_id: str, timeline_segments: List[Dict], voice: str, start_index: int):
    """Qolgan barcha gaplarning audiosini fonda xavfsiz sintezlash."""
    job_key = f"{video_id}_{voice}_{start_index}"
    if job_key in ACTIVE_JOBS:
        return
    ACTIVE_JOBS.add(job_key)

    try:
        batch_size = 3
        for i in range(start_index, len(timeline_segments), batch_size):
            batch = timeline_segments[i:i + batch_size]
            tasks = [
                tts_engine.generate_speech_async(
                    text=seg["uzbek_text"],
                    voice=voice,
                    target_duration=seg["duration"]
                )
                for seg in batch
                if seg.get("uzbek_text")
            ]
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.sleep(0.05)
    except Exception as e:
        print(f"[Background TTS] Xatolik: {e}")
    finally:
        ACTIVE_JOBS.discard(job_key)


@app.post("/api/dub")
async def process_video_dub(req: DubRequest):
    load_dotenv(ENV_PATH, override=True)

    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip() or req.openrouter_key
    engine_choice = req.engine or "google"
    model_name = req.openrouter_model or "openrouter/free"

    # Smart-detection: Hugging Face modelini OpenRouter ga aslo yubormaslik
    if (
        "ovozify" in model_name.lower()
        or "nllb" in model_name.lower()
        or engine_choice.startswith("hf:")
        or engine_choice in ["huggingface", "hf"]
        or model_name.startswith("hf:")
    ):
        engine_choice = "huggingface"
        if model_name.startswith("hf:"):
            model_name = model_name[3:]
        if not model_name or "openrouter" in model_name.lower():
            model_name = "OvozifyLabs/nllb-200-uz-en-v1"

    video_id = req.video_id.strip()
    voice = req.voice or "uz-UZ-SardorNeural"
    c_time = max(0.0, float(req.current_time or 0.0))
    w_secs = max(120.0, float(req.window_seconds or 360.0))

    if not video_id:
        raise HTTPException(status_code=400, detail="video_id kiritilmadi")

    # So'rovlar deduplikatsiyasi (bir xil so'rov bir vaqtda qayta ishlanmasligi uchun)
    req_key = f"{video_id}_{voice}_{round(c_time, 1)}_{engine_choice}_{model_name}"
    if req_key in IN_FLIGHT_DUB_REQUESTS:
        try:
            return await IN_FLIGHT_DUB_REQUESTS[req_key]
        except Exception:
            pass

    loop = asyncio.get_running_loop()
    future = loop.create_future()
    IN_FLIGHT_DUB_REQUESTS[req_key] = future

    try:
        # 1. Subtitrlarni olish
        all_subtitles = get_video_subtitles(video_id)
        if not all_subtitles:
            res_fail = {
                "success": False,
                "error": "Ushbu videoda subtitrlar topilmadi. Videoda subtitr mavjudligini tekshiring.",
                "video_id": video_id,
                "timeline": []
            }
            if not future.done():
                future.set_result(res_fail)
            return res_fail

        # 2. Oynadagi qismlarni ajratish
        window_end = c_time + w_secs
        window_segments = [
            s for s in all_subtitles
            if s["end"] >= c_time and s["start"] <= window_end
        ]

        if not window_segments and all_subtitles:
            window_segments = all_subtitles[:10]

        # 3. Tarjima qilish
        trans_res = translator.translate_segments(
            window_segments,
            source_lang=req.source_lang or "auto",
            engine=engine_choice,
            openrouter_key=openrouter_key,
            model_name=model_name
        )

        warnings = []
        if trans_res.get("warning"):
            warnings.append(trans_res["warning"])

        timeline = []
        translated_segs = trans_res["segments"]

        for i, seg in enumerate(translated_segs):
            uz_text = seg.get("uzbek_text", "")
            source_engine = seg.get("source", "google")
            used_model = seg.get("model", "Google Translate")

            content_hash = hashlib.md5(f"{uz_text}_{voice}".encode("utf-8")).hexdigest()
            filename = f"{content_hash}.mp3"
            audio_url = f"/api/audio/{filename}"

            AUDIO_TEXT_MAP[filename] = {
                "text": uz_text,
                "voice": voice,
                "duration": seg["duration"]
            }

            timeline.append({
                "index": i,
                "start": seg["start"],
                "end": seg["end"],
                "duration": seg["duration"],
                "original_text": seg["original_text"],
                "uzbek_text": uz_text,
                "source": source_engine,
                "model": used_model,
                "audio_url": audio_url
            })

        # Dastlabki 3 ta audio bo'lakni tezkor sintezlash (0.35s)
        tts_sync_count = min(3, len(timeline))
        sync_tasks = [
            tts_engine.generate_speech_async(
                text=timeline[j]["uzbek_text"],
                voice=voice,
                target_duration=timeline[j]["duration"]
            )
            for j in range(tts_sync_count)
        ]
        await asyncio.gather(*sync_tasks, return_exceptions=True)

        # Qolgan gaplarning audiosini fonda tayyorlab qo'yish
        if len(timeline) > tts_sync_count:
            asyncio.create_task(
                background_synthesize_remaining(
                    video_id=video_id,
                    timeline_segments=timeline,
                    voice=voice,
                    start_index=tts_sync_count
                )
            )

        ai_count = sum(1 for t in timeline if t.get("source") == "openrouter")
        hf_count = sum(1 for t in timeline if t.get("source") == "huggingface")
        google_count = sum(1 for t in timeline if t.get("source") == "google")

        result = {
            "success": True,
            "video_id": video_id,
            "window_start": c_time,
            "window_end": window_end,
            "total_video_segments": len(all_subtitles),
            "count": len(timeline),
            "ai_count": ai_count,
            "hf_count": hf_count,
            "google_count": google_count,
            "translation_engine": trans_res["engine"],
            "translation_model": trans_res["model"],
            "tts_model": voice,
            "warnings": warnings,
            "timeline": timeline
        }
        if not future.done():
            future.set_result(result)
        return result
    finally:
        IN_FLIGHT_DUB_REQUESTS.pop(req_key, None)
