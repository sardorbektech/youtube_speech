# 🇺🇿 YouTube Uzbek Speaker (O'zbekcha Dublyaj Tizimi)

Ushbu loyiha YouTube dagi istalgan xorijiy videolarni o'zbek tilida yuqori sifatli, tabiiy neyron ovoz (TTS) va video bilan sekundma-sekund sinxronlashtirilgan holda ko'rish imkonini beruvchi Chrome Extension va Python (FastAPI) tizimidir.

---

## 🚀 Qanday Ishlatiladi (Bosqichma-bosqich)

### 1-Qadam: Backend Serverni Ishga Tushirish
Tizim o'zbekcha ovoz sintezi va subtitrlarni sinxronlashtirish uchun lokal serverdan foydalanadi:
- Loyiha papkasidagi **`run_backend.bat`** faylini ikki marta bosing (yoki terminalda quyidagini bajaring):
  ```powershell
  .\run_backend.bat
  ```
- Server `http://127.0.0.1:8000` manzilida ishga tushadi.

---

### 2-Qadam: Chrome Kengaytmasini (Extension) O'rnatish
1. Google Chrome brauzerini oching va manzil qatoriga yozing:
   ```
   chrome://extensions
   ```
2. Yuqori o'ng burchakdagi **"Developer mode"** (Dasturchi rejimi) tugmachasini yoqing.
3. Chap tomondagi **"Load unpacked"** (Paketsiz yuklash) tugmasini bosing.
4. Ochilgan oynada ushbu loyiha ichidagi **`extension`** papkasini tanlang.
5. Kengaytma brauzeringizga muvaffaqiyatli qo'shiladi!

---

### 3-Qadam: YouTube da Videoni Tomosha Qilish
1. YouTube da istalgan xorijiy videoni oching (masalan, inglizcha yoki ruscha video).
2. Video pleyerning pastki o'ng tomonida paydo bo'lgan **"🇺🇿 O'zbekcha"** tugmasini bosing (yoki yuqoridagi kengaytma belgisini bosib, "O'zbekcha Ovoz" ni yoqing).
3. Tizim avtomatik ravishda:
   - Asl video ovozini o'chiradi (0% yoki siz tanlagan fon darajasiga tushiradi).
   - Subtitrlarni o'zbek tiliga aniq tarjima qiladi.
   - Microsoft Edge Neural TTS orqali tabiiy inson ovozida sintezlaydi.
   - Ovoz uzunligini video vaqtiga FFmpeg orqali sekundma-sekund moslab beradi.
4. Maroq bilan o'zbek tilida tomosha qiling!

---

## ⚙️ Sozlamalar va Imkoniyatlar

- **🎙 Ovoz tanlash:**
  - `Madina (Ayol - uz-UZ-MadinaNeural)` — Mayin va tabiiy ayol ovozi.
  - `Sardor (Erkak - uz-UZ-SardorNeural)` — Rasmiy va jiddiy erkak ovozi.
- **🔊 Fon ovozi (Audio Ducking):**
  - `0%` — Asl video to'liq o'chiriladi (faqat o'zbekcha ovoz eshitiladi).
  - `5% - 20%` — Asl video musiqasi va effektlari kuchsiz orqa fonda qoladi (professional televizion dublyaj effekti).
- **⚡ Tezkor Kesh (Caching):**
  - Bir marta eshitilgan video yoki jumlalar keshlanadi va keyingi safar 0 soniya kutish bilan bir zumda ochiladi.

---

## 📁 Loyiha Strukturasi
```
YouTube Speaker/
├── .agents/
│   └── rules                    # Loyiha qoidalari va talablari
├── backend/
│   ├── transcriber.py           # Subtitrlarni olish va jumlalarga birlashtirish
│   ├── translator.py            # O'zbek tiliga Google Translate shlyuzi orqali tarjima
│   ├── tts_engine.py            # Edge Neural TTS va FFmpeg sinxronizatsiyasi
│   └── server.py                # FastAPI REST API serveri
├── extension/
│   ├── manifest.json            # Manifest V3 konfiguratsiyasi
│   ├── icons/                   # Kengaytma piktogrammalari
│   ├── popup/                   # Kengaytma boshqaruv oynasi (HTML, CSS, JS)
│   └── content/                 # YouTube pleyeri bilan sinxronizatsiya qiluvchi skript
├── run_backend.bat              # 1-klik bilan backendni yoqish
├── test_pipeline.py             # Avtomatlashtirilgan to'liq tizim sinovi
└── README.md                    # Loyiha qo'llanmasi
```
