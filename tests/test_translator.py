import json
import urllib.request
from unittest.mock import MagicMock

from backend.translator import UzbekTranslator, parse_llm_json_response, strip_fillers


def test_parse_llm_json_clean_array():
    raw = '["Salom dunyo", "Bu sun\'iy intellekt"]'
    parsed = parse_llm_json_response(raw, 2)
    assert parsed == ["Salom dunyo", "Bu sun'iy intellekt"]


def test_parse_llm_json_with_think_and_safety_tags():
    raw = """<think>
I need to translate the two sentences to Uzbek carefully.
Sentence 1: Hello world -> Salom dunyo
Sentence 2: How are you -> Qandaysiz
</think>
User Safety: safe
[
  "Salom dunyo",
  "Qandaysiz"
]"""
    parsed = parse_llm_json_response(raw, 2)
    assert parsed == ["Salom dunyo", "Qandaysiz"]


def test_parse_llm_json_markdown_blocks():
    raw = "```json\n[\"Birinchi\", \"Ikkinchi\"]\n```"
    parsed = parse_llm_json_response(raw, 2)
    assert parsed == ["Birinchi", "Ikkinchi"]


def test_google_translate_batch():
    translator = UzbekTranslator()
    texts = ["Hello world", "Artificial intelligence"]
    res = translator.translate_batch_google(texts)
    assert len(res) == 2
    assert any("salom" in t.lower() or "dunyo" in t.lower() for t in res)


def test_huggingface_empty_and_graceful():
    translator = UzbekTranslator()
    res, err = translator.translate_with_huggingface([])
    assert res == []
    assert err is None


def test_multilingual_translation_to_uzbek():
    translator = UzbekTranslator()
    # Ruscha va Turkcha gaplar o'zbek tiliga to'g'ri tarjima qilinishini tekshirish
    ru_text = "Привет, как дела?"
    uz_ru = translator.translate_single_semantic(ru_text, source_lang="ru")
    assert uz_ru and uz_ru.lower() != ru_text.lower()

    tr_text = "Bugun hava cok guzel."
    uz_tr = translator.translate_single_semantic(tr_text, source_lang="tr")
    assert uz_tr and uz_tr.lower() != tr_text.lower()


def test_target_lang_russian_and_english():
    translator = UzbekTranslator()
    en_text = ["Good morning, friends."]

    # Translate to Russian
    ru_res = translator.translate_batch_google(en_text, target_lang="ru")
    assert len(ru_res) == 1
    if ru_res != en_text:
        assert any(w in ru_res[0].lower() for w in ["доброе", "утро", "друзья", "привет"])

    # Translate to English
    uz_text = ["Salom do'stlar"]
    en_res = translator.translate_batch_google(uz_text, target_lang="en")
    assert len(en_res) == 1
    if en_res != uz_text:
        assert any(w in en_res[0].lower() for w in ["hello", "friends", "hi"])


def test_same_language_passthrough():
    translator = UzbekTranslator()
    en_text = ["Hello world, this is English."]
    # Same language: source=en, target=en -> should return original without redundant translation
    res = translator.translate_batch_google(en_text, source_lang="en", target_lang="en")
    assert res == en_text


def test_dilmash_model_selection_and_lang_map():
    from backend.translator import NLLB_LANG_MAP
    assert NLLB_LANG_MAP.get("kaa") == "kaa_Latn"
    assert NLLB_LANG_MAP.get("uz") == "uzn_Latn"
    assert NLLB_LANG_MAP.get("ru") == "rus_Cyrl"
    assert NLLB_LANG_MAP.get("en") == "eng_Latn"

    translator = UzbekTranslator()
    res, err = translator.translate_with_huggingface([], model_name="hf:tahrirchi/dilmash", target_lang="kaa")
    assert res == []
    assert err is None


def test_parse_llm_json_id_based_order_preservation():
    # Gaplar teskari tartibda kelsa ham, ID bo'yicha to'g'ri o'rniga tushishi kerak
    raw = '[{"id": 1, "tr": "Ikkinchi gap"}, {"id": 0, "tr": "Birinchi gap"}]'
    parsed = parse_llm_json_response(raw, 2)
    assert parsed == ["Birinchi gap", "Ikkinchi gap"]


def test_parse_llm_json_internal_quotes_no_desync():
    # Gap ichida qo'shtirnoqlar bo'lganda gaplar bo'linib ketmasligi va surilmasligi kerak
    raw = '[{"id": 0, "tr": "U: \\"Xush kelibsiz!\\" dedi."}, {"id": 1, "tr": "Dasturni boshlaymiz."}]'
    parsed = parse_llm_json_response(raw, 2)
    assert parsed == ['U: "Xush kelibsiz!" dedi.', "Dasturni boshlaymiz."]


def test_openrouter_retry_on_429_mock(monkeypatch):
    import io
    import urllib.error
    from unittest.mock import MagicMock

    call_count = 0

    def mock_urlopen(req, timeout=30.0):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # 1-urinishda HTTP 429 Too Many Requests xatosi
            fp = io.BytesIO(b'{"error": {"message": "Rate limit exceeded", "code": 429}}')
            headers = {"Retry-After": "0.1"}
            raise urllib.error.HTTPError("https://openrouter.ai/api/v1/chat/completions", 429, "Too Many Requests", headers, fp)
        else:
            # 2-urinishda muvaffaqiyatli javob
            mock_resp = MagicMock()
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False
            success_payload = {
                "choices": [{
                    "message": {
                        "content": '[{"id": 0, "tr": "Salom dunyo"}]'
                    }
                }]
            }
            mock_resp.read1.side_effect = [json.dumps(success_payload).encode("utf-8"), b'']
            return mock_resp

    import json
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    translator = UzbekTranslator()
    res, err = translator.translate_with_openrouter(["Hello world"], api_key="test_key", model="openrouter/free", target_lang="uz", max_retries=2)
    assert call_count == 2
    assert res == ["Salom dunyo"]
    assert err is None


def test_huggingface_does_not_fallback_to_google(monkeypatch):
    """Foydalanuvchi Hugging Face tanlaganda, xatolik bo'lsa ham Google Translate ga o'tmaslik kafolati."""
    translator = UzbekTranslator()
    google_called = False

    def mock_google(text_list, source_lang="auto", target_lang="uz"):
        nonlocal google_called
        google_called = True
        return text_list

    def mock_hf(text_list, model_name="OvozifyLabs/nllb-200-uz-en-v1", source_lang="auto", target_lang="uz"):
        # Simulating temporary HF error
        return None, "Simulated local error"

    monkeypatch.setattr(translator, "translate_batch_google", mock_google)
    monkeypatch.setattr(translator, "translate_with_huggingface", mock_hf)

    test_segs = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Unique test sentence without cache"}]
    res = translator.translate_segments(
        test_segs,
        engine="huggingface",
        model_name="OvozifyLabs/nllb-200-uz-en-v1",
        target_lang="uz"
    )

    assert not google_called, "Google Translate should NOT be called when Hugging Face is selected!"
    assert res["engine"] == "huggingface"
    assert res["model"] == "OvozifyLabs/nllb-200-uz-en-v1"
    assert res["warning"] is not None


def test_openrouter_video_title_and_edge_tts_prompt_injection(monkeypatch):
    """OpenRouter ga video sarlavhasi, ilmiy atamalar va Edge TTS fonetik ko'rsatmalari uzatilishini tekshirish."""
    captured_payload = None

    def mock_urlopen(req, timeout=30.0):
        nonlocal captured_payload
        captured_payload = json.loads(req.data.decode("utf-8"))
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False
        payload = {
            "choices": [{
                "message": {
                    "content": '[{"id": 0, "tr": "Sun\'iy intellekt kelajak texnologiyasidir"}]'
                }
            }]
        }
        mock_resp.read1.side_effect = [json.dumps(payload).encode("utf-8"), b'']
        return mock_resp

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    translator = UzbekTranslator()
    video_title = "Sun'iy intellekt va Neyron tarmoqlari 2026"
    res, err = translator.translate_with_openrouter(
        text_list=["Artificial intelligence is the future technology"],
        api_key="sk-test-key",
        model="openrouter/free",
        target_lang="uz",
        video_title=video_title
    )

    assert err is None
    assert res == ["Sun'iy intellekt kelajak texnologiyasidir"]
    assert captured_payload is not None

    system_content = captured_payload["messages"][0]["content"]
    user_content = captured_payload["messages"][1]["content"]

    # 1. Video konteksti system va user promptda mavjudligi
    assert video_title in system_content
    assert video_title in user_content

    # 2. Edge TTS va ilmiy atamalar bo'yicha ko'rsatmalar
    assert "ILMIY VA TEXNIK ATAMALAR" in system_content
    assert "EDGE TTS" in system_content
    assert "oʻ" in system_content and "gʻ" in system_content
    assert "DUBLYAJ RITMI" in system_content


def test_translate_segments_passes_video_title(monkeypatch):
    """translate_segments orqali video_title uzatilishi va kontekstual keshlanishini tekshirish."""
    received_title = None

    def mock_or(text_list, api_key, model, target_lang="uz", max_retries=4, video_title="", **kwargs):
        nonlocal received_title
        received_title = video_title
        return ["Sinov tarjimasi"], None

    translator = UzbekTranslator()
    translator.cache = {}
    monkeypatch.setattr(translator, "translate_with_openrouter", mock_or)

    test_segs = [{"start": 10.0, "end": 14.0, "duration": 4.0, "text": "Unique contextual test phrase"}]
    v_title = "Kvant Kompyuterlari Haqida"

    res = translator.translate_segments(
        test_segs,
        engine="openrouter",
        openrouter_key="test_key",
        model_name="openrouter/free",
        target_lang="uz",
        video_title=v_title
    )

    assert received_title == v_title
    assert res["engine"] == "openrouter"
    assert res["segments"][0]["uzbek_text"] == "Sinov tarjimasi"


def test_normalize_lang_code_and_are_same_languages():
    from backend.translator import are_same_languages, normalize_lang_code

    assert normalize_lang_code("en-US") == "en"
    assert normalize_lang_code("en-GB") == "en"
    assert normalize_lang_code("en-auto") == "en"
    assert normalize_lang_code("ru_RU") == "ru"
    assert normalize_lang_code("uz-Cyrl") == "uz"
    assert normalize_lang_code("kaa") == "kaa"

    assert are_same_languages("en", "en-US") is True
    assert are_same_languages("en-US", "en") is True
    assert are_same_languages("ru-RU", "ru") is True
    assert are_same_languages("uz", "uz") is True
    assert are_same_languages("en", "ru") is False
    assert are_same_languages("en", "uz") is False
    assert are_same_languages("auto", "uz") is False


def test_same_language_skips_all_external_apis(monkeypatch):
    """Subtitr tili va maqsadli til bir xil bo'lsa, tashqi API umuman chaqirilmasligi kafolati."""
    translator = UzbekTranslator()
    api_called = False

    def mock_urlopen(req, timeout=30.0):
        nonlocal api_called
        api_called = True
        raise RuntimeError("External API must NOT be called for same language!")

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    test_segs = [
        {"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Good morning everybody."},
        {"start": 2.0, "end": 4.5, "duration": 2.5, "text": "Welcome to the podcast."}
    ]

    res = translator.translate_segments(
        test_segs,
        engine="openrouter",
        openrouter_key="sk-dummy",
        model_name="openrouter/free",
        source_lang="en-US",
        target_lang="en"
    )

    assert not api_called, "API was called when source_lang == target_lang!"
    assert res["engine"] == "original"
    assert len(res["segments"]) == 2
    assert res["segments"][0]["uzbek_text"] == "Good morning everybody."
    assert res["segments"][1]["uzbek_text"] == "Welcome to the podcast."
    assert res["segments"][0]["source"] == "original"


def test_in_batch_deduplication(monkeypatch):
    """Bir xil gaplar bir nechta marta kelsa, API ga faqat unique gaplar 1 marta yuborilishi kerak."""
    translator = UzbekTranslator()
    translator.cache = {}
    received_batch = None

    def mock_google(texts, source_lang="auto", target_lang="uz"):
        nonlocal received_batch
        received_batch = list(texts)
        return [f"Tr_{t}" for t in texts]

    monkeypatch.setattr(translator, "translate_batch_google", mock_google)

    test_segs = [
        {"start": 0.0, "end": 1.0, "duration": 1.0, "text": "Thank you."},
        {"start": 1.5, "end": 2.5, "duration": 1.0, "text": "Thank you."},
        {"start": 3.0, "end": 4.0, "duration": 1.0, "text": "Hello world."},
        {"start": 4.5, "end": 5.5, "duration": 1.0, "text": "Thank you."}
    ]

    res = translator.translate_segments(
        test_segs,
        engine="google",
        source_lang="en",
        target_lang="uz"
    )

    # received_batch should only contain unique texts
    assert received_batch == ["Thank you.", "Hello world."]
    # But result segments should map back correctly to all occurrences
    assert res["segments"][0]["uzbek_text"] == "Tr_Thank you."
    assert res["segments"][1]["uzbek_text"] == "Tr_Thank you."
    assert res["segments"][2]["uzbek_text"] == "Tr_Hello world."
    assert res["segments"][3]["uzbek_text"] == "Tr_Thank you."


def test_openai_translation_mock(monkeypatch):
    import json
    import urllib.request
    from unittest.mock import MagicMock

    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False
    success_payload = {
        "choices": [{
            "message": {
                "content": '[{"id": 0, "tr": "Salom dunyo"}]'
            }
        }]
    }
    mock_resp.read1.side_effect = [json.dumps(success_payload).encode("utf-8"), b'']
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=30.0: mock_resp)

    translator = UzbekTranslator()
    res, err = translator.translate_with_openai(["Hello world"], api_key="sk-test", model="gpt-4o-mini", target_lang="uz")
    assert err is None
    assert res == ["Salom dunyo"]


def test_openai_no_key_does_not_fallback_to_google():
    translator = UzbekTranslator()
    translator.cache = {}
    test_segs = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Hello world"}]
    res = translator.translate_segments(
        test_segs,
        engine="openai",
        openai_key=None,
        model_name="openai:gpt-4o-mini",
        source_lang="en",
        target_lang="uz"
    )
    assert res["engine"] == "openai"
    assert res["warning"] is not None
    assert "OPENAI_API_KEY" in res["warning"]
    assert res["segments"][0]["source"] == "openai"


def test_openrouter_no_key_does_not_fallback_to_google():
    translator = UzbekTranslator()
    translator.cache = {}
    test_segs = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Hello world"}]
    res = translator.translate_segments(
        test_segs,
        engine="openrouter",
        openrouter_key=None,
        model_name="openrouter/free",
        source_lang="en",
        target_lang="uz"
    )
    assert res["engine"] == "openrouter"
    assert res["warning"] is not None
    assert "OPENROUTER_API_KEY" in res["warning"]
    assert res["segments"][0]["source"] == "openrouter"


def test_openai_translate_segments_with_key(monkeypatch):
    translator = UzbekTranslator()
    translator.cache = {}

    def mock_oa(texts, api_key, model, target_lang="uz", source_lang="auto", video_title="", max_retries=2, **kwargs):
        return [f"OA_{t}" for t in texts], None

    monkeypatch.setattr(translator, "translate_with_openai", mock_oa)

    test_segs = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Artificial intelligence"}]
    res = translator.translate_segments(
        test_segs,
        engine="openai",
        openai_key="sk-test",
        model_name="openai:gpt-4o-mini",
        source_lang="en",
        target_lang="uz"
    )
    assert res["engine"] == "openai"
    assert res["warning"] is None
    assert res["segments"][0]["uzbek_text"] == "OA_Artificial intelligence"
    assert res["segments"][0]["source"] == "openai"


def test_openai_default_model_is_luna(monkeypatch):
    translator = UzbekTranslator()
    translator.cache = {}
    passed_model = []

    def mock_oa(texts, api_key, model="gpt-5.6-luna", target_lang="uz", source_lang="auto", video_title="", max_retries=2, **kwargs):
        passed_model.append(model)
        return [f"OA_{t}" for t in texts], None

    monkeypatch.setattr(translator, "translate_with_openai", mock_oa)

    test_segs = [{"start": 0.0, "end": 2.0, "duration": 2.0, "text": "Hello luna"}]
    res = translator.translate_segments(
        test_segs,
        engine="openai",
        openai_key="sk-test",
        model_name="openai",
        source_lang="en",
        target_lang="uz"
    )
    assert res["engine"] == "openai"
    assert passed_model == ["gpt-5.6-luna"]
    assert res["model"] == "gpt-5.6-luna"


def test_english_fillers_are_not_spoken():
    assert strip_fillers("Um it is really hard, uh to introduce you.") == "It is really hard, to introduce you."
    assert strip_fillers("The umbrella is under the drum.") == "The umbrella is under the drum."
    assert strip_fillers("Um.") == "Um."
