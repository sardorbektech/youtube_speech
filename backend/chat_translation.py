"""Chat modellari (Gemini, OpenAI, OpenRouter) orqali subtitrlarni butun kontekst bilan tarjima qiliş."""

import ast
import json
import re
import time
import urllib.error
import urllib.request

from .emotive import EMOTION_RULE
from .logger import get_logger
from .translation_engines import CHAT_PROVIDERS, ChatProvider

logger = get_logger("chat_translation")

REQUEST_TIMEOUT_SECONDS = 30.0
# Kengaytma javobni 45 soniya kutadi: sababni aytişga ulgurişimiz kerak
TOTAL_SECONDS = 38.0
MIN_REQUEST_SECONDS = 3.0
RETRY_STATUSES = {429, 500, 502, 503, 504}

LENGTH_RULE = (
    "\nLENGTH: every input item has max_chars, the longest translation that fits its time slot. "
    "Stay within it by rephrasing concisely; keep the meaning and never cut a sentence off."
)

STYLE_RULE = (
    "\nSTYLE: the items are consecutive spoken lines of one video, so read them together and use the context. "
    "Translate idioms, jokes, slang and exclamations by meaning, the way a native speaker would say them in that "
    "situation, never word for word. Keep each speaker's tone, use the informal or formal 'you' that fits their "
    "relationship and stay consistent. Keep character names. Every item must be in the target language."
)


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


def _build_messages(texts: list[str], target_lang: str, video_title: str, char_limits: dict[str, int] | None) -> list[dict]:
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
        user_inst = f"Переведите следующие {len(texts)} предложений на русский язык для дубляжа с сохранением id в формате JSON:\n"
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
        user_inst = f"Translate the following {len(texts)} sentences into concise English for dubbing preserving id as a JSON array:\n"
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
        user_inst = f"Video konteksti: '{vt_clean}'. Quyidagi {len(texts)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n" if vt_clean else f"Quyidagi {len(texts)} ta gapni tartib raqami (id) bilan o'zbek tiliga mazmuniy tarjima qilib JSON massiv bering:\n"

    items = json.dumps(_build_prompt_items(texts, char_limits), ensure_ascii=False)
    # Hissiyot belgisini faqat inglizça ovoz modeli tuşunadi
    emotion_rule = EMOTION_RULE if target_lang == "en" else ""
    return [
        {"role": "system", "content": system_prompt + STYLE_RULE + LENGTH_RULE + emotion_rule},
        {"role": "user", "content": f"{user_inst}{items}"},
    ]


def _send(provider: ChatProvider, api_key: str, payload: dict, timeout: float) -> str:
    request = urllib.request.Request(
        provider.url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    deadline = time.monotonic() + timeout
    chunks = []
    with urllib.request.urlopen(request, timeout=timeout) as response:
        # OpenRouter kutiş paytida böş belgilar yuborib turadi, şuning uçun soket timeout'i işlamaydi
        while chunk := response.read1(65536):
            chunks.append(chunk)
            if time.monotonic() > deadline:
                raise TimeoutError("response took too long")
    body = json.loads(b"".join(chunks).decode("utf-8"))
    return body["choices"][0]["message"]["content"] or ""


def _error_detail(error: urllib.error.HTTPError) -> str:
    try:
        body = json.loads(error.read().decode("utf-8"))
        # Gemini xatoni bir elementli röyxat içida qaytaradi
        body = body[0] if isinstance(body, list) else body
        return str(body["error"]["message"])
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError):
        return str(error)


def _explain(provider: ChatProvider, model: str, status: int, detail: str) -> str:
    if status in (401, 403) or "api key" in detail.lower():
        return (
            f"{provider.label} kaliti yaroqsiz yoki muddati ötgan: {provider.key_page} dan yangisini olib, "
            f".env dagi {provider.key_name} ni almaştiring"
        )
    if status == 402:
        return f"{provider.label} hisobida mablağ yetarli emas"
    if status == 404:
        return f"{provider.label} da {model} modeli topilmadi, boşqa model tanlang"
    if status == 429:
        return f"{provider.label} limiti tugadi: birozdan keyin urining yoki boşqa model tanlang"
    if status >= 500:
        return f"{provider.label} ({model}) hozir band: birozdan keyin urining yoki boşqa model tanlang"
    return f"{provider.label} xatosi (HTTP {status}): {detail[:200]}"


def _retry_delay(error: urllib.error.HTTPError, attempt: int) -> float:
    try:
        return min(15.0, max(1.5, float(error.headers.get("Retry-After")) + 0.5))
    except (TypeError, ValueError, AttributeError):
        return 2.0 * 2 ** attempt


def translate_with_chat(
    provider_name: str,
    texts: list[str],
    api_key: str,
    model: str,
    *,
    target_lang: str = "uz",
    source_lang: str = "auto",
    max_retries: int = 4,
    video_title: str = "",
    char_limits: dict[str, int] | None = None,
) -> tuple[list[str] | None, str | None]:
    """Gaplarni bitta sörovda tarjima qiladi; model taşlab ketgan gaplarni qayta söraydi.

    Args:
        provider_name: `CHAT_PROVIDERS` kaliti.
        texts: Ketma-ket gaplar.
        api_key: Xizmat kaliti.
        model: Model nomi.
        target_lang: Maqsad til kodi.
        source_lang: Asl til kodi (faqat log uçun).
        max_retries: Urinişlar soni.
        video_title: Mavzuni tuşuntiruvçi sarlavha.
        char_limits: Gap uçun eng köp belgi soni.

    Returns:
        Tarjimalar (kelmagani böş satr) va xato matni; ikkisidan biri doim None.
    """
    provider = CHAT_PROVIDERS[provider_name]
    results = [""] * len(texts)
    pending = list(range(len(texts)))
    error = None
    deadline = time.monotonic() + TOTAL_SECONDS
    for attempt in range(max_retries):
        remaining = deadline - time.monotonic()
        if not pending or remaining < MIN_REQUEST_SECONDS:
            break
        delay = 1.0
        try:
            batch = [texts[i] for i in pending]
            payload = {"model": model, "messages": _build_messages(batch, target_lang, video_title, char_limits)}
            if provider.temperature is not None:
                payload["temperature"] = provider.temperature
            if provider.reasoning_effort is not None:
                payload["reasoning_effort"] = provider.reasoning_effort
            content = _send(provider, api_key, payload, min(REQUEST_TIMEOUT_SECONDS, remaining))
            parsed = parse_llm_json_response(content, len(batch))
            if parsed is None:
                error = f"{provider.label} ({model}) javobini öqib bölmadi"
            else:
                for index, translation in zip(pending, parsed):
                    results[index] = translation.strip()
                second_pass = len(pending) < len(texts)
                pending = [i for i in pending if not results[i]]
                if second_pass:
                    break
        except urllib.error.HTTPError as e:
            detail = _error_detail(e)
            error = _explain(provider, model, e.code, detail)
            logger.warning("[%s] HTTP %d (%s -> %s): %s", provider.label, e.code, source_lang, target_lang, detail[:300])
            if e.code not in RETRY_STATUSES:
                break
            delay = _retry_delay(e, attempt)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            error = f"{provider.label} bilan aloqa uzildi"
            logger.warning("[%s] Request failed: %s", provider.label, e)
            delay = 1.5 * (attempt + 1)
        if pending and attempt < max_retries - 1:
            time.sleep(delay)
    return (results, None) if any(results) or not texts else (None, error)
