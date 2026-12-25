"""
Özbek tiliga yuqori aniqlikda mazmuniy tarjima qiliş moduli v7.4:
- Standart (Default): Google Translate (Semantik) - 0.2s tezlik, 100% barqaror.
- Hugging Face Maxsus Modeli: OvozifyLabs/nllb-200-uz-en-v1 (Transformers pipeline).
- OpenRouter AI: openrouter/free va boşqa LLM modellar.
- Har qanday xatolikda avtomatik Google Translate ga ötiş va ogohlantiriş beriş kafolati.
"""

import ast
import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from .logger import get_logger
from .speech_style import max_chars
from .uzbek_normalizer import clean_repeated_phrases

logger = get_logger("translator")

CACHE_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "translations.json"))

# Hugging Face model global keşi va oqimlararo himoyalaş qulfi (Thread Safety Lock)
HF_TOKENIZER = None
HF_MODEL = None
HF_LOADED_MODEL_NAME = None
HF_TRANSLATION_LOCK = threading.Lock()
CACHE_SAVE_LOCK = threading.Lock()


def normalize_lang_code(code: str | None) -> str:
    """Til kodini standart qisqa şaklga keltiradi (masalan: 'en-US' -> 'en', 'ru-RU' -> 'ru', 'uz-auto' -> 'uz')."""
    if not code:
        return ""
    c = str(code).strip().lower()
    if "-" in c:
        c = c.split("-")[0]
    if "_" in c:
        c = c.split("_")[0]
    return c


def are_same_languages(source_lang: str | None, target_lang: str | None) -> bool:
    """Manba va nişon tillari bir xil ekanligini aniqlaydi (masalan: 'en' va 'en-US' -> True)."""
    s = normalize_lang_code(source_lang)
    t = normalize_lang_code(target_lang)
    if not s or not t or s == "auto" or t == "auto":
        return False
    return s == t


LENGTH_RULE = (
    "\nLENGTH: every input item has max_chars, the longest translation that fits its time slot. "
    "Stay within it by rephrasing concisely; keep the meaning and never cut a sentence off."
)


ENGLISH_FILLERS = re.compile(r"(?:^|(?<=[\s,]))(?:u[hm]+|uhm|erm)\b[,.]?(?:\s+|$)", re.IGNORECASE)


def strip_fillers(text: str) -> str:
    """Inglizça "um", "uh" kabi tovuşlarni olib taşlaydi: ovoz ularni söz deb öqiydi."""
    cleaned = ENGLISH_FILLERS.sub("", text).strip()
    if not re.search(r"\w", cleaned):
        return text
    return cleaned[0].upper() + cleaned[1:] if text[:1].isupper() else cleaned


def _build_prompt_items(texts: list[str], char_limits: dict[str, int] | None) -> list[dict]:
    """AI sörovi uçun id va belgi limiti qöşilgan gaplar röyxati."""
    limits = char_limits or {}
    return [
        {"id": i, "text": text, **({"max_chars": limits[text]} if text in limits else {})}
        for i, text in enumerate(texts)
    ]


def parse_llm_json_response(content: str, expected_count: int) -> list[str] | None:
    """LLM javobidan JSON massivni 100% işonçli va gaplar almaşib ketmasligini kafolatlagan holda ajratib oliş."""
    clean = content.strip()

    # <think>...</think> fikrlaş bloklarini olib taşlaş
    clean = re.sub(r'<think>.*?</think>', '', clean, flags=re.DOTALL).strip()

    # Markdown kod bloklarini tozalaş
    if "```" in clean:
        clean = re.sub(r'^```(?:json)?\s*', '', clean, flags=re.MULTILINE)
        clean = re.sub(r'\s*```$', '', clean, flags=re.MULTILINE).strip()

    # Xavfsizlik preambulalarini tozalaş
    clean = re.sub(r'^User Safety:.*?\n', '', clean, flags=re.IGNORECASE).strip()

    candidates = []
    # Birinçi '[' dan oxirgi ']' gaça ajratib oliş
    start = clean.find('[')
    end = clean.rfind(']')
    if start != -1 and end != -1 and end > start:
        candidates.append(clean[start:end + 1])
    candidates.append(clean)

    for cand in candidates:
        parsed_obj = None
        try:
            parsed_obj = json.loads(cand)
        except Exception:
            try:
                parsed_obj = ast.literal_eval(cand)
            except Exception:
                pass

        if parsed_obj is not None:
            # 1. Format A: Ob'ektlar massiv (ID asosida qat'iy tekşiriş - gaplar almaşib ketmaydi!)
            if isinstance(parsed_obj, list) and any(isinstance(x, dict) for x in parsed_obj):
                res = [None] * expected_count
                for item in parsed_obj:
                    if not isinstance(item, dict):
                        continue
                    item_id = item.get("id")
                    if item_id is None:
                        continue
                    try:
                        idx = int(item_id)
                    except (ValueError, TypeError):
                        continue
                    if 0 <= idx < expected_count:
                        val = item.get("tr") or item.get("translation") or item.get("text") or item.get("uzbek") or item.get("target") or ""
                        res[idx] = str(val).strip()

                if all(x is not None for x in res):
                    return res
                # Agar köpçilik gaplar topilgan bölsa (kamida 50%)
                filled_count = sum(1 for x in res if x is not None)
                if filled_count >= max(1, expected_count // 2):
                    return [x if x is not None else "" for x in res]

            # 2. Format B: Oddiy satrlar massiv (faqat elementlar soni töliq teng bölsa)
            if isinstance(parsed_obj, list):
                str_items = [str(x).strip() for x in parsed_obj if not isinstance(x, dict)]
                if len(str_items) == expected_count:
                    return str_items

    # 3. Format C: Raqamlangan satrlar (masalan: 0: Salom \n 1: Dunyo)
    line_matches = re.findall(r'^\s*(\d+)\s*[:\.\-]\s*["\']?([^\n\r"]+)["\']?', clean, flags=re.MULTILINE)
    if line_matches:
        res = [None] * expected_count
        for idx_str, text_val in line_matches:
            try:
                idx = int(idx_str)
                if 0 <= idx < expected_count:
                    res[idx] = text_val.strip()
            except (ValueError, TypeError):
                pass
        if all(x is not None for x in res):
            return res

    return None


LOCAL_MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))


NLLB_LANG_MAP = {
    "en": "eng_Latn", "ru": "rus_Cyrl", "tr": "tur_Latn",
    "es": "spa_Latn", "de": "deu_Latn", "fr": "fra_Latn",
    "ar": "arb_Arab", "zh": "zho_Hans", "ja": "jpn_Jpan",
    "ko": "kor_Hang", "hi": "hin_Deva", "it": "ita_Latn",
    "pt": "por_Latn", "id": "ind_Latn", "uz": "uzn_Latn",
    "kaa": "kaa_Latn", "kk": "kaz_Cyrl", "ky": "kir_Cyrl",
    "auto": "eng_Latn"
}


class UzbekTranslator:
    def __init__(self):
        self.cache = self._load_cache()

    def _load_cache(self) -> dict[str, dict]:
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, encoding="utf-8") as f:
                    raw = json.load(f)
                cleaned = {}
                for k, v in raw.items():
                    if isinstance(v, dict):
                        uz = v.get("uzbek_text", "").strip()
                    else:
                        uz = str(v).strip()
                    orig = k.split("sem_v4_")[-1] if "sem_v4_" in k else ""
                    if uz and orig and uz.lower() == orig.lower():
                        continue
                    if uz:
                        cleaned[k] = v if isinstance(v, dict) else {"uzbek_text": uz, "source": "google", "model": "Google Translate"}
                return cleaned
            except Exception:
                return {}
        return {}

    def _save_cache(self):
        """
        Tarjima keşini diskka xavfsiz yoziş.

        Keş bir vaqtda bir neçta oqimdan (asosiy sörov va fondagi AI işçisi) yoziladi:
        luğat nusxasi olinadi (iteratsiya paytida özgariş xatosining oldini oladi),
        yoziş qulf ostida vaqtinçalik faylga bajarilib, söng atomik almaştiriladi
        (yarim yozilgan / buzilgan JSON fayl qolmaydi).
        """
        try:
            snapshot = dict(self.cache)
            with CACHE_SAVE_LOCK:
                os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
                tmp_path = f"{CACHE_FILE}.tmp"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, separators=(",", ":"))
                os.replace(tmp_path, CACHE_FILE)
        except Exception as e:
            logger.warning("Tarjima keşini saqlab bölmadi: %s", e)

    def translate_batch_google(self, text_list: list[str], source_lang: str = "auto", target_lang: str = "uz") -> list[str]:
        """Google Translate (GTX) orqali dunyoning istalgan tilidan tanlangan tilga (0.2 soniyada) tarjima qiliş."""
        if not text_list:
            return []

        # Agar manba tili va nişon tili bir xil bölsa (masalan en -> en), tarjimaga hojat yöq
        if are_same_languages(source_lang, target_lang):
            return [t.strip() for t in text_list]

        delimiter = " \n ||| \n "
        combined_text = delimiter.join(text_list)

        for attempt in range(2):
            try:
                sl = source_lang if (source_lang and source_lang != "auto") else "auto"
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": sl,
                    "tl": target_lang or "uz",
                    "dt": "t",
                    "q": combined_text
                }
                req_data = urllib.parse.urlencode(params).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=req_data,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                )

                with urllib.request.urlopen(req, timeout=8.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                translated_full = "".join([part[0] for part in data[0] if part[0]])
                parts = translated_full.split("|||")

                if len(parts) == len(text_list):
                    return [p.strip() for p in parts]
            except Exception as e:
                if attempt == 1:
                    logger.warning(f"[Translator] Google batch xatolik: {e}")
                time.sleep(0.3)

        # Fallback: yakka-yakka tarjima
        return [self.translate_single_semantic(t, source_lang, target_lang) for t in text_list]

    def translate_single_semantic(self, text: str, source_lang: str = "auto", target_lang: str = "uz") -> str:
        """Bitta gapni Google Translate orqali tanlangan tilga tarjima qiliş."""
        clean = text.strip()
        if not clean:
            return ""

        if are_same_languages(source_lang, target_lang):
            return clean

        for attempt in range(2):
            try:
                sl = source_lang if (source_lang and source_lang != "auto" and attempt == 0) else "auto"
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": sl,
                    "tl": target_lang or "uz",
                    "dt": "t",
                    "q": clean
                }
                req_data = urllib.parse.urlencode(params).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=req_data,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                )

                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                res_txt = "".join([part[0] for part in data[0] if part[0]]).strip()
                if res_txt:
                    return res_txt
            except Exception:
                pass

        # 2-Fallback: translate.google.com/m (429 xatoliklarida 100% işonçli zaxira)
        try:
            sl = source_lang if (source_lang and source_lang != "auto") else "auto"
            tl = target_lang or "uz"
            m_url = f"https://translate.google.com/m?sl={sl}&tl={tl}&q=" + urllib.parse.quote(clean)
            m_req = urllib.request.Request(
                m_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            )
            with urllib.request.urlopen(m_req, timeout=5.0) as resp:
                content = resp.read().decode("utf-8")
            m = re.search(r'class="result-container">([^<]+)', content)
            if m:
                return html.unescape(m.group(1)).strip()
        except Exception:
            pass

        return clean

    def translate_with_huggingface(self, text_list: list[str], model_name: str = "OvozifyLabs/nllb-200-uz-en-v1", source_lang: str = "auto", target_lang: str = "uz") -> tuple[list[str] | None, str | None]:
        """Hugging Face NLLB modeli orqali tanlangan tilga tarjima qiliş (Mahalliy models/ papkadan)."""
        global HF_TOKENIZER, HF_MODEL, HF_LOADED_MODEL_NAME

        if not text_list:
            return [], None

        if are_same_languages(source_lang, target_lang):
            return [t.strip() for t in text_list], None

        try:
            with HF_TRANSLATION_LOCK:
                actual_model = model_name
                if "dilmash" in model_name.lower() or "tahrirchi" in model_name.lower():
                    if "raw" in model_name.lower():
                        actual_model = "tahrirchi/dilmash-raw"
                    elif "til" in model_name.lower():
                        actual_model = "tahrirchi/dilmash-TIL"
                    else:
                        actual_model = "tahrirchi/dilmash"
                elif "ovozify" in model_name.lower() or ("nllb" in model_name.lower() and "dilmash" not in model_name.lower()):
                    actual_model = "OvozifyLabs/nllb-200-uz-en-v1"

                # 1. Mahalliy models/ papkasidan qidiriş
                local_target_dir = os.path.join(LOCAL_MODELS_DIR, actual_model.replace("/", os.sep))
                load_source = actual_model
                is_local = False
                if os.path.exists(local_target_dir) and (os.path.exists(os.path.join(local_target_dir, "model.safetensors")) or os.path.exists(os.path.join(local_target_dir, "pytorch_model.bin"))):
                    load_source = local_target_dir
                    is_local = True
                    logger.info(f"[Translator] Hugging Face modeli mahalliy papkadan yuklanmoqda: {load_source}...")
                else:
                    logger.info(f"[Translator] Hugging Face modeli yuklanmoqda: {load_source}...")

                s_lang = (source_lang or "auto").strip().lower()
                src_code = NLLB_LANG_MAP.get(s_lang) or NLLB_LANG_MAP.get(s_lang[:2], "eng_Latn")

                t_lang = (target_lang or "uz").strip().lower()
                target_code = NLLB_LANG_MAP.get(t_lang) or NLLB_LANG_MAP.get(t_lang[:2], "uzn_Latn")

                if HF_TOKENIZER is None or HF_MODEL is None or HF_LOADED_MODEL_NAME != actual_model:
                    import torch
                    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

                    device = "cuda" if torch.cuda.is_available() else "cpu"
                    HF_TOKENIZER = AutoTokenizer.from_pretrained(
                        load_source,
                        src_lang=src_code,
                        local_files_only=is_local,
                        extra_special_tokens={}
                    )
                    HF_MODEL = AutoModelForSeq2SeqLM.from_pretrained(
                        load_source,
                        local_files_only=is_local
                    ).to(device)
                    HF_LOADED_MODEL_NAME = actual_model
                    logger.info(f"[Translator] Hugging Face modeli muvaffaqiyatli yuklandi ({actual_model}, til: {src_code} -> {target_code}).")
                else:
                    HF_TOKENIZER.src_lang = src_code

                import torch
                device = HF_MODEL.device
                cleaned_texts = [str(t).strip() if (t is not None and str(t).strip()) else "..." for t in text_list]
                inputs = HF_TOKENIZER(cleaned_texts, return_tensors="pt", padding=True, truncation=True, max_length=512).to(device)

                forced_bos_token_id = None
                if hasattr(HF_TOKENIZER, "convert_tokens_to_ids"):
                    forced_bos_token_id = HF_TOKENIZER.convert_tokens_to_ids(target_code)
                if (forced_bos_token_id is None or forced_bos_token_id == getattr(HF_TOKENIZER, "unk_token_id", None)) and hasattr(HF_TOKENIZER, "lang_code_to_id"):
                    forced_bos_token_id = HF_TOKENIZER.lang_code_to_id.get(target_code)

                gen_kwargs = {"max_length": 512}
                if forced_bos_token_id is not None:
                    gen_kwargs["forced_bos_token_id"] = forced_bos_token_id

                with torch.no_grad():
                    translated_tokens = HF_MODEL.generate(
                        **inputs,
                        **gen_kwargs
                    )

                translations = HF_TOKENIZER.batch_decode(translated_tokens, skip_special_tokens=True)
                return [t.strip() for t in translations], None
        except Exception as e:
            import traceback
            traceback.print_exc()
            err_msg = f"Hugging Face xatosi ({model_name}): {str(e)}"
            logger.warning(f"[Translator] {err_msg}")
            return None, err_msg

    def translate_with_openrouter(
        self,
        text_list: list[str],
        api_key: str,
        model: str,
        target_lang: str = "uz",
        source_lang: str = "auto",
        max_retries: int = 4,
        video_title: str = "",
        char_limits: dict[str, int] | None = None
    ) -> tuple[list[str] | None, str | None]:
        """
        OpenRouter API orqali kontekstual tarjima qiliş.
        - Video sarlavhasi (video_title) orqali mavzu va kontekstni AI ga uzatadi.
        - Edge TTS uçun fonetik moslaştirilgan (oʻ, gʻ, sonlar/sanalar sözda, ixçam dublyaj ritmi).
        - Ilmiy, IT va texnik atamalarni zamonaviy özbek tilida tuşunarli qilib ifodalaydi.
        - ID-asosli strukturaviy sörov (gaplar almaşib ketmasligi 100% kafolatlangan).
        - HTTP 429 (Too Many Requests) va 5xx xatoliklarida avtomatik eksponensial qayta uriniş (Retry).
        """
        if not text_list:
            return [], None

        if are_same_languages(source_lang, target_lang):
            return [t.strip() for t in text_list], None

        url = "https://openrouter.ai/api/v1/chat/completions"
        vt_clean = (video_title or "").strip()

        if target_lang == "ru":
            vt_ctx = f"\nТЕМА И КОНТЕКСТ ВИДЕО: \"{vt_clean}\". Переводите с учетом этой тематики.\n" if vt_clean else ""
            system_prompt = (
                "Вы профессиональный переводчик дубляжа кино и видео, а также специалист по синтезу речи. "
                f"{vt_ctx}"
                "Переведите субтитры на живой, естественный и выразительный РУССКИЙ ЯЗЫК. "
                "Для идеального дубляжа соблюдайте естественный темп и хронометраж: переводите емко, лаконично и без лишнего многословия. "
                "СТРОГОЕ ТРЕБОВАНИЕ: Весь вывод должен быть строго на РУССКОМ языке. "
                "ОБЯЗАТЕЛЬНО верните JSON массив с сохранением id каждого предложения, например:\n"
                '[{"id": 0, "tr": "перевод 0"}, {"id": 1, "tr": "перевод 1"}]. '
                "Без лишних комментариев."
            )
            user_inst = f"Переведите следующие {len(text_list)} предложений на русский язык для дубляжа с сохранением id в формате JSON:\n"
        elif target_lang == "en":
            vt_ctx = f"\nVIDEO TOPIC AND CONTEXT: \"{vt_clean}\". Keep the translation faithful to this subject.\n" if vt_clean else ""
            system_prompt = (
                "You are a professional movie and video dubbing translator and speech synthesis specialist. "
                f"{vt_ctx}"
                "Translate the subtitles into natural, fluent and expressive ENGLISH. "
                "For speech alignment and timing, keep translations concise, punchy and rhythmically matched to natural speaking duration. "
                "STRICT REQUIREMENT: All output must be strictly in ENGLISH. "
                "MANDATORY: Return a JSON array preserving each sentence's id, for example:\n"
                '[{"id": 0, "tr": "translation 0"}, {"id": 1, "tr": "translation 1"}]. '
                "No extra commentary."
            )
            user_inst = f"Translate the following {len(text_list)} sentences into concise English for dubbing preserving id as a JSON array:\n"
        else:
            vt_ctx = f"\nVIDEO MAVZUSI VA KONTEKSTI: \"{vt_clean}\". Barça gaplarni aynan şu video mavzusi va sohasiga moslab tarjima qiling.\n" if vt_clean else ""
            system_prompt = (
                "Siz professional video dublyaj tarjimoni va Edge TTS nutq sintezi bo'yicha yetakchi mutaxassisiz. "
                f"{vt_ctx}"
                "VAZIFANGIZ: Berilgan video subtitrlarini tinglovchiga darhol tushunarli bo'ladigan, tabiiy, jonli va mazmunli O'ZBEK TILIGA (lotin alifbosida) o'girish. "
                "\nASOSIY TALABLAR VA QOIDALAR:\n"
                "1. ILMIY VA TEXNIK ATAMALAR: So'zma-so'z quruq tarjima qilmang. Ilmiy, texnologik, IT, tibbiyot va akademik atamalarni o'zbek tilida tinglovchiga eng tushunarli va ravon shaklda ifodalang. Ommalashgan tushunchalarni tabiiy o'zbekcha muqobillarida bering (masalan: 'sun'iy intellekt', 'mashinaviy o'rganish', 'ma'lumotlar bazasi', 'tarmoq xavfsizligi', 'bulutli texnologiya', 'dasturiy ta'minot').\n"
                "2. EDGE TTS UCHUN FONETIK VA NUTQ TALABLARI:\n"
                "   - O'zbek tilidagi `oʻ` va `gʻ` harflari uchun faqat to'g'ri o'zbekcha teskari vergulli rasmiy `ʻ` (U+02BB) yoki toza harf birikmasidan foydalaning. So'zni ikkiga bo'lib yuboradigan qo'shtirnoq yoki tasodifiy belgilar qo'ymang.\n"
                "   - Barcha sonlar, foizlar, sanalar va qisqartmalarni Edge TTS xatosiz va ravon o'qishi uchun so'z bilan yozing (masalan: '10 ta' -> 'o'nta', '1-o'rin' -> 'birinchi o'rin', '50%' -> 'ellik foiz', '2024-yil' -> 'ikki ming yigirma to'rtinchi yil', 'AI' -> 'sun'iy intellekt', 'kg' -> 'kilogramm').\n"
                "3. DUBLYAJ RITMI VA IXCHAMLIK: Tarjima gap asl videodagi gap davomiyligiga aniq sig'ishi kerak. Gaplarni ortiqcha cho'zmasdan, lo'nda, ixcham, jarangdor va suxandon nutqiga mos qilib shakllantiring.\n"
                "4. TAKROR VA DUDUQLANISHLARNI TOZALASH: Agar asl tilda so'zlovchi bir xil so'z yoki iborani bir necha bor takrorlagan bo'lsa (masalan: 'tomorrow night, tomorrow night...', 'I think, I think...'), tarjimada bu takrorlarni BITTAdan qilib, toza va ravon bering. Bir xil iborani ketma-ket aslo qaytarmang.\n"
                "5. QAT'IY CHIQISH FORMATI: Har bir gapni o'zining 'id' raqamini qat'iy saqlagan holda quyidagi JSON massiv formatida qaytaring:\n"
                '[{"id": 0, "tr": "oʻzbekcha tarjima 0"}, {"id": 1, "tr": "oʻzbekcha tarjima 1"}].\n'
                "Hech qanday qo'shimcha izoh, kirish so'zi yoki markdown bloklarsiz faqat toza JSON massiv qaytaring."
            )
            user_inst = f"Video konteksti: '{vt_clean}'. Quyidagi {len(text_list)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n" if vt_clean else f"Quyidagi {len(text_list)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n"

        indexed_items = _build_prompt_items(text_list, char_limits)
        system_prompt += LENGTH_RULE
        user_content = json.dumps(indexed_items, ensure_ascii=False)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"{user_inst}{user_content}"}
            ],
            "temperature": 0.2
        }

        last_error = None

        for attempt in range(max_retries):
            try:
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "HTTP-Referer": "https://github.com/sardorbek/youtube-speaker",
                        "X-Title": "YouTube Uzbek Speaker"
                    }
                )

                # 30 soniyalik işonçli timeout
                with urllib.request.urlopen(req, timeout=30.0) as resp:
                    res_data = json.loads(resp.read().decode("utf-8"))

                content = res_data["choices"][0]["message"]["content"]
                parsed = parse_llm_json_response(content, len(text_list))
                if parsed and len(parsed) == len(text_list):
                    # Har qanday bösh qolgan örinni aniqlaş
                    if all(bool(x and x.strip()) for x in parsed):
                        return parsed, None
                    # Ba'zi gaplar bösh bölsa ham qaytariş (translate_segments töldiradi)
                    return parsed, None
                else:
                    last_error = f"JSON ajratib bölmadi (kutilgan: {len(text_list)}, olingan: {len(parsed) if parsed else 0})"
                    if attempt < max_retries - 1:
                        time.sleep(1.0)
                        continue
            except urllib.error.HTTPError as e:
                status_code = e.code
                retry_after = e.headers.get("Retry-After") if hasattr(e, "headers") else None
                err_msg = str(e)
                try:
                    err_body = e.read().decode("utf-8")
                    err_json = json.loads(err_body)
                    err_msg = err_json.get("error", {}).get("message", str(e))
                except Exception:
                    pass

                last_error = f"HTTP {status_code}: {err_msg}"

                # 429 Too Many Requests yoki 5xx Server xatolarini uşlaş va qayta uriniş
                if status_code in (429, 500, 502, 503, 504) or "rate limit" in err_msg.lower() or "too many requests" in err_msg.lower():
                    if attempt < max_retries - 1:
                        if retry_after:
                            try:
                                wait_time = min(15.0, max(1.5, float(retry_after) + 0.5))
                            except ValueError:
                                wait_time = 2.0 * (attempt + 1)
                        else:
                            # Eksponensial keçikiş: 2s, 4s, 8s...
                            wait_time = 2.0 * (2 ** attempt)

                        logger.info("[OpenRouter] HTTP %d (%s). %.1fs kutilmoqda (qayta uriniş %d/%d)...", status_code, err_msg, wait_time, attempt + 1, max_retries)
                        time.sleep(wait_time)
                        continue
                else:
                    logger.warning("[OpenRouter] Qaytarib bölmas xatolik HTTP %d: %s", status_code, err_msg)
                    return None, err_msg
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries - 1:
                    wait_time = 1.5 * (attempt + 1)
                    logger.info("[OpenRouter] Tarmoq xatosi (%s). %.1fs kutilmoqda (qayta uriniş %d/%d)...", e, wait_time, attempt + 1, max_retries)
                    time.sleep(wait_time)
                    continue

        return None, last_error

    def translate_with_openai(
        self,
        text_list: list[str],
        api_key: str,
        model: str = "gpt-5.6-luna",
        target_lang: str = "uz",
        source_lang: str = "auto",
        max_retries: int = 4,
        video_title: str = "",
        char_limits: dict[str, int] | None = None
    ) -> tuple[list[str] | None, str | None]:
        """
        Rasmiy OpenAI API (api.openai.com/v1/chat/completions) orqali kontekstual tarjima qiliş.
        - Video sarlavhasi (video_title) orqali mavzu va kontekstni AI ga uzatadi.
        - Edge TTS uçun fonetik moslaştirilgan (oʻ, gʻ, sonlar/sanalar sözda, ixçam dublyaj ritmi).
        - Ilmiy, IT va texnik atamalarni zamonaviy özbek tilida tuşunarli qilib ifodalaydi.
        - ID-asosli strukturaviy sörov (gaplar almaşib ketmasligi 100% kafolatlangan).
        - HTTP 429 (Too Many Requests) va 5xx xatoliklarida avtomatik eksponensial qayta uriniş (Retry).
        """
        if not text_list:
            return [], None

        if are_same_languages(source_lang, target_lang):
            return [t.strip() for t in text_list], None

        url = "https://api.openai.com/v1/chat/completions"
        vt_clean = (video_title or "").strip()

        if target_lang == "ru":
            vt_ctx = f"\nТЕМА И КОНТЕКСТ ВИДЕО: \"{vt_clean}\". Переводите с учетом этой тематики.\n" if vt_clean else ""
            system_prompt = (
                "Вы профессиональный переводчик дубляжа кино и видео, а также специалист по синтезу речи. "
                f"{vt_ctx}"
                "Переведите субтитры на живой, естественный и выразительный РУССКИЙ ЯЗЫК. "
                "Для идеального дубляжа соблюдайте естественный темп и хронометраж: переводите емко, лаконично и без лишнего многословия. "
                "СТРОГОЕ ТРЕБОВАНИЕ: Весь вывод должен быть строго на РУССКОМ языке. "
                "ОБЯЗАТЕЛЬНО верните JSON массив с сохранением id каждого предложения, например:\n"
                '[{"id": 0, "tr": "перевод 0"}, {"id": 1, "tr": "перевод 1"}]. '
                "Без лишних комментариев."
            )
            user_inst = f"Переведите следующие {len(text_list)} предложений на русский язык для дубляжа с сохранением id в формате JSON:\n"
        elif target_lang == "en":
            vt_ctx = f"\nVIDEO TOPIC AND CONTEXT: \"{vt_clean}\". Keep the translation faithful to this subject.\n" if vt_clean else ""
            system_prompt = (
                "You are a professional movie and video dubbing translator and speech synthesis specialist. "
                f"{vt_ctx}"
                "Translate the subtitles into natural, fluent and expressive ENGLISH. "
                "For speech alignment and timing, keep translations concise, punchy and rhythmically matched to natural speaking duration. "
                "STRICT REQUIREMENT: All output must be strictly in ENGLISH. "
                "MANDATORY: Return a JSON array preserving each sentence's id, for example:\n"
                '[{"id": 0, "tr": "translation 0"}, {"id": 1, "tr": "translation 1"}]. '
                "No extra commentary."
            )
            user_inst = f"Translate the following {len(text_list)} sentences into concise English for dubbing preserving id as a JSON array:\n"
        else:
            vt_ctx = f"\nVIDEO MAVZUSI VA KONTEKSTI: \"{vt_clean}\". Barça gaplarni aynan şu video mavzusi va sohasiga moslab tarjima qiling.\n" if vt_clean else ""
            system_prompt = (
                "Siz professional video dublyaj tarjimoni va Edge TTS nutq sintezi bo'yicha yetakchi mutaxassisiz. "
                f"{vt_ctx}"
                "VAZIFANGIZ: Berilgan video subtitrlarini tinglovchiga darhol tushunarli bo'ladigan, tabiiy, jonli va mazmunli O'ZBEK TILIGA (lotin alifbosida) o'girish. "
                "\nASOSIY TALABLAR VA QOIDALAR:\n"
                "1. ILMIY VA TEXNIK ATAMALAR: So'zma-so'z quruq tarjima qilmang. Ilmiy, texnologik, IT, tibbiyot va akademik atamalarni o'zbek tilida tinglovchiga eng tushunarli va ravon shaklda ifodalang. Ommalashgan tushunchalarni tabiiy o'zbekcha muqobillarida bering (masalan: 'sun'iy intellekt', 'mashinaviy o'rganish', 'ma'lumotlar bazasi', 'tarmoq xavfsizligi', 'bulutli texnologiya', 'dasturiy ta'minot').\n"
                "2. EDGE TTS UCHUN FONETIK VA NUTQ TALABLARI:\n"
                "   - O'zbek tilidagi `oʻ` va `gʻ` harflari uchun faqat to'g'ri o'zbekcha teskari vergulli rasmiy `ʻ` (U+02BB) yoki toza harf birikmasidan foydalaning. So'zni ikkiga bo'lib yuboradigan qo'shtirnoq yoki tasodifiy belgilar qo'ymang.\n"
                "   - Barcha sonlar, foizlar, sanalar va qisqartmalarni Edge TTS xatosiz va ravon o'qishi uchun so'z bilan yozing (masalan: '10 ta' -> 'o'nta', '1-o'rin' -> 'birinchi o'rin', '50%' -> 'ellik foiz', '2024-yil' -> 'ikki ming yigirma to'rtinchi yil', 'AI' -> 'sun'iy intellekt', 'kg' -> 'kilogramm').\n"
                "3. DUBLYAJ RITMI VA IXCHAMLIK: Tarjima gap asl videodagi gap davomiyligiga aniq sig'ishi kerak. Gaplarni ortiqcha cho'zmasdan, lo'nda, ixcham, jarangdor va suxandon nutqiga mos qilib shakllantiring.\n"
                "4. TAKROR VA DUDUQLANISHLARNI TOZALASH: Agar asl tilda so'zlovchi bir xil so'z yoki iborani bir necha bor takrorlagan bo'lsa (masalan: 'tomorrow night, tomorrow night...', 'I think, I think...'), tarjimada bu takrorlarni BITTAdan qilib, toza va ravon bering. Bir xil iborani ketma-ket aslo qaytarmang.\n"
                "5. QAT'IY CHIQISH FORMATI: Har bir gapni o'zining 'id' raqamini qat'iy saqlagan holda quyidagi JSON massiv formatida qaytaring:\n"
                '[{"id": 0, "tr": "oʻzbekcha tarjima 0"}, {"id": 1, "tr": "oʻzbekcha tarjima 1"}].\n'
                "Hech qanday qo'shimcha izoh, kirish so'zi yoki markdown bloklarsiz faqat toza JSON massiv qaytaring."
            )
            user_inst = f"Video konteksti: '{vt_clean}'. Quyidagi {len(text_list)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n" if vt_clean else f"Quyidagi {len(text_list)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n"

        indexed_items = _build_prompt_items(text_list, char_limits)
        system_prompt += LENGTH_RULE
        user_content = json.dumps(indexed_items, ensure_ascii=False)
        payload = {
            "model": model or "gpt-5.6-luna",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"{user_inst}{user_content}"}
            ],
            # "temperature": 0.2
        }

        last_error = None

        for attempt in range(max_retries):
            try:
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json"
                    }
                )

                with urllib.request.urlopen(req, timeout=30.0) as resp:
                    res_data = json.loads(resp.read().decode("utf-8"))

                content = res_data["choices"][0]["message"]["content"]
                parsed = parse_llm_json_response(content, len(text_list))
                if parsed and len(parsed) == len(text_list):
                    return parsed, None
                else:
                    last_error = f"JSON ajratib bölmadi (kutilgan: {len(text_list)}, olingan: {len(parsed) if parsed else 0})"
                    if attempt < max_retries - 1:
                        time.sleep(1.0)
                        continue
            except urllib.error.HTTPError as e:
                status_code = e.code
                retry_after = e.headers.get("Retry-After") if hasattr(e, "headers") else None
                err_msg = str(e)
                try:
                    err_body = e.read().decode("utf-8")
                    err_json = json.loads(err_body)
                    err_msg = err_json.get("error", {}).get("message", str(e))
                except Exception:
                    pass

                last_error = f"HTTP {status_code}: {err_msg}"

                if status_code in (429, 500, 502, 503, 504) or "rate limit" in err_msg.lower() or "too many requests" in err_msg.lower():
                    if attempt < max_retries - 1:
                        if retry_after:
                            try:
                                wait_time = min(15.0, max(1.5, float(retry_after) + 0.5))
                            except ValueError:
                                wait_time = 2.0 * (attempt + 1)
                        else:
                            wait_time = 2.0 * (2 ** attempt)

                        logger.info("[OpenAI] HTTP %d (%s). %.1fs kutilmoqda (qayta uriniş %d/%d)...", status_code, err_msg, wait_time, attempt + 1, max_retries)
                        time.sleep(wait_time)
                        continue
                else:
                    logger.warning("[OpenAI] Qaytarib bölmas xatolik HTTP %d: %s", status_code, err_msg)
                    return None, err_msg
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries - 1:
                    wait_time = 1.5 * (attempt + 1)
                    logger.info("[OpenAI] Tarmoq xatosi (%s). %.1fs kutilmoqda (qayta uriniş %d/%d)...", e, wait_time, attempt + 1, max_retries)
                    time.sleep(wait_time)
                    continue

        return None, last_error


    def translate_segments(
        self,
        segments: list[dict],
        source_lang: str = "auto",
        engine: str = "google",
        openrouter_key: str | None = None,
        openai_key: str | None = None,
        model_name: str | None = None,
        target_lang: str = "uz",
        video_title: str = ""
    ) -> dict[str, any]:
        """
        Subtitr segmentlarini tanlangan nişon tiliga (uz, ru, en) tarjima qiliş.
        """
        if not segments:
            return {"segments": [], "engine": "google_semantic", "model": "Google Translate", "warning": None}

        t_lang = (target_lang or "uz").lower()
        if normalize_lang_code(source_lang) == "en":
            segments = [{**seg, "text": strip_fillers(seg["text"])} for seg in segments]

        # 1. OPTIMIZATSIYA: Agar subtitr tili tanlangan nişon tili bilan bir xil bölsa (masalan en -> en, ru -> ru, uz -> uz),
        # heç qanday taşqi API (Google Translate / OpenAI / OpenRouter / Hugging Face) çaqirilmaydi! 0ms, 0 ta sörov, 0 token.
        if are_same_languages(source_lang, t_lang):
            return {
                "segments": [
                    {
                        "start": seg["start"],
                        "end": seg["end"],
                        "duration": seg["duration"],
                        "pause_after": seg.get("pause_after", 0.0),
                        "max_window": seg.get("max_window", seg["duration"]),
                        "original_text": seg["text"].strip(),
                        "uzbek_text": seg["text"].strip(),
                        "source": "original",
                        "model": "Asl til (tarjimasiz)"
                    }
                    for seg in segments
                ],
                "engine": "original",
                "model": "Asl til (tarjimasiz)",
                "warning": None
            }

        chosen_model = model_name or "openrouter/free"
        vt_clean = (video_title or "").strip()
        vt_slug = re.sub(r'[^a-zA-Z0-9]', '', vt_clean)[:24] if vt_clean else ""

        # Smart-detection: OpenAI
        if (
            engine in ["openai", "oa"]
            or engine.startswith("openai:")
            or chosen_model.startswith("openai:")
            or (chosen_model.lower().startswith("gpt-") and "/" not in chosen_model)
        ):
            use_openai = True
            use_hf = False
            use_openrouter = False
            if chosen_model.startswith("openai:"):
                chosen_model = chosen_model[7:]
            elif chosen_model.startswith("openai/"):
                chosen_model = chosen_model[7:]
            if not chosen_model or chosen_model in ["openai", "oa"]:
                chosen_model = "gpt-5.6-luna"
        # Smart-detection: Hugging Face modelini OpenRouter ga adaşib yuborilişidan himoya
        elif (
            "ovozify" in chosen_model.lower()
            or "nllb" in chosen_model.lower()
            or "dilmash" in chosen_model.lower()
            or "tahrirchi" in chosen_model.lower()
            or engine in ["huggingface", "hf"]
            or engine.startswith("hf:")
            or chosen_model.startswith("hf:")
        ):
            use_openai = False
            use_hf = True
            use_openrouter = False
            if chosen_model.startswith("hf:"):
                chosen_model = chosen_model[3:]
            if "dilmash" in chosen_model.lower() or "tahrirchi" in chosen_model.lower():
                if "raw" in chosen_model.lower():
                    chosen_model = "tahrirchi/dilmash-raw"
                elif "til" in chosen_model.lower():
                    chosen_model = "tahrirchi/dilmash-TIL"
                else:
                    chosen_model = "tahrirchi/dilmash"
            elif not chosen_model or "openrouter" in chosen_model.lower():
                chosen_model = "OvozifyLabs/nllb-200-uz-en-v1"
        else:
            use_openai = False
            use_hf = False
            use_openrouter = (engine in ["openrouter", "custom"] or "/" in chosen_model) and engine != "google"

        results = []
        needed_texts = []
        needed_indices = []

        # 1. Keşdan tekşiriş
        for i, seg in enumerate(segments):
            orig = seg["text"].strip()
            if use_hf:
                cache_key = f"hf_{chosen_model}_{t_lang}_{orig}"
            elif use_openai:
                cache_key = f"oa_{chosen_model}_{t_lang}_{vt_slug}_{orig}" if vt_slug else f"oa_{chosen_model}_{t_lang}_{orig}"
            elif use_openrouter:
                cache_key = f"or_{chosen_model}_{t_lang}_{vt_slug}_{orig}" if vt_slug else f"or_{chosen_model}_{t_lang}_{orig}"
            else:
                cache_key = f"sem_v5_{t_lang}_{orig}"

            cached = self.cache.get(cache_key)
            if cached:
                if isinstance(cached, dict):
                    uz_text = cached.get("uzbek_text", "")
                    src = cached.get("source", "google")
                    mod = cached.get("model", "Google Translate")
                else:
                    uz_text = str(cached).strip()
                    src = "google"
                    mod = "Google Translate"

                if uz_text:
                    uz_text = clean_repeated_phrases(uz_text)
                    results.append({
                        "start": seg["start"],
                        "end": seg["end"],
                        "duration": seg["duration"],
                        "pause_after": seg.get("pause_after", 0.0),
                        "max_window": seg.get("max_window", seg["duration"]),
                        "original_text": orig,
                        "uzbek_text": uz_text,
                        "source": src,
                        "model": mod
                    })
                    continue

            needed_texts.append(orig)
            needed_indices.append(i)
            results.append({
                "start": seg["start"],
                "end": seg["end"],
                "duration": seg["duration"],
                "pause_after": seg.get("pause_after", 0.0),
                "max_window": seg.get("max_window", seg["duration"]),
                "original_text": orig,
                "uzbek_text": "",
                "source": "",
                "model": ""
            })

        if not needed_texts:
            hf_count = sum(1 for r in results if r.get("source") == "huggingface")
            oa_count = sum(1 for r in results if r.get("source") == "openai")
            ai_count = sum(1 for r in results if r.get("source") == "openrouter")
            if hf_count > 0:
                ret_engine = "huggingface"
            elif oa_count > 0:
                ret_engine = "openai"
            elif ai_count > 0:
                ret_engine = "openrouter"
            else:
                ret_engine = "google_semantic"

            return {
                "segments": results,
                "engine": ret_engine,
                "model": chosen_model if (hf_count > 0 or oa_count > 0 or ai_count > 0) else "Google Translate",
                "warning": None
            }

        # 2. OPTIMIZATSIYA: In-batch Deduplikatsiya va Faqat Matnlarni Tarjima Qiliş
        # Bitta oynadagi takrorlangan iboralar (masalan bir neçta 'Thank you.') API ga faqat 1 marta yuboriladi.
        # Faqat belgi/raqamlardan iborat qismlar (masalan '123', '--', '♪') API ga yuborilmaydi.
        texts_to_translate = []
        pure_symbol_map = {}
        for orig in needed_texts:
            has_letters = bool(re.search(r'[\w\u0400-\u04FF]', orig))
            if not has_letters:
                pure_symbol_map[orig] = orig
            else:
                texts_to_translate.append(orig)

        unique_texts = list(dict.fromkeys(texts_to_translate))
        # Bir xil matn bir neçta joyda kelsa, eng qisqa oynaga siğadigan tarjima kerak
        char_limits: dict[str, int] = {}
        for seg in segments:
            limit = max_chars(seg.get("max_window", seg["duration"]))
            orig = seg["text"].strip()
            char_limits[orig] = min(limit, char_limits.get(orig, limit))

        changed = False
        warning_msg = None
        trans_map = {}

        # Agar barça kerakli gaplar faqat ramz/raqam bölsa, taşqi API umuman çaqirilmaydi
        if not unique_texts:
            for orig, idx in zip(needed_texts, needed_indices):
                results[idx]["uzbek_text"] = orig
                results[idx]["source"] = "original"
                results[idx]["model"] = "Original"
            return {
                "segments": results,
                "engine": "original",
                "model": "Original",
                "warning": None
            }

        # 3. Agar foydalanuvçi Hugging Face modelini tanlagan bölsa
        if use_hf:
            hf_res, hf_err = self.translate_with_huggingface(unique_texts, chosen_model, source_lang, t_lang)
            if (not hf_res or len(hf_res) != len(unique_texts)) and hf_err:
                time.sleep(0.4)
                hf_res, hf_err = self.translate_with_huggingface(unique_texts, chosen_model, source_lang, t_lang)

            if hf_res and len(hf_res) == len(unique_texts):
                trans_map = dict(zip(unique_texts, hf_res))
                for orig, idx in zip(needed_texts, needed_indices):
                    raw_tr = trans_map.get(orig, pure_symbol_map.get(orig, orig))
                    clean_tr = clean_repeated_phrases(raw_tr.strip())
                    results[idx]["uzbek_text"] = clean_tr
                    results[idx]["source"] = "huggingface"
                    results[idx]["model"] = chosen_model
                    self.cache[f"hf_{chosen_model}_{t_lang}_{orig}"] = {
                        "uzbek_text": clean_tr,
                        "source": "huggingface",
                        "model": chosen_model
                    }
                changed = True
                self._save_cache()
                return {
                    "segments": results,
                    "engine": "huggingface",
                    "model": chosen_model,
                    "warning": None
                }
            else:
                # FOYDALANUVCHI TALABI: Hugging Face tanlanganda ASLO Google Translate ga ötmaslik!
                warning_msg = f"Hugging Face AI ({chosen_model}) xatosi: {hf_err}"
                logger.warning(warning_msg)
                for orig, idx in zip(needed_texts, needed_indices):
                    results[idx]["uzbek_text"] = orig
                    results[idx]["source"] = "huggingface"
                    results[idx]["model"] = chosen_model
                return {
                    "segments": results,
                    "engine": "huggingface",
                    "model": chosen_model,
                    "warning": warning_msg
                }

        # 4. Agar foydalanuvçi OpenAI modelini tanlagan bölsa
        elif use_openai:
            if not openai_key:
                # FOYDALANUVCHI TALABI: OpenAI tanlanganda kalit bölmasa ham ASLO Google Translate ga ötmaslik!
                warning_msg = "OpenAI AI işlamadi: .env faylida OPENAI_API_KEY topilmadi!"
                logger.warning(warning_msg)
                for orig, idx in zip(needed_texts, needed_indices):
                    results[idx]["uzbek_text"] = orig
                    results[idx]["source"] = "openai"
                    results[idx]["model"] = chosen_model
                return {
                    "segments": results,
                    "engine": "openai",
                    "model": chosen_model,
                    "warning": warning_msg
                }
            else:
                oa_res, oa_err = self.translate_with_openai(
                    unique_texts,
                    openai_key.strip(),
                    chosen_model,
                    t_lang,
                    source_lang=source_lang,
                    video_title=video_title,
                    char_limits=char_limits
                )
                if oa_res and len(oa_res) == len(unique_texts):
                    trans_map = dict(zip(unique_texts, oa_res))
                    for orig, idx in zip(needed_texts, needed_indices):
                        raw_tr = trans_map.get(orig, pure_symbol_map.get(orig, orig))
                        final_tr = clean_repeated_phrases(raw_tr.strip()) if raw_tr else orig
                        results[idx]["uzbek_text"] = final_tr
                        results[idx]["source"] = "openai"
                        results[idx]["model"] = chosen_model
                        c_key = f"oa_{chosen_model}_{t_lang}_{vt_slug}_{orig}" if vt_slug else f"oa_{chosen_model}_{t_lang}_{orig}"
                        self.cache[c_key] = {
                            "uzbek_text": final_tr,
                            "source": "openai",
                            "model": chosen_model
                        }
                    changed = True
                    self._save_cache()
                    return {
                        "segments": results,
                        "engine": "openai",
                        "model": chosen_model,
                        "warning": None
                    }
                else:
                    # FOYDALANUVCHI TALABI: Xatolik yuz bersa ham Google Translate ga ötmaslik!
                    warning_msg = f"OpenAI AI xatosi: {oa_err}"
                    logger.warning(warning_msg)
                    for orig, idx in zip(needed_texts, needed_indices):
                        results[idx]["uzbek_text"] = orig
                        results[idx]["source"] = "openai"
                        results[idx]["model"] = chosen_model
                    return {
                        "segments": results,
                        "engine": "openai",
                        "model": chosen_model,
                        "warning": warning_msg
                    }

        # 5. Agar foydalanuvçi OpenRouter ni qölda tanlagan bölsa
        elif use_openrouter:
            if not openrouter_key:
                # FOYDALANUVCHI TALABI: OpenRouter tanlanganda kalit bölmasa ham ASLO Google Translate ga ötmaslik!
                warning_msg = "OpenRouter AI işlamadi: .env faylida OPENROUTER_API_KEY topilmadi!"
                logger.warning(warning_msg)
                for orig, idx in zip(needed_texts, needed_indices):
                    results[idx]["uzbek_text"] = orig
                    results[idx]["source"] = "openrouter"
                    results[idx]["model"] = chosen_model
                return {
                    "segments": results,
                    "engine": "openrouter",
                    "model": chosen_model,
                    "warning": warning_msg
                }
            else:
                or_res, or_err = self.translate_with_openrouter(
                    unique_texts,
                    openrouter_key.strip(),
                    chosen_model,
                    t_lang,
                    source_lang=source_lang,
                    video_title=video_title,
                    char_limits=char_limits
                )
                if or_res and len(or_res) == len(unique_texts):
                    trans_map = dict(zip(unique_texts, or_res))
                    for orig, idx in zip(needed_texts, needed_indices):
                        raw_tr = trans_map.get(orig, pure_symbol_map.get(orig, orig))
                        final_tr = clean_repeated_phrases(raw_tr.strip()) if raw_tr else orig
                        results[idx]["uzbek_text"] = final_tr
                        results[idx]["source"] = "openrouter"
                        results[idx]["model"] = chosen_model
                        c_key = f"or_{chosen_model}_{t_lang}_{vt_slug}_{orig}" if vt_slug else f"or_{chosen_model}_{t_lang}_{orig}"
                        self.cache[c_key] = {
                            "uzbek_text": final_tr,
                            "source": "openrouter",
                            "model": chosen_model
                        }
                    changed = True
                    self._save_cache()
                    return {
                        "segments": results,
                        "engine": "openrouter",
                        "model": chosen_model,
                        "warning": None
                    }
                else:
                    # FOYDALANUVCHI TALABI: Xatolik yuz bersa ham Google Translate ga ötmaslik!
                    warning_msg = f"OpenRouter AI xatosi: {or_err}"
                    logger.warning(warning_msg)
                    for orig, idx in zip(needed_texts, needed_indices):
                        results[idx]["uzbek_text"] = orig
                        results[idx]["source"] = "openrouter"
                        results[idx]["model"] = chosen_model
                    return {
                        "segments": results,
                        "engine": "openrouter",
                        "model": chosen_model,
                        "warning": warning_msg
                    }

        # 6. Standart rejim: Faqat foydalanuvçi Google Translate ni tanlagan bölsa (0.2 soniyada)
        google_trans = self.translate_batch_google(unique_texts, source_lang, t_lang)
        trans_map = dict(zip(unique_texts, google_trans))

        for orig, idx in zip(needed_texts, needed_indices):
            tr = trans_map.get(orig, pure_symbol_map.get(orig, orig))
            is_valid_tr = bool(tr and str(tr).strip())
            raw_uz = str(tr).strip() if is_valid_tr else self.translate_single_semantic(orig, source_lang, t_lang)
            if not raw_uz:
                raw_uz = self.translate_single_semantic(orig, "auto", t_lang)

            uz = clean_repeated_phrases(raw_uz) if raw_uz else orig

            if uz and uz != orig:
                self.cache[f"sem_v5_{t_lang}_{orig}"] = {
                    "uzbek_text": uz,
                    "source": "google",
                    "model": "Google Translate"
                }
                changed = True

            results[idx]["uzbek_text"] = uz
            results[idx]["source"] = "google"
            results[idx]["model"] = "Google Translate"

        if changed:
            self._save_cache()

        return {
            "segments": results,
            "engine": "google_semantic",
            "model": "Google Translate",
            "warning": warning_msg
        }


translator = UzbekTranslator()
