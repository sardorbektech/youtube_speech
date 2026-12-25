# YouTube Uzbek Speaker — Loyiha Qoidalari va Standartlari (GEMINI.md)

Uşbu hujjat **YouTube Uzbek Speaker** loyihasiga xos arxitektura, kodlaş standartlari, xavfsizlik va sinov talablarini belgilaydi. Agent va dasturçilar uşbu qoidalarga qat'iy rioya qilişlari şart.

---

## 1. Loyiha Maqsadi va Asosiy Arxitekturasi
- **Vazifasi**: YouTube videolari uçun real-vaqt rejimida köp tilli (özbek, rus, ingliz, qoraqalpoq) subtitr tahlili, semantik tarjimasi va tabiiy neyron ovozda (Edge TTS) video bilan sinxron dublyaj yaratiş.
- **Tuzilişi**:
  - `backend/`: FastAPI asosidagi mahalliy REST API server (`127.0.0.1:8000`).
  - `extension/`: Chrome Extension (Manifest V3) — Content Script, Background Service Worker, Popup UI.
  - `tests/`: Pytest asosidagi unit va integration testlar töplami.
  - `cache/`: Audio (.mp3) va subtitr (.json) fayllarining 1.5 GB limitli LRU keşi.

---

## 2. Dasturlaş va Kodlaş Me'yorlari

### 2.1. Python (Backend)
- **Versiya**: Python 3.11+.
- **Virtual Muhit**: Faqat `.venv` içida işlaş şart. Global paket örnatiş taqiqlanadi.
- **Strict Types / Type Hints**: Barça funksiya va metodlarga töliq `typing` (masalan: `list[dict]`, `str`, `Optional[float]`, `dict[str, Any]`) yozilişi şart.
- **Hujjatlaştiriş (Docstrings)**: Har bir klass va funksiyaga uning vazifasi, argumentlari va qaytaradigan qiymatini ifodalovçi batafsil docstring yoziladi.
- **Linter va Formatter**: `ruff` orqali sintaktik tozalik va xatoliklar tekşiriladi (`.venv\Scripts\ruff.exe check backend/`).
- **Logging**:
  - Oddiy `print()` örniga `logging` modulidan foydalanilsin.
  - Log darajalari: `DEBUG` (keş tekşiruvlari), `INFO` (segmentlar tayyorlanişi), `WARNING` (API limitlari), `ERROR` (kritik uzilişlar).
  - Maxfiy ma'lumotlar (API kalitlar, foydalanuvçi ma'lumotlari) loglarga çiqarilmasin.
- **Xatoliklarni boşqariş**:
  - `except: pass` yoki böş `except Exception:` taqiqlanadi. Har qanday uşlangan istisno logga yozilişi yoki aniq qayta işlanişi lozim.

### 2.2. JavaScript (Extension)
- **Standart**: Zamonaviy ECMAScript (ES2022+), qat'iy asinxron xatoliklarni boşqariş (`try/catch`).
- **DOM & Xavfsizlik**: `innerHTML` örniga xavfsiz `textContent` va element yaratiş usullari qöllansin (XSS hujumlaridan himoya).
- **Video Pleyer In-Sync**:
  - Video kadrlari bilan dublyaj 40ms aniqlikda tekşirilsin (`checkFastSync`).
  - Suxandon nutqi 0-sekunddan toza va jarangdor boşlansin (`seekOffset` xatosiz).
  - Segmentlar avans sifatida fonda yuklansin (boşlanğiç 4 ta, keyin har safar +3 ta).

---

## 3. Taşqi API va Resurslardan Tejamkor Foydalaniş
- **Bir xil tillar uçun tarjimani töliq çetlab ötiş (Zero-Redundant Calls)**:
  - Subtitr tili va foydalanuvçi tanlagan dublyaj tili bir xil bölsa (`en` ➔ `en`, `ru` ➔ `ru`, `uz` ➔ `uz`), tarjima API-lari (Google, OpenRouter, HF) **umuman çaqirilmaydi**.
  - Fondagi continuous AI worker ham bu holatda işga tuşirilmaydi.
- **In-Batch Deduplication**:
  - Bitta vaqt oynasidagi takroriy gaplar (masalan bir neçta "Thank you.") API ga faqat 1 marta yuboriladi va natijalar xaritalanadi.
- **Matnsiz Qismlar**:
  - Raqamlar, tiniş belgilari va musiqa ramzlari (`[Music]`, `♪`) tarjimaga yuborilmasdan töğridan-töğri ötkaziladi.

---

## 4. Xavfsizlik va Maxfiylik
- **Origin Himoyasi**: Backend server faqat `https://www.youtube.com` va `chrome-extension://` dan kelgan sörovlarga ruxsat beradi; boşqa begona veb-saytlar bloklanadi (HTTP 403 Forbidden).
- **Maxfiy Kalitlar**: Agent heç qaçon foydalanuvçining `.env` fayliga kirmaydi va uni öqimaydi. Barça kalitlar faqat tizim muhitidan olinadi. `.env.example` namunasi toza saqlanadi.

---

## 5. Testlaş
- Har qanday kod özgarişidan söng quyidagi buyruqlar orqali testlar töliq ötişi şart:
  ```bash
  .venv\Scripts\pytest tests/ -v
  node -c extension/content/content.js
  node -c extension/popup/popup.js
  ```
- Test qamrovi doimiy ravişda yuqori darajada uşlab turiladi.
