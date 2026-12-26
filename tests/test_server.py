from unittest.mock import patch

from starlette.testclient import TestClient

from backend.server import app

client = TestClient(app)


def test_server_status():
    res = client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "online"
    assert data["default_engine"] == "google"
    assert "target_languages" in data
    assert any(lang["code"] == "uz" for lang in data["target_languages"])
    assert any(lang["code"] == "ru" for lang in data["target_languages"])
    assert any(lang["code"] == "en" for lang in data["target_languages"])
    assert any(m["id"] == "openai:gpt-5.6-luna" for m in data["default_models"])


def test_server_voices():
    # All voices
    res = client.get("/api/voices")
    assert res.status_code == 200
    voices = res.json()
    assert len(voices) >= 6

    # Uzbek voices (Edge TTS)
    res_uz = client.get("/api/voices?lang=uz")
    assert res_uz.status_code == 200
    assert len(res_uz.json()) == 2
    assert all(v["id"].startswith("uz-") for v in res_uz.json())

    # Russian voices
    res_ru = client.get("/api/voices?lang=ru")
    assert res_ru.status_code == 200
    assert {v["gender"] for v in res_ru.json()} == {"Male", "Female"}
    assert all(v["id"].startswith("ru-") or "Multilingual" in v["id"] for v in res_ru.json())

    # English voices
    res_en = client.get("/api/voices?lang=en")
    assert res_en.status_code == 200
    assert len(res_en.json()) == 2
    assert all(v["id"].startswith("en-") for v in res_en.json())


def test_security_origin_check():
    # Allowed origin: YouTube
    res_yt = client.get("/api/status", headers={"origin": "https://www.youtube.com"})
    assert res_yt.status_code == 200

    # Allowed origin: Chrome Extension
    res_ext = client.get("/api/status", headers={"origin": "chrome-extension://abcdefghijklmnop"})
    assert res_ext.status_code == 200

    # Untrusted origin: Malicious site
    res_evil = client.get("/api/status", headers={"origin": "http://evil-attacker.com"})
    assert res_evil.status_code == 403


def test_dub_request_accepts_video_title():
    from backend.server import DubRequest
    req = DubRequest(
        video_id="dQw4w9WgXcQ",
        video_title="Rick Astley - Never Gonna Give You Up"
    )
    assert req.video_title == "Rick Astley - Never Gonna Give You Up"


def test_dub_timeline_tail_to_head_overlap_trimming():
    from unittest.mock import patch
    mock_subs = [
        {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Biz bilan bog'laning", "source_lang": "uz"},
        {"start": 2.1, "end": 4.5, "duration": 2.4, "text": "bog'laning va ma'lumot oling", "source_lang": "uz"}
    ]
    with patch("backend.server.get_video_subtitles", return_value=mock_subs):
        res = client.post("/api/dub", json={"video_id": "test_overlap_vid_123", "target_lang": "uz"})
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        timeline = data["timeline"]
        assert len(timeline) == 2
        assert timeline[0]["uzbek_text"] == "Biz bilan bog'laning"
        assert timeline[1]["uzbek_text"].startswith("va ma'lumot")


def test_server_same_language_skips_ai_worker():
    """Inglizcha subtitrlar bo'lsa va foydalanuvchi inglizcha tanlasa, AI worker ishga tushmasligi va tarjima qilinmasligi kerak."""
    from unittest.mock import patch
    mock_subs = [
        {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Welcome to Python tutorial.", "source_lang": "en"}
    ]
    with patch("backend.server.get_video_subtitles", return_value=mock_subs):
        res = client.post("/api/dub", json={
            "video_id": "test_same_lang_vid",
            "target_lang": "en",
            "engine": "openrouter",
            "openrouter_model": "openrouter/free"
        })
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["translation_engine"] == "original"
        assert data["ai_upgrade_pending"] is False
        assert data["timeline"][0]["uzbek_text"] == "Welcome to Python tutorial."


def test_server_dub_openai_support():
    from unittest.mock import patch
    mock_subs = [
        {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Hello world.", "source_lang": "en"}
    ]
    mock_trans = {
        "segments": [
            {
                "start": 0.0, "end": 2.0, "duration": 2.0, "pause_after": 0.0,
                "max_window": 2.0, "original_text": "Hello world.",
                "uzbek_text": "Salom dunyo.", "source": "openai", "model": "gpt-4o-mini"
            }
        ],
        "engine": "openai",
        "model": "gpt-4o-mini",
        "warning": None
    }
    with patch("backend.server.get_video_subtitles", return_value=mock_subs):
        with patch("backend.server.translator.translate_segments", return_value=mock_trans):
            res = client.post("/api/dub", json={
                "video_id": "test_openai_vid",
                "target_lang": "uz",
                "engine": "openai",
                "openai_model": "gpt-4o-mini"
            })
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["translation_engine"] == "openai"
            assert data["translation_model"] == "gpt-4o-mini"
            assert data["ai_count"] == 1
            assert data["oa_count"] == 1
            assert data["google_count"] == 0
            assert data["timeline"][0]["source"] == "openai"


def test_openai_default_model_luna():
    mock_subs = [
        {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Hello world.", "source_lang": "en"}
    ]
    mock_trans = {
        "segments": [
            {
                "start": 0.0, "end": 2.0, "duration": 2.0, "pause_after": 0.0,
                "max_window": 2.0, "original_text": "Hello world.",
                "uzbek_text": "Salom dunyo.", "source": "openai", "model": "gpt-5.6-luna"
            }
        ],
        "engine": "openai",
        "model": "gpt-5.6-luna",
        "warning": None
    }
    with patch("backend.server.get_video_subtitles", return_value=mock_subs):
        with patch("backend.server.translator.translate_segments", return_value=mock_trans):
            res = client.post("/api/dub", json={
                "video_id": "test_openai_vid_luna",
                "target_lang": "uz",
                "engine": "openai"
            })
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["translation_engine"] == "openai"
            assert data["translation_model"] == "gpt-5.6-luna"
            assert data["ai_count"] == 1
            assert data["oa_count"] == 1
            assert data["google_count"] == 0
            assert data["timeline"][0]["source"] == "openai"


def test_dub_with_client_subtitles_bypasses_network():
    client_subs = [
        {"start": 0.0, "end": 2.5, "duration": 2.5, "text": "Client provided subtitle.", "source_lang": "en"}
    ]
    mock_trans = {
        "segments": [
            {
                "start": 0.0, "end": 2.5, "duration": 2.5, "pause_after": 0.0,
                "max_window": 2.5, "original_text": "Client provided subtitle.",
                "uzbek_text": "Mijoz taqdim etgan subtitr.", "source": "google", "model": "google"
            }
        ],
        "engine": "google",
        "model": "google",
        "warning": None
    }
    with patch("backend.server.get_video_subtitles") as mock_get_subs:
        with patch("backend.server.translator.translate_segments", return_value=mock_trans):
            res = client.post("/api/dub", json={
                "video_id": "test_client_subs_vid",
                "target_lang": "uz",
                "engine": "google",
                "client_subtitles": client_subs
            })
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            mock_get_subs.assert_not_called()
            assert len(data["timeline"]) == 1



def test_audio_rejects_non_cache_filenames():
    # Kesh papkasidan tashqaridagi fayllarga (path traversal) yo'l yo'q
    for bad in ["..%5C..%5C.env", "..%2F..%2F.env", "server.py", "abc.mp3"]:
        res = client.get(f"/api/audio/{bad}")
        assert res.status_code == 404, bad


def test_upgrades_since_skips_unchanged_timeline():
    from backend import server

    key = "vidSince01_uz-UZ-SardorNeural_uz"
    server.AI_UPGRADES[key] = {
        "timeline": [{"start": 0.0, "end": 1.0, "uzbek_text": "Salom"}],
        "engine": "openai",
        "model": "gpt-5.6-luna",
        "target_lang": "uz",
        "timestamp": 1000.0,
    }
    try:
        base = "/api/dub/upgrades?video_id=vidSince01&voice=uz-UZ-SardorNeural&target_lang=uz"
        full = client.get(base).json()
        assert full["has_upgrade"] is True and len(full["timeline"]) == 1

        unchanged = client.get(f"{base}&since=1000.0").json()
        assert unchanged["has_upgrade"] is False and unchanged["timeline"] == []

        newer = client.get(f"{base}&since=999.0").json()
        assert newer["has_upgrade"] is True
    finally:
        server.AI_UPGRADES.pop(key, None)
