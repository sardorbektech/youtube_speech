# YouTube Uzbek Speaker — Loyiha Qoidalari va Standartlari (GEMINI.md)

Ushbu hujjat **YouTube Uzbek Speaker** loyihasiga xos arxitektura, kodlash standartlari, xavfsizlik va sinov talablarini belgilaydi. Agent va dasturchilar ushbu qoidalarga qat'iy rioya qilishlari shart.

---

## 1. Loyiha Maqsadi va Asosiy Arxitekturasi
- **Vazifasi**: YouTube videolari uchun real-vaqt rejimida ko'p tilli (o'zbek, rus, ingliz, qoraqalpoq) subtitr tahlili, semantik tarjimasi va tabiiy neyron ovozda (Edge TTS) video bilan sinxron dublyaj yaratish.
- **Tuzilishi**:
  - `backend/`: FastAPI asosidagi mahalliy REST API server (`127.0.0.1:8000`).
  - `extension/`: Chrome Extension (Manifest V3) — Content Script, Background Service Worker, Popup UI.
  - `tests/`: Pytest asosidagi unit va integration testlar to'plami.
  - `cache/`: Audio (.mp3) va subtitr (.json) fayllarining 1.5 GB limitli LRU keshi.

---

## 2. Dasturlash va Kodlash Me'yorlari

### 2.1. Python (Backend)
- **Versiya**: Python 3.11+.
- **Virtual Muhit**: Faqat `.venv` ichida ishlash shart. Global paket o'rnatish taqiqlanadi.
- **Strict Types / Type Hints**: Barcha funksiya va metodlarga to'liq `typing` (masalan: `list[dict]`, `str`, `Optional[float]`, `dict[str, Any]`) yozilishi shart.
- **Hujjatlashtirish (Docstrings)**: Har bir klass va funksiyaga uning vazifasi, argumentlari va qaytaradigan qiymatini ifodalovchi batafsil docstring yoziladi.
- **Linter va Formatter**: `ruff` orqali sintaktik tozalik va xatoliklar tekshiriladi (`.venv\Scripts\ruff.exe check backend/`).
- **Logging**:
  - Oddiy `print()` o'rniga `logging` modulidan foydalanilsin.
  - Log darajalari: `DEBUG` (kesh tekshiruvlari), `INFO` (segmentlar tayyorlanishi), `WARNING` (API limitlari), `ERROR` (kritik uzilishlar).
  - Maxfiy ma'lumotlar (API kalitlar, foydalanuvchi ma'lumotlari) loglarga chiqarilmasin.
- **Xatoliklarni boshqarish**:
  - `except: pass` yoki bo'sh `except Exception:` taqiqlanadi. Har qanday ushlangan istisno logga yozilishi yoki aniq qayta ishlanishi lozim.

### 2.2. JavaScript (Extension)
- **Standart**: Zamonaviy ECMAScript (ES2022+), qat'iy asinxron xatoliklarni boshqarish (`try/catch`).
- **DOM & Xavfsizlik**: `innerHTML` o'rniga xavfsiz `textContent` va element yaratish usullari qo'llansin (XSS hujumlaridan himoya).
- **Video Pleyer In-Sync**:
  - Video kadrlari bilan dublyaj 40ms aniqlikda tekshirilsin (`checkFastSync`).
  - Suxandon nutqi 0-sekunddan toza va jarangdor boshlansin (`seekOffset` xatosiz).
  - Segmentlar avans sifatida fonda yuklansin (boshlang'ich 4 ta, keyin har safar +3 ta).

---

## 3. Tashqi API va Resurslardan Tejamkor Foydalanish
- **Bir xil tillar uchun tarjimani to'liq chetlab o'tish (Zero-Redundant Calls)**:
  - Subtitr tili va foydalanuvchi tanlagan dublyaj tili bir xil bo'lsa (`en` ➔ `en`, `ru` ➔ `ru`, `uz` ➔ `uz`), tarjima API-lari (Google, OpenRouter, HF) **umuman chaqirilmaydi**.
  - Fondagi continuous AI worker ham bu holatda ishga tushirilmaydi.
- **In-Batch Deduplication**:
  - Bitta vaqt oynasidagi takroriy gaplar (masalan bir nechta "Thank you.") API ga faqat 1 marta yuboriladi va natijalar xaritalanadi.
- **Matnsiz Qismlar**:
  - Raqamlar, tinish belgilari va musiqa ramzlari (`[Music]`, `♪`) tarjimaga yuborilmasdan to'g'ridan-to'g'ri o'tkaziladi.

---

## 4. Xavfsizlik va Maxfiylik
- **Origin Himoyasi**: Backend server faqat `https://www.youtube.com` va `chrome-extension://` dan kelgan so'rovlarga ruxsat beradi; boshqa begona veb-saytlar bloklanadi (HTTP 403 Forbidden).
- **Maxfiy Kalitlar**: Agent hech qachon foydalanuvchining `.env` fayliga kirmaydi va uni o'qimaydi. Barcha kalitlar faqat tizim muhitidan olinadi. `.env.example` namunasi toza saqlanadi.

---

## 5. Testlash
- Har qanday kod o'zgarishidan so'ng quyidagi buyruqlar orqali testlar to'liq o'tishi shart:
  ```bash
  .venv\Scripts\pytest tests/ -v
  node -c extension/content/content.js
  node -c extension/popup/popup.js
  ```
- Test qamrovi doimiy ravishda yuqori darajada ushlab turiladi.
