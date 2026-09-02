# YouTube Uzbek Speaker — Yangilangan Texnik Arxitektura va Ishonchli Mahsulot Qo'llanmasi (CLAUDE_ABOUT.md)

> Ushbu hujjat asl `ABOUT.md`dagi g'oya va ishlagan qismlarni saqlab qolgan holda, loyihani **haqiqiy, ishonchli va oddiy foydalanuvchi o'rnata oladigan mahsulotga** aylantirish uchun topilgan barcha kamchiliklar va ularning aniq texnik yechimlarini o'z ichiga oladi.

---

## 0. Qisqacha Xulosa: Nima O'zgardi?

Asl loyiha **texnik jihatdan ishlaydigan prototip**, lekin u hali **oddiy foydalanuvchiga tarqatsa bo'ladigan mahsulot** emas — sababi u dasturchi kompyuterida qo'lda ishga tushiriladigan lokal server, Windowsga xos xato patchlari va rasmiy bo'lmagan (norasmiy, "reverse-engineered") uchinchi tomon xizmatlariga tayanadi. Quyida — nima uchun bu muammoli ekanligi va nima qilish kerakligi.

---

## 1. Joriy Loyihadagi Kamchiliklar — To'liq Tahlil

### 1.1. Tarqatish va O'rnatish (eng katta muammo)
| # | Kamchilik | Nega bu muammo |
|---|---|---|
| 1 | Backend har safar qo'lda (`.venv` yaratish, `pip install`, `run_backend.bat`) ishga tushiriladi | Oddiy foydalanuvchi terminal, Python, venv nima ekanini bilmaydi. Bu — dasturchilar uchun demo, "10 daqiqada o'rnat va ishlat" mahsulot emas |
| 2 | FFmpeg alohida, qo'lda, PATH'ga qo'shilishi kerak | Ko'p Windows foydalanuvchisi buni to'g'ri qila olmaydi, xatolik xabarlari tushunarsiz bo'ladi |
| 3 | Kengaytma faqat "Load unpacked" (Developer mode) orqali o'rnatiladi | Chrome Web Store'da yo'q — foydalanuvchi ishonchsiz his qiladi, avtomatik yangilanish yo'q |
| 4 | Backend o'chirilgan bo'lsa, kengaytma "server offline" deb qoladi, lekin uni qayta yoqish uchun foydalanuvchi яна terminalga qaytishi kerak | Kundalik foydalanish uchun amaliy emas — har kompyuter qayta yoqilganda backend qo'lda ishga tushirilishi kerak |

### 1.2. Barqarorlik va Arxitektura Nozikligi
| # | Kamchilik | Nega bu muammo |
|---|---|---|
| 5 | `WinError 10054`, `WinError 32` kabi xatolarni **"patch" bilan bostirish**, ildizidan hal qilmaslik | Bu — mo'rt (fragile) yechim: Python versiyasi yoki Windows yangilanishi patchni buzishi mumkin. To'g'ri arxitektura bu muammolarni umuman keltirib chiqarmasligi kerak |
| 6 | Audio streaming doimiy ochiq TCP-ulanish orqali amalga oshiriladi, ulanish keskin uzilganda server qulaydi | HTTP Range so'rovlari orqali qisqa muddatli, stateless so'rovlar ishlatilsa, ulanish uzilishi umuman muammo bo'lmaydi |
| 7 | Kesh butunlay lokal disk fayllarida, hech qanday hajm chegarasi yoki eskirgan fayllarni tozalash mexanizmi yo'q | Uzoq foydalanishda `cache/` papkasi cheksiz o'sib, diskni to'ldirishi mumkin (10-20 soatlik video keshlari!) |
| 8 | `backend/server.py`da fon jarayonlari (background tasks) uchun xatoликlarni qayta urinish (retry) siyosati tavsiflanmagan | Tarmoq vaqtincha uzilsa, butun dublyaj jarayoni "silent fail" bo'lib qolishi mumkin |

### 1.3. Tarjima va Ovoz Sifatidagi Real Xavflar
| # | Kamchilik | Nega bu muammo |
|---|---|---|
| 9 | Google Translate **rasmiy bo'lmagan** `translate.googleapis.com/translate_a/single` endpointi ishlatiladi | Bu — hujjatlashtirilmagan, "scraping" hisoblanadi. Google istalgan vaqt IP darajasida bloklashi yoki formatni o'zgartirishi mumkin, hech qanday SLA yo'q |
| 10 | Microsoft Edge Neural TTS ham **rasmiy API emas** — bu Edge brauzerining ichki "Read Aloud" xizmatini aylanib o'tish (`edge-tts` kutubxonasi) | Microsoft ToS buzilishi ehtimoli bor, xizmat istalgan yangilanishda butunlay to'xtab qolishi mumkin — mahsulot uchun ishonchsiz poydevor |
| 11 | OpenRouter'ning **faqat bepul (`:free`) modellari** ishlatiladi | Bepul modellar ko'pincha kuniga juda past so'rov limitiga ega, tez-tez ishdan chiqadi yoki butunlay o'chirib tashlanadi (deprecated) — foydalanuvchi tajribasi beqaror bo'ladi |
| 12 | Dublyaj faqat YouTube subtitrlariga (`youtube_transcript_api` / `yt-dlp`) tayanadi, agar video subtitrsiz bo'lsa — funksiya butunlay ishlamaydi | Ko'p video (jonli efirlar, yangi yuklangan kontent, ba'zi musiqiy videolar) avtomatik subtitrga ega emas — bu katta foydalanuvchi qatlamini butunlay chetlab o'tadi |
| 13 | Qo'shiqlar uchun ham oddiy nutq dublyaji qo'llaniladi (faqat tezlik/pitch moslashtiriladi) | Kuylanayotgan matnni oddiy "o'qib berish" ohangdan chiqib, tabiiy eshitilmaydi — hujjatda bu holat alohida hal qilinmagan |

### 1.4. Xavfsizlik
| # | Kamchilik | Nega bu muammo |
|---|---|---|
| 14 | `127.0.0.1:8000` serverida **hech qanday autentifikatsiya yoki `Origin` tekshiruvi** yo'qligi aytilmagan | Har qanday ochiq brauzer tabida ishlayotgan **boshqa (zararli) veb-sahifa** ham shu portga `fetch()` so'rov yuborib, lokal serverdan foydalanishi mumkin (DNS rebinding / localhost CSRF xavfi) |
| 15 | `.env` faylida API kalit saqlanadi, lekin kalitni tasodifan Git'ga commit qilishdan himoya (masalan, `pre-commit` tekshiruvi) yo'q | Amaliyotda API kalitlar tez-tez tasodifan GitHub'ga oshib ketadi |
| 16 | CORS siyosati hujjatlashtirilmagan | Manifest V3 kengaytmasidan tashqari boshqa manbalar ham so'rov yubora olishi ehtimoli bor |

### 1.5. Kod Sifati va Uzoq Muddatli Qo'llab-quvvatlash
| # | Kamchilik | Nega bu muammo |
|---|---|---|
| 17 | Faqat bitta `test_pipeline.py` — real unit-testlar, CI/CD (GitHub Actions) yo'q | Kod o'zgarganda regressiyalarni avtomatik aniqlab bo'lmaydi |
| 18 | Manifest V3 uchun **background service worker** tavsiflanmagan (faqat content script) | Ko'p tab, kengaytma qayta ishga tushishi, xotira boshqaruvi kabi holatlar nazoratsiz qoladi — bu MV3 arxitekturasining muhim qismi tushirib qoldirilgan |
| 19 | Xatolik jurnali (logging), monitoring yoki foydalanuvchiga tushunarli xato xabarlari tizimi yo'q | Muammo yuzaga kelganda oddiy foydalanuvchi nima bo'lganini tushunmaydi, faqat "ishlamayapti" deydi |
| 20 | Versiyalash / avtomatik yangilanish mexanizmi yo'q | Kengaytma yangilanishi uchun foydalanuvchi qo'lda qayta yuklab olishi kerak |

---

## 2. Yangi Yechim: Ikki Bosqichli Arxitektura Strategiyasi

Yuqoridagi kamchiliklarning aksariyati **"lokal server + norasmiy API'lar"** dizayn tanlovidan kelib chiqadi. Shu sababli ikkita rejim taklif qilinadi:

### 2.1. "Lite" Rejim (hozirgi arxitekturaga eng yaqin, lekin mustahkamlangan)
Lokal backend saqlanadi, lekin quyidagi tuzatishlar bilan:
- **Bitta o'rnatuvchi skript** (`install.py` yoki PyInstaller bilan yig'ilgan `.exe`/`.app`) — venv yaratish, kutubxonalarni o'rnatish, FFmpeg'ni avtomatik yuklab olish va PATH'ga qo'shishni **bitta bosishda** bajaradi.
- **Native Messaging Host** orqali ulanish — Chrome'ning rasmiy tavsiya etilgan usuli. Kengaytma backendni **avtomatik ishga tushiradi** (agar u ishlamayotgan bo'lsa), foydalanuvchi terminalni umuman ko'rmaydi.
- Server faqat `127.0.0.1`ga bog'lanadi **va** har bir so'rovda kengaytma tomonidan generatsiya qilingan tasodifiy tokenni (`X-Extension-Token` header) tekshiradi — shunday qilib boshqa veb-sahifalar undan foydalana olmaydi.
- Tizim tepasida (system tray) kichik status ikonkasi — server holatini ko'rsatadi, bir bosishda to'xtatish/qayta ishga tushirish imkonini beradi.

### 2.2. "Cloud" Rejim (haqiqiy ommaviy mahsulot uchun tavsiya etiladi)
Og'ir hisoblash (tarjima, TTS, FFmpeg) **bulutdagi serverga** ko'chiriladi:
- Foydalanuvchi faqat kengaytmani o'rnatadi — Python, FFmpeg, venv haqida umuman bilishi shart emas.
- Backend markazlashtirilgan serverda (masalan, Cloud Run / Fly.io / VPS) ishlaydi, natijada barcha foydalanuvchilar uchun **umumiy kesh** ishlaydi (mashhur video birinchi marta kimdir tomonidan dublyaj qilingach, boshqalar uchun zudlik bilan tayyor bo'ladi — bu 10-20 soatlik videolarda ayniqsa katta tezlik va xarajat tejaydi).
- Rasmiy, pullik-lekin-barqaror provayderlar ishlatiladi (quyidagi 3-bo'limga qarang), shu bilan "norasmiy API" xavfi butunlay bartaraf etiladi.

> **Tavsiya:** MVP uchun 2.1 (Lite), keyingi bosqichda 2.2 (Cloud) ga o'tish — ikkalasi ham bir xil `translator.py` / `tts_engine.py` interfeysidan foydalanadigan qilib loyihalanadi, shunda kod deyarli o'zgarmaydi.

---

## 3. Komponent Darajasidagi Tuzatishlar

### 3.1. `transcriber.py` — Subtitrsiz Videolar Muammosi Hal Qilindi
Eski: faqat YouTube subtitrlariga tayanadi → subtitr yo'q video = ishlamaydi.

**Yangi zanjir (fallback chain):**
1. `youtube_transcript_api` — rasmiy/avto subtitr (eng tez, bepul).
2. Topilmasa → `yt-dlp --write-auto-subs` (zaxira).
3. **Ikkalasi ham topilmasa** → audio avtomatik yuklab olinadi va **mahalliy Whisper (`faster-whisper`, `small`/`base` model)** orqali nutqdan matnga aylantiriladi (ASR). Bu — eng katta funksional kengaytma: endi **har qanday video**, jumladan jonli efirlar va yangi yuklangan kontent ham dublyaj qilinishi mumkin.
4. Whisper natijasi sekinroq bo'lgani uchun, foydalanuvchiga popup orqali aniq ko'rsatiladi: `"Subtitr topilmadi — AI orqali nutq tanilmoqda (biroz sekinroq bo'lishi mumkin)"`.

### 3.2. `translator.py` — Ko'p Bosqichli Zaxira Zanjiri
Eski: Google GTX (norasmiy) → OpenRouter bepul model.

**Yangi zanjir:**
1. Foydalanuvchi tanlagan asosiy dvijok (Google GTX **yoki** rasmiy provayder — quyida).
2. Muvaffaqiyatsiz bo'lsa → OpenRouter'dagi tanlangan model.
3. U ham muvaffaqiyatsiz bo'lsa → keshdagi eng oxirgi ishlagan dvijokka avtomatik qaytish.
4. **Ixtiyoriy rasmiy provayderlar** (agar foydalanuvchi o'z kalitini kiritsa): Azure Translator yoki DeepL API — bular kafolatlangan SLA va barqarorlikka ega, lekin pullik. Popup'da "Bepul (beqaror bo'lishi mumkin)" va "Pullik (kafolatlangan barqaror)" deb aniq belgilanadi.
5. Har bir dvijokning muvaffaqiyat/xato statistikasi popup'da jonli ko'rsatiladi (allaqachon rejalashtirilgan "AI/Google hisoblagichi" kengaytiriladi).

### 3.3. `tts_engine.py` — Ovoz Barqarorligi
Eski: faqat norasmiy Edge Neural TTS.

**Yangi zanjir:**
1. Edge Neural TTS (bepul, sifatli, lekin norasmiy — birinchi tanlov sifatida qoladi).
2. Muvaffaqiyatsiz bo'lsa → mahalliy **Piper TTS** (ochiq manba, offline, o'zbek tili uchun community modeli) zaxira sifatida ishlaydi — internet yo'q bo'lsa ham ishlashda davom etadi.
3. Ixtiyoriy: Azure Cognitive Services Speech (rasmiy, pullik, eng barqaror) — foydalanuvchi o'z kalitini kiritganda.
4. **Qo'shiq/musiqa aniqlash:** agar segmentda musiqiy ohang ustunlik qilsa (energiya spektri tahlili yoki YouTube toifasi orqali aniqlanadi), tizim standart dublyaj o'rniga foydalanuvchiga tanlov beradi: *"Bu qo'shiq — to'liq dublyaj (tabiiy bo'lmasligi mumkin) yoki faqat subtitr ko'rsatish"*.
5. `IN_FLIGHT_TASKS` qulfi va `atempo` FFmpeg yechimi **saqlanadi** — bu qism yaxshi ishlagan, faqat endi qulf **video ID + engine + model** birikmasiga bog'lanadi (oldingi versiyada faqat matn hash'i ishlatilgani sababli, xato dvijokdan kelgan audio kesh bilan aralashib ketishi mumkin edi).

### 3.4. `server.py` — Ildizdan Barqarorlik
- Windows Proactor patchi **olib tashlanadi** — buning o'rniga audio uzatish `StreamingResponse` + qisqa muddatli HTTP Range so'rovlari orqali amalga oshiriladi (brauzer standart audio bufferlash mexanizmidan foydalanadi), bu esa uzun TCP ulanishini umuman kerak qilmaydi va WinError 10054'ni ildizidan yo'q qiladi.
- Har bir so'rovda `Origin` header tekshiriladi: faqat `chrome-extension://<extension_id>` dan kelgan so'rovlar qabul qilinadi.
- `/api/dub` endpointiga **rate limiting** (masalan, `slowapi`) qo'shiladi — bir xil video_id uchun ketma-ket ortiqcha so'rovlarning oldini oladi.
- Kesh uchun **avtomatik tozalash siyosati**: `cache/` papkasi 2 GB dan oshsa yoki fayllar 30 kundan ortiq ishlatilmagan bo'lsa, avtomatik o'chiriladi (LRU siyosati).

### 3.5. Chrome Extension — Manifest V3 To'liqligi
- **Background service worker (`background.js`)** qo'shiladi: kengaytma holatini boshqaradi, backend bilan native messaging orqali aloqani ushlab turadi, bir nechta YouTube tab'ini bir vaqtda kuzatadi.
- Xatolik jurnali: `chrome.storage.local`ga oxirgi 50 ta xatolik saqlanadi, popup'da "Diagnostika" bo'limi orqali ko'rish va nusxalash mumkin (support uchun juda foydali).
- Klaviatura yorlig'i (masalan, `Alt+U`) — dublyajni tez yoqish/o'chirish uchun (`commands` API).
- Kengaytma versiyasi va o'zgarishlar jurnali (`CHANGELOG.md`) popup pastida ko'rsatiladi.

---

## 4. Xavfsizlik va Maxfiylik — Aniq Siyosat

- Backend faqat `127.0.0.1`da ishlaydi, tashqi tarmoqqa **hech qachon** ochilmaydi.
- Kengaytma-backend aloqasi tasodifiy token bilan himoyalanadi (har o'rnatishda generatsiya qilinadi, `chrome.storage.local`da saqlanadi).
- `.env` fayli `.gitignore`da qoladi, qo'shimcha ravishda repo darajasida "secret scanning" (masalan, `gitleaks`) CI bosqichi qo'shiladi.
- Foydalanuvchiga popup'da aniq matn ko'rsatiladi: video sarlavhasi/subtitr matni tarjima uchun tashqi xizmatlarga (Google/OpenRouter/Azure) yuborilishi — va bu ixtiyoriy ravishda o'chirib qo'yilishi (faqat lokal Whisper + Piper bilan 100% offline rejim) mumkinligi.

---

## 5. Sifat Kafolati (yo'qolgan qism)

- `tests/` papkasi: `pytest` asosida `transcriber.py`, `translator.py`, `tts_engine.py` uchun alohida unit-testlar (mock HTTP javoblari bilan, tashqi xizmatlarga real so'rov yubormasdan).
- `test_pipeline.py` — integratsion (end-to-end) test sifatida saqlanadi, lekin endi CI'da (GitHub Actions) har bir push'da avtomatik ishga tushadi.
- Xato holatlarini sun'iy simulyatsiya qiluvchi testlar: "OpenRouter 500 qaytarsa", "subtitr topilmasa", "FFmpeg PATH'da bo'lmasa" — har biri uchun tizim to'g'ri fallback qilishini tekshiruvchi testlar.

---

## 6. Eski Muammolar vs Yangi Ildizdan Yechimlar (Qiyosiy Jadval)

| Eski Muammo | Eski Yechim (Patch) | Yangi Ildizdan Yechim |
|---|---|---|
| `WinError 10054` | Proactor'ga xavfsiz patch | Uzoq TCP ulanish o'rniga qisqa HTTP Range so'rovlar — muammo umuman yuzaga kelmaydi |
| `WinError 32` (0 baytli fayl) | `IN_FLIGHT_TASKS` qulfi | Saqlanadi + kesh kaliti endi engine/model'ni ham hisobga oladi |
| Subtitr yo'q video | Qo'llab-quvvatlanmaydi | Whisper ASR zaxira zanjiri qo'shildi |
| Norasmiy Google/Edge API | Hujjatlashtirilmagan xavf sifatida qoldirilgan | Ko'p bosqichli fallback + ixtiyoriy rasmiy (pullik) provayderlar |
| Qo'lda backend ishga tushirish | `run_backend.bat` | Native Messaging orqali avtomatik ishga tushirish + bitta o'rnatuvchi |
| Xavfsizlik nazorati yo'qligi | Faqat `127.0.0.1` bog'lanish | + Origin tekshiruvi + token autentifikatsiya + rate limiting |
| Kesh cheksiz o'sishi | Nazoratsiz | LRU asosida avtomatik tozalash (2 GB chegarasi) |

---

## 7. Yangilangan O'rnatish Tajribasi (Foydalanuvchi Nuqtai Nazaridan)

**Eski jarayon (7 qadam, texnik bilim talab qiladi):** venv yaratish → pip install → .env sozlash → ikonka generatsiya → test ishga tushirish → serverni qo'lda yoqish → kengaytmani "Load unpacked" orqali qo'shish.

**Yangi jarayon (2 qadam, texnik bilim talab qilmaydi):**
1. Chrome Web Store'dan kengaytmani o'rnatish (bitta bosish).
2. Birinchi ishga tushirishda kengaytma avtomatik backend o'rnatuvchisini yuklab olishni taklif qiladi (fon rejimida, progress-bar bilan) — foydalanuvchi terminal ko'rmaydi.

Shundan so'ng YouTube'da istalgan videoni ochib, "UZ" tugmasini bosish yetarli.

---

## 8. Kelajakdagi Yo'nalishlar (Roadmap)

1. Boshqa tillarga ham kengaytirish (faqat o'zbekchaga emas — arxitektura allaqachon buni qo'llab-quvvatlaydi, faqat `target_lang` parametrini qo'shish kifoya).
2. Umumiy (community) kesh — mashhur videolar uchun dublyajni foydalanuvchilar orasida bulutda ulashish, hisoblash xarajatlarini keskin kamaytiradi.
3. Mobil qo'llab-quvvatlash (Kiwi Browser kabi Chromium-asosli mobil brauzerlar uchun moslashtirish).
4. Foydalanuvchi lug'ati — atash/atamalarni qo'lda to'g'irlash imkoniyati (masalan, ism-familiyalarni noto'g'ri tarjima qilmaslik uchun).

---

## 9. Xulosa

Asl loyihaning **algoritmik yadrosi** (mazmuniy gap guruhlash, siljuvchi oyna, tezkor sinxronizatsiya, FFmpeg tezlashtirish) yaxshi ishlab chiqilgan va saqlanishi kerak. Ammo mahsulot **oddiy foydalanuvchiga yetib borishi** uchun uchta narsa shart: (1) o'rnatishni avtomatlashtirish, (2) norasmiy/beqaror tashqi xizmatlarga bog'liqlikni kamaytiruvchi zaxira zanjirlari, va (3) xavfsizlik/monitoring qatlamini qo'shish. Ushbu hujjat aynan shu uchta yo'nalish bo'yicha aniq, amalga oshirilishi mumkin bo'lgan yechimlarni taqdim etadi.
