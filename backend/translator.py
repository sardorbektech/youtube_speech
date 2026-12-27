"""
Özbek tiliga yuqori aniqlikda mazmuniy tarjima qiliş moduli v7.4:
- Standart (Default): Google Translate (Semantik) - 0.2s tezlik, 100% barqaror.
- Hugging Face Maxsus Modeli: OvozifyLabs/nllb-200-uz-en-v1 (Transformers pipeline).
- Gemini, OpenAI, OpenRouter: `chat_translation.py` orqali.
- Tanlangan AI işlamasa boşqa vositaga ötilmaydi, sababi `warning` da qaytadi.
"""

import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from .chat_translation import parse_llm_json_response, translate_with_chat
from .emotive import split_emotion
from .logger import get_logger
from .speech_style import max_chars
from .translation_engines import AI_ENGINES, CHAT_PROVIDERS, resolve_engine
from .uzbek_normalizer import clean_repeated_phrases

logger = get_logger("translator")

__all__ = ["UzbekTranslator", "parse_llm_json_response", "translator"]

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


ENGLISH_FILLERS = re.compile(r"(?:^|(?<=[\s,]))(?:u[hm]+|uhm|erm)\b[,.]?(?:\s+|$)", re.IGNORECASE)


def strip_fillers(text: str) -> str:
    """Inglizça "um", "uh" kabi tovuşlarni olib taşlaydi: ovoz ularni söz deb öqiydi."""
    cleaned = ENGLISH_FILLERS.sub("", text).strip()
    if not re.search(r"\w", cleaned):
        return text
    return cleaned[0].upper() + cleaned[1:] if text[:1].isupper() else cleaned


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


def _cache_key(engine: str, model: str, target_lang: str, title_slug: str, text: str) -> str:
    if engine == "google":
        return f"sem_v5_{target_lang}_{text}"
    if engine == "huggingface":
        return f"hf_{model}_{target_lang}_{text}"
    topic = f"{title_slug}_" if title_slug else ""
    # Hissiyot belgisisiz saqlangan eski inglizça tarjimalar qayta işlatilmaydi
    tagged = "emo_" if target_lang == "en" else ""
    return f"{CHAT_PROVIDERS[engine].cache_prefix}_{model}_{target_lang}_{tagged}{topic}{text}"


def _find_local_model(model: str) -> str | None:
    """Model `models/` yoki Hugging Face keşida bölsa uning papkasi."""
    folder = os.path.join(LOCAL_MODELS_DIR, model.replace("/", os.sep))
    if os.path.exists(os.path.join(folder, "model.safetensors")):
        return folder
    from huggingface_hub import try_to_load_from_cache

    cached = try_to_load_from_cache(model, "model.safetensors")
    return os.path.dirname(cached) if isinstance(cached, str) else None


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
                _, actual_model = resolve_engine("huggingface", model_name)
                load_source = _find_local_model(actual_model)
                if load_source is None:
                    # 2,5 GB ni sörov içida yuklab bölmaydi: brauzer kutib turolmaydi
                    return None, (
                        f"Mahalliy model ({actual_model}, 2.5 GB) yuklanmagan. "
                        f"Yuklaş: .venv\\Scripts\\python.exe scripts/download_models.py --translation {actual_model}"
                    )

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
                        local_files_only=True,
                        extra_special_tokens={}
                    )
                    HF_MODEL = AutoModelForSeq2SeqLM.from_pretrained(
                        load_source,
                        local_files_only=True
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
            err_msg = f"Hugging Face xatosi ({model_name}): {str(e)}"
            logger.exception("[Translator] Local model failed: %s", model_name)
            return None, err_msg

    def translate_with_openrouter(self, text_list: list[str], api_key: str, model: str, **options) -> tuple[list[str] | None, str | None]:
        """OpenRouter orqali tarjima; parametrlar: `translate_with_chat`."""
        return translate_with_chat("openrouter", text_list, api_key, model, **options)

    def translate_with_openai(self, text_list: list[str], api_key: str, model: str, **options) -> tuple[list[str] | None, str | None]:
        """OpenAI orqali tarjima; parametrlar: `translate_with_chat`."""
        return translate_with_chat("openai", text_list, api_key, model, **options)

    def translate_with_gemini(self, text_list: list[str], api_key: str, model: str, **options) -> tuple[list[str] | None, str | None]:
        """Google Gemini orqali tarjima; parametrlar: `translate_with_chat`."""
        return translate_with_chat("gemini", text_list, api_key, model, **options)

    def _translate_with_ai(
        self, engine: str, texts: list[str], model: str, api_key: str, **options
    ) -> tuple[list[str] | None, str | None]:
        if engine == "huggingface":
            translated, error = self.translate_with_huggingface(
                texts, model, options["source_lang"], options["target_lang"]
            )
        elif not api_key:
            provider = CHAT_PROVIDERS[engine]
            return None, f"{provider.label} kaliti yöq: {provider.key_page} dan olib, .env ga {provider.key_name} qilib yozing"
        else:
            call = {
                "openrouter": self.translate_with_openrouter,
                "openai": self.translate_with_openai,
                "gemini": self.translate_with_gemini,
            }[engine]
            translated, error = call(texts, api_key, model, **options)
        if translated and len(translated) == len(texts):
            return translated, None
        return None, error or f"{engine}: tarjima kelmadi"

    def translate_segments(
        self,
        segments: list[dict],
        source_lang: str = "auto",
        engine: str = "google",
        openrouter_key: str | None = None,
        openai_key: str | None = None,
        gemini_key: str | None = None,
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

        chosen_engine, chosen_model = resolve_engine(engine, model_name)
        vt_clean = (video_title or "").strip()
        vt_slug = re.sub(r'[^a-zA-Z0-9]', '', vt_clean)[:24] if vt_clean else ""

        results = []
        needed_texts = []
        needed_indices = []

        # 1. Keşdan tekşiriş
        for i, seg in enumerate(segments):
            orig = seg["text"].strip()
            cache_key = _cache_key(chosen_engine, chosen_model, t_lang, vt_slug, orig)

            cached = self.cache.get(cache_key)
            if cached:
                emotion = ""
                if isinstance(cached, dict):
                    emotion = cached.get("emotion", "")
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
                        "emotion": emotion,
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
            return {
                "segments": results,
                "engine": "google_semantic" if chosen_engine == "google" else chosen_engine,
                "model": chosen_model,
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

        # 3. AI tanlangan bölsa: xatoda Google Translate'ga ötilmaydi (foydalanuvçi talabi) va asl
        # matn tarjima deb berilmaydi (uni özbek ovozi öqib berardi) — gap böş qoladi, sabab aytiladi.
        if chosen_engine in AI_ENGINES:
            keys = {"openrouter": openrouter_key, "openai": openai_key, "gemini": gemini_key}
            translated, error = self._translate_with_ai(
                chosen_engine, unique_texts, chosen_model, (keys.get(chosen_engine) or "").strip(),
                source_lang=source_lang, target_lang=t_lang, video_title=video_title, char_limits=char_limits
            )
            trans_map = dict(zip(unique_texts, translated or []))
            for orig, idx in zip(needed_texts, needed_indices):
                raw = trans_map.get(orig, pure_symbol_map.get(orig, ""))
                emotion = ""
                if t_lang == "en":
                    raw, emotion = split_emotion(raw)
                text = clean_repeated_phrases(raw.strip()) if raw else ""
                results[idx].update(uzbek_text=text, emotion=emotion, source=chosen_engine, model=chosen_model)
                if text:
                    self.cache[_cache_key(chosen_engine, chosen_model, t_lang, vt_slug, orig)] = {
                        "uzbek_text": text, "emotion": emotion, "source": chosen_engine, "model": chosen_model
                    }
            if translated:
                self._save_cache()
            else:
                logger.warning("[Translator] %s (%s) failed: %s", chosen_engine, chosen_model, error)
            return {
                "segments": results,
                "engine": chosen_engine,
                "model": chosen_model,
                "warning": None if translated else error
            }

        # 4. Standart rejim: Faqat foydalanuvçi Google Translate ni tanlagan bölsa (0.2 soniyada)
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
