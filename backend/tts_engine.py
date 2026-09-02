"""
O'zbek tili uchun yuqori sifatli Edge Neural TTS moduli v6.0:
- uz-UZ-SardorNeural (Sardor - Erkak) ⭐ Standart
- uz-UZ-MadinaNeural (Madina - Ayol)
- FFmpeg atempo orqali millisekund darajasida video bilan tenglashuvchi vaqt-kompressiyasi.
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
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Erkak)", "gender": "Male", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Ayol)", "gender": "Female", "default": False}
]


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


def safe_speed_up_audio(input_file: str, output_file: str, speed_ratio: float):
    """FFmpeg atempo filtri orqali audio tezligini ohangni buzmagan holda oshirish."""
    ratio = min(max(speed_ratio, 0.8), 1.4)
    temp_stretched = output_file + f".tmp_{int(time.time()*1000)}.mp3"
    cmd = [
        "ffmpeg",
        "-y",
        "-i", input_file,
        "-filter:a", f"atempo={ratio:.3f}",
        "-vn",
        temp_stretched
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    for _ in range(5):
        try:
            if os.path.exists(output_file):
                os.remove(output_file)
            shutil.move(temp_stretched, output_file)
            break
        except Exception:
            time.sleep(0.1)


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

        # Ovozni tekshirish
        active_voice = voice if voice in ["uz-UZ-SardorNeural", "uz-UZ-MadinaNeural"] else self.default_voice

        # Kesh nomi
        content_hash = hashlib.md5(f"{clean_text}_{active_voice}".encode("utf-8")).hexdigest()
        final_filename = f"{content_hash}.mp3"
        final_path = os.path.join(AUDIO_CACHE_DIR, final_filename)

        if os.path.exists(final_path) and os.path.getsize(final_path) > 1000:
            duration = get_audio_duration(final_path)
            return {
                "filename": final_filename,
                "path": final_path,
                "duration": duration,
                "cached": True
            }

        temp_path = os.path.join(AUDIO_CACHE_DIR, f"temp_{content_hash}_{int(time.time()*1000)}.mp3")

        try:
            # rate="+7%" jonli ingliz tili so'zlashuv tezligi bilan sinxronlash uchun
            communicate = edge_tts.Communicate(clean_text, active_voice, rate="+7%")
            await communicate.save(temp_path)

            raw_duration = get_audio_duration(temp_path)

            # Vaqtga qarab sinxronlash
            if target_duration and target_duration > 0.5 and raw_duration > (target_duration * 1.15):
                speed_ratio = raw_duration / target_duration
                safe_speed_up_audio(temp_path, final_path, speed_ratio)
                try:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                except Exception:
                    pass
                final_dur = get_audio_duration(final_path)
            else:
                for _ in range(5):
                    try:
                        if os.path.exists(final_path):
                            os.remove(final_path)
                        shutil.move(temp_path, final_path)
                        break
                    except Exception:
                        await asyncio.sleep(0.1)
                final_dur = raw_duration

            return {
                "filename": final_filename,
                "path": final_path,
                "duration": final_dur,
                "cached": False
            }
        except Exception as e:
            print(f"[TTS Engine] Xatolik ({active_voice}): {e}")
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            return None


tts_engine = UzbekTTSEngine()
