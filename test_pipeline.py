import sys
from starlette.testclient import TestClient
from backend.server import app

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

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

    # 4. Russian Dubbing test
    print("\n--- Testing Russian Dubbing (target_lang='ru') ---")
    res_ru = client.post("/api/dub", json={
        "video_id": "jNQXAC9IVRw",
        "voice": "ru-RU-DmitryNeural",
        "target_lang": "ru"
    })
    assert res_ru.status_code == 200
    ru_timeline = res_ru.json().get("timeline", [])
    assert len(ru_timeline) > 0
    print("Russian translated sample:", ru_timeline[0]["uzbek_text"])

    # 5. English Dubbing test
    print("\n--- Testing English Dubbing (target_lang='en') ---")
    res_en = client.post("/api/dub", json={
        "video_id": "jNQXAC9IVRw",
        "voice": "en-US-GuyNeural",
        "target_lang": "en"
    })
    assert res_en.status_code == 200
    en_timeline = res_en.json().get("timeline", [])
    assert len(en_timeline) > 0
    print("English translated sample:", en_timeline[0]["uzbek_text"])

    print("\n[OK] Barcha testlar 100% muvaffaqiyatli yakunlandi!")

if __name__ == "__main__":
    run_tests()
