# 🇺🇿 YouTube Uzbek Speaker (YouTube Dublyaj Tizimi)

YouTube platformasidagi istalgan chet tili (ingliz, rus, turk, nemis va h.k.) videolarini real-vaqt rejimida tahlil qilib, ularni **O'zbek**, **Qoraqalpoq**, **Rus** yoki **Ingliz** tillariga tabiiy neyron ovoz (Edge Neural TTS) orqali video bilan sekundma-sekund sinxron dublyaj qiluvchi professional Chrome Extension va FastAPI (Python) backend tizimi.

---

## 📌 1. Loyiha Haqida Qisqacha
- **Asosiy maqsad**: Foydalanuvchilarga xorijiy video kontentlarni o'z ona tilida tabiiy inson ovozi bilan tomosha qilish imkonini yaratish.
- **Asosiy imkoniyatlar**:
  - **Ko'p tilli qo'llab-quvvatlash**: 🇺🇿 O'zbek (`uz`), 🇺🇿 Qoraqalpoq (`kaa`), 🇷🇺 Rus (`ru`), 🇬🇧 Ingliz (`en`).
  - **Gibrid tarjima arxitekturasi**:
    - *OpenAI LLM AI* — `gpt-5.6-luna` (standart GPT modeli), `gpt-4o`, `gpt-4o-mini` (to'g'ridan-to'g'ri rasmiy OpenAI API kaliti orqali).
    - *Google Translate (Semantik)* — 0.2s ultra-tezkor standart tarjima.
    - *Lokal Hugging Face AI* — `OvozifyLabs/nllb-200-uz-en-v1` va `tahrirchi/dilmash` maxsus neyron modellari.
    - *OpenRouter LLM AI* — `openrouter/free`, `gemini-2.0-flash` va boshqa zamonaviy modellar.
    - *Qat'iy tanlov (Zero-Google Fallback)* — foydalanuvchi qaysi tarjima usulini tanlasa, faqat o'sha olinadi (Google ga avtomatik o'tib ketilmaydi).
    - *Veb Dizayn va Model Darhol Sinxronlashuvi* — tarjima modeli o'zgartirilganda popup, YouTube suzuvchi nishoni (floating badge), subtitr va dublyaj taymline darhol bir vaqtda yangilanadi.
  - **Tashqi API-larni tejash (Zero-Redundant Calls)**: Agar manba tili va dublyaj tili bir xil bo'lsa (`en` ➔ `en`, `ru` ➔ `ru`), tarjima API-lari umuman chaqirilmaydi (0 ta ortiqcha so'rov).
  - **In-Batch Deduplikatsiya**: Bir oynada takrorlanuvchi iboralar ("Thank you", "Okay") API ga faqat 1 marta yuboriladi.
  - **Podkastlar uchun ko'p ovozli ajratish**: YouTube subtitrlaridagi suxandon belgilari (`>>`, `—`, `Host:`, `Guest:`) orqali har bir so'zlovchining gapi o'z vaqtida, boshqalari bilan aralashmasdan ijro etiladi.
  - **Uzluksiz ijro (Zero-Gap Playback)**: Boshlang'ich 4 ta audio segment darhol, qolganlari avans tariqasida (+3 ta) fonda yuklanadi.
  - **Ixcham Video Pleyer HUD**: Video boshlanganda 2.5 soniya `⏳ Dublyaj tayyorlanmoqda...` / `✅ Dublyaj tayyor` ko'rinadi va ekranni toza qoldirish uchun avtomatik yashirinadi.
  - **Fondagi barqaror ijro**: Boshqa dasturlarga o'tganda yoki brauzer minimallashtirilganda ham dublyaj to'xtab qolmaydi.
  - **Avtomatik LRU Kesh Tozalash**: Kesh hajmi 1.5 GB dan oshganda eng eski fayllar avtomatik tozalanadi.

---

## 💻 2. Tizim Talablari
- **Operatsion tizim**: Windows 10/11, macOS, Linux.
- **Python**: Versiya `3.11` yoki `3.12` (tavsiya etiladi).
- **Brauzer**: Google Chrome `110+`, Brave, Microsoft Edge yoki Chromium asosidagi boshqa brauzerlar.
- **FFmpeg**: Ovoz tempini o'zgartirish va audio konversiya uchun tizimda o'rnatilgan bo'lishi tavsiya etiladi.

---

## 🛠 3. Muhitni Sozlash (Installation)

### 3.1. Virtual Muhitni Yaratish va Faollashtirish
Loyiha papkasida terminalni (PowerShell yoki Bash) oching:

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

### 3.2. Bog'liqliklarni O'rnatish
Virtual muhit faollashtirilgach:
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 3.3. Muhit O'zgaruvchilari (`.env`)
Loyiha ildizidagi `.env.example` faylidan namuna olgan holda `.env` faylini yarating:
```bash
cp .env.example .env
```
Fayl mazmuni:
```env
# OpenAI API kaliti (ixtiyoriy, agar GPT-5.6 Luna, GPT-4o yoki GPT-4o mini tanlansa)
OPENAI_API_KEY=your_openai_api_key_here

# OpenRouter API kaliti (ixtiyoriy, agar OpenRouter LLM modellaridan foydalanmoqchi bo'lsangiz)
OPENROUTER_API_KEY=your_openrouter_api_key_here

# Log darajasi (ixtiyoriy, standart: INFO; sozlash: DEBUG, INFO, WARNING, ERROR)
LOG_LEVEL=INFO
```

---

## 🚀 4. Dasturni Ishga Tushirish

### 4.1. Tezkor (Avtomatik) Ishga Tushirish (Windows)
1. **`install.bat`** — Birinchi marta ishga tushirishda barcha kutubxonalarni avtomatik sozlaydi.
2. **`run_backend.bat`** — Backend serverni bir bosish bilan xavfsiz ishga tushiradi.

### 4.2. Qo'lda (Manual) Ishga Tushirish
Virtual muhit faol holatda:
```bash
uvicorn backend.server:app --host 127.0.0.1 --port 8000 --reload
```
Server `http://127.0.0.1:8000` manzilida ishlaydi.

### 4.3. Chrome Kengaytmasini (Extension) O'rnatish
1. Brauzerda manzil satriga `chrome://extensions` yozing.
2. Yuqori o'ng burchakdagi **"Developer mode"** (Dasturchi rejimi) kalitini yoqing.
3. Chap tomondagi **"Load unpacked"** (Paketsiz yuklash) tugmasini bosing.
4. Ushbu loyihaning **`extension`** papkasini tanlang.
5. YouTube saytida istalgan videoni ochib, pleyer pastki burchagidagi **"UZ"** tugmasini bosing yoki klaviaturada **`Alt+U`** bosing!

---

## 🧪 5. Testlarni Ishga Tushirish va Sifat Nazorati

Loyihada barcha modullar unit va integration testlar bilan 100% to'liq qamrab olingan.

### 5.1. Pytest Testlarini Ishga Tushirish:
```bash
.venv\Scripts\pytest tests/ -v
```
*Natija: 41 ta test barchasi 100% muvaffaqiyatli o'tadi (`41 passed`).*

### 5.2. Test Coverage Hisobotini Olish:
```bash
.venv\Scripts\pytest tests/ -v --cov=backend --cov-report=term-missing
```

### 5.3. Kod Sifatini Tekshirish (Ruff Linter):
```bash
.venv\Scripts\ruff.exe check .
```

### 5.4. Kengaytma JavaScript Kodlarini Tekshirish:
```bash
node -c extension/content/content.js
node -c extension/popup/popup.js
node -c extension/background/background.js
```

---

## 📂 6. Loyiha Tuzilishi

```
YouTube Speaker/
│
├── backend/                        # Python FastAPI backend serveri
│   ├── __init__.py                 # Modul initsializatsiyasi
│   ├── server.py                   # REST API marshrutlari, xavfsizlik va fon AI vazifalari
│   ├── transcriber.py              # YouTube subtitrlarini tahlil qilish va podkastlarni ajratish
│   ├── translator.py               # Gibrid tarjima (Google Translate, Hugging Face, OpenRouter)
│   ├── tts_engine.py               # Edge Neural TTS ovoz sintezi va atempo time-stretching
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
- **`Alt+U`** — Dublyajni bir zumda yoqish yoki o'chirish.
- **Mustaqil Ovoz Slayderi** — Asl YouTube ovoziga xalaqit bermasdan dublyaj ovoz balandligini (0%–100%) moslashtirish.
- **Avtomatik Rejim** — Video o'zgartirilganda yangi video uchun dublyaj avtomatik moslashadi.
