"""
Özbek tili uçun yuqori sifatli Edge Neural TTS moduli v7.1:
- uz-UZ-SardorNeural (Sardor - Erkak) Standart
- uz-UZ-MadinaNeural (Madina - Ayol)
- Dublikat generatsiyani oldini oluvçi in-flight task qulfi.
- Tezlik Edge'ning öz `rate` parametri bilan beriladi, FFmpeg faqat çetdagi sukunatni kesadi.
"""

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from dataclasses import replace

import edge_tts

from .emotive import EmotiveService, is_local
from .logger import get_logger
from .speech_style import DEFAULT_VOICE, SpeechStyle, estimate_duration
from .timbre import timbre_service
from .uzbek_normalizer import normalize_uzbek_for_edge_tts

logger = get_logger("tts")

AUDIO_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "audio"))
os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

# Audio tayyorlaş usuli özgarsa oşiriladi, eski fayllar qayta işlatilmaydi
CACHE_VERSION = "v8"
MIN_AUDIO_BYTES = 1000
# Tez suhbatda har 2 soniyada yangi gap keladi, bittasi esa 2–4 soniyada tayyor böladi
PARALLEL_SYNTHESES = 4
SYNTHESIS_ATTEMPTS = 5
RETRY_DELAY_SECONDS = 0.3
# Soğlom ulaniş 1–2 soniyada gapiradi; jim qolgani 14 soniyadan keyin baribir uziladi
STALL_SECONDS = 5.0

VOICES = [
    # 1-variant: Microsoft Edge TTS (Bulutli / Cloud)
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Edge TTS - Erkak)", "gender": "Male", "lang": "uz", "engine": "edge", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Edge TTS - Ayol)", "gender": "Female", "lang": "uz", "engine": "edge", "default": False},
    {"id": "uz-UZ-SardorNeural", "name": "Sardor (Edge TTS - Erkak)", "gender": "Male", "lang": "kaa", "engine": "edge", "default": True},
    {"id": "uz-UZ-MadinaNeural", "name": "Madina (Edge TTS - Ayol)", "gender": "Female", "lang": "kaa", "engine": "edge", "default": False},


    # Rus tili
    {"id": "ru-RU-DmitryNeural", "name": "Dmitriy (Edge TTS - Erkak)", "gender": "Male", "lang": "ru", "engine": "edge", "default": True},
    {"id": "ru-RU-SvetlanaNeural", "name": "Svetlana (Edge TTS - Ayol)", "gender": "Female", "lang": "ru", "engine": "edge", "default": False},
    {"id": "en-US-BrianMultilingualNeural", "name": "Brian (Edge TTS - Erkak, köp tilli)", "gender": "Male", "lang": "ru", "engine": "edge", "default": False},
    {"id": "en-US-EmmaMultilingualNeural", "name": "Emma (Edge TTS - Ayol, köp tilli)", "gender": "Female", "lang": "ru", "engine": "edge", "default": False},
    # Ingliz tili
    {"id": "en-US-GuyNeural", "name": "Guy (Edge TTS - Erkak)", "gender": "Male", "lang": "en", "engine": "edge", "default": True},
    {"id": "en-US-JennyNeural", "name": "Jenny (Edge TTS - Ayol)", "gender": "Female", "lang": "en", "engine": "edge", "default": False}
]

SUPPORTED_VOICES = {v["id"] for v in VOICES}

IN_FLIGHT_TASKS: dict[str, asyncio.Future] = {}


def get_audio_duration(file_path: str) -> float:
    """FFprobe yordamida audio davomiyligini aniqlaş."""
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


# Edge har bir audioga boşida ~0.2 s, oxirida ~0.85 s sukunat qöşadi: u gapni bekorga "uzun" qilib körsatadi
TRIM_FILTER = (
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse"
)


def trim_silence(input_file: str, output_file: str) -> None:
    """Audio boşi va oxiridagi sukunatni kesadi; FFmpeg xato bersa asl audio saqlanadi."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", input_file, "-af", TRIM_FILTER, "-b:a", "48k", "-f", "mp3", output_file]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=10.0)
        if os.path.getsize(output_file) > MIN_AUDIO_BYTES:
            return
        logger.warning("[TTS] Trimmed audio is empty, keeping the original")
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("[TTS] Silence trim failed, keeping the original: %s", e)
    shutil.copyfile(input_file, output_file)


def create_silent_mp3(file_path: str, duration: float = 0.5) -> bool:
    """Buzilgan yoki nutqsiz segmentlar uçun soqov MP3 generatsiya qiliş."""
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
        logger.warning("[Silent MP3] Xatolik: %s", e)
        return False


class UzbekTTSEngine:
    """Edge TTS orqali gaplarni ovozlaştiradi va natijani diskda keşlaydi."""

    def __init__(self) -> None:
        self._sem: asyncio.Semaphore | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        if self._sem is None:
            self._sem = asyncio.Semaphore(PARALLEL_SYNTHESES)
        return self._sem

    def get_audio_filename(self, text: str, style: SpeechStyle) -> str:
        """Matn va ohangga mos barqaror keş fayli nomi."""
        content = f"{CACHE_VERSION}_{text.strip()}_{style.cache_key}"
        return f"{hashlib.md5(content.encode()).hexdigest()}.mp3"

    async def generate_speech_async(self, text: str, style: SpeechStyle | None = None) -> dict[str, any] | None:
        """Matnni berilgan ohangda ovozlaştiradi.

        Args:
            text: Öqiladigan matn.
            style: Ovoz va ohang; None bölsa standart ovoz.

        Returns:
            Fayl nomi, yöli va davomiyligi; sintez bölmasa None.
        """
        clean_text = text.strip()
        if not clean_text:
            return None
        style = style or SpeechStyle()
        if is_local(style):
            return await self._local_file(clean_text, style)
        if style.voice not in SUPPORTED_VOICES:
            logger.warning("[TTS] Unsupported voice %s, using the default", style.voice)
            style = replace(style, voice=DEFAULT_VOICE)

        filename = self.get_audio_filename(clean_text, style)
        path = os.path.join(AUDIO_CACHE_DIR, filename)
        if os.path.exists(path) and os.path.getsize(path) > MIN_AUDIO_BYTES:
            return await self._describe(filename, clean_text, cached=True)

        if style.timbre:
            return await self._with_timbre(clean_text, style, path)

        # Şu faylni boşqa sörov yaratayotgan bölsa, öşani kutamiz
        if filename in IN_FLIGHT_TASKS:
            return await asyncio.shield(IN_FLIGHT_TASKS[filename])

        future = asyncio.get_running_loop().create_future()
        IN_FLIGHT_TASKS[filename] = future
        result = None
        try:
            if not re.search(r'[\w\u0400-\u04FF]', clean_text):
                created = await asyncio.to_thread(create_silent_mp3, path, 0.5)
            else:
                created = await self._synthesize(clean_text, style, path)
            if created:
                result = await self._describe(filename, clean_text, cached=False)
            return result
        finally:
            if not future.done():
                future.set_result(result)
            IN_FLIGHT_TASKS.pop(filename, None)

    async def _local_file(self, text: str, style: SpeechStyle) -> dict[str, any] | None:
        """Kompyuterdagi inglizça model gaplarini öz navbati tayyorlaydi; tayyor bölmasa boşqa ovoz bilan almaştirilmaydi."""
        filename = self.get_audio_filename(text, style)
        if os.path.exists(os.path.join(AUDIO_CACHE_DIR, filename)):
            return await self._describe(filename, text, cached=True)
        return None

    async def _with_timbre(self, text: str, style: SpeechStyle, path: str) -> dict[str, any] | None:
        """Oddiy gapni aktyor tembriga ötkazadi; xato bölsa oddiysini qaytaradi."""
        plain = await self.generate_speech_async(text, replace(style, timbre=""))
        if not plain:
            return None
        filename = os.path.basename(path)
        task = IN_FLIGHT_TASKS.get(filename)
        if task is None:
            task = asyncio.create_task(
                asyncio.to_thread(timbre_service.convert, plain["path"], path, style.voice, style.timbre)
            )
            IN_FLIGHT_TASKS[filename] = task
            task.add_done_callback(lambda _: IN_FLIGHT_TASKS.pop(filename, None))
        converted = await asyncio.shield(task)
        return await self._describe(filename, text, cached=False) if converted else plain

    async def _describe(self, filename: str, text: str, cached: bool) -> dict[str, any]:
        path = os.path.join(AUDIO_CACHE_DIR, filename)
        duration = await asyncio.to_thread(get_audio_duration, path)
        if duration <= 0.0:
            duration = estimate_duration(text)
        return {"filename": filename, "path": path, "duration": round(duration, 2), "cached": cached}

    @staticmethod
    async def _receive(speech: edge_tts.Communicate, path: str) -> None:
        """Audioni faylga yozadi; oqim jim qolsa TimeoutError beradi."""
        loop = asyncio.get_running_loop()
        with open(path, "wb") as f:
            async with asyncio.timeout(STALL_SECONDS) as limit:
                async for chunk in speech.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                        limit.reschedule(loop.time() + STALL_SECONDS)

    async def _synthesize(self, text: str, style: SpeechStyle, path: str) -> bool:
        """Faqat söralgan ovozda sintezlaydi: boşqa ovozga ötiş suxandon jinsini almaştirib qöyadi."""
        is_uzbek = style.voice.startswith("uz-")
        tts_text = normalize_uzbek_for_edge_tts(text) if is_uzbek else text
        base = os.path.join(AUDIO_CACHE_DIR, f"temp_{uuid.uuid4().hex}")
        raw_path, trimmed_path = f"{base}_raw.mp3", f"{base}.mp3"
        try:
            for attempt in range(SYNTHESIS_ATTEMPTS):
                try:
                    async with self._get_semaphore():
                        speech = edge_tts.Communicate(
                            tts_text, style.voice,
                            rate=f"{style.rate:+d}%", pitch=f"{style.pitch:+d}Hz", volume=f"{style.volume:+d}%",
                        )
                        await self._receive(speech, raw_path)
                    await asyncio.to_thread(trim_silence, raw_path, trimmed_path)
                    await asyncio.to_thread(os.replace, trimmed_path, path)
                    return True
                except Exception as e:  # tarmoq çegarasi: aiohttp, edge_tts va fayl xatolari
                    logger.warning("[TTS] Attempt %d failed (%s): %s: %s", attempt + 1, style.voice, type(e).__name__, str(e)[:120])
                    if attempt + 1 < SYNTHESIS_ATTEMPTS:
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
            # Keşni zararlamaslik uçun muvaffaqiyatsiz sintez örniga sukunat yozilmaydi
            logger.error("[TTS] Synthesis failed for voice %s", style.voice)
            return False
        finally:
            for leftover in (raw_path, trimmed_path):
                if os.path.exists(leftover):
                    os.remove(leftover)


tts_engine = UzbekTTSEngine()
emotive_service = EmotiveService(AUDIO_CACHE_DIR, tts_engine.get_audio_filename)
