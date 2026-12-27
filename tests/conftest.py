"""Barça testlar uçun umumiy himoya."""

from dataclasses import replace

import pytest

from backend import server
from backend.emotive import QUALITIES


@pytest.fixture(autouse=True)
def no_real_background_job(monkeypatch):
    """/api/dub fon tayyorlaşni boşlaydi: testlar YouTube'ga çiqmasligi kerak."""
    monkeypatch.setattr(
        server.background_service, "request", lambda *_: {"chunk_seconds": 60, "ready": [], "error": None}
    )


@pytest.fixture(autouse=True)
def no_real_voice_model(monkeypatch):
    """Inglizça /api/dub oğir modelni yuklamasligi kerak."""
    qualities = {name: replace(level, is_available=lambda: False) for name, level in QUALITIES.items()}
    monkeypatch.setattr(server.emotive_service, "_qualities", qualities)
    yield
    server.emotive_service.stop()
    server.emotive_service._edge_videos.clear()
