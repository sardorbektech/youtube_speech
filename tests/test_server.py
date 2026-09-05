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
    assert len(res_ru.json()) == 2
    assert all(v["id"].startswith("ru-") for v in res_ru.json())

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

