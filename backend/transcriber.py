"""
YouTube subtitrlarini tahlil qiliş va ma'no jihatdan yaxlit gaplarga birlaştiriş moduli v4.0.
- Nutqni aniqlaş (ASR) xatolarini töğrilaş (masalan: throw pick -> Anthropic).
- Inglizça iboralar (idiomalar)ni ma'no darajasida tozalaş.
- 10-20 soatlik videolarni xotira va diskda keşlaydi.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile

import requests
from youtube_transcript_api import YouTubeTranscriptApi

from .logger import get_logger
from .sentence_builder import build_sentences

logger = get_logger("transcriber")

TRANSCRIPT_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "transcripts"))
os.makedirs(TRANSCRIPT_CACHE_DIR, exist_ok=True)

# ASR xatoliklarini va iboralarni ma'noga qarab töğrilaş jadvali
PHONETIC_AND_IDIOM_FIXES = [
    (r'\bthrow pick\b', 'Anthropic'),
    (r'\bthro pick\b', 'Anthropic'),
    (r'\bscratching our heads\b', 'puzzled and wondering'),
    (r'\bgetting our cake and eating it\b', 'getting both benefits at once'),
    (r'\bhave our cake and eat it\b', 'getting both benefits at once'),
    (r'\bput it to the test\b', 'test it in practice'),
    (r'\bput to the test\b', 'test in practice'),
    (r'\bspice up\b', 'make more interesting'),
    (r'\bkick this one off\b', 'start this now'),
    (r'\btoo close to call\b', 'hard to separate the difference'),
    (r'\bhard-pressed\b', 'difficult to choose'),
    (r'\ba fair bit\b', 'quite a lot'),
]

DIALOG_DASH = re.compile(r'(^|\n|(?<=[.!?…"”])\s)\s*[-–—]\s*(?=[^\W\d_]|["“])')

TRANSITION_STARTERS = {
    'many', 'how', 'what', 'why', 'where', 'when', 'who', 'which',
    'to answer', 'now', 'first', 'and this is', 'so let', "let's",
    'and now', 'i put together', 'this is a', 'there is in fact',
    'and i got', 'i will reveal', 'i am really', "i'm really",
    'a very slick', 'all right', 'see some', 'everything here',
    'if you look', 'i see two', 'so what', 'and also', 'but first',
    'and in open code', 'and look', 'so there', 'it does indeed',
    'i would say', 'and so we have', 'in fact', 'for example'
}


def remove_internal_stutters(text: str) -> str:
    """Matn içidagi bir xil iboralar takrorini tozalaş (masalan: 'Start the timer! Start the timer!')."""
    if not text:
        return ""
    # 1. 4 dan 60 belgigaça bölgan iboralar ketma-ket takrorlangan bölsa
    text = re.sub(r'(?i)(?:^|\s)([\w\s\',-]{4,60}[.!?]?\s*)\1+', r' \1', text)
    # 2. 2 dan ortiq bir xil söz ketma-ket kelsa: 'hahH hahH hahH' -> 'hahH'
    text = re.sub(r'(?i)\b([A-Za-z0-9\']{2,15})\b(?:\s+\1\b)+', r'\1', text)
    return re.sub(r'\s+', ' ', text).strip()


def split_multi_speaker_snippets(snippets: list[dict]) -> list[dict]:
    """
    Agar bitta subtitr snippetining içida bir neçta sözlovçilar
    (masalan: 'Are you sure? >> Yes.' yoki '- First speaker. - Second speaker.')
    bölsa, ularni alohida vaqt oraliğidagi snippetlarga ajratadi.
    """
    if not snippets:
        return []
    result = []
    # Qator içida yangi sözlovçi belgisi (>> yoki dialog çiziği -)
    speaker_split_pat = re.compile(r'(?<=\S)\s*(?:(?:\r?\n)?>>+(?:\s*)|(?:\r?\n)[-–—]\s+)')

    for s in snippets:
        # "-Rahmat" kabi böş joysiz dialog çiziği ham yangi odamni bildiradi
        raw_t = DIALOG_DASH.sub(r'\1>> ', s.get('text', '').strip())
        if not raw_t:
            continue
        st = round(float(s.get('start', 0.0)), 2)
        dur = round(float(s.get('duration', 2.0)), 2)

        parts = [p.strip() for p in speaker_split_pat.split(raw_t) if p.strip()]
        if len(parts) > 1 and dur >= 1.4:
            total_chars = sum(len(p) for p in parts)
            curr_st = st
            for _idx, p in enumerate(parts):
                ratio = len(p) / max(1, total_chars)
                part_dur = round(max(0.5, dur * ratio), 2)
                part_text = p if (p.startswith(">>") or p.startswith("-")) else f">> {p}"
                result.append({
                    'start': curr_st,
                    'duration': part_dur,
                    'end': round(curr_st + part_dur, 2),
                    'text': part_text
                })
                curr_st = round(curr_st + part_dur, 2)
        else:
            result.append({**s, 'text': raw_t})
    return result


def strip_speaker_markers(text: str) -> str:
    """Yakuniy TTS va tarjimadan oldin sözlovçi belgilarini tozalaş."""
    if not text:
        return ""
    t = text.strip()
    t = re.sub(r'^(?:>>+|[-–—]\s+)+', '', t).strip()
    t = re.sub(r'^(?:Speaker\s*\d+|Host|Guest|Interviewer|Interviewee):\s*', '', t, flags=re.IGNORECASE).strip()
    return t


def clean_and_normalize_text(text: str, preserve_speaker_turn: bool = False) -> str:
    """Matnni tozalaş va iboralarni ma'nosiga qarab moslaştiriş."""
    text = re.sub(r'\[.*?\]', '', text)  # [Music], [Applause]
    text = re.sub(r'\(.*?\)', '', text)
    text = text.replace('&gt;', '>').replace('&lt;', '<').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
    if not preserve_speaker_turn:
        text = re.sub(r'>>+', '', text)
    text = re.sub(r'[♪♫]+', '', text)
    text = text.replace('\u200b', '')
    text = text.replace('\n', ' ')

    for pattern, replacement in PHONETIC_AND_IDIOM_FIXES:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    text = re.sub(r'\s+', ' ', text).strip()
    return remove_internal_stutters(text)


def _starts_speaker_turn(text: str) -> bool:
    """Matn yangi odam gapi bilan boşlanganini subtitr belgisidan aniqlaydi."""
    return (
        text.startswith(">>")
        or bool(re.match(r'^[-–—]\s+[A-Za-z\u0400-\u04FF]', text))
        or bool(re.match(r'^(?:[A-Z][a-zA-Z0-9\s]{1,15}|Speaker\s*\d+|Host|Guest):\s*', text))
    )


def clean_and_semantic_group(raw_snippets: list[dict], max_dur: float = 6.0, min_dur: float = 1.4) -> list[dict]:
    """
    Subtitrlarni ustma-ustlikdan, takroriy gaplardan va rolling-window qaytariqlaridan
    töliq tozalab, mazmunli töliq fikrlarga birlaştiradi.
    PODCAST VA KÖP SÖZLOVÇILAR (Intervyular):
    - Sözlovçilar almaşinuvi (>>, -, dialog belgilari, Speaker:) da qat'iy yangi segment boşlaydi.
    - Savollar (?) va 0.38s dan ortiq sukunatlarni alohida odam nutqi sifatida ajratadi.
    - Odamlarning gaplari bir-biriga qöşilib ketmaydi va har bir odamning gapi öz vaqtida aytiladi.
    """
    if not raw_snippets:
        return []
    # Keşdagi tayyor gaplar qayta yiğilsa çegaralari siljib, sörovlar orasida farq çiqadi
    if all(s.get('sentence') for s in raw_snippets):
        return raw_snippets

    # 1. Bitta qatordagi bir neçta sözlovçilarni alohida vaqtli snippetlarga ajratiş
    expanded_snippets = split_multi_speaker_snippets(raw_snippets)

    # 2. Dastlabki tozalaş va sözlovçi belgilarini saqlagan holda normallaştiriş
    cleaned_items = []
    for c in expanded_snippets:
        orig_text = c.get('text', '')
        has_speaker_marker = bool(c.get('speaker_turn')) or bool(re.match(r'^(?:>>|[-–—]\s+|[A-Z][a-zA-Z0-9\s]{1,15}:)', orig_text.strip()))
        t = clean_and_normalize_text(orig_text, preserve_speaker_turn=True)
        if not t or not re.search(r'[\w\u0400-\u04FF]', t):
            continue
        if has_speaker_marker and not t.startswith(">>") and not re.match(r'^[-–—]', t):
            t = f">> {t}"
        st = round(float(c.get('start', 0.0)), 2)
        dur = round(float(c.get('duration', 2.0)), 2)
        en = round(st + dur, 2)
        cleaned_items.append({'start': st, 'end': en, 'duration': dur, 'text': t})

    if not cleaned_items:
        return []

    # 3. Snippet darajasidagi dublikatlarni tozalaş (Broadcast/VTT roll-up deduplication)
    deduped = []
    for item in cleaned_items:
        if not deduped:
            deduped.append(item)
            continue
        prev = deduped[-1]

        # Yangi sözlovçi boşlangan bölsa (>> yoki dialog -), avvalgi odamning gapi bilan aslo birlaştirmaymiz!
        if item['text'].startswith(">>") or re.match(r'^[-–—]\s+', item['text']):
            deduped.append(item)
            continue

        # A) Aniq bir xil matn takrori (vaqtini uzaytiramiz)
        if item['text'].lower() == prev['text'].lower():
            prev['end'] = max(prev['end'], item['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue

        # B) Rolling caption: prev item ning boşlanişi bölsa
        if item['text'].lower().startswith(prev['text'].lower()) and (item['start'] - prev['start'] < 3.5):
            item['start'] = prev['start']
            item['duration'] = round(item['end'] - item['start'], 2)
            deduped[-1] = item
            continue

        # C) Rolling caption: item prev ning boşlanişi bölsa
        if prev['text'].lower().startswith(item['text'].lower()) and (item['start'] - prev['start'] < 3.5):
            prev['end'] = max(prev['end'], item['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue

        # D) Sözlar darajasidagi ustma-ustlik (rolling window overlap)
        prev_words = prev['text'].split()
        item_words = item['text'].split()
        max_overlap = min(len(prev_words), len(item_words))
        overlap_found = False
        for k in range(max_overlap, 0, -1):
            if [w.lower() for w in prev_words[-k:]] == [w.lower() for w in item_words[:k]]:
                new_text = " ".join(item_words[k:]).strip()
                if new_text and re.search(r'[\w\u0400-\u04FF]', new_text):
                    item['text'] = new_text
                    item['duration'] = round(item['end'] - item['start'], 2)
                    deduped.append(item)
                overlap_found = True
                break
        if overlap_found:
            continue

        deduped.append(item)

    # 4. Mazmuniy, sözlovçiga va pauzaga sezgir guruhlaş
    sentences = []
    c_start = None
    c_end = None
    c_words = []
    c_turn = False

    for item in deduped:
        if c_start is None:
            c_start = item['start']
            c_end = item['end']
            c_words = [item['text']]
            c_turn = _starts_speaker_turn(item['text'])
            continue

        text_lower = item['text'].lower()
        is_speaker_turn = _starts_speaker_turn(item['text'])
        starts_new_clause = any(text_lower.startswith(starter) for starter in TRANSITION_STARTERS)
        ends_with_q = bool(re.search(r'\?\s*$', c_words[-1]))
        ends_with_punct = bool(re.search(r'[.!?]\s*$', c_words[-1]))
        gap = item['start'] - c_end
        current_dur = c_end - c_start

        should_split = False
        # 1. Boşqa odam gap boşlagan bölsa (Speaker change) - 100% ajratiş
        if is_speaker_turn:
            should_split = True
        # 2. Ustma-ust intervyu nutqi (yangi odam gapni bölib boşlagan)
        elif gap < -0.15:
            should_split = True
        # 3. Savol tugagan bölsa (intervyuda savol-javob almaşinuvi)
        elif ends_with_q and gap >= 0.18:
            should_split = True
        # 4. Nuqta/undov bilan tugagan töliq gap (>= 1.2s)
        elif ends_with_punct and current_dur >= 1.2:
            should_split = True
        # 5. Dialog va suhbatdagi tabiiy pauza (>= 0.38s)
        elif gap >= 0.38 and current_dur >= 1.4:
            should_split = True
        elif gap >= 0.65:
            should_split = True
        # 6. Gap davomiyligi (podkastlar uçun 5.5-6.0 soniyadan oşmasligi kerak)
        elif current_dur >= min_dur:
            if starts_new_clause or current_dur >= max_dur:
                should_split = True

        if should_split:
            full_txt = strip_speaker_markers(remove_internal_stutters(' '.join(c_words).strip()))
            if full_txt and (not sentences or sentences[-1]['text'].lower() != full_txt.lower()):
                sentences.append({
                    'start': round(c_start, 2),
                    'end': round(c_end, 2),
                    'duration': round(max(0.4, c_end - c_start), 2),
                    'text': full_txt,
                    'speaker_turn': c_turn
                })
            c_start = item['start']
            c_end = item['end']
            c_words = [item['text']]
            c_turn = is_speaker_turn
        else:
            c_words.append(item['text'])
            c_end = max(c_end, item['end'])

    if c_words:
        full_txt = strip_speaker_markers(remove_internal_stutters(' '.join(c_words).strip()))
        if full_txt and (not sentences or sentences[-1]['text'].lower() != full_txt.lower()):
            sentences.append({
                'start': round(c_start, 2),
                'end': round(c_end, 2),
                'duration': round(max(0.4, c_end - c_start), 2),
                'text': full_txt,
                'speaker_turn': c_turn
            })

    # 5. Gap darajasidagi qat'iy deduplikatsiya
    clean_sentences = []
    for s in sentences:
        if not clean_sentences:
            clean_sentences.append(s)
            continue
        prev = clean_sentences[-1]
        # Bir xil ketma-ket gaplarni birlaştiriş
        if s['text'].strip().lower() == prev['text'].strip().lower():
            prev['end'] = max(prev['end'], s['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue
        # Biri ikkinçisining içida bölsa va juda yaqin boşlangan bölsa
        if (s['text'].strip().lower() in prev['text'].strip().lower()) and (s['start'] - prev['start'] < 1.5):
            continue

        # Ketma-ket gaplar orasidagi söz takrorini (tail-to-head overlap) tozalaş
        prev_w = prev['text'].strip().split()
        curr_w = s['text'].strip().split()
        max_overlap = min(len(prev_w), len(curr_w), 4)
        for k in range(max_overlap, 0, -1):
            clean_prev_tail = [re.sub(r'[^\w]', '', w.lower()) for w in prev_w[-k:]]
            clean_curr_head = [re.sub(r'[^\w]', '', w.lower()) for w in curr_w[:k]]
            if clean_prev_tail == clean_curr_head:
                trimmed = " ".join(curr_w[k:]).strip()
                if trimmed and re.search(r'[\w\u0400-\u04FF]', trimmed):
                    s['text'] = trimmed
                break

        clean_sentences.append(s)

    # 6. Vaqt böyiça qat'iy tartiblaş va nol-overlap
    clean_sentences.sort(key=lambda s: s['start'])
    for i in range(len(clean_sentences) - 1):
        if clean_sentences[i]['end'] > clean_sentences[i + 1]['start']:
            clean_sentences[i]['end'] = clean_sentences[i + 1]['start']
        clean_sentences[i]['duration'] = round(max(0.4, clean_sentences[i]['end'] - clean_sentences[i]['start']), 2)

    clean_sentences = build_sentences(clean_sentences)

    # 7. Nutq moslaşuvi (Speech Alignment) va pauzalarni hisoblaş
    for i in range(len(clean_sentences)):
        dur = round(max(0.4, clean_sentences[i]['end'] - clean_sentences[i]['start']), 2)
        clean_sentences[i]['duration'] = dur
        if i + 1 < len(clean_sentences):
            pause_after = round(max(0.0, clean_sentences[i + 1]['start'] - clean_sentences[i]['end']), 2)
        else:
            pause_after = 0.0
        clean_sentences[i]['pause_after'] = pause_after
        clean_sentences[i]['max_window'] = round(dur + pause_after, 2)

    return [s for s in clean_sentences if s.get('text') and re.search(r'[\w\u0400-\u04FF]', s['text'])]


def get_video_subtitles(video_id: str, preferred_lang: str = "en") -> list[dict]:
    """
    Video ID böyiça dunyoning istalgan tilidagi (ingliz, rus, turk, nemis, ispan, arab va barça)
    subtitrlarini oladi, manba tilini aniqlaydi va diskda keşlaydi.
    """
    pref_lang = (preferred_lang or "en").strip().lower()
    if "-" in pref_lang:
        pref_lang = pref_lang.split("-")[0]

    cache_pref = os.path.join(TRANSCRIPT_CACHE_DIR, f"{video_id}_{pref_lang}.json")
    cache_default = os.path.join(TRANSCRIPT_CACHE_DIR, f"{video_id}.json")

    # 1. Til böyiça maxsus keş mavjud bölsa:
    if os.path.exists(cache_pref):
        try:
            with open(cache_pref, encoding="utf-8") as f:
                cached = json.load(f)
            if cached and isinstance(cached, list):
                cleaned_cached = clean_and_semantic_group(cached)
                c_lang = cached[0].get("source_lang", pref_lang) if isinstance(cached[0], dict) else pref_lang
                for s in cleaned_cached:
                    s["source_lang"] = c_lang
                if cleaned_cached:
                    return cleaned_cached
        except Exception:
            pass

    # 2. Standart keş mavjud bölsa:
    cached_default_data = None
    if os.path.exists(cache_default):
        try:
            with open(cache_default, encoding="utf-8") as f:
                cached_default_data = json.load(f)
            if cached_default_data and isinstance(cached_default_data, list) and len(cached_default_data) > 0:
                c_lang = cached_default_data[0].get("source_lang", "auto") if isinstance(cached_default_data[0], dict) else "auto"
                # Agar keşdagi til söralgan til bilan bir xil bölsa, YOKI söralgan til o'zbek/qoraqalpoq
                # (YouTube-da xorijiy videolarda bölmaydigan til) bölsa, darhol mavjud keşdan foydalanamiz!
                if c_lang == pref_lang or pref_lang in ["uz", "kaa"]:
                    cleaned_cached = clean_and_semantic_group(cached_default_data)
                    for s in cleaned_cached:
                        s["source_lang"] = c_lang
                    if cleaned_cached:
                        return cleaned_cached
        except Exception:
            pass

    raw_snippets = []
    detected_lang = "auto"

    # 3. YouTubeTranscriptApi orqali har qanday tildagi subtitrni topiş (brauzer sessiyasi bilan)
    try:
        session = requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
            "Accept-Language": f"{pref_lang},en;q=0.9,ru;q=0.8",
        })
        ytt = YouTubeTranscriptApi(http_client=session)
        transcript_list = ytt.list(video_id)

        transcript = None
        priority_langs = [pref_lang]
        if pref_lang != "en":
            priority_langs.extend([f"{pref_lang}-orig", f"{pref_lang}-auto", "en"])
        priority_langs.extend(['ru', 'tr', 'es', 'de', 'fr', 'ar', 'zh', 'ja', 'ko', 'hi', 'it', 'pt', 'uz', 'id'])
        try:
            transcript = transcript_list.find_transcript(priority_langs)
        except Exception:
            # Agar ustuvor tillar bölmasa, mavjud birinçi subtitrni olamiz
            for t in transcript_list:
                transcript = t
                break

        if transcript:
            detected_lang = getattr(transcript, "language_code", "auto") or "auto"
            fetched = transcript.fetch()
            for item in fetched:
                raw_snippets.append({
                    "start": item.start,
                    "duration": item.duration,
                    "text": item.text
                })
    except Exception as e:
        err_line = str(e).strip().split("\n")[0]
        logger.warning("YouTubeTranscriptApi orqali subtitr olinmadi (%s): %s", video_id, err_line)

    # Agar YouTubeTranscriptApi yangi til topa olmagan bölsa va avvalgi default keş mavjud bölsa,
    # qayta yt-dlp orqali uzoq kutmasdan, mavjud keşdan foydalanamiz!
    if not raw_snippets and cached_default_data and isinstance(cached_default_data, list):
        cleaned_cached = clean_and_semantic_group(cached_default_data)
        c_lang = cached_default_data[0].get("source_lang", "auto") if isinstance(cached_default_data[0], dict) else "auto"
        for s in cleaned_cached:
            s["source_lang"] = c_lang
        if cleaned_cached:
            try:
                with open(cache_pref, "w", encoding="utf-8") as f:
                    json.dump(cleaned_cached, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            return cleaned_cached

    # 4. Fallback: yt-dlp orqali dunyodagi barça tillardagi subtitrlarni qidiriş
    if not raw_snippets:
        ytdlp_bin = shutil.which("yt-dlp")
        if not ytdlp_bin:
            venv_ytdlp = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".venv", "Scripts", "yt-dlp.exe"))
            if os.path.exists(venv_ytdlp):
                ytdlp_bin = venv_ytdlp
            else:
                ytdlp_bin = "yt-dlp"

        with tempfile.TemporaryDirectory() as tmpdir:
            output_tmpl = os.path.join(tmpdir, "sub")
            url = f"https://www.youtube.com/watch?v={video_id}"
            cmd = [
                ytdlp_bin,
                "--skip-download",
                "--write-subs",
                "--write-auto-subs",
                "--sub-lang", "en.*,ru.*,uz.*,auto.*,all",
                "--sub-format", "vtt",
                "--no-warnings",
                "--socket-timeout", "5",
                "-o", output_tmpl,
                url
            ]
            try:
                subprocess.run(cmd, capture_output=True, text=True, timeout=10.0)
            except Exception as e:
                logger.debug("yt-dlp işga tuşirişda xatolik: %s", e)
            vtt_file = None
            for f in os.listdir(tmpdir):
                if f.endswith(".vtt"):
                    vtt_file = os.path.join(tmpdir, f)
                    parts = f.split(".")
                    if len(parts) >= 3 and len(parts[-2]) <= 5:
                        detected_lang = parts[-2]
                    break

            if vtt_file and os.path.exists(vtt_file):
                time_pattern = re.compile(r'(\d{2}):(\d{2}):(\d{2}\.\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}\.\d{3})')
                with open(vtt_file, encoding="utf-8", errors="ignore") as vf:
                    lines = vf.readlines()
                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    m = time_pattern.search(line)
                    if m:
                        h1, m1, s1, h2, m2, s2 = m.groups()
                        st = int(h1)*3600 + int(m1)*60 + float(s1)
                        en = int(h2)*3600 + int(m2)*60 + float(s2)
                        i += 1
                        tlines = []
                        while i < len(lines) and lines[i].strip() and not time_pattern.search(lines[i]):
                            tlines.append(lines[i].strip())
                            i += 1
                        raw_snippets.append({"start": st, "duration": en - st, "text": " ".join(tlines)})
                    else:
                        i += 1

    segments = clean_and_semantic_group(raw_snippets)

    # Har bir segmentga aniqlangan manba tilini biriktiramiz
    for s in segments:
        s["source_lang"] = detected_lang

    if segments:
        try:
            target_cache_file = cache_pref if detected_lang == pref_lang else cache_default
            with open(target_cache_file, "w", encoding="utf-8") as f:
                json.dump(segments, f, ensure_ascii=False, indent=2)
            logger.info("Subtitrlar keşga saqlandi: %s (%d ta segment)", target_cache_file, len(segments))
        except Exception as e:
            logger.warning("Subtitrlarni keşga saqlaşda xatolik: %s", e)

    return segments
