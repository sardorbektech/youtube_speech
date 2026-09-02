"""
FastAPI backend serveri v7.1:
- Windows asyncio Proactor ConnectionResetError [WinError 10054] to'liq bartaraf etilgan.
- Google Translate (Semantik) standart va 0.2s tezkor.
- Dublikat TTS generatsiya qulfi va xavfsiz audio oqimi.
- Faqat http://127.0.0.1:8000 da ishlaydi.
"""

import sys
import os
import json
import asyncio
import hashlib
from typing import Optional, List, Dict, Set
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

# Windows asyncio Proactor [WinError 10054] patch (Mijoz ulanishni uzganda xatolik chiqmasligi uchun)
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
    description="YouTube videolarini o'zbekcha dublyaj qilish API si",
    version="7.1.0"
)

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
AUDIO_TEXT_MAP: Dict[str, Dict] = {}


class DubRequest(BaseModel):
    video_id: str
    voice: Optional[str] = "uz-UZ-SardorNeural"
    source_lang: Optional[str] = "auto"
    current_time: Optional[float] = 0.0
    window_seconds: Optional[float] = 360.0
    engine: Optional[str] = "google"  # Standart: "google"
    openrouter_model: Optional[str] = "openrouter/free"
    openrouter_key: Optional[str] = None


@app.on_event("startup")
async def on_startup():
    loop = asyncio.get_running_loop()
    orig_handler = loop.get_exception_handler()

    def custom_handler(l, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            return  # Mijoz (Chrome) ulanishni uzganda sokin qoldirish
        if orig_handler:
            orig_handler(l, context)
        else:
            l.default_exception_handler(context)

    loop.set_exception_handler(custom_handler)


@app.get("/api/status")
def get_status():
    load_dotenv(ENV_PATH, override=True)
    has_openrouter = bool(os.getenv("OPENROUTER_API_KEY", "").strip())

    return {
        "status": "online",
        "service": "YouTube Uzbek Speaker Backend v7.1",
        "default_engine": "google",
        "has_openrouter": has_openrouter,
        "voices": VOICES,
        "default_models": [
            {"id": "google", "name": "Google Translate (Semantik) Standart & Tezkor", "is_default": True},
            {"id": "openrouter/free", "name": "OpenRouter Free Router (Avtomatik Bepul AI)", "is_default": False},
            {"id": "google/gemini-2.0-flash:free", "name": "Gemini 2.0 Flash (AI Free)", "is_default": False},
            {"id": "meta-llama/llama-3.3-70b-instruct:free", "name": "Llama 3.3 70B (AI Free)", "is_default": False},
            {"id": "deepseek/deepseek-chat:free", "name": "DeepSeek V3 (AI Free)", "is_default": False}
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
    model_name = req.openrouter_model or "openrouter/free"
    engine_choice = req.engine or "google"

    video_id = req.video_id.strip()
    voice = req.voice or "uz-UZ-SardorNeural"
    c_time = max(0.0, float(req.current_time or 0.0))
    w_secs = max(120.0, float(req.window_seconds or 360.0))

    if not video_id:
        raise HTTPException(status_code=400, detail="video_id kiritilmadi")

    # 1. Subtitrlarni olish
    all_subtitles = get_video_subtitles(video_id)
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
    google_count = sum(1 for t in timeline if t.get("source") == "google")

    return {
        "success": True,
        "video_id": video_id,
        "window_start": c_time,
        "window_end": window_end,
        "total_video_segments": len(all_subtitles),
        "count": len(timeline),
        "ai_count": ai_count,
        "google_count": google_count,
        "translation_engine": trans_res["engine"],
        "translation_model": trans_res["model"],
        "tts_model": voice,
        "warnings": warnings,
        "timeline": timeline
    }
