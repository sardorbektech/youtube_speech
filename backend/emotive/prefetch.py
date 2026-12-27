"""Kelgusi qismlarni oldindan tarjima qiliş: ovozlaştiriş navbati video ortidan yetib yurmasligi uçun."""

import asyncio
from collections.abc import Callable

from ..logger import get_logger
from .schedule import Line, line_key
from .service import EmotiveService

logger = get_logger("emotive")

BATCH_SIZE = 25
CHECK_SECONDS = 5.0


async def translate_ahead(
    service: EmotiveService, video_id: str, segments: list[dict], translate: Callable[[list[dict]], list[dict]]
) -> None:
    """Hali tarjima qilinmagan gaplarni partiyalab tarjima qilib, navbatga qöyadi.

    Args:
        service: Ovozlaştiriş navbati.
        video_id: Video; boşqasiga ötilsa iş töxtaydi.
        segments: Videoning hamma subtitrlari.
        translate: Partiyani tarjima qiladigan (bloklovçi) funksiya.
    """
    previous = ""
    try:
        while service.has_untranslated(video_id):
            left = service.untranslated(video_id)
            batch = [seg for seg in segments if line_key(seg["start"]) in left][:BATCH_SIZE]
            if not batch:
                # Yetarlisi tayyor: tomoşabin oldinga yurguniça tarjima xizmati bekorga yuklanmaydi
                await asyncio.sleep(CHECK_SECONDS)
                continue
            for seg in await asyncio.to_thread(translate, batch):
                text = seg.get("uzbek_text", "").strip()
                # Pleyer ketma-ket bir xil gapni bir marta aytadi
                if text and text != previous:
                    window = seg.get("max_window", seg["duration"])
                    line = Line(seg["start"], seg["end"], text, seg.get("emotion", ""), window)
                    service.add(video_id, line, replace=False)
                previous = text
            service.mark_translated(video_id, [seg["start"] for seg in batch])
    except (OSError, ValueError, RuntimeError) as e:
        # Kerakli qismni kengaytmaning öz sörovi baribir tarjima qiladi
        logger.warning("[Emotive] Translating ahead stopped for %s: %s", video_id, e)
    finally:
        service.set_translating(video_id, False)
