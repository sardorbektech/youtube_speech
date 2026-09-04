# 🇺🇿 YouTube Uzbek Speaker (O'zbekcha Dublyaj Tizimi)

YouTube dagi istalgan videolarni o'zbek tilida yuqori sifatli, tabiiy neyron ovoz (TTS) va video bilan sekundma-sekund sinxronlashtirilgan holda ko'rish imkonini beruvchi Chrome Extension va Python (FastAPI) tizimi (v7.4).

---

## 🚀 Qanday Ishlatiladi (Bosqichma-bosqich)

### 1-Qadam: Avtomatik O'rnatish
- Loyiha papkasidagi **`install.bat`** faylini ikki marta bosing.
- Skript avtomatik ravishda `.venv` muhitini yaratadi, kerakli kutubxonalarni (jumladan `transformers`, `torch`, `edge-tts`) o'rnatadi va barcha testlarni o'tkazadi.

### 2-Qadam: Backend Serverni Ishga Tushirish
- Loyiha papkasidagi **`run_backend.bat`** faylini ikki marta bosing.
- Server `http://127.0.0.1:8000` manzilida xavfsiz va barqaror ishga tushadi.

### 3-Qadam: Chrome Kengaytmasini (Extension) O'rnatish
1. Google Chrome brauzerini oching va manzil qatoriga yozing: `chrome://extensions`
2. Yuqori o'ng burchakdagi **"Developer mode"** (Dasturchi rejimi) tugmachasini yoqing.
3. Chap tomondagi **"Load unpacked"** (Paketsiz yuklash) tugmasini bosing.
4. Ushbu loyiha ichidagi **`extension`** papkasini tanlang.

### 4-Qadam: YouTube da Foydalanish
1. YouTube da istalgan xorijiy videoni oching.
2. Pleyerning pastki o'ng tomonidagi **"UZ"** tugmasini bosing yoki klaviaturada **`Alt+U`** bosing!
3. 0.8 soniyada video o'zbek tilida tabiiy neyron ovozda yangraydi!

---

## ⚙️ Tarjima Dvijoklari va Modellar

- **🌐 Google Translate (Semantik) ⭐ Standart & Ultra-tezkor:**
  - 0.2 soniyada tarjima qiladi, hech qanday qo'shimcha resurs yoki token talab qilmaydi.
- **🤗 Hugging Face Maxsus Modellari:**
  - **`OvozifyLabs/nllb-200-uz-en-v1`**: O'zbek tili uchun maxsus moslashtirilgan NLLB-200 modeli.
  - **`tahrirchi/dilmash`**: Qoraqalpoq, O'zbek, Rus va Ingliz tillari uchun maxsus o'qitilgan neyron tarjima modeli (Dilmash corpus).
  - Kengaytma popupidagi "Tarjima Usuli / Modeli" menyusidan bir zumda tanlanadi.
- **🤖 OpenRouter AI:**
  - Bepul yoki pullik LLM modellar (`openrouter/free`, `gemini-2.0-flash`, `llama-3.3-70b`).
  - Agar tanlangan AI model ishlamay qolsa, avtomatik ravishda Google Translate ga o'tiladi va ekranda aniq ogohlantirish ko'rsatiladi.

---

## 🎙 Ovozlar (TTS)
- **Sardor (Erkak - `uz-UZ-SardorNeural`)** — Standart, jiddiy va rasmiy ovoz.
- **Madina (Ayol - `uz-UZ-MadinaNeural`)** — Mayin va tabiiy ayol ovozi.

---

## ⌨️ Tezkor Boshqaruv
- **`Alt+U`** — Dublyajni bir zumda yoqish / to'xtatish.
- **Mustaqil Ovoz Slayderi** — YouTube asl ovoziga tegmasdan, tarjima ovozi balandligini (0%–100%) alohida boshqarish.

---

## 🧪 Sifat Kafolati (Testlar)
Barcha modullar to'liq testlangan:
```bash
.venv\Scripts\pytest tests/ -v
.venv\Scripts\python test_pipeline.py
```
Natija: 100% muvaffaqiyatli (`13 passed`).
