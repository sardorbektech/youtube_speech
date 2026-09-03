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
from contextlib import asynccontextmanager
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

os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

ACTIVE_JOBS: Set[str] = set()
IN_FLIGHT_DUB_REQUESTS: Dict[str, asyncio.Future] = {}
AUDIO_TEXT_MAP: Dict[str, Dict] = {}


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
            except Exception:
                pass

        # Agar hajm belgilangan limitdan (1.5 GB) oshib ketsa, eng eski fayllarni tozalash
        if total_size > max_bytes:
            files.sort(key=lambda x: x[0])
            target_size = max_bytes * 0.7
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


@asynccontextmanager
async def lifespan(app: FastAPI):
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


AI_UPGRADES: Dict[str, Dict[str, any]] = {}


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


ACTIVE_AI_WORKERS: Set[str] = set()


async def background_continuous_ai_worker(
    video_id: str,
    all_segments: List[Dict],
    start_time: float,
    voice: str,
    target_engine: str,
    target_model: str,
    openrouter_key: str,
    source_lang: str = "auto"
):
    """
    Fonda tanlangan AI (Lokal Hugging Face yoki OpenRouter) orqali butun videoni
    uzluksiz partiyalarda (15 tadan) tarjima qilib boradi.
    Natijada video davomida hech qachon Google Translate ga qaytib ketilmaydi!
    """
    worker_key = f"{video_id}_{voice}_{target_engine}_{target_model}"
    if worker_key in ACTIVE_AI_WORKERS:
        return
    ACTIVE_AI_WORKERS.add(worker_key)

    upgrade_key = f"{video_id}_{voice}"
    if upgrade_key not in AI_UPGRADES:
        AI_UPGRADES[upgrade_key] = {
            "timeline": [],
            "engine": target_engine,
            "model": target_model,
            "timestamp": time.time()
        }

    try:
        # Hozirgi ijro vaqtidan boshlab kelgusi barcha segmentlarni olamiz
        future_segments = [s for s in all_segments if s["end"] >= start_time]
        if not future_segments:
            future_segments = all_segments

        BATCH_SIZE = 15
        total_batches = (len(future_segments) + BATCH_SIZE - 1) // BATCH_SIZE
        print(f"[Continuous AI] {video_id} uchun uzluksiz tarjima boshlandi ({len(future_segments)} ta gap, {total_batches} ta partiya)...")

        for b_idx in range(0, len(future_segments), BATCH_SIZE):
            batch = future_segments[b_idx:b_idx + BATCH_SIZE]
            batch_num = b_idx // BATCH_SIZE + 1

            trans_res = await asyncio.to_thread(
                translator.translate_segments,
                batch,
                source_lang=source_lang,
                engine=target_engine,
                openrouter_key=openrouter_key,
                model_name=target_model
            )

            upgraded_batch = []
            for seg in trans_res.get("segments", []):
                uz_text = seg.get("uzbek_text", "")
                if not uz_text:
                    continue
                src = seg.get("source", target_engine)
                mod = seg.get("model", target_model)

                content_hash = hashlib.md5(f"{uz_text}_{voice}".encode("utf-8")).hexdigest()
                filename = f"{content_hash}.mp3"
                audio_url = f"/api/audio/{filename}"

                record_audio_text(filename, uz_text, voice, seg["duration"])

                upgraded_batch.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "duration": seg["duration"],
                    "original_text": seg.get("original_text", ""),
                    "uzbek_text": uz_text,
                    "source": src,
                    "model": mod,
                    "audio_url": audio_url
                })

            # Dastlabki 3 ta audio faylni tezkor sintezlash
            tts_count = min(3, len(upgraded_batch))
            tts_tasks = [
                tts_engine.generate_speech_async(
                    text=upgraded_batch[j]["uzbek_text"],
                    voice=voice,
                    target_duration=upgraded_batch[j]["duration"]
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
            for idx, s in enumerate(cur_timeline):
                s["index"] = idx

            AI_UPGRADES[upgrade_key]["timeline"] = cur_timeline
            AI_UPGRADES[upgrade_key]["engine"] = target_engine
            AI_UPGRADES[upgrade_key]["model"] = target_model
            AI_UPGRADES[upgrade_key]["timestamp"] = time.time()
            print(f"[Continuous AI] {video_id} {batch_num}/{total_batches}-partiya tayyor! Jami {len(cur_timeline)} ta AI gap keshda.")

            # Qolgan audio fayllarni ham fonda sintezlab boramiz
            if len(upgraded_batch) > tts_count:
                asyncio.create_task(
                    background_synthesize_remaining(video_id, upgraded_batch, voice, tts_count)
                )

            await asyncio.sleep(0.08)

        print(f"[Continuous AI] {video_id} uchun barcha {len(future_segments)} ta gap AI orqali to'liq tayyor bo'ldi!")
    except Exception as e:
        print(f"[Continuous AI] Xatolik: {e}")
    finally:
        ACTIVE_AI_WORKERS.discard(worker_key)


@app.get("/api/dub/upgrades")
def get_dub_upgrades(video_id: str, voice: Optional[str] = "uz-UZ-SardorNeural"):
    """Kengaytma uchun tayyor bo'lgan AI tarjimalarni qaytarish."""
    upgrade_key = f"{video_id.strip()}_{voice.strip()}"
    data = AI_UPGRADES.get(upgrade_key)
    if data and data.get("timeline"):
        return {
            "has_upgrade": True,
            "timeline": data["timeline"],
            "engine": data["engine"],
            "model": data["model"],
            "timestamp": data["timestamp"]
        }
    return {"has_upgrade": False, "timeline": []}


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
    # Tezkor (0.8s) boshlash uchun dastlabki oyna 75-90 sekund (15-20 ta gap) bo'ladi
    w_secs = max(45.0, min(90.0, float(req.window_seconds or 90.0)))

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

        # 3. TEKSHIRUV: Ushbu oyna uchun AI segmentlari allaqachon tayyormi?
        needs_ai_upgrade = engine_choice in ["openrouter", "huggingface"]
        upgrade_key = f"{video_id}_{voice}"
        existing_ai_data = AI_UPGRADES.get(upgrade_key)

        ready_ai_segments = []
        if needs_ai_upgrade and existing_ai_data:
            ready_ai_timeline = existing_ai_data.get("timeline", [])
            ready_ai_segments = [
                s for s in ready_ai_timeline
                if s["end"] >= c_time and s["start"] <= window_end and s.get("source") in ["openrouter", "huggingface"]
            ]

        # Agar bu oynadagi gaplarning kamida 50% allaqachon AI da tayyor bo'lsa:
        # TO'G'RIDAN-TO'G'RI AI TIMELINE QAYTARAMIZ! Google ga qaytishga HOJAT YO'Q!
        if needs_ai_upgrade and len(ready_ai_segments) >= max(1, int(len(window_segments) * 0.5)):
            timeline = ready_ai_segments
            ai_count = sum(1 for t in timeline if t.get("source") in ["openrouter", "huggingface"])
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
                "translation_engine": engine_choice,
                "translation_model": model_name,
                "tts_model": voice,
                "ai_upgrade_pending": False,
                "target_engine": engine_choice,
                "target_model": model_name,
                "warnings": [],
                "timeline": timeline
            }
            if not future.done():
                future.set_result(result)
            return result

        # Manba tilini aniqlash (har qanday til: ingliz, rus, turk, nemis, ispan, arab va b.)
        effective_source_lang = req.source_lang or "auto"
        if all_subtitles and all_subtitles[0].get("source_lang") and all_subtitles[0]["source_lang"] != "auto":
            effective_source_lang = all_subtitles[0]["source_lang"]

        # 4. 1-BOSQICH (INSTANT FAST-PATH):
        # AI hali tayyor bo'lmagan yangi qismlar uchun Google Translate (0.2s) orqali darhol boshlaymiz!
        trans_res = translator.translate_segments(
            window_segments,
            source_lang=effective_source_lang,
            engine="google",
            openrouter_key=openrouter_key,
            model_name="Google Translate"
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

            record_audio_text(filename, uz_text, voice, seg["duration"])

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

        # Dastlabki 1-ta audio bo'lakni tezkor sintezlash (0.2s) - foydalanuvchiga ovoz bir zumda yangrashi uchun!
        # 2-gap va qolgan barcha gaplar fonda foydalanuvchi 1-gapni eshitayotganda sintezlanadi!
        if timeline and timeline[0].get("uzbek_text"):
            await tts_engine.generate_speech_async(
                text=timeline[0]["uzbek_text"],
                voice=voice,
                target_duration=timeline[0]["duration"]
            )

        # Qolgan barcha gaplarning audiosini fonda sintezlab borish
        if len(timeline) > 1:
            asyncio.create_task(
                background_synthesize_remaining(
                    video_id=video_id,
                    timeline_segments=timeline,
                    voice=voice,
                    start_index=1
                )
            )

        # 5. 2-BOSQICH: Agar AI tanlangan bo'lsa, butun videoni uzluksiz fonda AI ga tarjima qilamiz!
        if needs_ai_upgrade:
            asyncio.create_task(
                background_continuous_ai_worker(
                    video_id=video_id,
                    all_segments=all_subtitles,
                    start_time=c_time,
                    voice=voice,
                    target_engine=engine_choice,
                    target_model=model_name,
                    openrouter_key=openrouter_key,
                    source_lang=effective_source_lang
                )
            )

        ai_count = sum(1 for t in timeline if t.get("source") in ["openrouter", "huggingface"])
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
            "ai_upgrade_pending": needs_ai_upgrade,
            "target_engine": engine_choice if needs_ai_upgrade else "google",
            "target_model": model_name if needs_ai_upgrade else "Google Translate",
            "warnings": warnings,
            "timeline": timeline
        }
        if not future.done():
            future.set_result(result)
        return result
    finally:
        IN_FLIGHT_DUB_REQUESTS.pop(req_key, None)
