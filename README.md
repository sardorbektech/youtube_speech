# 🇺🇿 YouTube Uzbek Speaker (YouTube Dublyaj Tizimi)

YouTube platformasidagi istalgan çet tili (ingliz, rus, turk, nemis va h.k.) videolarini real-vaqt rejimida tahlil qilib, ularni **Özbek**, **Qoraqalpoq**, **Rus** yoki **Ingliz** tillariga tabiiy neyron ovoz (Edge Neural TTS) orqali video bilan sekundma-sekund sinxron dublyaj qiluvçi professional Chrome Extension va FastAPI (Python) backend tizimi.

---

## 📌 1. Loyiha Haqida Qisqaça
- **Asosiy maqsad**: Foydalanuvçilarga xorijiy video kontentlarni öz ona tilida tabiiy inson ovozi bilan tomoşa qiliş imkonini yaratiş.
- **Asosiy imkoniyatlar**:
  - **Köp tilli qöllab-quvvatlaş**: 🇺🇿 Özbek (`uz`), 🇺🇿 Qoraqalpoq (`kaa`), 🇷🇺 Rus (`ru`), 🇬🇧 Ingliz (`en`).
  - **Gibrid tarjima arxitekturasi**:
    - *OpenAI LLM AI* — `gpt-5.6-luna` (standart GPT modeli), `gpt-4o`, `gpt-4o-mini` (töğridan-töğri rasmiy OpenAI API kaliti orqali).
    - *Google Translate (Semantik)* — 0.2s ultra-tezkor standart tarjima.
    - *Lokal Hugging Face AI* — `OvozifyLabs/nllb-200-uz-en-v1`, internetsiz işlaydi. Avval yuklanadi (2.5 GB): `python scripts/download_models.py --translation OvozifyLabs/nllb-200-uz-en-v1`
    - *Google Gemini* — `gemini-3.1-flash-lite`, bepul tarifi bor (`GEMINI_API_KEY`).
    - *OpenRouter* — `anthropic/claude-haiku-5.5` (pullik), `openrouter/free` va boşqa modellar.
    - *Qat'iy tanlov (Zero-Google Fallback)* — foydalanuvçi qaysi tarjima usulini tanlasa, faqat ösha olinadi (Google ga avtomatik ötib ketilmaydi).
    - *Veb Dizayn va Model Darhol Sinxronlaşuvi* — tarjima modeli özgartirilganda popup, YouTube suzuvçi nişoni (floating badge), subtitr va dublyaj taymline darhol bir vaqtda yangilanadi.
  - **Taşqi API-larni tejaş (Zero-Redundant Calls)**: Agar manba tili va dublyaj tili bir xil bölsa (`en` ➔ `en`, `ru` ➔ `ru`), tarjima API-lari umuman çaqirilmaydi (0 ta ortiqça sörov).
  - **In-Batch Deduplikatsiya**: Bir oynada takrorlanuvçi iboralar ("Thank you", "Okay") API ga faqat 1 marta yuboriladi.
  - **Podkastlar uçun köp ovozli ajratiş**: YouTube subtitrlaridagi suxandon belgilari (`>>`, `—`, `Host:`, `Guest:`) orqali har bir sözlovçining gapi öz vaqtida, boşqalari bilan aralaşmasdan ijro etiladi.
  - **Erkak va ayol ovozi (bepul, kalitsiz)**: "Avto" rejimda gapiruvçilar şu kompyuterda ajratiladi, erkakka Sardor, ayolga Madina ovozi beriladi. Tahlil tayyor bölgunça standart ovoz işlaydi.
  - **Tabiiy ritm**: audio sun'iy çözilmaydi. Tezlik odatda ±8% içida, faqat keçikiş 1.5 soniyadan oşsa 1.25x gaça.
  - **Asl ohangga moslaşiş**: balandlik, tezlik va ovoz kuçi asl gapiruvçiga qarab biroz özgaradi (yiğlaş yoki kuliş taqlid qilinmaydi).
  - **Subtitrsiz videolar**: nutq lokal Whisper (`base`) bilan matnga aylantiriladi. Model (~145 MB) birinçi işlatilganda yuklanadi. Bu paytda video asl holatida ketadi, nutq tanilsa dublyaj qöşiladi; nutq topilmasa (masalan, qöşiq) sababi aytiladi.
  - **Inglizça ovoz, uç daraja (bepul, kalitsiz)**: ingliz tiliga dublyajda gaplarni şu kompyuterdagi model aytadi, darajasi popup'da tanlanadi:
    - *Yaxşi* (odatda şu) — Supertonic 3, nutqdan tezroq gapiradi: video uzunligidan qat'i nazar 1–2 daqiqada boşlanadi. Ovozi asl aktyorning ohangiga ergaşadi: baqirsa balandroq va tezroq, sokin gapirsa pastroq.
    - *Örtaça* — Chatterbox Nano, hissiyotliroq, boşida bir neça daqiqa kutadi.
    - *Sifatli* — Chatterbox Turbo, eng tabiiy va eng sekin.

    Zaxira tugasa, video qisqa töxtab kutadi, gap taşlab ketilmaydi. Hissiyot belgisini faqat AI tarjimonlar qöyadi, Google tarjimada ohang matnning özidan olinadi. Model işlamasa, video töxtab turadi va Edge ovoziga ötişga ruxsat söraladi.
  - **Aktyorga öxşatiş** (ixtiyoriy, ingliz tilidan boşqa tillarda): dublyaj ovozining rangini videodagi odamga yaqinlaştiradi. Avval bir marta `.venv\Scripts\python.exe scripts/build_timbre_model.py` ni işga tuşiring (131 MB). Faqat özingiz köriş uçun: birovning ovoziga öxşatilgan yozuvni ruxsatisiz tarqatmang.
  - **Mustaqil ovozlar**: dastur YouTube ovoziga tegmaydi. YouTube balandligi YouTube pleyerida, dublyaj balandligi popup'da sozlanadi; birini öçirsangiz, ikkinçisi işlayveradi. YouTube ovozi öçiq bölsa, dastur dublyaj bilan birga musiqa va muhit tovuşlarini ham çaladi (asl nutqsiz).

Dastur yoqiq bölsa, video dublyaj tayyor bölguniça pauzada turadi va pleyerda taxminan neça soniya qolgani körinadi. Kutmasdan köriş uçun dublyajni öçiring (Alt+U).
  - **Uzluksiz ijro (Zero-Gap Playback)**: Boşlanğiç 4 ta audio segment darhol, qolganlari avans tariqasida (+3 ta) fonda yuklanadi.
  - **Ixçam Video Pleyer HUD**: Video boşlanganda 2.5 soniya `⏳ Dublyaj tayyorlanmoqda...` / `✅ Dublyaj tayyor` körinadi va ekranni toza qoldiriş uçun avtomatik yaşirinadi.
  - **Fondagi barqaror ijro**: Boşqa dasturlarga ötganda yoki brauzer minimallaştirilganda ham dublyaj töxtab qolmaydi.
  - **Avtomatik LRU Keş Tozalaş**: Keş hajmi 1.5 GB dan oşganda eng eski fayllar avtomatik tozalanadi.

---

## 💻 2. Tizim Talablari
- **Operatsion tizim**: Windows 10/11, macOS, Linux.
- **Python**: Versiya `3.11` yoki `3.12` (tavsiya etiladi).
- **Brauzer**: Google Chrome `110+`, Brave, Microsoft Edge yoki Chromium asosidagi boşqa brauzerlar.
- **FFmpeg**: Gapiruvçilarni ajratiş, nutqni taniş va audio konversiya uçun kerak.
- **GPU şart emas**: barça lokal modellar CPU'da işlaydi.

---

## 🛠 3. Muhitni Sozlaş (Installation)

### 3.1. Virtual Muhitni Yaratiş va Faollaştiriş
Loyiha papkasida terminalni (PowerShell yoki Bash) oçing:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS (Bash):**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3.2. Boğliqliklarni Örnatiş
Virtual muhit faollaştirilgaç:
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Gapiruvçilarni ajratiş va inglizça ovoz modellarini yuklaş (`install.bat` buni özi bajaradi, inglizça ovoz diskda ~730 MB egallaydi):
```bash
python scripts/download_models.py
```

### 3.3. Muhit Özgaruvçilari (`.env`)
Loyiha ildizidagi `.env.example` faylidan namuna olgan holda `.env` faylini yarating:
```bash
cp .env.example .env
```
Fayl mazmuni:
```env
# Google Gemini API kaliti (ixtiyoriy, bepul tarifi bor, aistudio.google.com/apikey)
GEMINI_API_KEY=your_gemini_api_key_here

# OpenAI API kaliti (ixtiyoriy, agar GPT-5.6 Luna, GPT-4o yoki GPT-4o mini tanlansa)
OPENAI_API_KEY=your_openai_api_key_here

# OpenRouter API kaliti (ixtiyoriy, agar OpenRouter LLM modellaridan foydalanmoqchi bo'lsangiz)
OPENROUTER_API_KEY=your_openrouter_api_key_here

# Log darajasi (ixtiyoriy, standart: INFO; sozlash: DEBUG, INFO, WARNING, ERROR)
LOG_LEVEL=INFO
```

---

## 🚀 4. Dasturni Işga Tuşiriş

### 4.1. Tezkor (Avtomatik) Işga Tuşiriş (Windows)
1. **`install.bat`** — Birinçi marta işga tuşirişda barça kutubxonalarni avtomatik sozlaydi.
2. **`run_backend.bat`** — Backend serverni bir bosiş bilan xavfsiz işga tuşiradi.

### 4.2. Qölda (Manual) Işga Tuşiriş
Virtual muhit faol holatda:
```bash
uvicorn backend.server:app --host 127.0.0.1 --port 8000
```
Server `http://127.0.0.1:8000` manzilida işlaydi.

### 4.3. Chrome Kengaytmasini (Extension) Örnatiş
1. Brauzerda manzil satriga `chrome://extensions` yozing.
2. Yuqori öng burçakdagi **"Developer mode"** (Dasturçi rejimi) kalitini yoqing.
3. Çap tomondagi **"Load unpacked"** (Paketsiz yuklaş) tugmasini bosing.
4. Uşbu loyihaning **`extension`** papkasini tanlang.
5. YouTube saytida istalgan videoni oçib, pleyer pastki burçagidagi **"UZ"** tugmasini bosing yoki klaviaturada **`Alt+U`** bosing!
6. Chrome YouTube uçun lokal tarmoqqa ruxsat sörasa, **Allow** bosing: aks holda kengaytma `127.0.0.1` dagi serverga ulana olmaydi.
7. Loyiha yangilangandan keyin `chrome://extensions` da kengaytmani qayta yuklang.

---

## 🧪 5. Testlarni Işga Tuşiriş va Sifat Nazorati

### 5.1. Pytest Testlarini Işga Tuşiriş:
```bash
.venv\Scripts\pytest tests/ -v
```

### 5.2. Test Coverage Hisobotini Oliş:
```bash
.venv\Scripts\pytest tests/ -v --cov=backend --cov-report=term-missing
```

### 5.3. Kod Sifatini Tekşiriş (Ruff Linter):
```bash
.venv\Scripts\ruff.exe check .
```

### 5.4. Kengaytma JavaScript Kodlarini Tekşiriş:
```bash
node --test tests/speech_sync.test.js tests/background_sound.test.js tests/ready_gate.test.js tests/popup_model.test.js tests/local_voice.test.js
node -c extension/content/speech_sync.js
node -c extension/content/content.js
node -c extension/popup/popup.js
node -c extension/background/background.js
```

---

## 📂 6. Loyiha Tuzilişi

```
YouTube Speaker/
│
├── backend/                        # Python FastAPI backend serveri
│   ├── __init__.py                 # Modul initsializatsiyasi
│   ├── server.py                   # REST API marshrutlari, xavfsizlik va fon AI vazifalari
│   ├── transcriber.py              # YouTube subtitrlarini tahlil qilish va podkastlarni ajratish
│   ├── translator.py               # Gibrid tarjima (Google Translate, Hugging Face, OpenRouter)
│   ├── tts_engine.py               # Edge Neural TTS ovoz sintezi (uslub, sukunatni qirqish, kesh)
│   ├── emotive/                    # Inglizça ovoz (Supertonic 3, Chatterbox): navbat, modellar, ovoz tanlaş
│   ├── speech_style.py             # Ovoz uslubi (rate/pitch/volume) va vaqtga sig'dirish
│   ├── prosody.py                  # Asl ohangdan Edge TTS sozlamalari
│   ├── voice_casting.py            # Gapiruvchiga ovoz tanlash
│   ├── transcription.py            # Subtitrsiz videolar uchun lokal Whisper
│   ├── diarization/                # Gapiruvchi va jinsni aniqlash (sherpa-onnx)
│   ├── uzbek_normalizer.py         # O'zbek tili fonetikasi, sonlar, belgilar va takrorlarni tozalash
│   └── logger.py                   # Strukturalangan markaziy logging moduli
│
├── extension/                      # Chrome Extension (Manifest V3)
│   ├── manifest.json               # Kengaytma manifest konfiguratsiyasi
│   ├── background/                 # Fon xizmati (background.js, global Alt+U hodisasi)
│   ├── content/                    # Video sahifasida ishlovchi content script (content.js, content.css)
│   ├── popup/                      # Foydalanuvchi sozlamalari oynasi (popup.html, popup.js, popup.css)
│   └── icons/                      # Kengaytma piktogrammalari (16x16, 32x32, 48x48, 128x128)
│
├── tests/                          # Pytest avtomatlashtirilgan testlar to'plami
│   ├── __init__.py
│   ├── test_server.py              # API endpointlari, xavfsizlik va tillar integratsiya testlari
│   ├── test_transcriber.py         # Subtitrlar, duduqlanishlar, podkast suxandonlari testlari
│   ├── test_translator.py          # Tarjima algoritmlari, kesh, deduplikatsiya, AI testlari
│   ├── test_voices.py              # Gapiruvchilar, ovoz tanlash, ritm, nutqni tanish
│   ├── test_emotive.py             # Inglizça ovoz navbati, xatolar va Edge ruxsati
│   ├── local_voice.test.js         # Inglizça ovozni kutiş va ruxsat oynasi
│   ├── speech_sync.test.js         # Kengaytma tezlik va ovoz hisoblari
│   └── test_tts.py                 # Ovozlar, Edge TTS va matn normalizatsiyasi testlari
│
├── cache/                          # Lokal kesh (subtitrlar, tarjimalar va generatsiya qilingan mp3lar)
│   ├── audio/                      # Sintez qilingan mp3 fayllari
│   └── transcripts/                # Yuklangan JSON subtitrlar
│
├── .env.example                    # Muhit o'zgaruvchilari namunasi (maxfiy ma'lumotlarsiz)
├── .gitignore                      # Git e'tibor bermasligi kerak bo'lgan fayllar ro'yxati
├── requirements.txt                # Python bog'liqliklari
├── pyproject.toml                  # Ruff va Pytest standart konfiguratsiyasi
├── GEMINI.md                       # Loyiha darajasidagi qoidalar va me'yorlar
├── ABOUT.md                        # Master Prompt va to'liq texnik spetsifikatsiya
├── install.bat                     # Bir bosishda o'rnatish skripti (Windows)
└── run_backend.bat                 # Serverni ishga tushirish skripti (Windows)
```

---

## ⌨️ 7. Tezkor Klaviatura Buyruqlari
- **`Alt+U`** — Dublyajni bir zumda yoqiş yoki öçiriş.
- **Mustaqil Ovoz Slayderi** — Asl YouTube ovoziga xalaqit bermasdan dublyaj ovoz balandligini (0%–100%) moslaştiriş.
- **Avtomatik Rejim** — Video özgartirilganda yangi video uçun dublyaj avtomatik moslaşadi.
