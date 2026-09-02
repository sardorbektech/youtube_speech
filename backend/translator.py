"""
O'zbek tiliga yuqori aniqlikda mazmuniy tarjima qilish moduli v7.0.
- Standart (Default): Google Translate (Semantik) - 0.2s tezlik, 100% barqaror.
- Qo'lda tanlanganda: OpenRouter AI (openrouter/free yoki boshqa model).
- OpenRouter ishlamay qolsa, "ishlamadi" degan xabar beriladi va Google Translate ga o'tiladi.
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
        if isinstance(arr, list) and len(arr) > 0:
            return [str(x).strip() for x in arr]
    except Exception:
        pass

    return None


class UzbekTranslator:
    def __init__(self):
        self.cache = self._load_cache()

    def _load_cache(self) -> Dict[str, any]:
        try:
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _save_cache(self):
        try:
            os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.cache, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def get_cached_item(self, text: str, engine: str, model_name: str) -> Optional[Dict]:
        """Keshdan tarjima va uning manbasini olish."""
        clean = text.strip()
        or_key = f"or_{model_name}_{clean}"
        sem_key = f"sem_v4_{clean}"

        if engine == "openrouter":
            if or_key in self.cache:
                val = self.cache[or_key]
                if isinstance(val, dict):
                    return val
                return {"uzbek_text": str(val), "source": "openrouter", "model": model_name}
        else:
            if sem_key in self.cache:
                val = self.cache[sem_key]
                if isinstance(val, dict):
                    return val
                return {"uzbek_text": str(val), "source": "google", "model": "Google Translate"}

        return None

    def translate_with_openrouter(
        self,
        texts: List[str],
        api_key: str,
        model: str = "openrouter/free"
    ) -> Tuple[Optional[List[str]], Optional[str]]:
        """
        OpenRouter API orqali tarjima qilish.
        """
        if not api_key:
            return None, "OPENROUTER_API_KEY kaliti .env faylida topilmadi"

        chosen_model = model.strip() if model and model.strip() else "openrouter/free"
        url = "https://openrouter.ai/api/v1/chat/completions"

        system_instruction = (
            "Siz professional YouTube dublyaj muharririsiz. "
            "Matnni o'zbek tiliga tabiiy, tushunarli va ravon dublyaj qilib bering. "
            "Qat'iy qoida: Javobni FAQAT JSON massiv ko'rinishida qaytaring: [\"gap 1\", \"gap 2\"]. "
            "Boshqa hech qanday so'z yoki izoh yozmang."
        )

        user_content = "Quyidagi gaplarni mazmuniy o'zbek tiliga dublyaj uchun tarjima qiling:\n" + json.dumps(texts, ensure_ascii=False)

        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content}
            ],
            "temperature": 0.3
        }

        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key.strip()}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://127.0.0.1:8000",
                    "X-Title": "YouTube Uzbek Speaker"
                }
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choice_text = data["choices"][0]["message"]["content"]
                parsed = parse_llm_json_response(choice_text, len(texts))
                if parsed:
                    if len(parsed) >= len(texts):
                        return parsed[:len(texts)], None
                    else:
                        return None, f"Javoblar soni kam ({len(parsed)}/{len(texts)})"
                else:
                    return None, f"Model javobidan JSON ajratib bo'lmadi ({choice_text[:70]})"
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="ignore")
                err_json = json.loads(err_body)
                msg = err_json.get("error", {}).get("message", f"HTTP {e.code}")
            except Exception:
                msg = f"HTTP {e.code}: {e.reason}"
            return None, msg
        except Exception as e:
            return None, str(e)

    def translate_single_semantic(self, text: str, source_lang: str = "auto") -> str:
        clean = text.strip()
        if not clean:
            return ""

        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source_lang}&tl=uz&dt=t&q={urllib.parse.quote(clean)}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )

        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=6) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    res = "".join([part[0] for part in data[0] if part[0]]).strip()
                    if res:
                        return res
            except Exception:
                time.sleep(0.1 * (attempt + 1))

        return clean

    def translate_batch_google(self, texts: List[str], source_lang: str = "auto") -> List[str]:
        """Google Translate orqali partiyali tezkor tarjima (0.2 soniyada)."""
        if not texts:
            return []

        combined = "\n".join(texts)
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source_lang}&tl=uz&dt=t&q={urllib.parse.quote(combined)}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )

        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                translated_combined = "".join([part[0] for part in data[0] if part[0]])
                lines = [l.strip() for l in translated_combined.split("\n") if l.strip()]
                if len(lines) == len(texts):
                    return lines
        except Exception:
            pass

        return [self.translate_single_semantic(t, source_lang) for t in texts]

    def translate_segments(
        self,
        segments: List[Dict],
        source_lang: str = "auto",
        engine: str = "google",
        openrouter_key: Optional[str] = None,
        model_name: Optional[str] = None
    ) -> Dict:
        """
        Segmentlarni tarjima qilish.
        - engine="google" (STANDART): To'g'ridan-to'g'ri Google Translate orqali 0.2s da ishlaydi.
        - engine="openrouter": OpenRouter orqali urinadi, ishlamasa aniq ogohlantirish qaytaradi.
        """
        chosen_model = (model_name or "openrouter/free").strip()
        use_openrouter = (engine == "openrouter")

        results = []
        needed_texts = []
        needed_indices = []

        # 1. Keshni tekshirish
        for i, seg in enumerate(segments):
            orig = seg["text"].strip()
            cached = self.get_cached_item(orig, engine, chosen_model)
            if cached and cached.get("uzbek_text") and cached["uzbek_text"] != orig:
                results.append({
                    "start": seg["start"],
                    "end": seg["end"],
                    "duration": seg["duration"],
                    "original_text": orig,
                    "uzbek_text": cached["uzbek_text"],
                    "source": cached.get("source", "google"),
                    "model": cached.get("model", "Google Translate")
                })
            else:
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
            ai_count = sum(1 for r in results if r.get("source") == "openrouter")
            return {
                "segments": results,
                "engine": "openrouter" if ai_count > 0 else "google_semantic",
                "model": chosen_model if ai_count > 0 else "Google Translate",
                "warning": None
            }

        changed = False
        warning_msg = None

        # 2. Agar foydalanuvchi OpenRouter ni qo'lda tanlagan bo'lsa
        if use_openrouter:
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

        # 3. Standart rejim yoki OpenRouter ishlamaganda: Google Translate (0.2 soniyada)
        google_trans = self.translate_batch_google(needed_texts, source_lang)
        for orig, tr, idx in zip(needed_texts, google_trans, needed_indices):
            uz = tr if tr and tr.strip() else self.translate_single_semantic(orig, source_lang)
            results[idx]["uzbek_text"] = uz
            results[idx]["source"] = "google"
            results[idx]["model"] = "Google Translate"
            self.cache[f"sem_v4_{orig}"] = {
                "uzbek_text": uz,
                "source": "google",
                "model": "Google Translate"
            }
            changed = True

        if changed:
            self._save_cache()

        return {
            "segments": results,
            "engine": "google_semantic",
            "model": "Google Translate",
            "warning": warning_msg
        }


translator = UzbekTranslator()
