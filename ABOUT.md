# YouTube Uzbek Speaker — Töliq Texnik Arxitektura va Işonçli Mahsulot Spetsifikatsiyasi (ABOUT.md)

Uşbu hujjat **YouTube Uzbek Speaker** loyihasining töliq texnik arxitekturasi, ma'lumotlar oqimi, xavfsizlik protokollari, podkastlar uçun suxandonlarni ajratiş algoritmlari, gibrid sun'iy intellekt tarjima tizimlari va barça amaliy yeçimlarini öz içiga oladi. Uşbu qöllanma boşqa dasturçi yoki Sun'iy Intellekt (AI) agentiga loyihani noldan 100% qayta yaratiş (recreate), kengaytiriş va qöllab-quvvatlaş imkoniyatini beradi.

---

## 1. Loyihaning Maqsadi va Asosiy Imkoniyatlari

### 1.1. Asosiy Maqsad
YouTube platformasidagi istalgan videoni (ma'ruzalar, intervyular, podkastlar, hujjatli filmlar, IT-darsliklar va köngiloçar kontentlar) töğridan-töğri brauzer içida özbek, qoraqalpoq, rus yoki ingliz tillariga real-vaqt rejimida (real-time) sinxron tarjima qiliş, insoniy neyron ovozda (TTS) dublyaj qiliş hamda video kadrlariga millisekund darajasida moslaştirib eşittiriş.

### 1.2. Asosiy Imkoniyatlari
- **Köp Tilli Dublyaj (Multilingual Target Support):**
  - 🇺🇿 **Özbekça (`uz`)**: `uz-UZ-SardorNeural` (Erkak), `uz-UZ-MadinaNeural` (Ayol).
  - 🇺🇿 **Qoraqalpoqça (`kaa`)**: Qoraqalpoq tili uçun maxsus moslaştirilgan ovoz va tarjima.
  - 🇷🇺 **Rusça (`ru`)**: Avto — `en-US-BrianMultilingualNeural` (Erkak), `en-US-EmmaMultilingualNeural` (Ayol); qölda — `ru-RU-DmitryNeural`, `ru-RU-SvetlanaNeural` (ulanişlari tez-tez jim uziladi).
  - 🇬🇧 **Inglizça (`en`)**: `en-US-GuyNeural` (Erkak), `en-US-JennyNeural` (Ayol).
- **Podcast va Köp Ovozli Suhbatlarni Töğri Ajratiş (Multi-Speaker Dialogue Separation):**
  - Podkast va intervyularda YouTube subtitrlaridagi suxandon almaşiş belgilari (`>>`, `— `, `- [Katta harf]`, `Speaker 1:`, `Host:`, `Guest:`) saqlanadi va yangi suxandon çegarasi sifatida aniqlanadi.
  - Bitta subtitr qatori içida bir neçta odam gapirsa (`split_multi_speaker_snippets`), ular har bir suxandon uçun mustaqil vaqt oraliği bilan bölib çiqiladi.
  - Savoldan söng töxtaliş (`ends_with_q and gap >= 0.18s`) bölsa, javob beruvçi odam uçun yangi segment oçiladi. Odamlarning gaplari bir-birinikiga çalkaşib ketmaydi.
  - Podkastlarda gap davomiyligi 6.0 soniyadan oşmasligi ta'minlanadi (kadr almaşuvlariga moslaşadi).
- **Uzluksiz Dublyaj va Sözlarni Boşidan Yeyilmasligi (Zero-Gap Continuous Dubbing):**
  - Taymline kelişi bilanoq dastlabki 4 ta audio segment (`0, 1, 2, 3`) darhol fonda keşlanadi.
  - Ijro davomida doimiy ravişda oldindagi 3 ta segment avans tariqasida yuklab boriladi (`preloadUpcoming`).
  - `playSegment` da sözlarni boşidan yutib yuboruvçi `seekOffset` xatosi yöqotilgan: har bir gap 0-sekunddan toza va jarangdor boşlanadi.
  - Suxandon almaşinuvida avvalgi audio dumi `<= 0.35s` qolgan bölsa, keyingi suxandon öz vaqtida, heç qanday töxtalişsiz gap boşlaydi.
- **Takrorlanişlarga Qarşi Kuçli Deduplikatsiya (Anti-Stuttering & De-duplication):**
  - Ketma-ket bir xil subtitrlarni qayta aytişni töliq bloklaş (`playedSegmentKeys`).
  - Rolling window (siljuvçi qatorlar) takrorlarini tozalaş.
  - Gap içidagi duduqlanişlar (masalan, 'biz biz bugun') va söz takrorlarini avtomatik tozalaş (`clean_repeated_phrases`).
  - **Tail-to-head overlap trimming:** Yangi gapning boşlanişi avvalgi gapning oxirgi sözlarini takrorlasa, keş va taymline darajasida avtomatik kesib taşlanadi.
- **Gibrid va Köp Poğonali Tarjima Tizimi:**
  - **OpenAI LLM AI (`gpt-5.6-luna`, `gpt-4o`, `gpt-4o-mini`):** Rasmiy OpenAI API kaliti (`OPENAI_API_KEY`) orqali töğridan-töğri integratsiya. Standart GPT modeli sifatida `gpt-5.6-luna` tanlangan. Tarjima modeli özgartirilişi bilan pleyerning veb dizayni, suzuvçi nişoni va dublyaj oynasi bir zumda sinxronlaşadi.
  - **Google Translate (Semantik GTX + translate.google.com/m fallback):** 0.2 soniyada ultra-tezkor, xarajatlarsiz va 100% barqaror.
  - **Lokal Hugging Face AI (`OvozifyLabs/nllb-200-uz-en-v1`):** Mahalliy kompyuterda oflayn, token va internet talab qilmasdan işlaydigan neyron model.
  - **Google Gemini (`gemini-3.1-flash-lite`, `gemini-3.5-flash`):** bepul tarifli `GEMINI_API_KEY` bilan.
  - **OpenRouter:** `anthropic/claude-haiku-5.5`, `openrouter/free` va qölda yozilgan istalgan model.
  - **Qat'iy Tanlangan Model (Zero-Google Stealth Fallback):** Foydalanuvçi qaysi tarjima modelini tanlasa, faqat ösha model olinadi. Boşlanğiç oynada ham, keyingilarida ham Google Translate ga yaşirin ötiş yoki fallback butunlay yöq qilingan. Agar kalit topilmasa yoki API xato bersa, tuşunarli xabar çiqariladi.
  - **Video Kontekstini Tuşuniş:** YouTube video nomi (`video_title`) AI promptiga uzatilib, AI qaysi mavzuda gap ketayotganini bilib tarjima qiladi.
  - **Edge TTS Fonetik Moslaştiruvçisi:** AI tarjimani şunçaki yozmasdan, Edge TTS töğri öqişi uçun `oʻ` va `gʻ` harflari, sonlar va sanalarni söz bilan, ilmiy atamalarni tuşunarli qilib yozadi.
  - **Uzluksiz Continuous AI Worker:** Tanlangan AI orqali butun video partiyalarda uzluksiz tarjima qilib çiqiladi.
- **Soddalaştirilgan Video Pleyer HUD (Ekranni Toza Saqlaş):**
  - Pleyerning yuqori çap burçagidagi körsatkiç faqat video boşida yoki yuklanayotganda `⏳ Dublyaj tayyorlanmoqda...` deb çiqadi.
  - Tayyor bölgaç, `✅ Dublyaj tayyor` deb 2.5 soniya körinadi va **butunlay yaşirinadi**.
  - Video davomida ekranda xalaqit beruvçi bildirişnomalar çiqmaydi. Töliq jonli monitoring esa kengaytma Popup oynasida körinadi.
- **Fondagi YouTube Pleyeri va Fon Jarayonlari (Background Keepalive):**
  - Boşqa dasturga ötilganda yoki brauzer minimallaştirilganda ham audio sinxronizatsiyasi töxtab qolmaydi.
- **Ikki Yönalişli Mustaqil Ovoz (Dual-Track Audio):**
  - YouTube'ning asl ovozi öçmaydi; dublyaj alohida öynaladi va foydalanuvçi tarjima balandligini (0%–100%) sozlaşi mumkin.
- **Tezkor Klaviatura Buyruği (`Alt+U`):**
  - Kengaytma popupini oçmasdan, YouTube sahifasining özida `Alt+U` orqali dublyajni yoqish/to'xtatish.
- **Avtomatik LRU Keş Tozalaş (1.5 GB limit):**
  - Disk tölib ketişini oldini oluvçi Least-Recently-Used tozalaş mexanizmi.

---

## 2. Umumiy Tizim Arxitekturasi

Tizim ikkita asosiy qismdan iborat:
1. **Frontend:** Google Chrome Kengaytmasi (Manifest V3: Content Script + Background Service Worker + Popup UI).
2. **Backend:** FastAPI (Python 3.12, Uvicorn) mahalliy serveri (`http://127.0.0.1:8000`).

```
+-----------------------------------------------------------------------------------------+
|                               YOUTUBE SAHIFASI (BRAUZER)                                |
|                                                                                         |
|   +------------------------------------+          +---------------------------------+   |
|   |   YouTube HTML5 Video Player       |          |  In-Player 'UZ' Boshqaruv Tugmasi|  |
|   |   (video.html5-main-video)         |          |  va Alt+U Klaviatura Yorlig'i   |   |
|   +-----------------+------------------+          +----------------+----------------+   |
|                     | videoElement.currentTime                     |                    |
|                     v                                              v                    |
|   +---------------------------------------------------------------------------------+   |
|   |                  Chrome Extension Content Script (content.js)                   |   |
|   |  - 40ms Sinxronizatsiya sikli (checkFastSync)                                   |   |
|   |  - Avans Preloading (0..3 segmentlar darhol, keyingilar +3 oldindan)            |   |
|   |  - Suxandon almashuvini ta'minlovchi Smooth Handoff (remainSecs <= 0.35s)       |   |
|   |  - HTML5 Audio Pool & Zero-Gap Player (0-sekunddan toza ijro)                   |   |
|   |  - Minimal HUD: Yuklanishda 'Tayyorlanmoqda', so'ng 2.5s 'Tayyor' va yashirinish |   |
|   |  - Fondagi ijro (Background keepalive) & SPA navigatsiya nazorati               |   |
|   +------------------------+--------------------------------------------------------+   |
|                            ^                                                            |
|                            | chrome.runtime.sendMessage / onMessage                     |
|                            v                                                            |
|   +---------------------------------------------------------------------------------+   |
|   |               Background Service Worker (background.js - MV3)                   |   |
|   |  - chrome.commands (Alt+U) global tinglovchisi                                  |   |
|   |  - Diagnostika jurnali (Oxirgi 50 ta voqea buferi)                              |   |
|   +------------------------+--------------------------------------------------------+   |
+----------------------------|------------------------------------------------------------+
                             | HTTP REST API (Faqat 127.0.0.1:8000, Origin Himoyalangan)
                             v
+-----------------------------------------------------------------------------------------+
|                           FASTAPI BACKEND SERVER (server.py)                            |
|                                                                                         |
|  +-----------------------------------------------------------------------------------+  |
|  | [0] SECURITY & LRU CACHE CLEANUP                                                  |  |
|  |     Origin Middleware (CSRF / DNS rebinding himoyasi) + 1.5GB LRU kesh tozalash   |  |
|  +-----------------------------------------+-----------------------------------------+  |
|                                            |                                            |
|  +-----------------------------------------+-----------------------------------------+  |
|  | [1] TRANSCRIBER (transcriber.py)                                                  |  |
|  |     YouTubeTranscriptApi / yt-dlp -> Podkast suxandon ajratish (>>, - , Q&A)     |  |
|  |     Deduplikatsiya (Rolling window, stutters, tail-to-head overlap trimming)     |  |
|  +-----------------------------------------+-----------------------------------------+  |
|                                            | window_segments (max_window hisoblangan)   |
|                                            v                                            |
|  +-----------------------------------------------------------------------------------+  |
|  | [2] TRANSLATOR (translator.py)                                                    |  |
|  |     - Google GTX (0.2s) / translate.google.com/m fallback                         |  |
|  |     - Lokal Hugging Face (OvozifyLabs/nllb-200-uz-en-v1) - Thread-Safe Lock       |  |
|  |     - OpenRouter AI (Video sarlavhasi inyeksiyasi, Edge TTS fonetikasi, JSON ID)  |  |
|  |     Kesh: cache/translations.json                                                 |  |
|  +-----------------------------------------+-----------------------------------------+  |
|                                            | translated_segments                        |
|                                            v                                            |
|  +-----------------------------------------------------------------------------------+  |
|  | [3] TTS ENGINE (tts_engine.py)                                                    |  |
|  |     - Microsoft Edge Neural TTS (uz, kaa, ru, en)                                 |  |
|  |     - O'zbek tili normalizatori (uzbek_normalizer.py)                             |  |
|  |     - Edge rate (ko'pi bilan +20%), chetdagi sukunatni qirqish                   |  |
|  |     - IN_FLIGHT_TASKS qulfi (WinError 32 ga qarshi) + TTS_QUEUE Worker            |  |
|  |     Kesh: cache/audio/{hash}.mp3                                                  |  |
|  +-----------------------------------------+-----------------------------------------+  |
|                                            | timeline + audio_urls                      |
|                                            v                                            |
|  +-----------------------------------------------------------------------------------+  |
|  | [4] STREAMING & ON-DEMAND CACHE API                                               |  |
|  |     GET /api/audio/{filename} -> 206 Partial Content (Accept-Ranges)              |  |
|  |     Proactor EventLoop [WinError 10054] patch                                     |  |
|  +-----------------------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------------------+
```

---

## 3. Fayl va Papkalar Strukturasi

```
YouTube Speaker/
│
├── .agents/
│   └── rules                        # Loyiha qoidalari (aldovsiz kod, faqat .venv)
│
├── .github/
│   └── workflows/
│       └── ci.yml                   # GitHub Actions CI/CD avtomatik test pipeline
│
├── backend/
│   ├── __init__.py                  # Python paket initsializatsiyasi
│   ├── server.py                    # FastAPI server, Origin himoyasi, LRU kesh, TTS navbati
│   ├── transcriber.py               # Subtitrlar, podkast suxandon ajratish, deduplikatsiya
│   ├── translator.py                # Google, lokal Hugging Face, keş va vositalarni boşqariş
│   ├── translation_engines.py       # Tarjima vositalari röyxati va tanlovi
│   ├── chat_translation.py          # Gemini, OpenAI, OpenRouter uçun umumiy kod
│   ├── emotive/                     # Inglizça ovoz, uç daraja
│   ├── tts_engine.py                # Edge Neural TTS, SpeechStyle, in-flight qulflar
│   └── uzbek_normalizer.py          # O'zbek tili fonetikasi, sonlar va takrorlarni tozalovchi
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
│   │   ├── local_voice.js           # Inglizça ovoz holatini kuzatuvçi
│   │   ├── voice_dialog.js          # Edge'ga ötiş ruxsati oynasi
│   │   └── content.css              # Subtitr qutisi, pleyer tugmasi, ixcham HUD stillari
│   ├── popup/
│   │   ├── popup.html               # Sozlamalar, til tanlash, jonli kartalar interfeysi
│   │   ├── popup_model.js           # Holat matnlari va model nomini ajratiş (DOM'siz)
│   │   ├── popup.js                 # 700ms jonli polling, server tekshiruvi, diagnostika
│   │   └── popup.css                # Yoruğ va qorong'i mavzuli dizayn
│   └── icons/
│       ├── icon16.png
│       ├── icon48.png
│       └── icon128.png
│
├── models/                          # Mahalliy neyron modellar papkasi
│   └── OvozifyLabs/                 # NLLB-200 o'zbekcha tarjima modeli
│
├── tests/                           # Modulli unit testlar to'plami
│   ├── __init__.py
│   ├── test_transcriber.py          # Podkast suxandon ajratish, normalizatsiya va deduplikatsiya
│   ├── test_translator.py           # Google, HF, OpenRouter, kontekst va JSON tartib testlari
│   ├── test_tts.py                  # TTS ovozlar, Edge normalizatori va takror tozalash
│   └── test_server.py               # Server endpointlari, video sarlavhasi va Origin xavfsizligi
│
├── .env                             # Maxfiy kalitlar (OPENROUTER_API_KEY) — Gitga kirmaydi
├── .env.example                     # Namuna konfiguratsiya fayli
├── .gitignore                       # Git istisnolar (.venv, .env, cache, __pycache__, models)
├── ABOUT.md                         # Loyihaning to'liq texnik spetsifikatsiyasi (ushbu fayl)
├── README.md                        # Foydalanuvchi uchun tezkor qo'llanma
├── requirements.txt                 # Barcha Python bog'liqliklari
├── install.py                       # Bitta bosishda to'liq avtomatik o'rnatuvchi skript
├── install.bat                      # Windows uchun ikki marta bosishda ishga tushiruvchi
├── run_backend.bat                  # Backend serverni 127.0.0.1:8000 da ishga tushiruvchi skript
├── generate_icons.py                # Kengaytma piktogrammalarini avtomatik chizuvchi skript
└── test_pipeline.py                 # To'liq integratsion tekshirish skripti
```

---

## 4. Backend Modullari Texnik Spetsifikatsiyasi

### 4.1. `backend/server.py` — API Şlyuzi, Xavfsizlik va Keş Menejeri
- **Asosiy manzil:** `http://127.0.0.1:8000`.
- **Origin & CSRF Himoyasi (`SecurityOriginMiddleware`):**
  Zararli saytlar orqali foydalanuvçining lokal tarmoğiga uyuştiriladigan localhost CSRF yoki DNS rebinding hujumlarini bartaraf etiş uçun har bir kiruvçi sörov tekşiriladi:
  - Ruxsat etilgan: `chrome-extension://*`, `https://www.youtube.com`, `https://m.youtube.com`, `https://music.youtube.com`, `http://127.0.0.1`, `http://localhost`.
  - Noma'lum manbalar uçun: `403 Forbidden` qaytariladi.
  - Chrome Private Network Access (PNA) va CORS Preflight (OPTIONS) töliq qöllab-quvvatlanadi.
  - Range sörovlari va mijoz aloqani uzganda (seeking) Starlette `RuntimeError` bermasligi uçun sof ASGI middleware qöllanilgan.
- **LRU Keş Tozalaş Siyosati (`cleanup_cache_lru`):**
  `cache/audio` papkasi tekşiriladi. Agar umumiy hajm 1.5 GB dan oşsa, eng oxirgi marta foydalanilgan vaqti (`st_atime`) böyiça eng eski fayllar avtomatik öçiriladi. 14 kundan oşgan yoki 0 baytli fayllar tozalanadi.
- **Windows Proactor Bug Patch:**
  Chrome ulanişni tösatdan uzganda (`TCP RST`) `ConnectionResetError: [WinError 10054]` xatosi bilan server qulamasligi uçun `_call_connection_lost` xavfsiz holatga keltirilgan.
- **TTS Navbati va Mustaqil Işçi (`TTS_QUEUE` & `tts_queue_worker`):**
  Segmentlar tarjima qilingaç, ularning audiosi fonda ketma-ket generatsiya qilinadi. Brauzer söraganda audio allaqaçon tayyor turadi.
- **Uzluksiz Continuous AI Worker (`background_continuous_ai_worker`):**
  OpenRouter yoki Mahalliy HF tanlanganda, dastlabki 5 ta gap tezkor generatsiya qilinib 2-3 soniyada AI ga ötiladi, qolgan barça gaplar fonda 6-8 tadan partiyalarda uzluksiz tarjima qilinadi. Natijada video davomida Google Translate ga qaytiş bölmaydi.
- **Audio Matn Xaritasi (`record_audio_text`):**
  Keşda bölmagan audio fayl söralsa, 404 beriş örniga on-demand (joyida) sintez qilib uzatadi.

---

### 4.2. `backend/transcriber.py` — Subtitrlarni Oliş, Podkast Suxandon Ajratiş va Deduplikatsiya
- **1-Bosqiç: Zaxira Zanjiri (Fallback Chain):**
  1. `YouTubeTranscriptApi` orqali rasmiy yoki avtomatik subtitrlarni oliş.
  2. Topilmasa, `yt-dlp --write-auto-subs` orqali VTT formatida yuklab oliş.
- **2-Bosqiç: Podkast va Köp Ovozli Suhbatlarni Ajratiş:**
  - Subtitrlardagi suxandon almaşiş teglari (`>>`, `— `, `- [Katta harf]`, `Speaker \d+:`, `Host:`, `Guest:`) aniqlanadi.
  - `split_multi_speaker_snippets`: Bitta subtitr içida ikki kişi gapirsa (masalan, `">> How are you? >> Good."`), ularning matni alohida ajratilib, belgi uzunligiga qarab vaqt oraliqlari taqsimlanadi.
  - `strip_speaker_markers`: Matn TTS ga yuborilişidan oldin `>>` va tire kabi belgilar tozalanadi (Edge TTS ularni öqib yubormaydi).
  - Savol-javob töxtalişi (`ends_with_q and gap >= 0.18s`) paydo bölganda yangi suxandon uçun darhol yangi segment oçiladi.
  - Podkastlarda maksimal gap davomiyligi 6.0s bilan çeklanadi (kadrlar kesilişiga mos keladi).
- **3-Bosqiç: Mazmuniy Yaxlitlaş (`clean_and_semantic_group`):**
  - Uzuq-yuluq sözlarni töliq gaplarga birlaştiradi (`. ? !` belgilari va ötiş sözlari orqali).
  - Har bir segment uçun `max_window = round(dur + pause_after, 2)` aniq hisoblanadi.
- **4-Bosqiç: 4 Qavatli Deduplikatsiya:**
  1. `deduplicate_identical_consecutive_snippets`: Ketma-ket kelgan bir xil subtitrlarni öçiriş.
  2. `deduplicate_rolling_window_captions`: YouTube'ning siljuvçi va takrorlanuvçi avtomatik subtitrlarini tekislaş.
  3. `deduplicate_internal_stutters`: Gap içidagi söz takrorlarini tozalaş.
  4. `tail_to_head_overlap_trimming`: Yangi gapning boşlanişi avvalgi gapning oxirgi sözlarini takrorlasa (1..4 söz), avtomatik qirqib taşlaş.

---

### 4.3. `backend/translator.py` — Gibrid va Köp Poğonali Tarjima Tizimi
- **1. Vosita tanlaş (`translation_engines.py`):** `resolve_engine(engine, model)` popup tanlovini `gemini`, `openai`, `openrouter`, `huggingface` yoki `google` ga aylantiradi. `CHAT_PROVIDERS` da har bir xizmatning manzili, `.env` kaliti va standart modeli turadi.
- **2. Chat modellari (`chat_translation.py`):** Gemini, OpenAI va OpenRouter bitta umumiy kod orqali işlaydi.
  - Ketma-ket gaplar, video nomi va har gapning belgi limiti bitta sörovda yuboriladi; javob `[{"id": 0, "tr": "..."}]` şaklida. Model taşlab ketgan gaplar qayta söraladi.
  - 429 va 5xx da qayta uriniladi, jami 38 soniyadan oşmaydi (kengaytma 45 soniya kutadi). 401, 402, 404 da darhol tuşunarli sabab qaytadi.
  - Standart modellar: `gemini-3.1-flash-lite` (bepul tarif), `gpt-5.6-luna`, `anthropic/claude-haiku-5.5` (OpenRouter, pullik).
- **3. Google Translate Semantik (Standart):**
  - 0.20–0.25 soniyada butun oynani tanlangan tilga (uz, kaa, ru, en) ögiradi.
  - Agar GTX endpointi vaqtinça 429 xatolik bersa, avtomatik ravişda `translate.google.com/m` zaxirasiga ötadi (100% kafolatlangan barqarorlik).
- **4. Mahalliy Hugging Face Modeli (`OvozifyLabs/nllb-200-uz-en-v1`):**
  - Model `models/OvozifyLabs/...` dan yuklanadi (2.5 GB, `python scripts/download_models.py --translation OvozifyLabs/nllb-200-uz-en-v1`). Yuklanmagan bölsa, şu buyruq xabarda körsatiladi.
  - Heç qanday taşqi internet yoki token talab qilmaydi.
  - `HF_TRANSLATION_LOCK` (Thread-Safety Lock) orqali parallel çaqiruvlarda xotira buzilişidan himoyalangan.
- **5. Qat'iy Model Tanlovi (Zero-Google Stealth Fallback):**
  - Foydalanuvçi qaysi tarjima modelini tanlasa (OpenAI, OpenRouter, HF), tizim dastlabki daqiqalarda ham, fonda ham faqat şu modeldan foydalanadi.
  - Ilgari mavjud bölgan "dastlabki 45s Google Translate orqali boşlaş" butunlay olib taşlangan.
  - API kaliti bölmasa yoki xatolik bersa, Google Translate ga ötmaydi va asl matnni tarjima örnida öqimaydi: sababi pleyerda va popup'da körsatiladi.
  - Model almaştirilsa, eski modelning fondagi işi töxtaydi va natijasi işlatilmaydi.
- **6. Taşqi API-larni Tejamkor Boşqariş (Zero-Redundant & Deduplication):**
  - **Bir Xil Tillar Uçun Töğridan-Töğri Ötiş (`are_same_languages`)**: Subtitr tili va maqsadli til bir xil bölsa (`en` ➔ `en`, `ru` ➔ `ru`, `uz` ➔ `uz`), Google Translate, OpenAI, OpenRouter va HF API-lari **100% çetlab ötiladi** (0 ta HTTP çaqiruv).
  - **In-Batch Deduplication**: Bir vaqt oynasida takroriy gaplar ("Thank you.", "Okay.") faqat 1 marta tarjima API ga uzatiladi va natijalar xaritalanadi.
  - **Belgi va Musiqa Ramzlarini Ötkaziş**: `[Music]`, `♪`, raqamlar va tiniş belgilari tarjimaga yuborilmaydi.
- **7. Maxsus Neyron Modellari (`tahrirchi/dilmash` va `nllb-200`):**
  - Özbek, Qoraqalpoq, Rus va Ingliz tillari uçun Dilmaş neyron korpusi qöllab-quvvatlanadi (`kaa_Latn`, `uzn_Latn`, `rus_Cyrl`, `eng_Latn`).

---

### 4.4. `backend/logger.py` — Strukturalangan Markaziy Logging Moduli
- Global GEMINI.md Qoida 12 talablariga töliq mos keladi.
- Standart `logging.Formatter` orqali sana, vaqt, log darajasi (`DEBUG`, `INFO`, `WARNING`, `ERROR`) va submodul nomi bilan xabarlar yoziladi.
- Maxfiy kalitlar va tokenlar loglarga aslo tuşmaydi.
- `except: pass` kabi xatoliklarni yutiş örniga, barça taşqi çaqiruvlar `logger.debug` yoki `logger.warning` orqali qayd etiladi.

---

### 4.4. `backend/tts_engine.py` — Neyron Nutq Sintezi va FFmpeg Tezlaştiriş
- **Köp Tilli Ovozlar:**
  - `uz`: `uz-UZ-SardorNeural`, `uz-UZ-MadinaNeural`.
  - `ru`: `en-US-BrianMultilingualNeural`, `en-US-EmmaMultilingualNeural` (Avto), `ru-RU-DmitryNeural`, `ru-RU-SvetlanaNeural`.
  - `en`: `en-US-GuyNeural`, `en-US-JennyNeural`.
- **Dublikat Generatsiya Qulfi (`IN_FLIGHT_TASKS`):**
  Bir vaqtda bir xil matn va ovoz uçun TTS sörovi kelsa, ikkinçi sörov qayta sintez qilmasdan birinçisining natijasini kutib oladi. Bu Windows tizimidagi fayl bloklanişi (`WinError 32`) va 0 baytli fayllarni yöqotadi.
- **`SpeechStyle` (`speech_style.py`):** `voice`, `rate`, `pitch`, `volume`; keş kalitining bir qismi. `fit_to_window` gapni oynaga siğdiriş uçun faqat Edge `rate` ini oşiradi (köpi bilan +20%). `atempo` işlatilmaydi.
- **Jim ulaniş:** 5 s audio kelmasa ulaniş yangilanadi (5 martagaça), bir vaqtda 4 ta gap sintezlanadi.
- **Sukunatni qirqiş:** Edge klipining boşi va oxiridagi sukunat olib taşlanadi.
- **Xato holati:** şu ovozda 3 marta uriniladi, keyin aniq xato. Boşqa ovozga ötilmaydi. `edge-tts` 7.4.2 dan eski bölsa Microsoft HTTP 403 qaytaradi.

### 4.4.1. Gapiruvçilar, ohang va nutqni taniş (hammasi lokal, CPU, kalitsiz)
- **`sentence_builder.py`:** subtitr qatorlari sözlarga yoyilib, töliq gaplarga (köpi bilan 10 s) qayta yiğiladi. Tarjima va ovoz faqat şu gaplar bilan işlaydi.
- **`diarization/`:** audio töliq yuklanmaydi: `yt-dlp` manzilni aniqlaydi (12 s da javob bölmasa, parallel yana söraladi), `remote_audio.py` esa faylni 512 KB böliklab, qayta urinib öqiydi va PyAV bilan oçadi: YouTube uzun ulanişni uzadi. Bitta oqimdan suxandon, fon va nutq taniş xizmatlari birga foydalanadi; u ham ötmasa, fayl yuklanadi. Tarmoq xatosidan keyin tahlil va fon tayyorlaş qayta boşlanadi. Böliklar körilayotgan joydan boşlab, 30 daqiqagaça oldinga tahlil qilinadi: pyannote segmentation 3.0 + CAM++ zh-en (3D-Speaker), `sherpa-onnx`, klaster çegarasi 0.5. Böliklararo bir odam ovoz izi kosinusi bilan taniladi: >= 0.38, 3 s dan qisqa nutqda >= 0.30. Jins F0 dan emas (baqirgan erkak ham 200–300 Hz), alohida ECAPA-TDNN modelidan (`gender.py`, MIT) olinadi: baho nutq uzunligi böyiça örtaçalanadi, > 0.5 ayol; 20 s nutqdan keyin faqat aniq dalil bilan özgaradi. Natija `cache/speakers/v3/<video_id>.json`.
- **Alohida jarayon (`worker.py`):** sherpa-onnx GIL'ni uşlaydi, şuning uçun server jarayonida işlatilmaydi.
- **`voice_casting.py`:** `voice="auto"` da erkak/ayol ovozi, bir jinsdagilar kiçik `pitch` farqi bilan; noaniq bölsa tilning standart ovozi. Jins matndan taxmin qilinmaydi.
- **`prosody.py`:** gapning odam odatiy nutqidan farqi: `pitch` farqning 40% i (köpi bilan ±1.5 yarim ton: ortiği bitta odamni bir neçta odamdek eşittiradi), `volume` ±25%, `rate` ±12%.
- **`transcription.py`:** subtitr topilmasa `faster-whisper` `base` (int8) 60 s böliklarda matn tayyorlaydi. Matn kamida 30 s oldinda bölganda dublyaj boşlanadi, tugagaç `cache/transcripts/` ga yoziladi. Işonçi past gaplar (`avg_logprob` < −1.0, odatda qöşiq) taşlanadi. Bu paytda video kutdirilmaydi: javobdagi `no_subtitles` sabab kengaytma subtitr yöqligini aytib, videoni asl holatida qöyib yuboradi.
- **`emotive/` — inglizça ovoz (CPU, alohida jarayon):** `voice_quality` uç darajadan birini tanlaydi (`quality.py`): `fast` — Supertonic 3 (`sherpa-onnx`, 2 oqim, 5 qadam, 1 s nutqqa 0.4–0.6 s), `medium` — Chatterbox Nano (6 oqim, 1.05–1.84 s), `high` — Chatterbox Turbo (1.84–3.0 s). Bir vaqtda bitta model yuklanadi. `target_lang="en"` da Edge işlatilmaydi. `/api/dub` va fon tarjimoni gaplarni navbatga qöyadi (`service.py`), tomoşabin joyidan keyingi eng yaqin gap birinçi aytiladi; suxandoni aniqlanmagan gap kutadi. Google va original vositada `prefetch.py` keyingi 30 daqiqani 25 talab oldindan tarjima qiladi. Ovozlar: `super-m1..m5`, `super-f1..f5` modelning öz ovozlari; `nano-`/`turbo-` `m1..m4`, `f1..f4` Edge'ning sun'iy ovozidan olingan namunalar, haqiqiy odam ovozi emas (`casting.py`). AI tarjimon gap boşiga `[angry]` kabi belgi qöyadi, `split_emotion` uni matndan ajratadi, `SpeechStyle.emotion` keş kalitiga kiradi. Kutiş vaqti (`schedule.py`): har gap uçun undan oldingi iş hajmi × ölçangan tezlik × 1.15 minus video u gapga yetib boradigan vaqt, eng kattasi; faqat keyingi 10 daqiqa hisoblanadi. `fast` da kutiş 100 s bilan çeklangan, suxandon 45 s da aniqlanmasa gap standart ovozda aytiladi. Bitta gapga 3 urinişdan keyin xato: Edge'ga jim ötilmaydi, ruxsat faqat şu videoga. Sahifadan 120 s sörov kelmasa iş töxtaydi. Modellar `scripts/build_english_voices.py` bilan (`download_models.py` çaqiradi) SHA-256 tekşirib `models/emotive/` ga olinadi. Manbalar: `Masterx/chatterbox-nano-ONNX` (MIT, hamjamiyat nusxasi), `ResembleAI/chatterbox-turbo-ONNX` (MIT), Supertonic 3 (OpenRAIL-M, foydalaniş çeklovlari `models/emotive/supertonic/LICENSE` da). `fast` ovozi asl aktyorning balandlik, tezlik va kuçiga ergaşadi (`casting.py`, `audio_file.py`); 5 kişidan keyin ovozlar yarim ton siljiş bilan qaytariladi. 8 va 12 qadam sinalgan: 8 qadamda söz aniqligi oşmadi, 12 qadam nutqdan sekin.
- **`timbre/` va `timbre_queue.py`:** ixtiyoriy "Aktyorga öxşatiş" (`similar_voice`, odatda öçiq, faqat avto ovozda). Har odamning 5–15 s nutqidan musiqasiz ovoz izi olinadi (`cache/timbre/`), kelgusi gaplar OpenVoice V2 (ONNX, CPU, alohida jarayon) bilan şu tembrga oldindan ötkaziladi. Pleyerga faqat tayyor fayl manzili beriladi, ulgurmagan yoki xato bergan gap oddiy Edge ovozida qoladi. Ohang özgarmaydi. Model `scripts/build_timbre_model.py` bilan tayyorlanadi.
- **`background/`:** videoning nutqsiz foni. Spleeter (2 yölka, int8, CPU, alohida jarayon) 60 s stereo bölikdan ovozni ajratadi; nutq bölmagan joyda (suxandon tahlili böyiça) ovoz yölkasi saqlanadi, şuning uçun kulgi va qöşiq qoladi. Faqat joriy va keyingi ikki bölik tayyorlanadi, `cache/background/` da 500 MB gaça saqlanadi. `GET /api/background` holatni beradi va işni boşlaydi, `GET /api/background/{id}_{n}.mp3` bölikni uzatadi. Bölmasa faqat dublyaj ovozi eşitiladi va popup sababini aytadi.

---

### 4.5. `backend/uzbek_normalizer.py` — Özbek Tili Fonetik Normalizatori
- **Özbek Tili Normalizatori:**
  - Apostroflar va tutuq belgilarini standartlaştiriş (`o'`, `oʻ`, `g'`, `gʻ`).
  - Raqamlarni, sanalarni, yillarni va ölçov birliklarini matnga aylantiriş.
  - Duduqlaniş va iboralar takrorini tozalaş (`clean_repeated_phrases`).

---

## 5. Frontend (Chrome Extension Manifest V3) Spetsifikatsiyasi

### 5.1. `background/background.js` — Background Service Worker
- `chrome.commands` global tinglovçisi: `Alt+U` bosilganda faol YouTube tabiga `TOGGLE_DUBBING` xabarini yuboradi.
- Oxirgi 50 ta diagnostika jurnallarini saqlaydi va popup bilan sinxronlaştiradi.
- Brauzer orqa fonga ötganda aloqani tirik saqlaydi.

### 5.2. `content/content.js` — Sinxronizator, Audio Pool va Pleyer Nazorati
- **40ms Fast-Sync Sikli (`checkFastSync`):**
  - Video ijro vaqtini millisekund darajasida kuzatadi.
  - Jonli drift korreksiyasi: video va audio orasidagi farqqa qarab ovoz tezligini ±8% içida sozlaydi; keçikiş 1.5 s dan oşsagina 1.25x gaça. Hisoblar `content/speech_sync.js` da.
- **Ovoz almaşinuvi:** `/api/dub/voices` söraladi va faqat hali öynalmagan segmentlarning audiosi yangilanadi.
- **Mustaqil ovozlar:** kengaytma YouTube pleyerining `volume` va `muted` qiymatini heç qaçon özgartirmaydi. Dublyaj balandligi faqat popup'dagi `dubVolume` dan olinadi va YouTube ovoziga boğliq emas.
- **Inglizça ovoz (`local_voice.js`, `voice_dialog.js`):** javobda `local_voice: true` bölsa, `/api/emotive` har soniyada söraladi va faqat tayyor gaplarning audiosi biriktiriladi. Video zaxira yetguniça (`wait` 0) çegarasiz kutadi; zaxira tugasa yana töxtaydi, gap taşlab ketilmaydi. `status: failed` da pleyer ustida ruxsat oynasi çiqadi: Edge, qayta uriniş yoki dublyajsiz köriş. Server 10 s javob bermasa, sababi aytilib video asl holatida davom etadi.
- **Kutiş (`ready_gate.js`):** har yangi dublyaj oynasida (video oçilişi, uzoqqa sakraş, model almaşuvi) video matn, dastlabki 2 ta gap ovozi va, YouTube ovozi öçiq bölsa, musiqa tayyor bölguniça pauzada turadi. Qolgan vaqt şu modelning oldingi natijalaridan (`prepareSeconds`) taxmin qilinadi, nutq tanilayotganda `ready_until`/`needed_until` dan hisoblanadi. Xato bölsa yoki dublyaj öçirilsa, video darhol davom etadi; reklama töxtatilmaydi. Tayyor qism tugab, keyingisi ulgurmasa, video şu çegarada ham kutadi; keyingi qism xato bersa, sababi aytilib video davom etadi. Sahifa yangilanmay boşqa videoga ötilganda boşlaniş vaqti havoladagi `t` dan olinadi, eski videoning vaqti va nomi işlatilmaydi.
- **Fon tovuşi (`background_sound.js`):** YouTube ovozi öçirilgan bölsa, dastur nutqsiz fonni (musiqa, kulgi, muhit) özi çaladi. YouTube ovozi yoqiq bölsa çalinmaydi: musiqa unda bor, ikki nusxa aks-sado berardi. Balandligi ham `dubVolume` dan. Birinçi bölik suxandonlar tahlilini kutmaydi: avval barça ovozlar olib taşlangan tezkor nusxa (`*.quick.mp3`), tahlil tugagaç kulgi va xitoblari saqlangan aniq nusxa tayyorlanadi.
- **Avans Preloading (Zero-Gap Dubbing):**
  - Dastlabki 4 ta audio segment darhol keşlanadi.
  - Ijro davomida oldindagi 3 ta segment oldindan yuklanadi.
- **Suxandon Almaşinuvi (Smooth Handoff):**
  - Agar avvalgi suxandonning faqat oxirgi nafasi / 0.35s gaça dumi qolgan bölsa, yangi odamning nutqi keçikmasligi uçun avvalgi audio darhol töxtatilib, yangi odam 0-sekunddan töliq boşlanadi.
- **Sözlarni Yutilmasligi Kafolati:**
  - `playSegment` da boşlanğiç sözlarni kesib taşlovçi `seekOffset` olib taşlangan — har bir gap 0-sekunddan töliq aytiladi.
- **Takrorlaniş Himoyasi:**
  - Bir marta aytilgan gap `playedSegmentKeys` töplamiga kiritiladi va oddiy oqimda qayta takrorlanmaydi.
  - `audio._hasEnded` bayroği HTML5 audio `ended` hodisasidagi çeksiz sikllarni oldini oladi.
- **YouTube SPA Navigatsiyasi:**
  - `yt-navigate-start` da eski audio darhol töxtatiladi va keşlar tozalanadi.
  - `yt-navigate-finish` da yangi video aniqlanib, pleyer avtomatik ulanadi.
- **Fondagi Ijro (Background Keepalive):**
  - Foydalanuvçi boşqa dasturni oçganda yoki brauzerni minimallaştirganda dublyaj töxtamasdan uzluksiz davom etadi.

### 5.3. `content/content.css` — Pleyer HUD va Subtitr Dizayni
- **Ixçam Pleyer HUD (`yt-uzbek-status-pill`):**
  - Pleyerning yuqori çap burçagida joylaşgan.
  - Yuklanayotganda: `⏳ Dublyaj tayyorlanmoqda...` (sariq spinner).
  - Tayyor bölgaç: `✅ Dublyaj tayyor` (yaşil belgi) deb çiqib, **2.5 soniyadan keyin töliq yöqoladi**.
  - Gap aytilganda yoki pauza bölganda ekranda paydo bölmaydi — video ekrani 100% toza qoladi.
- **Pleyer Boşqaruv Tugmasi (`ytp-uzbek-native-btn`):**
  - YouTube pleyerining pastki paneliga mahalliy uslubda qöşiladi.
  - Tayyorlaniş paytida miltillovçi animatsiya, faol holatda neon-kök qoplama.
- **Subtitr Qutisi (`yt-uzbek-subtitle-display`):**
  - Zamonaviy glassmorphism effekti, orqa foni xiralaştirilgan, matn ölçami video ekraniga mutanosib ravişda kattalaşadi.

### 5.4. `popup/` — Kengaytma Boşqaruv Paneli
- **Tuzilişi:** `popup_model.js` — DOM'siz mantiq (model nomini ajratiş, holat matnlari, testlari bor), `popup.js` — körsatiş va sozlamalarni saqlaş. Yuqorida holat va katta tugma, keyin balandlik, ovoz, til, tarjimon; tizimning yoruğ yoki qorong'i mavzusiga moslaşadi. `GET_STATUS` dagi `musicStatus` (`playing`, `preparing`, `youtube`, `failed`) musiqa nega eşitilmayotganini aytadi.
- **Jonli Faollik Kartasi (Real-time Status Card):**
  - 700ms intervalli avtomatik polling (qölda yangilaş şart emas).
  - Video nomi (`🎬 [Video Sarlavhasi]`).
  - Dinamik progress bar va gaplar hisoblagiçi (masalan: `Ijro: 4 / 18 ta gap (22%)`).
- **Sozlamalar:**
  - Til tanlaş: Özbekça (🇺🇿), Qoraqalpoqça (🇺🇿), Rusça (🇷🇺), Inglizça (🇬🇧).
  - Suxandon ovozi va mustaqil ovoz balandligi slayderi (0%–100%).
  - Tarjima dvijogi: Google Translate, Lokal Hugging Face, OpenRouter AI.
  - Model tanlaş: Bepul modellar yoki foydalanuvçining öz modeli.
- **Diagnostika Jurnali:**
  - Oxirgi 50 ta voqea va xatoliklarni köriş, bir bosişda nusxalaş (Copy) va tozalaş (Clear).

---

## 6. REST API Spetsifikatsiyasi

### 6.1. `GET /api/status`
Server holati, mavjud tillar, ovozlar va modellarni qaytaradi.
- **Javob namunasi:**
```json
{
  "status": "online",
  "service": "YouTube Speaker Backend v9.0 (Ko'p Tilli Dublyaj)",
  "default_engine": "google",
  "default_lang": "uz",
  "target_languages": [
    {"id": "uz", "code": "uz", "name": "O'zbekcha", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
    {"id": "kaa", "code": "kaa", "name": "Qoraqalpoqcha", "flag": "🇺🇿", "default_voice": "uz-UZ-SardorNeural"},
    {"id": "ru", "code": "ru", "name": "Русский", "flag": "🇷🇺", "default_voice": "ru-RU-DmitryNeural"},
    {"id": "en", "code": "en", "name": "English", "flag": "🇬🇧", "default_voice": "en-US-GuyNeural"}
  ],
  "has_openrouter": true,
  "voices": [...],
  "default_models": [...]
}
```

### 6.2. `POST /api/dub`
Videoning ma'lum vaqt oraliği uçun dublyaj vaqt şkalasi (timeline) va dastlabki audio fayllarni tayyorlaydi.
- **Sörov tanasi:**
```json
{
  "video_id": "dQw4w9WgXcQ",
  "voice": "uz-UZ-SardorNeural",
  "target_lang": "uz",
  "source_lang": "auto",
  "current_time": 0.0,
  "window_seconds": 360.0,
  "engine": "google",
  "openrouter_model": "openrouter/free",
  "openrouter_key": null,
  "video_title": "Video sarlavhasi..."
}
```
- **Javob namunasi:**
```json
{
  "video_id": "dQw4w9WgXcQ",
  "voice": "uz-UZ-SardorNeural",
  "target_lang": "uz",
  "translation_engine": "google_semantic",
  "translation_model": "Google Translate",
  "timeline": [
    {
      "start": 1.2,
      "end": 4.5,
      "duration": 3.3,
      "max_window": 3.8,
      "original_text": "Hello everyone, welcome back.",
      "uzbek_text": "Hammaga salom, yana xush kelibsiz.",
      "audio_url": "/api/audio/3a9f8...mp3"
    }
  ],
  "warnings": []
}
```

Subtitr bölmasa va nutq hali tanilayotgan bölsa: `{"success": false, "pending": true, "error": "<holat>", "timeline": []}` (`pending` faqat sörovda `can_wait: true` bölsa). Mijoz 4 s dan keyin qayta söraydi.

### 6.2.1. `GET /api/dub/voices?video_id&target_lang&position&since`
Gapiruvçilar tahlili holati: `status`, `error`, `speakers`, `version` va `since` dan keyin ovozi aniqlangan `segments` (`start`, `voice`, `audio_url`).

### 6.2.2. `GET /api/emotive?video_id&position&rate`
Inglizça ovoz holati: `status` (`off`, `working`, `done`, `failed`), `error`, `wait` (video boşlanişigaça soniya, noma'lum bölsa `null`) va tayyor `lines` (`start`, `text`, `audio_url`).

### 6.2.3. `POST /api/emotive/decision`
`{"video_id", "action": "retry" | "edge"}`. `edge` faqat şu videoga ruxsat beradi. Video oçiq bölmasa 409.

### 6.3. `GET /api/audio/{filename}`
Sintezlangan `.mp3` faylni HTTP 206 Partial Content (Accept-Ranges) rejimida uzatadi. Agar audio hali yaratilmagan bölsa, on-demand yaratadi; yaratib bölmasa 503 qaytaradi va kengaytma ovoz yöqligini aytadi (sukunatli fayl qaytarilmaydi).

### 6.4. `GET /api/dub/ai-upgrade`
Fonda `background_continuous_ai_worker` tomonidan tarjima qilingan AI segmentlarini oladi va frontend taymlaynini silliq yangilaydi.

---

## 7. Sifat Kafolati (Unit Testlar va CI/CD)

Testlar taşqi API'larga çiqmaydi.

- `tests/test_server.py` — endpointlar, Origin himoyasi, taymlayn.
- `tests/test_transcriber.py` — subtitrni tozalaş, guruhlaş, suxandon almaşişi.
- `tests/test_translator.py` — tarjima dvijoklari, JSON ajratiş, deduplikatsiya.
- `tests/test_translation_engines.py` — vosita tanlaş, xato xabarlari, model almaştiriş.
- `tests/test_tts.py` — ovozlar va özbekça normalizator.
- `tests/test_voices.py` — jins, gapiruvçilar, ovoz tanlaş, keş kaliti, ritm, nutqni taniş.
- `tests/test_emotive.py`, `tests/local_voice.test.js` — inglizça ovoz navbati, kutiş, xato va Edge ruxsati.
- `tests/speech_sync.test.js` — kengaytmaning tezlik va drift hisoblari (`node --test`).
- `tests/test_background.py` — nutqsiz fonni tayyorlaş.

---

## 8. Bitta Bosişda Örnatiş va Işga Tuşiriş

### 8.1. Örnatiş (Installation)
1. Windows tizimida **`install.bat`** faylini ikki marta bosing (yoki terminalda `python install.py`).
2. Skript quyidagilarni töliq avtomatlaştirilgan tarzda bajaradi:
   - Python versiyasini tekşiradi (3.10+).
   - `.venv` virtual muhitini yaratadi.
   - `requirements.txt`dagi barça kutubxonalarni örnatadi.
   - FFmpeg örnatilganligini tekşiradi.
   - `.env` faylini yaratadi.
   - Barça unit testlarni yurgizib, tizim şayligini tasdiqlaydi.

### 8.2. Backend Serverni Işga Tuşiriş
- **`run_backend.bat`** faylini ikki marta bosing. Server `http://127.0.0.1:8000` manzilida işga tuşadi.

### 8.3. Chrome Kengaytmasini Ulaş
1. Google Chrome brauzerida `chrome://extensions` sahifasiga öting.
2. Öng yuqori burçakdagi **'Developer mode' (Dasturçi rejimi)** switchini yoqing.
3. **'Load unpacked' (Yuklanmagan kengaytmani yuklaş)** tugmasini bosing va loyihadagi `extension` papkasini tanlang.

### 8.4. Foydalaniş
1. YouTube'da istalgan videoni oçing.
2. Video pleyeridagi **'UZ'** tugmasini bosing yoki klaviaturada **`Alt+U`** yorliğini bosing.
3. Ekranning çap yuqorisida dastlab `⏳ Dublyaj tayyorlanmoqda...` körinadi, bir zumda `✅ Dublyaj tayyor` deb 2.5 soniya körinib, butunlay yöqoladi va video sof, tiniq neyron ovozda özbekça yangraydi!
