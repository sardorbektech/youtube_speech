"""Barça testlar uçun umumiy himoya."""

import pytest

from backend import server


@pytest.fixture(autouse=True)
def no_real_background_job(monkeypatch):
    """/api/dub fon tayyorlaşni boşlaydi: testlar YouTube'ga çiqmasligi kerak."""
    monkeypatch.setattr(
        server.background_service, "request", lambda *_: {"chunk_seconds": 60, "ready": [], "error": None}
    )


@pytest.fixture(autouse=True)
def no_real_voice_model(monkeypatch):
    """Inglizça /api/dub 350 MB modelni yuklamasligi kerak."""
    monkeypatch.setattr(server.emotive_service, "_is_available", lambda: False)
    yield
    server.emotive_service.stop()
    server.emotive_service._edge_videos.clear()
