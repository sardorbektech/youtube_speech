# YouTube Uzbek Speaker — Yangilangan Texnik Arxitektura va Işonçli Mahsulot Qöllanmasi (CLAUDE_ABOUT.md)

> Uşbu hujjat asl `ABOUT.md`dagi ğoya va işlagan qismlarni saqlab qolgan holda, loyihani **haqiqiy, işonçli va oddiy foydalanuvçi örnata oladigan mahsulotga** aylantiriş uçun topilgan barça kamçiliklar va ularning aniq texnik yeçimlarini öz içiga oladi.

---

## 0. Qisqaça Xulosa: Nima Özgardi?

Asl loyiha **texnik jihatdan işlaydigan prototip**, lekin u hali **oddiy foydalanuvçiga tarqatsa böladigan mahsulot** emas — sababi u dasturçi kompyuterida qölda işga tuşiriladigan lokal server, Windowsga xos xato patchlari va rasmiy bölmagan (norasmiy, "reverse-engineered") uçinçi tomon xizmatlariga tayanadi. Quyida — nima uçun bu muammoli ekanligi va nima qiliş kerakligi.

---

## 1. Joriy Loyihadagi Kamçiliklar — Töliq Tahlil

### 1.1. Tarqatiş va Örnatiş (eng katta muammo)
| # | Kamçilik | Nega bu muammo |
|---|---|---|
| 1 | Backend har safar qölda (`.venv` yaratiş, `pip install`, `run_backend.bat`) işga tuşiriladi | Oddiy foydalanuvçi terminal, Python, venv nima ekanini bilmaydi. Bu — dasturçilar uçun demo, "10 daqiqada örnat va işlat" mahsulot emas |
| 2 | FFmpeg alohida, qölda, PATH'ga qöşilişi kerak | Köp Windows foydalanuvçisi buni töğri qila olmaydi, xatolik xabarlari tuşunarsiz böladi |
| 3 | Kengaytma faqat "Load unpacked" (Developer mode) orqali örnatiladi | Chrome Web Store'da yöq — foydalanuvçi işonçsiz his qiladi, avtomatik yangilaniş yöq |
| 4 | Backend öçirilgan bölsa, kengaytma "server offline" deb qoladi, lekin uni qayta yoqiş uçun foydalanuvçi яна terminalga qaytişi kerak | Kundalik foydalaniş uçun amaliy emas — har kompyuter qayta yoqilganda backend qölda işga tuşirilişi kerak |

### 1.2. Barqarorlik va Arxitektura Nozikligi
| # | Kamçilik | Nega bu muammo |
|---|---|---|
| 5 | `WinError 10054`, `WinError 32` kabi xatolarni **"patch" bilan bostiriş**, ildizidan hal qilmaslik | Bu — mört (fragile) yeçim: Python versiyasi yoki Windows yangilanişi patchni buzişi mumkin. Töğri arxitektura bu muammolarni umuman keltirib çiqarmasligi kerak |
| 6 | Audio streaming doimiy oçiq TCP-ulaniş orqali amalga oşiriladi, ulaniş keskin uzilganda server qulaydi | HTTP Range sörovlari orqali qisqa muddatli, stateless sörovlar işlatilsa, ulaniş uzilişi umuman muammo bölmaydi |
| 7 | Keş butunlay lokal disk fayllarida, heç qanday hajm çegarasi yoki eskirgan fayllarni tozalaş mexanizmi yöq | Uzoq foydalanişda `cache/` papkasi çeksiz ösib, diskni töldirişi mumkin (10-20 soatlik video keşlari!) |
| 8 | `backend/server.py`da fon jarayonlari (background tasks) uçun xatoликlarni qayta uriniş (retry) siyosati tavsiflanmagan | Tarmoq vaqtinça uzilsa, butun dublyaj jarayoni "silent fail" bölib qolişi mumkin |

### 1.3. Tarjima va Ovoz Sifatidagi Real Xavflar
| # | Kamçilik | Nega bu muammo |
|---|---|---|
| 9 | Google Translate **rasmiy bölmagan** `translate.googleapis.com/translate_a/single` endpointi işlatiladi | Bu — hujjatlaştirilmagan, "scraping" hisoblanadi. Google istalgan vaqt IP darajasida bloklaşi yoki formatni özgartirişi mumkin, heç qanday SLA yöq |
| 10 | Microsoft Edge Neural TTS ham **rasmiy API emas** — bu Edge brauzerining içki "Read Aloud" xizmatini aylanib ötiş (`edge-tts` kutubxonasi) | Microsoft ToS buzilişi ehtimoli bor, xizmat istalgan yangilanişda butunlay töxtab qolişi mumkin — mahsulot uçun işonçsiz poydevor |
| 11 | OpenRouter'ning **faqat bepul (`:free`) modellari** işlatiladi | Bepul modellar köpinça kuniga juda past sörov limitiga ega, tez-tez işdan çiqadi yoki butunlay öçirib taşlanadi (deprecated) — foydalanuvçi tajribasi beqaror böladi |
| 12 | Dublyaj faqat YouTube subtitrlariga (`youtube_transcript_api` / `yt-dlp`) tayanadi, agar video subtitrsiz bölsa — funksiya butunlay işlamaydi | Köp video (jonli efirlar, yangi yuklangan kontent, ba'zi musiqiy videolar) avtomatik subtitrga ega emas — bu katta foydalanuvçi qatlamini butunlay çetlab ötadi |
| 13 | Qöşiqlar uçun ham oddiy nutq dublyaji qöllaniladi (faqat tezlik/pitch moslaştiriladi) | Kuylanayotgan matnni oddiy "öqib beriş" ohangdan çiqib, tabiiy eşitilmaydi — hujjatda bu holat alohida hal qilinmagan |

### 1.4. Xavfsizlik
| # | Kamçilik | Nega bu muammo |
|---|---|---|
| 14 | `127.0.0.1:8000` serverida **heç qanday autentifikatsiya yoki `Origin` tekşiruvi** yöqligi aytilmagan | Har qanday oçiq brauzer tabida işlayotgan **boşqa (zararli) veb-sahifa** ham şu portga `fetch()` sörov yuborib, lokal serverdan foydalanişi mumkin (DNS rebinding / localhost CSRF xavfi) |
| 15 | `.env` faylida API kalit saqlanadi, lekin kalitni tasodifan Git'ga commit qilişdan himoya (masalan, `pre-commit` tekşiruvi) yöq | Amaliyotda API kalitlar tez-tez tasodifan GitHub'ga oşib ketadi |
| 16 | CORS siyosati hujjatlaştirilmagan | Manifest V3 kengaytmasidan taşqari boşqa manbalar ham sörov yubora olişi ehtimoli bor |

### 1.5. Kod Sifati va Uzoq Muddatli Qöllab-quvvatlaş
| # | Kamçilik | Nega bu muammo |
|---|---|---|
| 17 | Faqat bitta `test_pipeline.py` — real unit-testlar, CI/CD (GitHub Actions) yöq | Kod özgarganda regressiyalarni avtomatik aniqlab bölmaydi |
| 18 | Manifest V3 uçun **background service worker** tavsiflanmagan (faqat content script) | Köp tab, kengaytma qayta işga tuşişi, xotira boşqaruvi kabi holatlar nazoratsiz qoladi — bu MV3 arxitekturasining muhim qismi tuşirib qoldirilgan |
| 19 | Xatolik jurnali (logging), monitoring yoki foydalanuvçiga tuşunarli xato xabarlari tizimi yöq | Muammo yuzaga kelganda oddiy foydalanuvçi nima bölganini tuşunmaydi, faqat "işlamayapti" deydi |
| 20 | Versiyalaş / avtomatik yangilaniş mexanizmi yöq | Kengaytma yangilanişi uçun foydalanuvçi qölda qayta yuklab olişi kerak |

---

## 2. Yangi Yeçim: Ikki Bosqiçli Arxitektura Strategiyasi

Yuqoridagi kamçiliklarning aksariyati **"lokal server + norasmiy API'lar"** dizayn tanlovidan kelib çiqadi. Şu sababli ikkita rejim taklif qilinadi:

### 2.1. "Lite" Rejim (hozirgi arxitekturaga eng yaqin, lekin mustahkamlangan)
Lokal backend saqlanadi, lekin quyidagi tuzatişlar bilan:
- **Bitta örnatuvçi skript** (`install.py` yoki PyInstaller bilan yiğilgan `.exe`/`.app`) — venv yaratiş, kutubxonalarni örnatiş, FFmpeğni avtomatik yuklab oliş va PATH'ga qöşişni **bitta bosişda** bajaradi.
- **Native Messaging Host** orqali ulaniş — Chrome'ning rasmiy tavsiya etilgan usuli. Kengaytma backendni **avtomatik işga tuşiradi** (agar u işlamayotgan bölsa), foydalanuvçi terminalni umuman körmaydi.
- Server faqat `127.0.0.1`ga boğlanadi **va** har bir sörovda kengaytma tomonidan generatsiya qilingan tasodifiy tokenni (`X-Extension-Token` header) tekşiradi — şunday qilib boşqa veb-sahifalar undan foydalana olmaydi.
- Tizim tepasida (system tray) kiçik status ikonkasi — server holatini körsatadi, bir bosişda to'xtatish/qayta işga tuşiriş imkonini beradi.

### 2.2. "Cloud" Rejim (haqiqiy ommaviy mahsulot uçun tavsiya etiladi)
Oğir hisoblaş (tarjima, TTS, FFmpeg) **bulutdagi serverga** köçiriladi:
- Foydalanuvçi faqat kengaytmani örnatadi — Python, FFmpeg, venv haqida umuman bilişi şart emas.
- Backend markazlaştirilgan serverda (masalan, Cloud Run / Fly.io / VPS) işlaydi, natijada barça foydalanuvçilar uçun **umumiy keş** işlaydi (maşhur video birinçi marta kimdir tomonidan dublyaj qilingaç, boşqalar uçun zudlik bilan tayyor böladi — bu 10-20 soatlik videolarda ayniqsa katta tezlik va xarajat tejaydi).
- Rasmiy, pullik-lekin-barqaror provayderlar işlatiladi (quyidagi 3-bölimga qarang), şu bilan "norasmiy API" xavfi butunlay bartaraf etiladi.

> **Tavsiya:** MVP uçun 2.1 (Lite), keyingi bosqiçda 2.2 (Cloud) ga ötiş — ikkalasi ham bir xil `translator.py` / `tts_engine.py` interfeysidan foydalanadigan qilib loyihalanadi, şunda kod deyarli özgarmaydi.

---

## 3. Komponent Darajasidagi Tuzatişlar

### 3.1. `transcriber.py` — Subtitrsiz Videolar Muammosi Hal Qilindi
Eski: faqat YouTube subtitrlariga tayanadi → subtitr yöq video = işlamaydi.

**Yangi zanjir (fallback chain):**
1. `youtube_transcript_api` — rasmiy/avto subtitr (eng tez, bepul).
2. Topilmasa → `yt-dlp --write-auto-subs` (zaxira).
3. **Ikkalasi ham topilmasa** → audio avtomatik yuklab olinadi va **mahalliy Whisper (`faster-whisper`, `small`/`base` model)** orqali nutqdan matnga aylantiriladi (ASR). Bu — eng katta funksional kengaytma: endi **har qanday video**, jumladan jonli efirlar va yangi yuklangan kontent ham dublyaj qilinişi mumkin.
4. Whisper natijasi sekinroq bölgani uçun, foydalanuvçiga popup orqali aniq körsatiladi: `"Subtitr topilmadi — AI orqali nutq tanilmoqda (biroz sekinroq bo'lishi mumkin)"`.

### 3.2. `translator.py` — Köp Bosqiçli Zaxira Zanjiri
Eski: Google GTX (norasmiy) → OpenRouter bepul model.

**Yangi zanjir:**
1. Foydalanuvçi tanlagan asosiy dvijok (Google GTX **yoki** rasmiy provayder — quyida).
2. Muvaffaqiyatsiz bölsa → OpenRouter'dagi tanlangan model.
3. U ham muvaffaqiyatsiz bölsa → keşdagi eng oxirgi işlagan dvijokka avtomatik qaytiş.
4. **Ixtiyoriy rasmiy provayderlar** (agar foydalanuvçi öz kalitini kiritsa): Azure Translator yoki DeepL API — bular kafolatlangan SLA va barqarorlikka ega, lekin pullik. Popup'da "Bepul (beqaror bölişi mumkin)" va "Pullik (kafolatlangan barqaror)" deb aniq belgilanadi.
5. Har bir dvijokning muvaffaqiyat/xato statistikasi popup'da jonli körsatiladi (allaqaçon rejalaştirilgan "AI/Google hisoblagiçi" kengaytiriladi).

### 3.3. `tts_engine.py` — Ovoz Barqarorligi
Eski: faqat norasmiy Edge Neural TTS.

**Yangi zanjir:**
1. Edge Neural TTS (bepul, sifatli, lekin norasmiy — birinçi tanlov sifatida qoladi).
2. Muvaffaqiyatsiz bölsa → mahalliy **Piper TTS** (oçiq manba, offline, özbek tili uçun community modeli) zaxira sifatida işlaydi — internet yöq bölsa ham işlaşda davom etadi.
3. Ixtiyoriy: Azure Cognitive Services Speeç (rasmiy, pullik, eng barqaror) — foydalanuvçi öz kalitini kiritganda.
4. **Qo'shiq/musiqa aniqlaş:** agar segmentda musiqiy ohang ustunlik qilsa (energiya spektri tahlili yoki YouTube toifasi orqali aniqlanadi), tizim standart dublyaj örniga foydalanuvçiga tanlov beradi: *"Bu qöşiq — töliq dublyaj (tabiiy bölmasligi mumkin) yoki faqat subtitr körsatiş"*.
5. `IN_FLIGHT_TASKS` qulfi va `atempo` FFmpeg yeçimi **saqlanadi** — bu qism yaxşi işlagan, faqat endi qulf **video ID + engine + model** birikmasiga boğlanadi (oldingi versiyada faqat matn hash'i işlatilgani sababli, xato dvijokdan kelgan audio keş bilan aralaşib ketişi mumkin edi).

### 3.4. `server.py` — Ildizdan Barqarorlik
- Windows Proactor patchi **olib taşlanadi** — buning örniga audio uzatiş `StreamingResponse` + qisqa muddatli HTTP Range sörovlari orqali amalga oşiriladi (brauzer standart audio bufferlaş mexanizmidan foydalanadi), bu esa uzun TCP ulanişini umuman kerak qilmaydi va WinError 10054'ni ildizidan yöq qiladi.
- Har bir sörovda `Origin` header tekşiriladi: faqat `chrome-extension://<extension_id>` dan kelgan sörovlar qabul qilinadi.
- `/api/dub` endpointiga **rate limiting** (masalan, `slowapi`) qöşiladi — bir xil video_id uçun ketma-ket ortiqça sörovlarning oldini oladi.
- Keş uçun **avtomatik tozalaş siyosati**: `cache/` papkasi 2 GB dan oşsa yoki fayllar 30 kundan ortiq işlatilmagan bölsa, avtomatik öçiriladi (LRU siyosati).

### 3.5. Chrome Extension — Manifest V3 Töliqligi
- **Background service worker (`background.js`)** qöşiladi: kengaytma holatini boşqaradi, backend bilan native messaging orqali aloqani uşlab turadi, bir neçta YouTube tab'ini bir vaqtda kuzatadi.
- Xatolik jurnali: `chrome.storage.local`ga oxirgi 50 ta xatolik saqlanadi, popup'da "Diagnostika" bölimi orqali köriş va nusxalaş mumkin (support uçun juda foydali).
- Klaviatura yorliği (masalan, `Alt+U`) — dublyajni tez yoqish/o'chirish uçun (`commands` API).
- Kengaytma versiyasi va özgarişlar jurnali (`CHANGELOG.md`) popup pastida körsatiladi.

---

## 4. Xavfsizlik va Maxfiylik — Aniq Siyosat

- Backend faqat `127.0.0.1`da işlaydi, taşqi tarmoqqa **heç qaçon** oçilmaydi.
- Kengaytma-backend aloqasi tasodifiy token bilan himoyalanadi (har örnatişda generatsiya qilinadi, `chrome.storage.local`da saqlanadi).
- `.env` fayli `.gitignore`da qoladi, qöşimça ravişda repo darajasida "secret scanning" (masalan, `gitleaks`) CI bosqiçi qöşiladi.
- Foydalanuvçiga popup'da aniq matn körsatiladi: video sarlavhasi/subtitr matni tarjima uçun taşqi xizmatlarga (Google/OpenRouter/Azure) yuborilişi — va bu ixtiyoriy ravişda öçirib qöyilişi (faqat lokal Whisper + Piper bilan 100% offline rejim) mumkinligi.

---

## 5. Sifat Kafolati (yöqolgan qism)

- `tests/` papkasi: `pytest` asosida `transcriber.py`, `translator.py`, `tts_engine.py` uçun alohida unit-testlar (mock HTTP javoblari bilan, taşqi xizmatlarga real sörov yubormasdan).
- `test_pipeline.py` — integratsion (end-to-end) test sifatida saqlanadi, lekin endi CI'da (GitHub Actions) har bir push'da avtomatik işga tuşadi.
- Xato holatlarini sun'iy simulyatsiya qiluvçi testlar: "OpenRouter 500 qaytarsa", "subtitr topilmasa", "FFmpeg PATH'da bölmasa" — har biri uçun tizim töğri fallback qilişini tekşiruvçi testlar.

---

## 6. Eski Muammolar vs Yangi Ildizdan Yeçimlar (Qiyosiy Jadval)

| Eski Muammo | Eski Yeçim (Patch) | Yangi Ildizdan Yeçim |
|---|---|---|
| `WinError 10054` | Proactor'ga xavfsiz patch | Uzoq TCP ulaniş örniga qisqa HTTP Range sörovlar — muammo umuman yuzaga kelmaydi |
| `WinError 32` (0 baytli fayl) | `IN_FLIGHT_TASKS` qulfi | Saqlanadi + keş kaliti endi engine/model'ni ham hisobga oladi |
| Subtitr yöq video | Qöllab-quvvatlanmaydi | Whisper ASR zaxira zanjiri qöşildi |
| Norasmiy Google/Edge API | Hujjatlaştirilmagan xavf sifatida qoldirilgan | Köp bosqiçli fallback + ixtiyoriy rasmiy (pullik) provayderlar |
| Qölda backend işga tuşiriş | `run_backend.bat` | Native Messaging orqali avtomatik işga tuşiriş + bitta örnatuvçi |
| Xavfsizlik nazorati yöqligi | Faqat `127.0.0.1` boğlaniş | + Origin tekşiruvi + token autentifikatsiya + rate limiting |
| Keş çeksiz ösişi | Nazoratsiz | LRU asosida avtomatik tozalaş (2 GB çegarasi) |

---

## 7. Yangilangan Örnatiş Tajribasi (Foydalanuvçi Nuqtai Nazaridan)

**Eski jarayon (7 qadam, texnik bilim talab qiladi):** venv yaratiş → pip install → .env sozlaş → ikonka generatsiya → test işga tuşiriş → serverni qölda yoqiş → kengaytmani "Load unpacked" orqali qöşiş.

**Yangi jarayon (2 qadam, texnik bilim talab qilmaydi):**
1. Chrome Web Store'dan kengaytmani örnatiş (bitta bosiş).
2. Birinçi işga tuşirişda kengaytma avtomatik backend örnatuvçisini yuklab olişni taklif qiladi (fon rejimida, progress-bar bilan) — foydalanuvçi terminal körmaydi.

Şundan söng YouTube'da istalgan videoni oçib, "UZ" tugmasini bosiş yetarli.

---

## 8. Kelajakdagi Yönalişlar (Roadmap)

1. Boşqa tillarga ham kengaytiriş (faqat özbekçaga emas — arxitektura allaqaçon buni qöllab-quvvatlaydi, faqat `target_lang` parametrini qöşiş kifoya).
2. Umumiy (community) keş — maşhur videolar uçun dublyajni foydalanuvçilar orasida bulutda ulaşiş, hisoblaş xarajatlarini keskin kamaytiradi.
3. Mobil qöllab-quvvatlaş (Kiwi Browser kabi Chromium-asosli mobil brauzerlar uçun moslaştiriş).
4. Foydalanuvçi luğati — atash/atamalarni qölda töğirlaş imkoniyati (masalan, ism-familiyalarni notöğri tarjima qilmaslik uçun).

---

## 9. Xulosa

Asl loyihaning **algoritmik yadrosi** (mazmuniy gap guruhlaş, siljuvçi oyna, tezkor sinxronizatsiya, FFmpeg tezlaştiriş) yaxşi işlab çiqilgan va saqlanişi kerak. Ammo mahsulot **oddiy foydalanuvçiga yetib borişi** uçun uçta narsa şart: (1) örnatişni avtomatlaştiriş, (2) norasmiy/beqaror taşqi xizmatlarga boğliqlikni kamaytiruvçi zaxira zanjirlari, va (3) xavfsizlik/monitoring qatlamini qöşiş. Uşbu hujjat aynan şu uçta yönaliş böyiça aniq, amalga oşirilişi mumkin bölgan yeçimlarni taqdim etadi.
