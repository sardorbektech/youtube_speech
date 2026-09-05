"""
O'zbek tili uchun yuqori sifatli Edge Neural TTS moduli v7.1:
- uz-UZ-SardorNeural (Sardor - Erkak) Standart
- uz-UZ-MadinaNeural (Madina - Ayol)
- Dublikat generatsiyani oldini oluvchi in-flight task qulfi.
- FFmpeg atempo time-stretching async thread da bajariladi (event loop bloklanmaydi).
"""

import asyncio
import os
import re
import hashlib
import json
import shutil
import subprocess
import time
from typing import Optional, Dict
import edge_tts

AUDIO_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "audio"))
os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

VOICES = [
    # 1-variant: Microsoft Edge TTS (Bulutli / Cloud)
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Edge TTS - Erkak)", "gender": "Male", "lang": "uz", "engine": "edge", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Edge TTS - Ayol)", "gender": "Female", "lang": "uz", "engine": "edge", "default": False},
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Edge TTS - Erkak)", "gender": "Male", "lang": "kaa", "engine": "edge", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Edge TTS - Ayol)", "gender": "Female", "lang": "kaa", "engine": "edge", "default": False},

    # 2-variant: Sayro AI (Hugging Face Lokal Modeli / uzlm/sayro-tts-1.7B)
    {"id": "sayro-neutral", "name": "Sayro AI (Vazmin / Tabiiy)", "gender": "Neutral", "lang": "uz", "engine": "sayro", "default": False},
    {"id": "sayro-happy", "name": "Sayro AI (Quvnoq / Xushmuomala)", "gender": "Happy", "lang": "uz", "engine": "sayro", "default": False},
    {"id": "sayro-excited", "name": "Sayro AI (To'lqinlangan / Jonli)", "gender": "Excited", "lang": "uz", "engine": "sayro", "default": False},
    {"id": "sayro-neutral", "name": "Sayro AI (Vazmin / Tabiiy)", "gender": "Neutral", "lang": "kaa", "engine": "sayro", "default": False},

    # Rus tili
    {"id": "ru-RU-DmitryNeural", "name": "Dmitriy (Edge TTS - Erkak)", "gender": "Male", "lang": "ru", "engine": "edge", "default": True},
    {"id": "ru-RU-SvetlanaNeural", "name": "Svetlana (Edge TTS - Ayol)", "gender": "Female", "lang": "ru", "engine": "edge", "default": False},
    # Ingliz tili
    {"id": "en-US-GuyNeural", "name": "Guy (Edge TTS - Erkak)", "gender": "Male", "lang": "en", "engine": "edge", "default": True},
    {"id": "en-US-JennyNeural", "name": "Jenny (Edge TTS - Ayol)", "gender": "Female", "lang": "en", "engine": "edge", "default": False}
]

SUPPORTED_VOICES = {v["id"] for v in VOICES}

IN_FLIGHT_TASKS: Dict[str, asyncio.Future] = {}


def get_audio_duration(file_path: str) -> float:
    """FFprobe yordamida audio davomiyligini aniqlash."""
    try:
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            file_path
        ]
        res = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
        data = json.loads(res)
        return float(data["format"]["duration"])
    except Exception:
        return 0.0


def _run_ffmpeg_atempo(input_file: str, output_file: str, speed_ratio: float):
    """FFmpeg ni alohida oqimda ishga tushirish (ovoz balandligi/pitch buzilmaydi)."""
    ratio = min(max(speed_ratio, 0.92), 1.35)
    temp_stretched = output_file + f".tmp_{int(time.time()*1000)}.mp3"
    cmd = [
        "ffmpeg",
        "-y",
        "-i", input_file,
        "-filter:a", f"atempo={ratio:.3f}",
        "-vn",
        temp_stretched
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5.0)
        for _ in range(5):
            try:
                if os.path.exists(output_file):
                    os.remove(output_file)
                shutil.move(temp_stretched, output_file)
                break
            except Exception:
                time.sleep(0.05)
    except Exception as e:
        print(f"[TTS FFmpeg] Xatolik: {e}")
        try:
            if os.path.exists(temp_stretched):
                os.remove(temp_stretched)
        except Exception:
            pass


def create_silent_mp3(file_path: str, duration: float = 0.5) -> bool:
    """Buzilgan yoki nutqsiz segmentlar uchun soqov MP3 generatsiya qilish."""
    try:
        dur = max(0.2, min(duration, 3.0))
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "anullsrc=r=24000:cl=mono",
            "-t", str(dur),
            "-acodec", "libmp3lame",
            "-q:a", "9",
            file_path
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5.0)
        return True
    except Exception as e:
        print(f"[Silent MP3] Xatolik: {e}")
        return False


class UzbekTTSEngine:
    def __init__(self):
        self.default_voice = "uz-UZ-SardorNeural"
        self._sem = None

    def _get_semaphore(self):
        if self._sem is None:
            self._sem = asyncio.Semaphore(2)
        return self._sem

    def get_audio_filename(self, text: str, voice: str, target_duration: Optional[float] = None) -> str:
        clean_text = text.strip()
        active_voice = voice if voice in SUPPORTED_VOICES else self.default_voice
        dur_tag = f"_w{round(target_duration * 2) / 2:.1f}" if (target_duration and target_duration > 0.5) else ""
        content_hash = hashlib.md5(f"{clean_text}_{active_voice}{dur_tag}".encode("utf-8")).hexdigest()
        return f"{content_hash}.mp3"

    async def generate_speech_async(
        self,
        text: str,
        voice: str = "uz-UZ-SardorNeural",
        target_duration: Optional[float] = None
    ) -> Optional[Dict[str, any]]:
        clean_text = text.strip()
        if not clean_text:
            return None

        active_voice = voice if voice in SUPPORTED_VOICES else self.default_voice

        # Kesh kaliti va fayl nomi
        final_filename = self.get_audio_filename(clean_text, active_voice, target_duration)
        content_hash = final_filename.replace(".mp3", "")
        final_path = os.path.join(AUDIO_CACHE_DIR, final_filename)

        # 1. Agar keshda allaqachon mavjud bo'lsa
        if os.path.exists(final_path) and os.path.getsize(final_path) > 1000:
            duration = get_audio_duration(final_path)
            if duration <= 0.0:
                duration = max(0.5, len(clean_text) * 0.075)
            return {
                "filename": final_filename,
                "path": final_path,
                "duration": round(duration, 2),
                "cached": True
            }

        # 2. Agar ayni paytda boshqa so'rov ushbu faylni generatsiya qilayotgan bo'lsa, o'shani kutamiz!
        if content_hash in IN_FLIGHT_TASKS:
            try:
                return await asyncio.shield(IN_FLIGHT_TASKS[content_hash])
            except asyncio.CancelledError:
                raise
            except Exception:
                return None

        # 3. Yangi generatsiya vazifasi yaratish
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        IN_FLIGHT_TASKS[content_hash] = future

        # Nutqsiz belgilarni tekshirish (masalan '>>', '...', '---', '♪')
        has_letters = bool(re.search(r'[\w\u0400-\u04FF]', clean_text))
        if not has_letters:
            dur = max(0.5, target_duration or 1.0)
            if create_silent_mp3(final_path, dur):
                result = {
                    "filename": final_filename,
                    "path": final_path,
                    "duration": dur,
                    "cached": False
                }
                if not future.done():
                    future.set_result(result)
                IN_FLIGHT_TASKS.pop(content_hash, None)
                return result

        temp_path = os.path.join(AUDIO_CACHE_DIR, f"temp_{content_hash}_{int(time.time()*1000)}.mp3")

        try:
            for attempt in range(2):
                try:
                    sem = self._get_semaphore()
                    async with sem:
                        if active_voice.startswith("sayro"):
                            from .sayro_tts import synthesize_sayro_sync
                            ok, raw_dur = await asyncio.to_thread(synthesize_sayro_sync, clean_text, active_voice, temp_path)
                            if not ok or not os.path.exists(temp_path):
                                raise RuntimeError("Sayro TTS sintezi muvaffaqiyatsiz bo'ldi")
                            raw_duration = raw_dur or get_audio_duration(temp_path)
                        else:
                            # Tabiiy nutq ohangi (+0%) - so'zlar shoshilmasdan, chiroyli va ifodali aytiladi
                            communicate = edge_tts.Communicate(clean_text, active_voice, rate="+0%")
                            await asyncio.wait_for(communicate.save(temp_path), timeout=20.0)
                            raw_duration = get_audio_duration(temp_path)

                    if raw_duration <= 0.0:
                        raw_duration = max(0.5, len(clean_text) * 0.075)

                    # Speech Alignment & Duration Fitting
                    if target_duration and target_duration > 0.5 and raw_duration > (target_duration * 1.04):
                        speed_ratio = min(1.35, raw_duration / target_duration)
                        await asyncio.to_thread(_run_ffmpeg_atempo, temp_path, final_path, speed_ratio)
                        try:
                            if os.path.exists(temp_path):
                                os.remove(temp_path)
                        except Exception:
                            pass
                        final_dur = get_audio_duration(final_path)
                        if final_dur <= 0.0:
                            final_dur = round(raw_duration / speed_ratio, 2)
                    elif target_duration and target_duration > 2.0 and raw_duration < (target_duration * 0.72):
                        speed_ratio = max(0.92, raw_duration / target_duration)
                        await asyncio.to_thread(_run_ffmpeg_atempo, temp_path, final_path, speed_ratio)
                        try:
                            if os.path.exists(temp_path):
                                os.remove(temp_path)
                        except Exception:
                            pass
                        final_dur = get_audio_duration(final_path)
                        if final_dur <= 0.0:
                            final_dur = round(raw_duration / speed_ratio, 2)
                    else:
                        try:
                            os.replace(temp_path, final_path)
                        except Exception:
                            for _ in range(5):
                                try:
                                    if os.path.exists(final_path):
                                        os.remove(final_path)
                                    shutil.move(temp_path, final_path)
                                    break
                                except Exception:
                                    await asyncio.sleep(0.02)
                        final_dur = raw_duration

                    result = {
                        "filename": final_filename,
                        "path": final_path,
                        "duration": round(final_dur, 2),
                        "cached": False
                    }
                    if not future.done():
                        future.set_result(result)
                    return result
                except Exception as e:
                    err_name = type(e).__name__ if not str(e) else str(e)
                    print(f"[TTS Engine] Urinish {attempt + 1} ({active_voice}): {err_name}")
                    if active_voice.startswith("sayro") and attempt == 0:
                        print(f"[TTS Engine] Sayro modeli o'rniga zaxira Edge TTS (Sardor) ga o'tildi.")
                        active_voice = "uz-UZ-SardorNeural"
                    try:
                        if os.path.exists(temp_path):
                            os.remove(temp_path)
                    except Exception:
                        pass
                    if attempt == 0:
                        await asyncio.sleep(0.4)

            # Agar ikkala urinish ham omadsiz bo'lsa, faylga sukunat YOZMAYMIZ (keshni zararlamaslik uchun)
            if not future.done():
                future.set_result(None)
            return None
        finally:
            if not future.done():
                future.set_result(None)
            IN_FLIGHT_TASKS.pop(content_hash, None)


tts_engine = UzbekTTSEngine()
