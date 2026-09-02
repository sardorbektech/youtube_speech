# YouTube Uzbek Speaker — To'liq Texnik Arxitektura va Ishonchli Mahsulot Spetsifikatsiyasi (ABOUT.md)

Ushbu hujjat **YouTube Uzbek Speaker** loyihasining to'liq texnik arxitekturasi, ma'lumotlar oqimi, xavfsizlik protokollari, algoritmlari va barcha yechimlarini o'z ichiga oladi. Ushbu qo'llanma boshqa dasturchi yoki Sun'iy Intellekt (AI) agentiga loyihani noldan 100% qayta yaratish (recreate) imkoniyatini beradigan darajada to'liq va mukammal yozilgan.

---

## 1. Loyihaning Maqsadi va Asosiy Vazifalari

### 1.1. Asosiy Maqsad
YouTube platformasidagi istalgan videoni (ma'ruzalar, darsliklar, podkastlar, kinolar, qo'shiqlar) to'g'ridan-to'g'ri brauzer ichida o'zbek tiliga real-vaqt rejimida (real-time) sinxron tarjima qilish, insoniy va tabiiy neyron ovozda (TTS) dublyaj qilish hamda video vaqtiga millisekund darajasida tenglashtirib eshittirish.

### 1.2. Asosiy Imkoniyatlari
- **Ikki yo'nalishli mustaqil audio (Dual-Track Audio):** YouTube'ning o'z asl ovozi o'chmaydi; o'zbekcha dublyaj qo'shimcha qatlam sifatida ijro etiladi. Foydalanuvchi tarjima ovozi balandligini alohida (0%–100%) sozlashi mumkin.
- **Tezkor klaviatura buyrug'i (`Alt+U`):** Kengaytma popupini ochmasdan, YouTube sahifasining o'zida `Alt+U` tugmalarini bosish orqali dublyajni yoqish yoki to'xtatish.
- **Ultra-tezkor ishga tushish (< 0.8 soniya):** Video ochilishi bilan o'zbekcha ovoz 1 soniyadan kam vaqt ichida boshlanadi.
- **Cheksiz davomiylik (10–20+ soatlik videolar):** Butun videoni birdaniga yuklamasdan, 6 daqiqalik "Sliding Window" (Siljuvchi oyna) orqali xotira va tarmoqni tejab uzluksiz ishlaydi.
- **Avtomatik LRU Kesh Tozalash (2 GB limit):** Disk to'lib ketishini oldini oluvchi Least-Recently-Used tozalash mexanizmi.
- **Gibrid Tarjima Tizimi:**
  - **Standart (Default):** Google Translate (Semantik GTX) — 0.2 soniyada ultra-tezkor, xarajatlarsiz va barqaror.
  - **Ixtiyoriy (AI):** OpenRouter bepul modellari (`openrouter/free`, `gemini-2.0-flash:free`, `llama-3.3-70b`, `deepseek-chat`) — kontekstual va badiiy tarjima. Agar AI ishlamay qolsa, avtomatik ravishda Google Translate ga o'tadi va ekranda aniq ogohlantirish ko'rsatadi.
- **Neyron Ovoz (Microsoft Edge Neural TTS):** O'zbek tili uchun eng ravon va tabiiy `uz-UZ-SardorNeural` (Erkak) va `uz-UZ-MadinaNeural` (Ayol) ovozlari.
- **FFmpeg Dinamik Tezlashtirish (Time-stretching):** O'zbekcha matn inglizcha jumlaga nisbatan uzunroq bo'lsa, audio ohangini (pitch) o'zgartirmasdan `atempo` filtri orqali kadrga moslab tezlashtiradi.
- **Bitta Bosishda O'rnatish (`install.bat` / `install.py`):** Virtual muhit, paketlar, .env, FFmpeg tekshiruvi va testlarni bir zumda tayyorlaydi.
- **Xavfsizlik & Origin Himoyasi:** Serverga faqat Chrome Extension va YouTube orqali so'rov yuborilishi ta'minlangan (localhost CSRF va DNS rebindingdan himoya).

---

## 2. Umumiy Tizim Arxitekturasi

Tizim ikkita asosiy qismdan iborat:
1. **Frontend:** Google Chrome Kengaytmasi (Manifest V3: Content Script + Background Service Worker + Popup UI).
2. **Backend:** FastAPI (Python 3.12, Uvicorn) mahalliy serveri (`http://127.0.0.1:8000`).

```
+-----------------------------------------------------------------------------------+
|                            YOUTUBE SAHIFASI (BRAUZER)                             |
|                                                                                   |
|   +------------------------------------+    +---------------------------------+   |
|   |   YouTube HTML5 Video Player       |    |  In-Player "UZ" Boshqaruv Tugmasi|  |
|   |   (video.html5-main-video)         |    |  va Alt+U Klaviatura Yorlig'i   |   |
|   +-----------------+------------------+    +----------------+----------------+   |
|                     | videoElement.currentTime               |                    |
|                     v                                        v                    |
|   +---------------------------------------------------------------------------+   |
|   |               Chrome Extension Content Script (content.js)                |   |
|   |  - 40ms Sinxronizatsiya sikli (checkFastSync)                             |   |
|   |  - Audio Pool va Kesh (HTML5 Audio ob'ektlari)                            |   |
|   |  - Shaffof Subtitr Ko'rsatgich (Glassmorphism Pill)                       |   |
|   |  - SPA Navigatsiya Nazorati (yt-navigate-start / yt-navigate-finish)      |   |
|   +--------------------+------------------------------------------------------+   |
|                        ^                                                          |
|                        | chrome.runtime.sendMessage / onMessage                   |
|                        v                                                          |
|   +---------------------------------------------------------------------------+   |
|   |          Background Service Worker (background.js - MV3)                  |   |
|   |  - chrome.commands (Alt+U) global tinglovchisi                            |   |
|   |  - Diagnostika jurnali (Oxirgi 50 ta voqea buferi)                        |   |
|   |  - Xavfsizlik tokeni boshqaruvi                                           |   |
|   +--------------------+------------------------------------------------------+   |
+------------------------|----------------------------------------------------------+
                         | HTTP REST API (Faqat 127.0.0.1:8000, Origin Himoyalangan)
                         v
+-----------------------------------------------------------------------------------+
|                        FASTAPI BACKEND SERVER (server.py)                         |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
|  | [0] SECURITY & LRU CACHE CLEANUP                                            |  |
|  |     Origin Middleware (CSRF himoyasi) + 1.5GB LRU kesh tozalash             |  |
|  +-------------------------------------+---------------------------------------+  |
|                                        |                                          |
|  +-------------------------------------+---------------------------------------+  |
|  | [1] TRANSCRIBER (transcriber.py)                                            |  |
|  |     YouTubeTranscriptApi -> Matn Tozalash -> Mazmuniy Yaxlitlash (Sentence)  |  |
|  +-------------------------------------+---------------------------------------+  |
|                                        | window_segments                          |
|                                        v                                          |
|  +-----------------------------------------------------------------------------+  |
|  | [2] TRANSLATOR (translator.py)                                              |  |
|  |     Google GTX (0.2s) YOKI OpenRouter AI (openrouter/free)                  |  |
|  |     Kesh: cache/translations.json                                           |  |
|  +-------------------------------------+---------------------------------------+  |
|                                        | translated_segments                      |
|                                        v                                          |
|  +-----------------------------------------------------------------------------+  |
|  | [3] TTS ENGINE (tts_engine.py)                                              |  |
|  |     Microsoft Edge TTS -> FFmpeg atempo -> IN_FLIGHT_TASKS Qulfi            |  |
|  |     Kesh: cache/audio/{hash}.mp3                                            |  |
|  +-------------------------------------+---------------------------------------+  |
|                                        | timeline + audio_urls                    |
|                                        v                                          |
|  +-----------------------------------------------------------------------------+  |
|  | [4] STREAMING & CACHE API                                                   |  |
|  |     GET /api/audio/{filename} -> 206 Partial Content (Accept-Ranges)        |  |
|  |     Proactor EventLoop [WinError 10054] Himoyasi                            |  |
|  +-----------------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------------+
```

---

## 3. Fayl va Papkalar Strukturasi

```
YouTube Speaker/
│
├── .agents/
│   └── rules                        # Loyiha qonun-qoidalari (aldovsiz kod, faqat .venv)
│
├── .github/
│   └── workflows/
│       └── ci.yml                   # GitHub Actions CI/CD avtomatik test pipeline
│
├── backend/
│   ├── __init__.py                  # Python paket initsializatsiyasi
│   ├── server.py                    # FastAPI server, Origin himoyasi, LRU kesh, WinError patch
│   ├── transcriber.py               # Subtitrlarni olish, fonetik tozalash, mazmuniy guruhlash
│   ├── translator.py                # Google Translate + OpenRouter AI gibrid tarjimoni
│   └── tts_engine.py                # Edge Neural TTS, FFmpeg atempo, in-flight qulflar
│
├── cache/                           # Avtomatik yaratiluvchi va LRU orqali tozalanuvchi keshlar
│   ├── audio/                       # Sintezlangan .mp3 audio fayllar (1.5 GB limit)
│   ├── transcripts/                 # Yuklab olingan xom va guruhlangan subtitrlar
│   ├── videos/                      # Video tayyor vaqt shkalalari (timeline .json)
│   └── translations.json            # Tarjima qilingan jumlalar lug'at keshi
│
├── extension/                       # Chrome Kengaytmasi (Manifest V3)
│   ├── manifest.json                # Kengaytma konfiguratsiyasi, ruxsatlar, commands
│   ├── background/
│   │   └── background.js            # MV3 Background Service Worker (Alt+U, diagnostika)
│   ├── content/
│   │   ├── content.js               # YouTube pleyeriga ulanuvchi asosiy skript (sinxronizator)
│   │   └── content.css              # Subtitr qutisi, pleyer tugmasi va nishonlar stillari
│   ├── popup/
│   │   ├── popup.html               # Sozlamalar va diagnostika oynasi interfeysi
│   │   ├── popup.js                 # Popup logikasi, server tekshiruvi, diagnostika nusxalash
│   │   └── popup.css                # Zamonaviy qorong'i (dark mode) UI dizayni
│   └── icons/
│       ├── icon16.png
│       ├── icon48.png
│       └── icon128.png
│
├── tests/                           # Modulli unit testlar to'plami (pytest)
│   ├── __init__.py
│   ├── test_transcriber.py          # Fonetik tozalash va mazmuniy guruhlash testlari
│   ├── test_translator.py           # Google Translate va LLM JSON tozalash testlari
│   ├── test_tts.py                  # TTS ovozlar va asinxron sintez testlari
│   └── test_server.py               # Server endpointlari va Origin xavfsizlik testlari
│
├── .env                             # Maxfiy kalitlar (OPENROUTER_API_KEY) — Gitga kirmaydi
├── .env.example                     # Namuna konfiguratsiya fayli
├── .gitignore                       # Git istisnolar (.venv, .env, cache, __pycache__)
├── ABOUT.md                         # Loyihaning to'liq texnik spetsifikatsiyasi (ushbu fayl)
├── CLAUDE_ABOUT.md                  # Mahsulot tahlili va talablar qo'llanmasi
├── README.md                        # Foydalanuvchi uchun tezkor qo'llanma
├── requirements.txt                 # Barcha Python bog'liqliklari
├── install.py                       # Bitta bosishda to'liq avtomatik o'rnatuvchi skript
├── install.bat                      # Windows uchun ikki marta bosishda ishga tushiruvchi
├── run_backend.bat                  # Backend serverni 127.0.0.1:8000 da ishga tushiruvchi skript
├── generate_icons.py                # Kengaytma piktogrammalarini avtomatik chizuvchi skript
└── test_pipeline.py                 # To'liq integratsion (end-to-end) tekshirish testi
```

---

## 4. Backend Texnik Tafsilotlari va Spetsifikatsiyasi

### 4.1. `backend/server.py` — API Shlyuzi, Xavfsizlik va Kesh Menejeri
- **Asosiy manzil:** `http://127.0.0.1:8000`.
- **Xavfsizlik (Origin Middleware):**
  Zararli saytlar orqali foydalanuvchining lokal tarmog'iga uyushtiriladigan localhost CSRF yoki DNS rebinding hujumlarini bartaraf etish uchun har bir kiruvchi so'rov tekshiriladi:
  - Ruxsat etilgan: `chrome-extension://*`, `https://www.youtube.com`, `http://127.0.0.1`, `http://localhost`.
  - Noma'lum manbalar uchun: `403 Forbidden` qaytariladi.
- **LRU Kesh Tozalash Siyosati (`cleanup_cache_lru`):**
  `cache/audio` papkasi tekshiriladi. Agar umumiy hajm 1.5 GB dan oshsa, eng oxirgi marta foydalanilgan vaqti (`st_atime`) bo'yicha eng eski fayllar avtomatik o'chiriladi. Shuningdek, 14 kundan oshgan eskirgan fayllar va 0 baytli buzilgan fayllar tozalanadi.
- **Windows Proactor Bug Patch:**
  Chrome ulanishni to'satdan uzganda (`TCP RST`) `ConnectionResetError: [WinError 10054]` xatosi bilan server qulamasligi uchun `_call_connection_lost` xavfsiz holatga keltirilgan.
- **Deduplikatsiya:**
  Bir xil video_id va vaqt oynasi uchun bir vaqtda kelgan takroriy so'rovlar bitta `Future` orqali taqsimlanadi.

---

### 4.2. `backend/transcriber.py` — Subtitrlarni Olish va Mazmuniy Yaxlitlash
- **Bosqich 1: Zaxira Zanjiri (Fallback Chain):**
  1. `YouTubeTranscriptApi` orqali rasmiy yoki avtomatik subtitrlarni olish.
  2. Topilmasa, `yt-dlp --write-auto-subs` orqali VTT formatida yuklab olish.
- **Bosqich 2: Fonetik va ASR Tozalash:**
  Nutqni aniqlash xatolari to'g'rilanadi (`throw pick` -> `Anthropic`, `claude fable` -> `Claude Sonnet`, `fable 5` -> `Sonnet 3.5`).
- **Bosqich 3: Mazmuniy Gaplarga Birlashtirish (`clean_and_semantic_group`):**
  Uzuq-yuluq so'zlarni to'liq gaplarga birlashtiradi (`. ? !` belgilari va o'tish so'zlari orqali). Segment davomiyligi minimal `3.5s`, maksimal `12.0s` oralig'ida saqlanadi.

---

### 4.3. `backend/translator.py` — Gibrid Tarjima Tizimi
- **Google Translate Semantik (Standart):** 0.20–0.25 soniyada butun oynani o'zbek tiliga o'giradi. Hech qanday token talab qilinmaydi.
- **OpenRouter AI (Ixtiyoriy):** Prompt orqali JSON massiv talab qilinadi. Fikrlovchi modellar uchun `<think>...</think>` teglari va `User Safety: safe` preambulalari tozalab tashlanadi.
- **Xatolik Ogohlantirishi:** Agar OpenRouter da xatolik yuz bersa, tizim qotib qolmaydi, balki darhol Google Translate ga o'tib, javobda `warnings: ["OpenRouter AI ishlamadi..."]` xabarini qaytaradi.

---

### 4.4. `backend/tts_engine.py` — Neyron Nutq Sintezi
- **Ovozlar:** `uz-UZ-SardorNeural` (Erkak) va `uz-UZ-MadinaNeural` (Ayol). `rate="+7%"` jonli so'zlashuv sur'ati.
- **Dublikat Generatsiya Qulfi (`IN_FLIGHT_TASKS`):**
  Bir vaqtning o'zida bir xil matn va ovoz uchun TTS so'rovi kelsa, ikkinchi so'rov qaytadan generatsiya qilmasdan, birinchisining natijasini kutib oladi. Bu Windows tizimidagi fayl bloklanishi (`WinError 32`) va 0 baytli fayllar paydo bo'lishini butkul yo'qotadi.
- **Asinxron FFmpeg `atempo`:** Audio kadrga nisbatan uzun bo'lsa, `asyncio.to_thread` orqali asinxron ravishda tezlashtiriladi.

---

## 5. Frontend (Chrome Extension Manifest V3) Spetsifikatsiyasi

### 5.1. `background/background.js` — Background Service Worker
- `chrome.commands` tinglovchisi: foydalanuvchi `Alt+U` tugmalarini bosganda faol YouTube tabiga `TOGGLE_DUBBING` xabarini yuboradi.
- Oxirgi 50 ta diagnostika jurnallarini `chrome.storage.local`da xavfsiz saqlaydi.
- Har bir o'rnatishda unikal xavfsizlik tokenini yaratadi.

### 5.2. `content/content.js` — Sinxronizator va Pleyer Nazorati
- **40ms Fast-Sync:** `videoElement.currentTime + 0.08s` vaqtiga qarab audioni o'ynatadi.
- **Takrorlanishni Oldini Olish:** HTML5 audio `ended` hodisasida `audio.paused = true` bo'lishi sababli yuzaga keladigan cheksiz takrorlash xatosi `audio._hasEnded` bayrog'i orqali to'liq bartaraf etilgan. Har bir gap faqat bir marta aytiladi.
- **Xavfsiz Audio To'xtatish:** `audio.src = ""` qilinmaydi, faqat `pause()` va `currentTime = 0`.
- **YouTube SPA Navigatsiyasi:** `yt-navigate-start` da eski audio darhol o'chiriladi, `yt-navigate-finish` da yangi video uchun pleyer avtomatik ulanadi.
- **6 Daqiqalik Siljuvchi Oyna:** Video davomida keyingi 6 daqiqalik qismlar fonda uzluksiz yuklab boriladi.

### 5.3. `popup/` — Foydalanuvchi Interfeysi
- Onlayn/oflayn server indikatori.
- Dublyaj switchi va `Alt+U` yorlig'i ko'rsatgichi.
- Jonli manba nishoni (`[ 🤖 AI: model ]` vs `[ 🌐 Google Translate ]`) va gaplar statistikasi.
- OpenRouter ishlamaganda ko'rinuvchi sariq/qizil ogohlantirish paneli.
- Suxandon ovozi (Sardor / Madina) va mustaqil ovoz balandligi slayderi.
- **Diagnostika Jurnali:** Oxirgi 50 ta xatolik va hodisani ko'rish, bir bosishda nusxalash (Copy) va tozalash (Clear).

---

## 6. Sifat Kafolati (Unit Testlar va CI/CD)

Loyihada to'liq avtomatlashtirilgan testlar tizimi mavjud:
- `tests/test_transcriber.py`: Fonetik tozalash, matn normallashuvi va mazmuniy guruhlash.
- `tests/test_translator.py`: Google Translate va OpenRouter JSON tozalash (think va safety teglari).
- `tests/test_tts.py`: Ovozlar konfiguratsiyasi va bo'sh matn tekshiruvi.
- `tests/test_server.py`: Server status, voices va Origin xavfsizlik tekshiruvi.
- `.github/workflows/ci.yml`: GitHub Actions orqali har bir commit va PR da barcha testlarni avtomatik ishga tushirish.

---

## 7. Bitta Bosishda O'rnatish va Ishga Tushirish

1. **O'rnatish:**
   - Windows da `install.bat` faylini ikki marta bosing (yoki terminalda `python install.py`).
   - Skript virtual muhitni yaratadi, kutubxonalarni o'rnatadi, FFmpeg tekshiruvini o'tkazadi va testlarni yurgizadi.
2. **Serverni Ishga Tushirish:**
   - `run_backend.bat` faylini bosing (`http://127.0.0.1:8000` da ishga tushadi).
3. **Chrome Kengaytmasini Qo'shish:**
   - `chrome://extensions` sahifasida "Developer mode" ni yoqing.
   - "Load unpacked" orqali loyihadagi `extension` papkasini tanlang.
4. **Foydalanish:**
   - YouTube da istalgan videoni oching va pleyerdagi **"UZ"** tugmasini yoki klaviaturada **`Alt+U`** bosing!
