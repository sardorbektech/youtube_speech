from starlette.testclient import TestClient
from backend.server import app

def run_tests():
    client = TestClient(app)
    
    # 1. Status test
    res = client.get("/api/status")
    print("Status code:", res.status_code)
    print("Status response:", res.json())
    assert res.status_code == 200
    
    # 2. Voices test
    res_voices = client.get("/api/voices")
    print("Voices code:", res_voices.status_code)
    voices = res_voices.json()
    print("Voices:", voices)
    assert len(voices) >= 2
    
    # 3. Dubbing test
    print("\n--- Testing Dubbing on real YouTube video (jNQXAC9IVRw) ---")
    res_dub = client.post("/api/dub", json={
        "video_id": "jNQXAC9IVRw",
        "voice": "uz-UZ-MadinaNeural"
    })
    print("Dubbing status code:", res_dub.status_code)
    data = res_dub.json()
    print("Success:", data.get("success"))
    print("Cached:", data.get("cached"))
    timeline = data.get("timeline", [])
    print("Segments count:", len(timeline))
    
    for item in timeline:
        print(f"[{item['start']}s -> {item['end']}s]:")
        print(f"   Asl matn:   {item['original_text']}")
        print(f"   O'zbekcha:  {item['uzbek_text']}")
        dur = item.get('audio_duration', item['duration'])
        print(f"   Audio URL:  {item['audio_url']} (Davomiyligi: {dur:.2f}s)")
        
        # Audio mavjudligini tekshirish
        audio_res = client.get(item['audio_url'])
        print(f"   Audio yuklab olish statusi: {audio_res.status_code} ({len(audio_res.content)} bayt)")
        assert audio_res.status_code == 200
        assert len(audio_res.content) > 1000

    print("\n[OK] Barcha testlar 100% muvaffaqiyatli yakunlandi!")

if __name__ == "__main__":
    run_tests()
