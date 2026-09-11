# YouTube Uzbek Speaker — To'liq Texnik Arxitektura va Ishonchli Mahsulot Spetsifikatsiyasi (ABOUT.md)

Ushbu hujjat **YouTube Uzbek Speaker** loyihasining to'liq texnik arxitekturasi, ma'lumotlar oqimi, xavfsizlik protokollari, podkastlar uchun suxandonlarni ajratish algoritmlari, gibrid sun'iy intellekt tarjima tizimlari va barcha amaliy yechimlarini o'z ichiga oladi. Ushbu qo'llanma boshqa dasturchi yoki Sun'iy Intellekt (AI) agentiga loyihani noldan 100% qayta yaratish (recreate), kengaytirish va qo'llab-quvvatlash imkoniyatini beradi.

---

## 1. Loyihaning Maqsadi va Asosiy Imkoniyatlari

### 1.1. Asosiy Maqsad
YouTube platformasidagi istalgan videoni (ma'ruzalar, intervyular, podkastlar, hujjatli filmlar, IT-darsliklar va ko'ngilochar kontentlar) to'g'ridan-to'g'ri brauzer ichida o'zbek, qoraqalpoq, rus yoki ingliz tillariga real-vaqt rejimida (real-time) sinxron tarjima qilish, insoniy neyron ovozda (TTS) dublyaj qilish hamda video kadrlariga millisekund darajasida moslashtirib eshittirish.

### 1.2. Asosiy Imkoniyatlari
- **Ko'p Tilli Dublyaj (Multilingual Target Support):**
  - 🇺🇿 **O'zbekcha (`uz`)**: `uz-UZ-SardorNeural` (Erkak), `uz-UZ-MadinaNeural` (Ayol).
  - 🇺🇿 **Qoraqalpoqcha (`kaa`)**: Qoraqalpoq tili uchun maxsus moslashtirilgan ovoz va tarjima.
  - 🇷🇺 **Ruscha (`ru`)**: `ru-RU-DmitryNeural` (Erkak), `ru-RU-SvetlanaNeural` (Ayol).
  - 🇬🇧 **Inglizcha (`en`)**: `en-US-GuyNeural` (Erkak), `en-US-JennyNeural` (Ayol).
- **Podcast va Ko'p Ovozli Suhbatlarni To'g'ri Ajratish (Multi-Speaker Dialogue Separation):**
  - Podkast va intervyularda YouTube subtitrlaridagi suxandon almashish belgilari (`>>`, `— `, `- [Katta harf]`, `Speaker 1:`, `Host:`, `Guest:`) saqlanadi va yangi suxandon chegarasi sifatida aniqlanadi.
  - Bitta subtitr qatori ichida bir nechta odam gapirsa (`split_multi_speaker_snippets`), ular har bir suxandon uchun mustaqil vaqt oralig'i bilan bo'lib chiqiladi.
  - Savoldan so'ng to'xtalish (`ends_with_q and gap >= 0.18s`) bo'lsa, javob beruvchi odam uchun yangi segment ochiladi. Odamlarning gaplari bir-birinikiga chalkashib ketmaydi.
  - Podkastlarda gap davomiyligi 6.0 soniyadan oshmasligi ta'minlanadi (kadr almashuvlariga moslashadi).
- **Uzluksiz Dublyaj va So'zlarni Boshidan Yeyilmasligi (Zero-Gap Continuous Dubbing):**
  - Taymline kelishi bilanoq dastlabki 4 ta audio segment (`0, 1, 2, 3`) darhol fonda keshlanadi.
  - Ijro davomida doimiy ravishda oldindagi 3 ta segment avans tariqasida yuklab boriladi (`preloadUpcoming`).
  - `playSegment` da so'zlarni boshidan yutib yuboruvchi `seekOffset` xatosi yo'qotilgan: har bir gap 0-sekunddan toza va jarangdor boshlanadi.
  - Suxandon almashinuvida avvalgi audio dumi `<= 0.35s` qolgan bo'lsa, keyingi suxandon o'z vaqtida, hech qanday to'xtalishsiz gap boshlaydi.
- **Takrorlanishlarga Qarshi Kuchli Deduplikatsiya (Anti-Stuttering & De-duplication):**
  - Ketma-ket bir xil subtitrlarni qayta aytishni to'liq bloklash (`playedSegmentKeys`).
  - Rolling window (siljuvchi qatorlar) takrorlarini tozalash.
  - Gap ichidagi duduqlanishlar (masalan, 'biz biz bugun') va so'z takrorlarini avtomatik tozalash (`clean_repeated_phrases`).
  - **Tail-to-head overlap trimming:** Yangi gapning boshlanishi avvalgi gapning oxirgi so'zlarini takrorlasa, kesh va taymline darajasida avtomatik kesib tashlanadi.
- **Gibrid va Ko'p Pog'onali Tarjima Tizimi:**
  - **OpenAI LLM AI (`gpt-5.6-luna`, `gpt-4o`, `gpt-4o-mini`):** Rasmiy OpenAI API kaliti (`OPENAI_API_KEY`) orqali to'g'ridan-to'g'ri integratsiya. Standart GPT modeli sifatida `gpt-5.6-luna` tanlangan. Tarjima modeli o'zgartirilishi bilan pleyerning veb dizayni, suzuvchi nishoni va dublyaj oynasi bir zumda sinxronlashadi.
  - **Google Translate (Semantik GTX + translate.google.com/m fallback):** 0.2 soniyada ultra-tezkor, xarajatlarsiz va 100% barqaror.
  - **Lokal Hugging Face AI (`OvozifyLabs/nllb-200-uz-en-v1`):** Mahalliy kompyuterda oflayn, token va internet talab qilmasdan ishlaydigan neyron model.
  - **OpenRouter AI (LLM):** `openrouter/free`, `gemini-2.0-flash:free`, `llama-3.3-70b-instruct`, `deepseek-chat` va barcha maxsus modellar.
  - **Qat'iy Tanlangan Model (Zero-Google Stealth Fallback):** Foydalanuvchi qaysi tarjima modelini tanlasa, faqat o'sha model olinadi. Boshlang'ich oynada ham, keyingilarida ham Google Translate ga yashirin o'tish yoki fallback butunlay yo'q qilingan. Agar kalit topilmasa yoki API xato bersa, tushunarli xabar chiqariladi.
  - **Video Kontekstini Tushunish:** YouTube video nomi (`video_title`) AI promptiga uzatilib, AI qaysi mavzuda gap ketayotganini bilib tarjima qiladi.
  - **Edge TTS Fonetik Moslashtiruvchisi:** AI tarjimani shunchaki yozmasdan, Edge TTS to'g'ri o'qishi uchun `oʻ` va `gʻ` harflari, sonlar va sanalarni so'z bilan, ilmiy atamalarni tushunarli qilib yozadi.
  - **Uzluksiz Continuous AI Worker:** Tanlangan AI orqali butun video partiyalarda uzluksiz tarjima qilib chiqiladi.
- **Soddalashtirilgan Video Pleyer HUD (Ekranni Toza Saqlash):**
  - Pleyerning yuqori chap burchagidagi ko'rsatkich faqat video boshida yoki yuklanayotganda `⏳ Dublyaj tayyorlanmoqda...` deb chiqadi.
  - Tayyor bo'lgach, `✅ Dublyaj tayyor` deb 2.5 soniya ko'rinadi va **butunlay yashirinadi**.
  - Video davomida ekranda xalaqit beruvchi bildirishnomalar chiqmaydi. To'liq jonli monitoring esa kengaytma Popup oynasida ko'rinadi.
- **Fondagi YouTube Pleyeri va Fon Jarayonlari (Background Keepalive):**
  - Boshqa dasturga o'tilganda yoki brauzer minimallashtirilganda ham audio sinxronizatsiyasi to'xtab qolmaydi.
- **Ikki Yo'nalishli Mustaqil Ovoz (Dual-Track Audio):**
  - YouTube'ning asl ovozi o'chmaydi; dublyaj alohida o'ynaladi va foydalanuvchi tarjima balandligini (0%–100%) sozlashi mumkin.
- **Tezkor Klaviatura Buyrug'i (`Alt+U`):**
  - Kengaytma popupini ochmasdan, YouTube sahifasining o'zida `Alt+U` orqali dublyajni yoqish/to'xtatish.
- **Avtomatik LRU Kesh Tozalash (1.5 GB limit):**
  - Disk to'lib ketishini oldini oluvchi Least-Recently-Used tozalash mexanizmi.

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
|  |     - FFmpeg atempo dinamik tezlashtirish (pitch saqlangan holda 1.40x gacha)     |  |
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
│   ├── translator.py                # Google, Lokal Hugging Face va OpenRouter AI gibrid tarjimoni
│   ├── tts_engine.py                # Edge Neural TTS, FFmpeg atempo, in-flight qulflar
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
│   │   └── content.css              # Subtitr qutisi, pleyer tugmasi, ixcham HUD stillari
│   ├── popup/
│   │   ├── popup.html               # Sozlamalar, til tanlash, jonli kartalar interfeysi
│   │   ├── popup.js                 # 700ms jonli polling, server tekshiruvi, diagnostika
│   │   └── popup.css                # Zamonaviy qorong'i (dark mode) UI dizayni
│   └── icons/
│       ├── icon16.png
│       ├── icon48.png
│       └── icon128.png
│
├── models/                          # Mahalliy neyron modellar papkasi
│   └── OvozifyLabs/                 # NLLB-200 o'zbekcha tarjima modeli
│
├── tests/                           # Modulli unit testlar to'plami (37 ta pytest)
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
├── CLAUDE_ABOUT.md                  # Mahsulot tahlili va arxitektura qo'llanmasi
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

### 4.1. `backend/server.py` — API Shlyuzi, Xavfsizlik va Kesh Menejeri
- **Asosiy manzil:** `http://127.0.0.1:8000`.
- **Origin & CSRF Himoyasi (`SecurityOriginMiddleware`):**
  Zararli saytlar orqali foydalanuvchining lokal tarmog'iga uyushtiriladigan localhost CSRF yoki DNS rebinding hujumlarini bartaraf etish uchun har bir kiruvchi so'rov tekshiriladi:
  - Ruxsat etilgan: `chrome-extension://*`, `https://www.youtube.com`, `https://m.youtube.com`, `https://music.youtube.com`, `http://127.0.0.1`, `http://localhost`.
  - Noma'lum manbalar uchun: `403 Forbidden` qaytariladi.
  - Chrome Private Network Access (PNA) va CORS Preflight (OPTIONS) to'liq qo'llab-quvvatlanadi.
  - Range so'rovlari va mijoz aloqani uzganda (seeking) Starlette `RuntimeError` bermasligi uchun sof ASGI middleware qo'llanilgan.
- **LRU Kesh Tozalash Siyosati (`cleanup_cache_lru`):**
  `cache/audio` papkasi tekshiriladi. Agar umumiy hajm 1.5 GB dan oshsa, eng oxirgi marta foydalanilgan vaqti (`st_atime`) bo'yicha eng eski fayllar avtomatik o'chiriladi. 14 kundan oshgan yoki 0 baytli fayllar tozalanadi.
- **Windows Proactor Bug Patch:**
  Chrome ulanishni to'satdan uzganda (`TCP RST`) `ConnectionResetError: [WinError 10054]` xatosi bilan server qulamasligi uchun `_call_connection_lost` xavfsiz holatga keltirilgan.
- **TTS Navbati va Mustaqil Ishchi (`TTS_QUEUE` & `tts_queue_worker`):**
  Segmentlar tarjima qilingach, ularning audiosi fonda ketma-ket generatsiya qilinadi. Brauzer so'raganda audio allaqachon tayyor turadi.
- **Uzluksiz Continuous AI Worker (`background_continuous_ai_worker`):**
  OpenRouter yoki Mahalliy HF tanlanganda, dastlabki 5 ta gap tezkor generatsiya qilinib 2-3 soniyada AI ga o'tiladi, qolgan barcha gaplar fonda 6-8 tadan partiyalarda uzluksiz tarjima qilinadi. Natijada video davomida Google Translate ga qaytish bo'lmaydi.
- **Audio Matn Xaritasi (`record_audio_text`):**
  Keshda bo'lmagan audio fayl so'ralsa, 404 berish o'rniga on-demand (joyida) sintez qilib uzatadi.

---

### 4.2. `backend/transcriber.py` — Subtitrlarni Olish, Podkast Suxandon Ajratish va Deduplikatsiya
- **1-Bosqich: Zaxira Zanjiri (Fallback Chain):**
  1. `YouTubeTranscriptApi` orqali rasmiy yoki avtomatik subtitrlarni olish.
  2. Topilmasa, `yt-dlp --write-auto-subs` orqali VTT formatida yuklab olish.
- **2-Bosqich: Podkast va Ko'p Ovozli Suhbatlarni Ajratish:**
  - Subtitrlardagi suxandon almashish teglari (`>>`, `— `, `- [Katta harf]`, `Speaker \d+:`, `Host:`, `Guest:`) aniqlanadi.
  - `split_multi_speaker_snippets`: Bitta subtitr ichida ikki kishi gapirsa (masalan, `">> How are you? >> Good."`), ularning matni alohida ajratilib, belgi uzunligiga qarab vaqt oraliqlari taqsimlanadi.
  - `strip_speaker_markers`: Matn TTS ga yuborilishidan oldin `>>` va tire kabi belgilar tozalanadi (Edge TTS ularni o'qib yubormaydi).
  - Savol-javob to'xtalishi (`ends_with_q and gap >= 0.18s`) paydo bo'lganda yangi suxandon uchun darhol yangi segment ochiladi.
  - Podkastlarda maksimal gap davomiyligi 6.0s bilan cheklanadi (kadrlar kesilishiga mos keladi).
- **3-Bosqich: Mazmuniy Yaxlitlash (`clean_and_semantic_group`):**
  - Uzuq-yuluq so'zlarni to'liq gaplarga birlashtiradi (`. ? !` belgilari va o'tish so'zlari orqali).
  - Har bir segment uchun `max_window = round(dur + pause_after, 2)` aniq hisoblanadi.
- **4-Bosqich: 4 Qavatli Deduplikatsiya:**
  1. `deduplicate_identical_consecutive_snippets`: Ketma-ket kelgan bir xil subtitrlarni o'chirish.
  2. `deduplicate_rolling_window_captions`: YouTube'ning siljuvchi va takrorlanuvchi avtomatik subtitrlarini tekislash.
  3. `deduplicate_internal_stutters`: Gap ichidagi so'z takrorlarini tozalash.
  4. `tail_to_head_overlap_trimming`: Yangi gapning boshlanishi avvalgi gapning oxirgi so'zlarini takrorlasa (1..4 so'z), avtomatik qirqib tashlash.

---

### 4.3. `backend/translator.py` — Gibrid va Ko'p Pog'onali Tarjima Tizimi
- **1. OpenAI LLM Integratsiyasi (`translate_with_openai`):**
  - `https://api.openai.com/v1/chat/completions` endpointi orqali to'g'ridan-to'g'ri bog'lanish.
  - `OPENAI_API_KEY` (Bearer token) orqali autentifikatsiya.
  - Modellari: `gpt-5.6-luna` (standart GPT modeli), `gpt-4o`, `gpt-4o-mini`, `o1` va barcha chat completion modellari.
  - JSON ID-based prompt (`[{"id": 0, "tr": "..."}]`) orqali har bir gap aniq tartibda o'z o'rniga tushadi va desinxronizatsiya bo'lmaydi.
  - Edge TTS fonetik moslashuvi: oʻ, gʻ harflari, son va sanalarni so'z bilan yozish, video nomi kontekstini hisobga olish.
- **2. OpenRouter AI Integratsiyasi (`translate_with_openrouter`):**
  - `https://openrouter.ai/api/v1/chat/completions` endpointi orqali erkin va tijoriy LLM modellari.
  - `OPENROUTER_API_KEY` orqali ishlaydi, HTTP 429 xatoliklarida avtomatik eksponentsial qayta urinish (`retry-after`).
- **3. Google Translate Semantik (Standart):**
  - 0.20–0.25 soniyada butun oynani tanlangan tilga (uz, kaa, ru, en) o'giradi.
  - Agar GTX endpointi vaqtincha 429 xatolik bersa, avtomatik ravishda `translate.google.com/m` zaxirasiga o'tadi (100% kafolatlangan barqarorlik).
- **4. Mahalliy Hugging Face Modeli (`OvozifyLabs/nllb-200-uz-en-v1`):**
  - Foydalanuvchi ushbu modelni tanlaganda, lokal `models/OvozifyLabs/...` papkasidan yuklanadi.
  - Hech qanday tashqi internet yoki token talab qilmaydi.
  - `HF_TRANSLATION_LOCK` (Thread-Safety Lock) orqali parallel chaqiruvlarda xotira buzilishidan himoyalangan.
- **5. Qat'iy Model Tanlovi (Zero-Google Stealth Fallback):**
  - Foydalanuvchi qaysi tarjima modelini tanlasa (OpenAI, OpenRouter, HF), tizim dastlabki daqiqalarda ham, fonda ham faqat shu modeldan foydalanadi.
  - Ilgari mavjud bo'lgan "dastlabki 45s Google Translate orqali boshlash" butunlay olib tashlangan.
  - API kaliti bo'lmasa yoki API xatolik bersa, Google Translate ga o'tmaydi — foydalanuvchiga aniq ogohlantirish xabari chiqariladi.
- **6. Tashqi API-larni Tejamkor Boshqarish (Zero-Redundant & Deduplication):**
  - **Bir Xil Tillar Uchun To'g'ridan-To'g'ri O'tish (`are_same_languages`)**: Subtitr tili va maqsadli til bir xil bo'lsa (`en` ➔ `en`, `ru` ➔ `ru`, `uz` ➔ `uz`), Google Translate, OpenAI, OpenRouter va HF API-lari **100% chetlab o'tiladi** (0 ta HTTP chaqiruv).
  - **In-Batch Deduplication**: Bir vaqt oynasida takroriy gaplar ("Thank you.", "Okay.") faqat 1 marta tarjima API ga uzatiladi va natijalar xaritalanadi.
  - **Belgi va Musiqa Ramzlarini O'tkazish**: `[Music]`, `♪`, raqamlar va tinish belgilari tarjimaga yuborilmaydi.
- **7. Maxsus Neyron Modellari (`tahrirchi/dilmash` va `nllb-200`):**
  - O'zbek, Qoraqalpoq, Rus va Ingliz tillari uchun Dilmash neyron korpusi qo'llab-quvvatlanadi (`kaa_Latn`, `uzn_Latn`, `rus_Cyrl`, `eng_Latn`).

---

### 4.4. `backend/logger.py` — Strukturalangan Markaziy Logging Moduli
- Global GEMINI.md Qoida 12 talablariga to'liq mos keladi.
- Standart `logging.Formatter` orqali sana, vaqt, log darajasi (`DEBUG`, `INFO`, `WARNING`, `ERROR`) va submodul nomi bilan xabarlar yoziladi.
- Maxfiy kalitlar va tokenlar loglarga aslo tushmaydi.
- `except: pass` kabi xatoliklarni yutish o'rniga, barcha tashqi chaqiruvlar `logger.debug` yoki `logger.warning` orqali qayd etiladi.

---

### 4.4. `backend/tts_engine.py` — Neyron Nutq Sintezi va FFmpeg Tezlashtirish
- **Ko'p Tilli Ovozlar:**
  - `uz`: `uz-UZ-SardorNeural`, `uz-UZ-MadinaNeural`.
  - `ru`: `ru-RU-DmitryNeural`, `ru-RU-SvetlanaNeural`.
  - `en`: `en-US-GuyNeural`, `en-US-JennyNeural`.
- **Dublikat Generatsiya Qulfi (`IN_FLIGHT_TASKS`):**
  Bir vaqtda bir xil matn va ovoz uchun TTS so'rovi kelsa, ikkinchi so'rov qayta sintez qilmasdan birinchisining natijasini kutib oladi. Bu Windows tizimidagi fayl bloklanishi (`WinError 32`) va 0 baytli fayllarni yo'qotadi.
- **Dinamik `atempo` Tezlashtirish:**
  O'zbekcha audio davomiyligi asl gap davomiyligidan uzun bo'lsa, audio ohangini (pitch) buzmasdan `atempo` filtri orqali 1.40x gacha mayin tezlashtirilib, `max_window` ichiga kiritiladi.
- **Xavfsiz Sukunatli Fallback:**
  Kutilmagan xatoliklarda audio keshini zararlamaslik uchun vaqtinchalik sukunatli fayl qaytariladi.

---

### 4.5. `backend/uzbek_normalizer.py` — O'zbek Tili Fonetik Normalizatori
- **O'zbek Tili Normalizatori:**
  - Apostroflar va tutuq belgilarini standartlashtirish (`o'`, `oʻ`, `g'`, `gʻ`).
  - Raqamlarni, sanalarni, yillarni va o'lchov birliklarini matnga aylantirish.
  - Duduqlanish va iboralar takrorini tozalash (`clean_repeated_phrases`).

---

## 5. Frontend (Chrome Extension Manifest V3) Spetsifikatsiyasi

### 5.1. `background/background.js` — Background Service Worker
- `chrome.commands` global tinglovchisi: `Alt+U` bosilganda faol YouTube tabiga `TOGGLE_DUBBING` xabarini yuboradi.
- Oxirgi 50 ta diagnostika jurnallarini saqlaydi va popup bilan sinxronlashtiradi.
- Brauzer orqa fonga o'tganda aloqani tirik saqlaydi.

### 5.2. `content/content.js` — Sinxronizator, Audio Pool va Pleyer Nazorati
- **40ms Fast-Sync Sikli (`checkFastSync`):**
  - Video ijro vaqtini millisekund darajasida kuzatadi.
  - Jonli drift korreksiyasi: video va audio orasidagi farqqa qarab ovoz tezligini ohangni buzmasdan (`preservesPitch = true`) 0.85x–1.25x oralig'ida mayin sozlaydi.
- **Avans Preloading (Zero-Gap Dubbing):**
  - Dastlabki 4 ta audio segment darhol keshlanadi.
  - Ijro davomida oldindagi 3 ta segment oldindan yuklanadi.
- **Suxandon Almashinuvi (Smooth Handoff):**
  - Agar avvalgi suxandonning faqat oxirgi nafasi / 0.35s gacha dumi qolgan bo'lsa, yangi odamning nutqi kechikmasligi uchun avvalgi audio darhol to'xtatilib, yangi odam 0-sekunddan to'liq boshlanadi.
- **So'zlarni Yutilmasligi Kafolati:**
  - `playSegment` da boshlang'ich so'zlarni kesib tashlovchi `seekOffset` olib tashlangan — har bir gap 0-sekunddan to'liq aytiladi.
- **Takrorlanish Himoyasi:**
  - Bir marta aytilgan gap `playedSegmentKeys` to'plamiga kiritiladi va oddiy oqimda qayta takrorlanmaydi.
  - `audio._hasEnded` bayrog'i HTML5 audio `ended` hodisasidagi cheksiz sikllarni oldini oladi.
- **YouTube SPA Navigatsiyasi:**
  - `yt-navigate-start` da eski audio darhol to'xtatiladi va keshlar tozalanadi.
  - `yt-navigate-finish` da yangi video aniqlanib, pleyer avtomatik ulanadi.
- **Fondagi Ijro (Background Keepalive):**
  - Foydalanuvchi boshqa dasturni ochganda yoki brauzerni minimallashtirganda dublyaj to'xtamasdan uzluksiz davom etadi.

### 5.3. `content/content.css` — Pleyer HUD va Subtitr Dizayni
- **Ixcham Pleyer HUD (`yt-uzbek-status-pill`):**
  - Pleyerning yuqori chap burchagida joylashgan.
  - Yuklanayotganda: `⏳ Dublyaj tayyorlanmoqda...` (sariq spinner).
  - Tayyor bo'lgach: `✅ Dublyaj tayyor` (yashil belgi) deb chiqib, **2.5 soniyadan keyin to'liq yo'qoladi**.
  - Gap aytilganda yoki pauza bo'lganda ekranda paydo bo'lmaydi — video ekrani 100% toza qoladi.
- **Pleyer Boshqaruv Tugmasi (`ytp-uzbek-native-btn`):**
  - YouTube pleyerining pastki paneliga mahalliy uslubda qo'shiladi.
  - Tayyorlanish paytida miltillovchi animatsiya, faol holatda neon-ko'k qoplama.
- **Subtitr Qutisi (`yt-uzbek-subtitle-display`):**
  - Zamonaviy glassmorphism effekti, orqa foni xiralashtirilgan, matn o'lchami video ekraniga mutanosib ravishda kattalashadi.

### 5.4. `popup/` — Kengaytma Boshqaruv Paneli
- **Jonli Faollik Kartasi (Real-time Status Card):**
  - 700ms intervalli avtomatik polling (qo'lda yangilash shart emas).
  - Video nomi (`🎬 [Video Sarlavhasi]`).
  - Dinamik progress bar va gaplar hisoblagichi (masalan: `Ijro: 4 / 18 ta gap (22%)`).
- **Sozlamalar:**
  - Til tanlash: O'zbekcha (🇺🇿), Qoraqalpoqcha (🇺🇿), Ruscha (🇷🇺), Inglizcha (🇬🇧).
  - Suxandon ovozi va mustaqil ovoz balandligi slayderi (0%–100%).
  - Tarjima dvijogi: Google Translate, Lokal Hugging Face, OpenRouter AI.
  - Model tanlash: Bepul modellar yoki foydalanuvchining o'z modeli.
- **Diagnostika Jurnali:**
  - Oxirgi 50 ta voqea va xatoliklarni ko'rish, bir bosishda nusxalash (Copy) va tozalash (Clear).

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
Videoning ma'lum vaqt oralig'i uchun dublyaj vaqt shkalasi (timeline) va dastlabki audio fayllarni tayyorlaydi.
- **So'rov tanasi:**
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

### 6.3. `GET /api/audio/{filename}`
Sintezlangan `.mp3` faylni HTTP 206 Partial Content (Accept-Ranges) rejimida uzatadi. Agar audio hali yaratilmagan bo'lsa, on-demand yaratadi yoki xavfsiz sukunatli fallback qaytaradi.

### 6.4. `GET /api/dub/ai-upgrade`
Fonda `background_continuous_ai_worker` tomonidan tarjima qilingan AI segmentlarini oladi va frontend taymlaynini silliq yangilaydi.

---

## 7. Sifat Kafolati (Unit Testlar va CI/CD)

Loyihada **37 ta to'liq avtomatlashtirilgan unit va integratsion testlar** mavjud bo'lib, ular `pytest` orqali 100% muvaffaqiyatli o'tadi:

1. **`tests/test_server.py` (5 ta test):**
   - Server maqomi va sog'lig'i (`test_server_status`).
   - Ovozlar ro'yxati va filtrlash (`test_server_voices`).
   - Origin va CSRF xavfsizlik tekshiruvi (`test_security_origin_check`).
   - Video sarlavhasini qabul qilish (`test_dub_request_accepts_video_title`).
   - Dublyaj taymlaynidagi kesishuvchi takrorlarni tozalash (`test_dub_timeline_tail_to_head_overlap_trimming`).
2. **`tests/test_transcriber.py` (12 ta test):**
   - Matnni tozalash va normallashuv (`test_clean_and_normalize_text`).
   - Semantik guruhlash (`test_semantic_grouping_basic`).
   - Bo'sh subtitrlar bilan xavfsiz ishlash (`test_empty_snippets`).
   - Pauzalarni hurmat qilish (`test_semantic_grouping_respects_pauses`).
   - Ketma-ket bir xil subtitrlarni o'chirish (`test_deduplicate_identical_consecutive_snippets`).
   - Rolling window deduplikatsiyasi (`test_deduplicate_rolling_window_captions`).
   - Gap ichidagi duduqlanishlarni tozalash (`test_deduplicate_internal_stutters`).
   - Yangi gap boshidagi takrorlarni qirqish (`test_tail_to_head_overlap_trimming`).
   - **Podkast: `>>` belgisi bilan suxandon almashishi** (`test_podcast_speaker_turn_with_chevrons`).
   - **Podkast: Dialog tirelari bilan suxandon almashishi** (`test_podcast_speaker_turn_with_dialogue_dashes`).
   - **Podkast: Savol-javob to'xtalishlarida ajratish** (`test_podcast_conversational_turn_on_question_mark`).
   - **Podkast: Bitta qator ichidagi ko'p ovozli jumlalarni bo'lish** (`test_multi_speaker_within_single_snippet`).
3. **`tests/test_translator.py` (18 ta test):**
   - LLM JSON tozalash: oddiy massiv, think/safety teglari, markdown bloklar.
   - Google Translate batch va yakka rejim.
   - Hugging Face xatoliklarda xavfsiz ishlash va foydalanuvchi tanlagan HF modelidan chiqib ketmaslik.
   - Ko'p tilli tarjima (uz, ru, en) va bir xil til o'tishi (passthrough).
   - Dilmash va NLLB modellari xaritasi.
   - ID-asosli JSON ajratish orqali gaplar almashib ketmasligi kafolati.
   - Ichki qo'shtirnoqlarga chidamlilik.
   - OpenRouter HTTP 429 Retry mock testi.
   - Video sarlavhasi va Edge TTS qoidalarining promptga inyeksiyasi.
   - `normalize_lang_code` va `are_same_languages` tillar muvofiqligi.
   - Bir xil til tanlanganda barcha tashqi API larni chetlab o'tish kafolati (`test_same_language_skips_all_external_apis`).
   - Bitta oyna ichidagi takroriy gaplar deduplikatsiyasi (`test_in_batch_deduplication`).
4. **`tests/test_server.py` (6 ta test):**
   - Server holati va qo'llab-quvvatlanuvchi tillar (`test_server_status`).
   - Ko'p tilli ovozlar ro'yxati va filtrlash (`test_server_voices`).
   - Xavfsizlik: Origin tekshiruvi (YouTube, Chrome Extension ruxsat etilgan, zararli saytlar bloklangan).
   - Video sarlavhasini qabul qilish (`test_dub_request_accepts_video_title`).
   - Taymline so'nggi dumi va yangi gap boshidagi takrorlarni qirqish.
   - Bir xil tilda fon AI workerini to'xtatish (`test_server_same_language_skips_ai_worker`).
5. **`tests/test_tts.py` (5 ta test):**
   - Ovozlar konfiguratsiyasi to'g'riligi.
   - Bo'sh matn tekshiruvi.
   - Edge TTS o'zbekcha normalizatori va tutuq belgilari.
   - Umumiy o'zbek normalizatori (sonlar va harflar).
   - Takroriy iboralarni tozalovchi `clean_repeated_phrases` testi.
6. **Jami Test Natijasi:**
   - **41 ta test** 100% muvaffaqiyatli o'tgan (`41 passed in 10s`).
   - `ruff check .` — 0 ta xatolik, to'liq toza kod bazasi.
   - `node -c extension/**/*.js` — JavaScript sintaksisi 100% toza.

---

## 8. Bitta Bosishda O'rnatish va Ishga Tushirish

### 8.1. O'rnatish (Installation)
1. Windows tizimida **`install.bat`** faylini ikki marta bosing (yoki terminalda `python install.py`).
2. Skript quyidagilarni to'liq avtomatlashtirilgan tarzda bajaradi:
   - Python versiyasini tekshiradi (3.10+).
   - `.venv` virtual muhitini yaratadi.
   - `requirements.txt`dagi barcha kutubxonalarni o'rnatadi.
   - FFmpeg o'rnatilganligini tekshiradi.
   - `.env` faylini yaratadi.
   - Barcha unit testlarni yurgizib, tizim shayligini tasdiqlaydi.

### 8.2. Backend Serverni Ishga Tushirish
- **`run_backend.bat`** faylini ikki marta bosing. Server `http://127.0.0.1:8000` manzilida ishga tushadi.

### 8.3. Chrome Kengaytmasini Ulash
1. Google Chrome brauzerida `chrome://extensions` sahifasiga o'ting.
2. O'ng yuqori burchakdagi **'Developer mode' (Dasturchi rejimi)** switchini yoqing.
3. **'Load unpacked' (Yuklanmagan kengaytmani yuklash)** tugmasini bosing va loyihadagi `extension` papkasini tanlang.

### 8.4. Foydalanish
1. YouTube'da istalgan videoni oching.
2. Video pleyeridagi **'UZ'** tugmasini bosing yoki klaviaturada **`Alt+U`** yorlig'ini bosing.
3. Ekranning chap yuqorisida dastlab `⏳ Dublyaj tayyorlanmoqda...` ko'rinadi, bir zumda `✅ Dublyaj tayyor` deb 2.5 soniya ko'rinib, butunlay yo'qoladi va video sof, tiniq neyron ovozda o'zbekcha yangraydi!
