"""
O'zbek tili uchun yuqori sifatli Edge Neural TTS moduli v7.1:
- uz-UZ-SardorNeural (Sardor - Erkak) Standart
- uz-UZ-MadinaNeural (Madina - Ayol)
- Dublikat generatsiyani oldini oluvchi in-flight task qulfi.
- FFmpeg atempo time-stretching async thread da bajariladi (event loop bloklanmaydi).
"""

import asyncio
import os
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
    # O'zbek tili
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Erkak)", "gender": "Male", "lang": "uz", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Ayol)", "gender": "Female", "lang": "uz", "default": False},
    # Rus tili
    {"id": "ru-RU-DmitryNeural", "name": "Dmitriy (Erkak)", "gender": "Male", "lang": "ru", "default": True},
    {"id": "ru-RU-SvetlanaNeural", "name": "Svetlana (Ayol)", "gender": "Female", "lang": "ru", "default": False},
    # Ingliz tili
    {"id": "en-US-GuyNeural", "name": "Guy (Erkak)", "gender": "Male", "lang": "en", "default": True},
    {"id": "en-US-JennyNeural", "name": "Jenny (Ayol)", "gender": "Female", "lang": "en", "default": False}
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
    """FFmpeg ni alohida oqimda ishga tushirish (sinxrondir, ammo asyncio.to_thread orqali chaqiriladi)."""
    ratio = min(max(speed_ratio, 0.8), 1.45)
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
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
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


class UzbekTTSEngine:
    def __init__(self):
        self.default_voice = "uz-UZ-SardorNeural"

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

        # Kesh nomi
        content_hash = hashlib.md5(f"{clean_text}_{active_voice}".encode("utf-8")).hexdigest()
        final_filename = f"{content_hash}.mp3"
        final_path = os.path.join(AUDIO_CACHE_DIR, final_filename)

        # 1. Agar keshda allaqachon mavjud bo'lsa
        if os.path.exists(final_path) and os.path.getsize(final_path) > 1000:
            duration = get_audio_duration(final_path)
            return {
                "filename": final_filename,
                "path": final_path,
                "duration": duration,
                "cached": True
            }

        # 2. Agar ayni paytda boshqa so'rov ushbu faylni generatsiya qilayotgan bo'lsa, o'shani kutamiz!
        if content_hash in IN_FLIGHT_TASKS:
            try:
                return await IN_FLIGHT_TASKS[content_hash]
            except Exception:
                pass

        # 3. Yangi generatsiya vazifasi yaratish
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        IN_FLIGHT_TASKS[content_hash] = future

        temp_path = os.path.join(AUDIO_CACHE_DIR, f"temp_{content_hash}_{int(time.time()*1000)}.mp3")

        try:
            # Tabiiy nutq ohangi (+0%) - so'zlar shoshilmasdan, chiroyli va ifodali aytiladi
            communicate = edge_tts.Communicate(clean_text, active_voice, rate="+0%")
            await communicate.save(temp_path)

            raw_duration = get_audio_duration(temp_path)

            # Vaqt bo'yicha video bilan sinxronlash (inson qulog'i tushunadigan tabiiy maksimal 1.38x)
            if target_duration and target_duration > 0.5 and raw_duration > (target_duration * 1.06):
                speed_ratio = min(1.38, raw_duration / target_duration)
                await asyncio.to_thread(_run_ffmpeg_atempo, temp_path, final_path, speed_ratio)
                try:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                except Exception:
                    pass
                final_dur = get_audio_duration(final_path)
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
                "duration": final_dur,
                "cached": False
            }
            if not future.done():
                future.set_result(result)
            return result
        except Exception as e:
            print(f"[TTS Engine] Xatolik ({active_voice}): {e}")
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            if not future.done():
                future.set_result(None)
            return None
        finally:
            IN_FLIGHT_TASKS.pop(content_hash, None)


tts_engine = UzbekTTSEngine()
