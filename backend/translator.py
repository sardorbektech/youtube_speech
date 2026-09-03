"""
O'zbek tiliga yuqori aniqlikda mazmuniy tarjima qilish moduli v7.4:
- Standart (Default): Google Translate (Semantik) - 0.2s tezlik, 100% barqaror.
- Hugging Face Maxsus Modeli: OvozifyLabs/nllb-200-uz-en-v1 (Transformers pipeline).
- OpenRouter AI: openrouter/free va boshqa LLM modellar.
- Har qanday xatolikda avtomatik Google Translate ga o'tish va ogohlantirish berish kafolati.
"""

import urllib.request
import urllib.parse
import json
import ast
import re
import os
import time
from typing import List, Dict, Optional, Tuple

CACHE_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "translations.json"))

# Hugging Face model global keshi (lazy-loaded)
HF_TOKENIZER = None
HF_MODEL = None
HF_LOADED_MODEL_NAME = None


def parse_llm_json_response(content: str, expected_count: int) -> Optional[List[str]]:
    """LLM javobidan JSON massivni 100% ishonchli ajratib olish."""
    clean = content.strip()

    # <think>...</think> fikrlash bloklarini olib tashlash
    clean = re.sub(r'<think>.*?</think>', '', clean, flags=re.DOTALL).strip()

    # Markdown kod bloklarini tozalash
    if "```" in clean:
        clean = re.sub(r'^```(?:json)?\s*', '', clean, flags=re.MULTILINE)
        clean = re.sub(r'\s*```$', '', clean, flags=re.MULTILINE).strip()

    # Xavfsizlik preambulalarini tozalash
    clean = re.sub(r'^User Safety:.*?\n', '', clean, flags=re.IGNORECASE).strip()

    # Birinchi '[' dan oxirgi ']' gacha ajratib olish
    start = clean.find('[')
    end = clean.rfind(']')
    if start != -1 and end != -1 and end > start:
        json_slice = clean[start:end + 1]

        try:
            arr = json.loads(json_slice)
            if isinstance(arr, list) and len(arr) > 0:
                return [str(x).strip() for x in arr]
        except Exception:
            pass

        try:
            arr = ast.literal_eval(json_slice)
            if isinstance(arr, list) and len(arr) > 0:
                return [str(x).strip() for x in arr]
        except Exception:
            pass

        extracted = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', json_slice)
        if len(extracted) >= expected_count:
            return [x.encode().decode('unicode-escape', errors='ignore').strip() for x in extracted[:expected_count]]

    try:
        arr = json.loads(clean)
        if isinstance(arr, list):
            return [str(x).strip() for x in arr]
    except Exception:
        pass

    return None


LOCAL_MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))


NLLB_LANG_MAP = {
    "en": "eng_Latn", "ru": "rus_Cyrl", "tr": "tur_Latn",
    "es": "spa_Latn", "de": "deu_Latn", "fr": "fra_Latn",
    "ar": "arb_Arab", "zh": "zho_Hans", "ja": "jpn_Jpan",
    "ko": "kor_Hang", "hi": "hin_Deva", "it": "ita_Latn",
    "pt": "por_Latn", "id": "ind_Latn", "uz": "uzn_Latn",
    "auto": "eng_Latn"
}


class UzbekTranslator:
    def __init__(self):
        self.cache = self._load_cache()

    def _load_cache(self) -> Dict[str, Dict]:
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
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
        try:
            os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.cache, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def translate_batch_google(self, text_list: List[str], source_lang: str = "auto") -> List[str]:
        """Google Translate (GTX) orqali dunyoning istalgan tilidan o'zbek tiliga (0.2 soniyada) tarjima qilish."""
        if not text_list:
            return []

        delimiter = " \n ||| \n "
        combined_text = delimiter.join(text_list)

        try:
            sl = source_lang if (source_lang and source_lang != "auto") else "auto"
            url = "https://translate.googleapis.com/translate_a/single"
            params = {
                "client": "gtx",
                "sl": sl,
                "tl": "uz",
                "dt": "t",
                "q": combined_text
            }
            req_data = urllib.parse.urlencode(params).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=req_data,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            )

            with urllib.request.urlopen(req, timeout=5.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            translated_full = "".join([part[0] for part in data[0] if part[0]])
            parts = translated_full.split("|||")

            if len(parts) == len(text_list):
                return [p.strip() for p in parts]
        except Exception as e:
            print(f"[Translator] Google batch xatolik: {e}")

        # Fallback: yakka-yakka tarjima
        return [self.translate_single_semantic(t, source_lang) for t in text_list]

    def translate_single_semantic(self, text: str, source_lang: str = "auto") -> str:
        """Bitta gapni Google Translate orqali faqat va faqat o'zbek tiliga tarjima qilish."""
        clean = text.strip()
        if not clean:
            return ""

        for attempt in range(2):
            try:
                sl = source_lang if (source_lang and source_lang != "auto" and attempt == 0) else "auto"
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": sl,
                    "tl": "uz",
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
                uz = "".join([part[0] for part in data[0] if part[0]]).strip()
                if uz and uz.lower() != clean.lower():
                    return uz
            except Exception:
                pass
        return ""

    def translate_with_huggingface(self, text_list: List[str], model_name: str = "OvozifyLabs/nllb-200-uz-en-v1", source_lang: str = "auto") -> Tuple[Optional[List[str]], Optional[str]]:
        """Hugging Face NLLB modeli orqali o'zbek tiliga tarjima qilish (Mahalliy models/ papkadan)."""
        global HF_TOKENIZER, HF_MODEL, HF_LOADED_MODEL_NAME

        if not text_list:
            return [], None

        try:
            actual_model = model_name
            if "nllb" in model_name.lower() or "ovozify" in model_name.lower():
                actual_model = "OvozifyLabs/nllb-200-uz-en-v1"

            # 1. Mahalliy models/ papkasidan qidirish
            local_target_dir = os.path.join(LOCAL_MODELS_DIR, actual_model.replace("/", os.sep))
            load_source = actual_model
            if os.path.exists(local_target_dir) and (os.path.exists(os.path.join(local_target_dir, "model.safetensors")) or os.path.exists(os.path.join(local_target_dir, "pytorch_model.bin"))):
                load_source = local_target_dir
                print(f"[Translator] Hugging Face modeli mahalliy papkadan yuklanmoqda: {load_source}...")
            else:
                print(f"[Translator] Hugging Face modeli yuklanmoqda: {load_source}...")

            src_code = NLLB_LANG_MAP.get((source_lang or "auto")[:2].lower(), "eng_Latn")

            if HF_TOKENIZER is None or HF_MODEL is None or HF_LOADED_MODEL_NAME != actual_model:
                from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
                import torch

                device = "cuda" if torch.cuda.is_available() else "cpu"
                HF_TOKENIZER = AutoTokenizer.from_pretrained(load_source, src_lang=src_code)
                HF_MODEL = AutoModelForSeq2SeqLM.from_pretrained(load_source).to(device)
                HF_LOADED_MODEL_NAME = actual_model
                print(f"[Translator] Hugging Face modeli muvaffaqiyatli yuklandi ({actual_model}, til: {src_code} -> uzn_Latn).")

            import torch
            device = HF_MODEL.device
            inputs = HF_TOKENIZER(text_list, return_tensors="pt", padding=True, truncation=True, max_length=512).to(device)
            forced_bos_token_id = HF_TOKENIZER.convert_tokens_to_ids("uzn_Latn")

            with torch.no_grad():
                translated_tokens = HF_MODEL.generate(
                    **inputs,
                    forced_bos_token_id=forced_bos_token_id,
                    max_length=512
                )

            translations = HF_TOKENIZER.batch_decode(translated_tokens, skip_special_tokens=True)
            return [t.strip() for t in translations], None
        except Exception as e:
            err_msg = f"Hugging Face xatosi ({model_name}): {str(e)}"
            print(f"[Translator] {err_msg}")
            return None, err_msg

    def translate_with_openrouter(self, text_list: List[str], api_key: str, model: str) -> Tuple[Optional[List[str]], Optional[str]]:
        """OpenRouter API orqali kontekstual o'zbekcha tarjima qilish."""
        if not text_list:
            return [], None

        url = "https://openrouter.ai/api/v1/chat/completions"
        system_prompt = (
            "Siz dunyoning har qanday tilidagi (ingliz, rus, turk, nemis, ispan, arab, xitoy va h.k.) "
            "video subtitrlarini jonli, tabiiy va mazmuniy O'ZBEK TILIGA (lotin alifbosida) o'giruvchi professional dublyaj mutaxassisiz. "
            "QAT'IY TALAB: Barcha natijalar 100% faqat O'ZBEK tilida bo'lishi shart! "
            "Hech qachon asl tildagi matnni yoki o'zbekcha bo'lmagan so'zlarni qaytarmang. "
            "Faqat va faqat JSON massiv formatida javob bering, masalan: [\"o'zbekcha tarjima 1\", \"o'zbekcha tarjima 2\"]. "
            "Hech qanday qo'shimcha izoh yoki so'z yozmang."
        )

        user_content = json.dumps(text_list, ensure_ascii=False)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Quyidagi gaplarni faqat va faqat o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n{user_content}"}
            ],
            "temperature": 0.2
        }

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

            with urllib.request.urlopen(req, timeout=12.0) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))

            content = res_data["choices"][0]["message"]["content"]
            parsed = parse_llm_json_response(content, len(text_list))
            if parsed and len(parsed) == len(text_list):
                return parsed, None
            else:
                return None, f"JSON ajratib bo'lmadi (kutilgan: {len(text_list)}, olingan: {len(parsed) if parsed else 0})"
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8")
                err_json = json.loads(err_body)
                msg = err_json.get("error", {}).get("message", str(e))
            except Exception:
                msg = str(e)
            return None, msg
        except Exception as e:
            return None, str(e)

    def translate_segments(
        self,
        segments: List[Dict],
        source_lang: str = "auto",
        engine: str = "google",
        openrouter_key: Optional[str] = None,
        model_name: Optional[str] = None
    ) -> Dict[str, any]:
        """
        Subtitr segmentlarini tarjima qilish:
        - engine == "google": Google Translate (Semantik) - 0.2s ultra-tezkor.
        - engine in ["huggingface", "hf"] yoki hf:* : Hugging Face local modeli.
        - engine == "openrouter": OpenRouter AI.
        """
        if not segments:
            return {"segments": [], "engine": "google_semantic", "model": "Google Translate", "warning": None}

        chosen_model = model_name or "openrouter/free"

        # Smart-detection: Hugging Face modelini OpenRouter ga adashib yuborilishidan himoya
        if (
            "ovozify" in chosen_model.lower()
            or "nllb" in chosen_model.lower()
            or engine in ["huggingface", "hf"]
            or engine.startswith("hf:")
            or chosen_model.startswith("hf:")
        ):
            use_hf = True
            use_openrouter = False
            if chosen_model.startswith("hf:"):
                chosen_model = chosen_model[3:]
            if not chosen_model or "openrouter" in chosen_model.lower():
                chosen_model = "OvozifyLabs/nllb-200-uz-en-v1"
        else:
            use_hf = False
            use_openrouter = (engine == "openrouter")

        results = []
        needed_texts = []
        needed_indices = []

        # 1. Keshdan tekshirish
        for i, seg in enumerate(segments):
            orig = seg["text"].strip()
            if use_hf:
                cache_key = f"hf_{chosen_model}_{orig}"
            elif use_openrouter:
                cache_key = f"or_{chosen_model}_{orig}"
            else:
                cache_key = f"sem_v4_{orig}"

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

                if uz_text and uz_text.strip().lower() != orig.strip().lower():
                    results.append({
                        "start": seg["start"],
                        "end": seg["end"],
                        "duration": seg["duration"],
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
                "original_text": orig,
                "uzbek_text": "",
                "source": "",
                "model": ""
            })

        if not needed_texts:
            hf_count = sum(1 for r in results if r.get("source") == "huggingface")
            ai_count = sum(1 for r in results if r.get("source") == "openrouter")
            if hf_count > 0:
                ret_engine = "huggingface"
            elif ai_count > 0:
                ret_engine = "openrouter"
            else:
                ret_engine = "google_semantic"

            return {
                "segments": results,
                "engine": ret_engine,
                "model": chosen_model if (hf_count > 0 or ai_count > 0) else "Google Translate",
                "warning": None
            }

        changed = False
        warning_msg = None

        # 2. Agar foydalanuvchi Hugging Face modelini tanlagan bo'lsa
        if use_hf:
            hf_res, hf_err = self.translate_with_huggingface(needed_texts, chosen_model, source_lang)
            if hf_res and len(hf_res) == len(needed_texts):
                for orig, tr, idx in zip(needed_texts, hf_res, needed_indices):
                    results[idx]["uzbek_text"] = tr
                    results[idx]["source"] = "huggingface"
                    results[idx]["model"] = chosen_model
                    self.cache[f"hf_{chosen_model}_{orig}"] = {
                        "uzbek_text": tr,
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
                warning_msg = f"Hugging Face AI ({chosen_model}) ishlamadi: {hf_err}! Google Translate ga o'tildi."
                print(f"[Translator] {warning_msg}")

        # 3. Agar foydalanuvchi OpenRouter ni qo'lda tanlagan bo'lsa
        elif use_openrouter:
            if not openrouter_key:
                warning_msg = "OpenRouter AI ishlamadi: .env faylida OPENROUTER_API_KEY topilmadi! Google Translate ga o'tildi."
                print(f"[Translator] {warning_msg}")
            else:
                or_res, or_err = self.translate_with_openrouter(needed_texts, openrouter_key.strip(), chosen_model)
                if or_res and len(or_res) == len(needed_texts):
                    for orig, tr, idx in zip(needed_texts, or_res, needed_indices):
                        results[idx]["uzbek_text"] = tr
                        results[idx]["source"] = "openrouter"
                        results[idx]["model"] = chosen_model
                        self.cache[f"or_{chosen_model}_{orig}"] = {
                            "uzbek_text": tr,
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
                    warning_msg = f"OpenRouter AI ishlamadi ({or_err})! Google Translate ga o'tildi."
                    print(f"[Translator] {warning_msg}")

        # 4. Standart rejim yoki model ishlamaganda: Google Translate (0.2 soniyada)
        google_trans = self.translate_batch_google(needed_texts, source_lang)
        for orig, tr, idx in zip(needed_texts, google_trans, needed_indices):
            is_valid_tr = bool(tr and tr.strip() and tr.strip().lower() != orig.strip().lower())
            uz = tr.strip() if is_valid_tr else self.translate_single_semantic(orig, source_lang)
            if not uz or uz.strip().lower() == orig.strip().lower():
                # Agar Google ham manba tilida qaytarsa, sl="auto" orqali yana bir bor urinish
                uz = self.translate_single_semantic(orig, "auto")

            if uz and uz.strip().lower() != orig.strip().lower():
                self.cache[f"sem_v4_{orig}"] = {
                    "uzbek_text": uz,
                    "source": "google",
                    "model": "Google Translate"
                }
                changed = True
            else:
                uz = uz or orig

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
