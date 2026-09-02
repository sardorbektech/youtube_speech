# YouTube Uzbek Speaker — To'liq Texnik Arxitektura va Tizim Qo'llanmasi (ABOUT.md)

Ushbu hujjat **YouTube Uzbek Speaker** loyihasining to'liq texnik spetsifikatsiyasi, ichki arxitekturasi, ma'lumotlar oqimi, algoritmlari va barcha yechimlarini o'z ichiga oladi. Ushbu qo'llanma boshqa dasturchi yoki Sun'iy Intellekt (AI) agentiga loyihani noldan 100% qayta yaratish (recreate) imkoniyatini beradigan darajada to'liq va mukammal yozilgan.

---

## 1. Loyihaning Maqsadi va Asosiy Vazifalari

### 1.1. Asosiy Maqsad
YouTube platformasidagi istalgan videoni (ma'ruzalar, darsliklar, podkastlar, kinolar, qo'shiqlar) to'g'ridan-to'g'ri brauzer ichida o'zbek tiliga real-vaqt rejimida (real-time) sinxron tarjima qilish, insoniy va tabiiy neyron ovozda (TTS) dublyaj qilish hamda video vaqtiga millisekund darajasida tenglashtirib eshittirish.

### 1.2. Asosiy Imkoniyatlari
- **Ikki yo'nalishli mustaqil audio (Dual-Track Audio):** YouTube'ning o'z asl ovozi o'chmaydi; o'zbekcha dublyaj qo'shimcha qatlam sifatida ijro etiladi. Foydalanuvchi tarjima ovozi balandligini alohida (0%–100%) sozlashi mumkin.
- **Ultra-tezkor ishga tushish (< 0.8 soniya):** Video ochilishi bilan o'zbekcha ovoz 1 soniyadan kam vaqt ichida boshlanadi.
- **Cheksiz davomiylik (10–20+ soatlik videolar):** Butun videoni birdaniga yuklamasdan, 6 daqiqalik "Sliding Window" (Siljuvchi oyna) orqali xotira va tarmoqni tejab uzluksiz ishlaydi.
- **Gibrid Tarjima Tizimi:**
  - **Standart (Default):** Google Translate (Semantik GTX) — 0.2 soniyada ultra-tezkor, xarajatlarsiz va barqaror.
  - **Ixtiyoriy (AI):** OpenRouter bepul modellari (`openrouter/free`, `gemini-2.0-flash:free`, `llama-3.3-70b`, `deepseek-chat`) — kontekstual va badiiy tarjima. Agar AI ishlamay qolsa, avtomatik ravishda Google Translate ga o'tadi va ekranda aniq ogohlantirish ko'rsatadi.
- **Neyron Ovoz (Microsoft Edge Neural TTS):** O'zbek tili uchun eng ravon va tabiiy `uz-UZ-SardorNeural` (Erkak) va `uz-UZ-MadinaNeural` (Ayol) ovozlari.
- **FFmpeg Dinamik Tezlashtirish (Time-stretching):** O'zbekcha matn inglizcha jumlaga nisbatan uzunroq bo'lsa, audio ohangini (pitch) o'zgartirmasdan `atempo` filtri orqali kadrga moslab tezlashtiradi.
- **YouTube SPA Navigatsiyasiga 100% Mos:** Sahifani yangilamasdan boshqa videoga o'tilganda eski audio darhol to'xtatiladi, yangi video pleyeriga avtomatik qayta ulanadi.

---

## 2. Umumiy Tizim Arxitekturasi

Tizim ikkita asosiy qismdan iborat:
1. **Frontend:** Google Chrome Kengaytmasi (Manifest V3).
2. **Backend:** FastAPI (Python 3.12, Uvicorn) mahalliy serveri (`http://127.0.0.1:8000`).

```
+-----------------------------------------------------------------------------------+
|                            YOUTUBE SAHIFASI (BRAUZER)                             |
|                                                                                   |
|   +------------------------------------+    +---------------------------------+   |
|   |   YouTube HTML5 Video Player       |    |  In-Player "UZ" Boshqaruv Tugmasi|  |
|   |   (video.html5-main-video)         |    +---------------------------------+   |
|   +-----------------+------------------+                     |                    |
|                     | videoElement.currentTime               | Click/Toggle       |
|                     v                                        v                    |
|   +---------------------------------------------------------------------------+   |
|   |               Chrome Extension Content Script (content.js)                |   |
|   |  - 40ms Sinxronizatsiya sikli (checkFastSync)                             |   |
|   |  - Audio Pool va Kesh (HTML5 Audio ob'ektlari)                            |   |
|   |  - Shaffof Subtitr Ko'rsatgich (Glassmorphism Pill)                       |   |
|   |  - SPA Navigatsiya Nazorati (yt-navigate-start / yt-navigate-finish)      |   |
|   +------------------------------------+--------------------------------------+   |
+----------------------------------------|------------------------------------------+
                                         | HTTP REST API (Faqat 127.0.0.1:8000)
                                         v
+-----------------------------------------------------------------------------------+
|                        FASTAPI BACKEND SERVER (server.py)                         |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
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
├── backend/
│   ├── __init__.py                  # Python paket initsializatsiyasi
│   ├── server.py                    # FastAPI server, marshrutlar, streaming, WinError patch
│   ├── transcriber.py               # Subtitrlarni olish, fonetik tozalash, mazmuniy guruhlash
│   ├── translator.py                # Google Translate + OpenRouter AI gibrid tarjimoni
│   └── tts_engine.py                # Edge Neural TTS, FFmpeg atempo, in-flight qulflar
│
├── cache/                           # Avtomatik yaratiluvchi mahalliy keshlar
│   ├── audio/                       # Sintezlangan .mp3 audio fayllar
│   ├── transcripts/                 # Yuklab olingan xom va guruhlangan subtitrlar
│   ├── videos/                      # Video tayyor vaqt shkalalari (timeline .json)
│   └── translations.json            # Tarjima qilingan jumlalar lug'at keshi
│
├── extension/                       # Chrome Kengaytmasi (Manifest V3)
│   ├── manifest.json                # Kengaytma konfiguratsiyasi va ruxsatlar
│   ├── content/
│   │   ├── content.js               # YouTube pleyeriga ulanuvchi asosiy skript (sinxronizator)
│   │   └── content.css              # Subtitr qutisi, pleyer tugmasi va nishonlar stillari
│   ├── popup/
│   │   ├── popup.html               # Sozlamalar oynasi interfeysi
│   │   ├── popup.js                 # Popup logikasi, server tekshiruvi, sozlamalarni saqlash
│   │   └── popup.css                # Zamonaviy qorong'i (dark mode) UI dizayni
│   └── icons/
│       ├── icon16.png
│       ├── icon48.png
│       └── icon128.png
│
├── .env                             # Maxfiy kalitlar (OPENROUTER_API_KEY) — Gitga kirmaydi
├── .env.example                     # Namuna konfiguratsiya fayli
├── .gitignore                       # Git istisnolar (.venv, .env, cache, __pycache__)
├── ABOUT.md                         # Loyihaning to'liq texnik spetsifikatsiyasi (ushbu fayl)
├── README.md                        # Foydalanuvchi uchun tezkor qo'llanma
├── run_backend.bat                  # Backend serverni 127.0.0.1:8000 da ishga tushiruvchi skript
├── generate_icons.py                # Kengaytma piktogrammalarini avtomatik chizuvchi skript
└── test_pipeline.py                 # To'liq tizimni avtomatlashtirilgan tekshirish testi
```

---

## 4. Backend Texnik Tafsilotlari va Spetsifikatsiyasi

### 4.1. `backend/server.py` — API Shlyuzi va Aloqa Markazi
- **Asosiy manzil:** `http://127.0.0.1:8000` (Xavfsizlik va barqarorlik uchun `localhost` yoki tashqi IP ishlatilmaydi).
- **Muhim texnik yechim (Windows Proactor Bug Patch):**
  Windows tizimlarida brauzer (Chrome) audio oqimini to'xtatganda yoki keyingi qismga o'tganda TCP ulanishni to'satdan uzadi (`TCP RST`). Python 3.12 `asyncio` ProactorEventLoop bu uzilishda `ConnectionResetError: [WinError 10054]` xatosini berib qulamasligi uchun server startida quyidagi patch qo'llaniladi:
  ```python
  if sys.platform == "win32":
      from asyncio.proactor_events import _ProactorBasePipeTransport
      _orig_call_connection_lost = _ProactorBasePipeTransport._call_connection_lost

      def _safe_call_connection_lost(self, exc):
          try:
              if getattr(self, "_sock", None) is not None:
                  try:
                      self._sock.shutdown(1)
                  except (OSError, ConnectionResetError, BrokenPipeError):
                      pass
          except Exception:
              pass
          try:
              _orig_call_connection_lost(self, exc)
          except (OSError, ConnectionResetError, BrokenPipeError):
              pass

      _ProactorBasePipeTransport._call_connection_lost = _safe_call_connection_lost
  ```
- **API Marshrutlari:**
  1. `GET /api/status`: Server holati, mavjud ovozlar va AI modellar ro'yxatini qaytaradi.
  2. `GET /api/voices`: `uz-UZ-SardorNeural` va `uz-UZ-MadinaNeural` ro'yxati.
  3. `POST /api/dub`: Dublyaj yaratish so'rovi.
     - **Kiruvchi parametrlar (JSON):**
       - `video_id` (str, majburiy)
       - `voice` (str, default: `"uz-UZ-SardorNeural"`)
       - `current_time` (float, default: `0.0`)
       - `window_seconds` (float, default: `360.0` — 6 daqiqalik oyna)
       - `engine` (str, `"google"` yoki `"openrouter"`)
       - `openrouter_model` (str, default: `"openrouter/free"`)
     - **Chiquvchi javob (JSON):**
       - `success`: boolean
       - `timeline`: segmentlar massivi (`start`, `end`, `duration`, `original_text`, `uzbek_text`, `source`, `model`, `audio_url`)
       - `ai_count`: AI orqali tarjima qilingan gaplar soni
       - `google_count`: Google orqali tarjima qilingan gaplar soni
       - `warnings`: OpenRouter ishlamay qolsa foydalanuvchiga ko'rsatiladigan ogohlantirishlar ro'yxati
  4. `GET /api/audio/{filename}`: Sintezlangan MP3 faylni `Accept-Ranges: bytes` sarlavhasi bilan uzatadi. Agar fayl hali diskka yozib ulgurilmagan bo'lsa, uni real-vaqtda darhol generatsiya qilib beradi.

---

### 4.2. `backend/transcriber.py` — Subtitrlarni Olish va Mazmuniy Yaxlitlash
YouTube'ning xom avto-subtitrlari so'zma-so'z, uzuq-yuluq (masalan, har 1.2 soniyada 2-3 ta so'z) bo'ladi. Ularni to'g'ridan-to'g'ri tarjima qilib bo'lmaydi.
- **Bosqich 1: Yuklab olish:**
  `youtube_transcript_api.YouTubeTranscriptApi` orqali rasmiy yoki avtomatik yaratilgan subtitrlar olinadi. Agar topilmasa, `yt-dlp --write-auto-subs` orqali zaxira usulida yuklanadi.
- **Bosqich 2: Fonetik va ASR Xatolarini Tozalash:**
  Nutqni aniqlash (ASR) xatolarini to'g'rilash lug'ati (`PHONETIC_AND_IDIOM_FIXES`):
  Masalan: `"throw pick"` -> `"Anthropic"`, `"claude fable"` -> `"Claude Sonnet"`, `"fable 5"` -> `"Sonnet 3.5"`, `"scratching our heads"` -> `"puzzled and wondering"`.
- **Bosqich 3: Mazmuniy Gaplarga Birlashtirish Algoritmi (`clean_and_semantic_group`):**
  - Uzluksiz so'zlarni gap chegaralari bo'yicha birlashtiradi.
  - Tugatish belgilari: Nuqta (`.`), so'roq (`?`), undov (`!`).
  - O'tish so'zlari (`TRANSITION_STARTERS`): `"and now"`, `"so let"`, `"in fact"`, `"first"`, `"for example"` kabi so'zlar kelganda, agar avvalgi jumla 3.5 soniyadan oshgan bo'lsa, yangi gap ochiladi.
  - Chegaralar: Har bir segmentning davomiyligi minimal `3.5s`, maksimal `12.0s` oralig'ida muvozanatlanadi.

---

### 4.3. `backend/translator.py` — Gibrid Tarjima Tizimi
- **Google Translate Semantik (Standart Dvijok):**
  - `https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=uz&dt=t` endpointi orqali ishlaydi.
  - Barcha jumlalar bitta partiyada (batch) yuboriladi.
  - **Tezlik:** 50 ta gapni **0.20–0.25 soniyada** to'liq o'zbek tiliga o'giradi. Hech qanday token, hisob yoki kutish talab qilinmaydi.
- **OpenRouter AI (Ixtiyoriy Dvijok):**
  - Foydalanuvchi popupdan modelni tanlaganda ishga tushadi (`openrouter/free`, `google/gemini-2.0-flash:free`, va h.k.).
  - **Prompt Dizayni:**
    LLM ga qat'iy tizim ko'rsatmasi beriladi:
    > "Siz professional kino va hujjatli filmlar dublyaj tarjimonisiz. Berilgan inglizcha subtitrlarni o'zbek tiliga jonli, tabiiy va mazmuniy qilib tarjima qiling. Faqat JSON formatida javob bering."
  - **Javobni Tozalash va Robust Parsing:**
    1. `<think>...</think>` teglari (DeepSeek R1 fikrlash jurnallari) tozalab tashlanadi.
    2. Modellar ba'zan JSON dan oldin qaytaradigan `User Safety: safe` kabi preambula matnlari qirqiladi.
    3. Matn ichidagi birinchi `[` va oxirgi `]` belgilari kesib olinib, `json.loads` orqali o'qiladi.
  - **Avtomatik Zaxira va Ogohlantirish:**
    Agar OpenRouter javob bermasa, xatolik bersa yoki JSON buzilgan bo'lsa, tizim qotib qolmaydi:
    U darhol Google Translate orqali tarjima qiladi va foydalanuvchiga aniq ogohlantirish qaytaradi:
    `"OpenRouter AI ishlamadi: [xato sababi]. Google Translate ga o'tildi."`

---

### 4.4. `backend/tts_engine.py` — Neyron Nutq Sintezi va Audio Barqarorligi
- **Modellar:**
  - `uz-UZ-SardorNeural` (Erkak) — Default.
  - `uz-UZ-MadinaNeural` (Ayol).
  - So'zlashuv sur'atini jonli nutqqa tenglashtirish uchun `rate="+7%"` parametri qo'llaniladi.
- **Kritik Yechim 1: Dublikat Generatsiya Qulfi (`IN_FLIGHT_TASKS`):**
  Bir vaqtning o'zida fon jarayoni va pleyer bitta audio faylga so'rov yuborganda Windows faylni bloklab (`WinError 32`), 0 baytli buzilgan fayllar hosil qilmasligi uchun:
  ```python
  IN_FLIGHT_TASKS: Dict[str, asyncio.Future] = {}
  # Agar ayni paytda generatsiya ketayotgan bo'lsa, ikkinchi so'rov qaytadan boshlamaydi:
  if content_hash in IN_FLIGHT_TASKS:
      return await IN_FLIGHT_TASKS[content_hash]
  ```
- **Kritik Yechim 2: Asinxron FFmpeg Time-Stretching:**
  Agar o'zbekcha audio davomiyligi video kadriga nisbatan 15% dan ko'p cho'zilib ketsa:
  `speed_ratio = raw_duration / target_duration`
  FFmpeg `atempo` filtri orqali tezlashtiriladi (`0.8` dan `1.45` gacha).
  FFmpeg jarayoni FastAPI event loopini to'sib (block) qo'ymasligi uchun `await asyncio.to_thread(_run_ffmpeg_atempo, ...)` orqali alohida tizim oqimida bajariladi.

---

## 5. Frontend (Chrome Extension Manifest V3) Spetsifikatsiyasi

### 5.1. `extension/manifest.json`
- `manifest_version`: 3.
- `host_permissions`:
  - `"https://www.youtube.com/*"`
  - `"http://127.0.0.1:8000/*"` (Hech qanday boshqa manzil kiritilmaydi).
- `content_scripts`: YouTube sahifasida `content.js` va `content.css` avtomatik yuklanadi.

---

### 5.2. `extension/content/content.js` — Sinxronizator va Pleyer Nazorati

#### A. DOM Elementlarini Joylashtirish
1. **Pleyer Boshqaruv Tugmasi ("UZ"):**
   YouTube pleyerining pastki o'ng paneliga (`.ytp-right-controls`) maxsus SVG naushnik belgisi va yashil/kulrang holat indikatori bo'lgan tugma kiritiladi. Tugma bosilganda dublyaj darhol yoqiladi/o'chiriladi.
2. **Shaffof Subtitr Ko'rsatgich (Glassmorphism Floating Box):**
   Video ustida suzuvchi chiroyli panel:
   - Bayroq belgisi: `🇺🇿`
   - Dinamik manba nishoni (Pill):
     - `[ 🤖 AI: openrouter/free ]` (binafsharang pulsatsiyalanuvchi nuqta bilan).
     - `[ 🌐 Google Translate ]` (moviy rangli).
   - O'zbekcha tarjima matni.

#### B. Tezkor Sinxronizatsiya Sikli (`checkFastSync` — har 40 ms)
- Video joriy vaqtini oladi: `syncTime = videoElement.currentTime + 0.08` (80ms oldindan sezish kompensatsiyasi).
- `timeline` massividan `syncTime >= seg.start && syncTime < seg.end` shartiga mos keluvchi segment indeksini topadi.
- **Kritik Xatolik Yechimi (HTML5 Audio Qayta Takrorlanishini Yo'qotish):**
  HTML5 Audio standartiga ko'ra audio ijrosi tugagach, avtomatik tarzda `audio.ended = true` va `audio.paused = true` bo'ladi. Agar faqat `audio.paused` tekshirilsa, audio tugashi bilan har 40 millisekundda `.play()` chaqirilib, bitta gapni cheksiz takrorlayveradi!
  **Tuzatilgan shart:**
  ```javascript
  if (segIndex !== -1) {
    if (segIndex !== activeSegmentIndex) {
      const offset = Math.max(0, currentTime - timeline[segIndex].start);
      playSegment(segIndex, offset);
    } else if (currentAudio && currentAudio.paused && !currentAudio.ended && !currentAudio._hasEnded && !videoElement.paused) {
      // Faqat video pauzadan chiqarilganda va audio hali tugamagan bo'lsagina davom ettirish
      currentAudio.play().catch(() => {});
    }
  }
  ```
- **Xavfsiz Audio To'xtatish:**
  Hech qachon `audio.src = ""` qilinmaydi (bu Windows serverida `WinError 10054` soket uzilishini keltirib chiqaradi). Buning o'rniga:
  `audio.pause(); audio.currentTime = 0; audio._hasEnded = false;`

#### C. YouTube SPA Navigatsiyasi (Video Almashtirish)
YouTube videolari sahifani qayta yuklamasdan o'zgaradi (Single Page Application).
- `window.addEventListener("yt-navigate-start", ...)`:
  Yangi video bosilgan soniyada eski audio o'chiriladi, kesh tozalanadi, so'rovlar bekor qilinadi.
- `window.addEventListener("yt-navigate-finish", ...)`:
  Yangi `<video>` elementi avtomatik topiladi, hodisalar qayta ulanadi, "UZ" tugmasi tiklanadi va yangi video uchun dublyaj 1 soniyada start oladi.
- Qo'shimcha ravishda har 500ms da `getVideoIdFromUrl()` tekshirib turiladi.

#### D. Siljuvchi Oyna (Sliding Window — 10–20 soatlik videolar uchun)
- Standart oyna: 360 soniya (6 daqiqa).
- Agar foydalanuvchi videoning 5-daqiqasiga kelsa (`currentTime >= windowEnd - 60`), tizim fonda avtomatik ravishda keyingi 6 daqiqalik qismni so'rab oladi va ro'yxatga qo'shadi (`isAppend = true`).
- Foydalanuvchi videoni 2 soat oldinga sursa (`onSeeked`), o'sha nuqtadan boshlab yangi 6 daqiqalik oyna ochiladi.

---

### 5.3. `extension/popup/` — Sozlamalar Boshqaruv Paneli
- **Holat Indikatori:** Server onlayn/oflayn ekanligini rangli nuqta orqali ko'rsatadi.
- **Asosiy Switch:** Dublyajni global yoqish/o'chirish.
- **Jonli Tarjima Manbasi Kartasi:** Qaysi model ishlayotgani va videoda nechta gap AI, nechta gap Google Translate orqali tarjima qilingani jonli ko'rsatiladi.
- **Ogohlantirish Qutisi (`#model-warning-box`):** Agar foydalanuvchi tanlagan OpenRouter AI ishlamasa, darhol qizil-sariq fonli aniq xabar chiqadi.
- **Dvijok va Model Tanlash:**
  - Google Translate (Semantik) Standart.
  - OpenRouter Free Router (AI).
  - Gemini 2.0 Flash, Llama 3.3 70B, DeepSeek V3.
  - Boshqa model nomini kiritish maydoni.
- **Ovoz Tanlash:** Sardor (Erkak) yoki Madina (Ayol).
- **Mustaqil Ovoz Balandligi:** 0% dan 100% gacha slayder (YouTube ovoziga tegmaydi).
- **Subtitr Chiqishi:** O'zbekcha subtitr ekranda ko'rinishini yoqish/o'chirish (default: o'chiq).

---

## 6. Texnik Muammolar va Ularning Aniq Yechimlari Arxivi

Loyihani yaratish davomida duch kelingan va muvaffaqiyatli bartaraf etilgan eng murakkab muammolar:

| Muammo | Sababi | Qanday Hal Qilindi |
|---|---|---|
| **`ConnectionResetError: [WinError 10054]`** | Chrome pleyeri audio oqimini to'xtatganda `audio.src = ""` qilingani sababli TCP soket uzilgan. Windows asyncio Proactor buni xato deb hisoblab qulagan. | 1. `_ProactorBasePipeTransport._call_connection_lost` ga xavfsiz patch qo'yildi.<br>2. Frontendda `audio.src = ""` olib tashlanib, faqat `pause()` va `currentTime = 0` ishlatildi. |
| **Bitta gapni qayta-qayta takrorlash** | HTML5 Audio fayl tugagach, `audio.paused = true` bo'lib qoladi. 40ms lik sikl buni "pauza bo'lib qolibdi" deb o'ylab, yana `.play()` chaqirgan. | `audio._hasEnded` bayrog'i kiritildi. Agar audio tugagan bo'lsa (`ended`), u hech qachon qayta boshlanmaydi. |
| **Keshdagi 0 baytli buzilgan MP3 fayllar (`WinError 32`)** | Fon sintezatori va pleyer bir vaqtning o'zida bir xil matn uchun TTS chaqirganda Windows faylni bloklagan. | `IN_FLIGHT_TASKS` asinxron qulfi kiritildi. Bir xil audio uchun faqat bitta jarayon ishlaydi, qolgan so'rovlar o'sha vazifa natijasini kutib oladi. |
| **DeepSeek/OpenRouter `<think>` teglari va xavfsizlik matnlari** | Yangi fikrlovchi modellar JSON dan oldin `<think>...</think>` yoki `User Safety: safe` so'zlarini qaytargan. | Maxsus regex tozalagich va birinchi `[` hamda oxirgi `]` oralig'idagi JSON massivni ajratib oluvchi xavfsiz parser yozildi. |
| **Boshqa videoga o'tganda audiolarning bir-biriga qo'shilib ketishi** | YouTube sahifani to'liq yangilamaydi (SPA). Eski video audiosi orqa fonda yangrashda davom etgan. | `yt-navigate-start` hodisasida darhol barcha ijroni to'xtatuvchi `resetAudioState()` va yangi video uchun ID tekshiruvchi kuzatuvchi kiritildi. |
| **Inglizcha so'zlarning o'zbekcha gapga aylanmay qolishi** | Qo'shiqlar yoki tezkor videolarda keshdan topilmagan gaplar asl holida qolib ketgan edi. | Har bir segment 100% o'zbek tiliga tarjima qilingani tekshiriladigan va bo'sh qolmasligini kafolatlovchi qat'iy tekshiruv o'rnatildi. |

---

## 7. Loyihani Noldan Ishga Tushirish Qo'llanmasi

Ushbu loyihani yangi kompyuterda yoki toza muhitda ishga tushirish qadamlari:

### 7.1. Tizim Talablari
- **Operatsion tizim:** Windows 10/11, macOS yoki Linux.
- **Python:** Versiya `3.10`, `3.11` yoki `3.12`.
- **FFmpeg va FFprobe:** Tizim PATH muhitiga qo'shilgan bo'lishi shart (`ffmpeg -version` orqali tekshiriladi).
- **Brauzer:** Google Chrome, Brave yoki Microsoft Edge.

### 7.2. O'rnatish Qadamlari

1. **Virtual Muhitni Yaratish va Faollashtirish:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Yoki CMD:
   .venv\Scripts\activate.bat
   ```

2. **Kerakli Kutubxonalarni O'rnatish:**
   ```bash
   pip install fastapi uvicorn edge-tts youtube-transcript-api yt-dlp python-dotenv requests starlette httpx
   ```

3. **Konfiguratsiya Faylini Sozlash (`.env`):**
   Loyiha ildizida `.env` faylini yarating:
   ```env
   # OpenRouter API kaliti (ixtiyoriy, openrouter.ai/keys)
   # Agar kiritilmasa ham tizim Google Translate orqali 100% bepul ishlayveradi!
   OPENROUTER_API_KEY=sk-or-v1-sizning_kalitingiz
   ```

4. **Kengaytma Piktogrammalarini Yaratish (Agar mavjud bo'lmasa):**
   ```bash
   python generate_icons.py
   ```

5. **Avtomatlashtirilgan Testni Ishga Tushirish:**
   Barcha komponentlar (subtitr, tarjima, ovozlashtirish, kesh) to'g'ri ulanganini tekshirish:
   ```bash
   python test_pipeline.py
   ```
   Kutilayotgan natija: `[OK] Barcha testlar 100% muvaffaqiyatli yakunlandi!`

6. **Backend Serverni Ishga Tushirish:**
   ```bash
   run_backend.bat
   # Yoki qo'lda:
   python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000
   ```

7. **Chrome Brauzeriga Kengaytmani O'rnatish:**
   - Chrome brauzerini oching va manzil qatoriga `chrome://extensions` deb yozing.
   - Yuqori o'ng burchakdagi **"Developer mode" (Dasturchi rejimi)** ni yoqing.
   - Chap tomondagi **"Load unpacked" (Paketdan chiqarilganini yuklash)** tugmasini bosing.
   - Loyiha ichidagi `extension` papkasini tanlang.

8. **YouTube da Foydalanish:**
   - YouTube'da istalgan inglizcha (yoki boshqa tildagi) videoni oching.
   - Pleyerning pastki o'ng qismidagi **"UZ"** tugmasini bosing yoki kengaytma belgisini ochib, dublyajni yoqing.
   - 0.8 soniyada video tabiiy o'zbek ovozida yangrashni boshlaydi!

---

## 8. Xulosa
Ushbu hujjatdagi ko'rsatmalar, kod parchalari va arxitektura tamoyillari orqali har qanday AI modeli yoki dasturchi loyihani birorta funksiyasini yo'qotmasdan aynan o'zidek qayta yozib chiqa oladi.
