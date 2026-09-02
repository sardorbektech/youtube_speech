from starlette.testclient import TestClient
from backend.server import app

client = TestClient(app)


def test_server_status():
    res = client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "online"
    assert data["default_engine"] == "google"


def test_server_voices():
    res = client.get("/api/voices")
    assert res.status_code == 200
    voices = res.json()
    assert len(voices) >= 2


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
