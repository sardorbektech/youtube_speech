"""
YouTube subtitrlarini tahlil qilish va ma'no jihatdan yaxlit gaplarga birlashtirish moduli v4.0.
- Nutqni aniqlash (ASR) xatolarini to'g'rilash (masalan: throw pick -> Anthropic).
- Inglizcha iboralar (idiomalar)ni ma'no darajasida tozalash.
- 10-20 soatlik videolarni xotira va diskda keshlaydi.
"""

import re
import subprocess
import tempfile
import os
import json
from typing import List, Dict
from youtube_transcript_api import YouTubeTranscriptApi

TRANSCRIPT_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache", "transcripts"))
os.makedirs(TRANSCRIPT_CACHE_DIR, exist_ok=True)

# ASR xatoliklarini va iboralarni ma'noga qarab to'g'rilash jadvali
PHONETIC_AND_IDIOM_FIXES = [
    (r'\bthrow pick\b', 'Anthropic'),
    (r'\bthro pick\b', 'Anthropic'),
    (r'\bclaude fable\b', 'Claude Sonnet'),
    (r'\bfable 5\b', 'Sonnet 3.5'),
    (r'\bkimmy k3\b', 'Kimi K1.5'),
    (r'\bkimiko 3\b', 'Kimi K1.5'),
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
    """Matn ichidagi bir xil iboralar takrorini tozalash (masalan: 'Start the timer! Start the timer!')."""
    if not text:
        return ""
    # 1. 4 dan 60 belgigacha bo'lgan iboralar ketma-ket takrorlangan bo'lsa
    text = re.sub(r'(?i)(?:^|\s)([\w\s\',-]{4,60}[.!?]?\s*)\1+', r' \1', text)
    # 2. 2 dan ortiq bir xil so'z ketma-ket kelsa: 'hahH hahH hahH' -> 'hahH'
    text = re.sub(r'(?i)\b([A-Za-z0-9\']{2,15})\b(?:\s+\1\b)+', r'\1', text)
    return re.sub(r'\s+', ' ', text).strip()


def clean_and_normalize_text(text: str) -> str:
    """Matnni tozalash va iboralarni ma'nosiga qarab moslashtirish."""
    text = re.sub(r'\[.*?\]', '', text)  # [Music], [Applause]
    text = re.sub(r'\(.*?\)', '', text)
    text = text.replace('&gt;', '>').replace('&lt;', '<').replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
    text = re.sub(r'>>+', '', text)
    text = re.sub(r'[♪♫]+', '', text)
    text = text.replace('\u200b', '')
    text = text.replace('\n', ' ')

    for pattern, replacement in PHONETIC_AND_IDIOM_FIXES:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    text = re.sub(r'\s+', ' ', text).strip()
    return remove_internal_stutters(text)


def clean_and_semantic_group(raw_snippets: List[Dict], max_dur: float = 8.5, min_dur: float = 1.8) -> List[Dict]:
    """
    Subtitrlarni ustma-ustlikdan, takroriy (dublikat) gaplardan va rolling-window
    teleprompter qaytariqlaridan to'liq tozalab, mazmunli to'liq fikrlarga birlashtiradi.
    MUHIM: Nutq oraliqlaridagi pauzalarni (gap >= 0.65s) qat'iy saqlaydi, shunda
    tarjima asl odamdan oldinga o'tib ketmaydi va sukunat joylari buzilmaydi.
    """
    if not raw_snippets:
        return []

    # 1. Dastlabki tozalash va yaroqsiz belgilarni tashlash
    cleaned_items = []
    for c in raw_snippets:
        t = clean_and_normalize_text(c.get('text', ''))
        if not t or not re.search(r'[\w\u0400-\u04FF]', t):
            continue
        st = round(float(c.get('start', 0.0)), 2)
        dur = round(float(c.get('duration', 2.0)), 2)
        en = round(st + dur, 2)
        cleaned_items.append({'start': st, 'end': en, 'duration': dur, 'text': t})

    if not cleaned_items:
        return []

    # 2. Snippet darajasidagi dublikatlarni tozalash (Broadcast/VTT roll-up deduplication)
    deduped = []
    for item in cleaned_items:
        if not deduped:
            deduped.append(item)
            continue
        prev = deduped[-1]

        # A) Aniq bir xil matn takrori (vaqtini uzaytiramiz)
        if item['text'].lower() == prev['text'].lower():
            prev['end'] = max(prev['end'], item['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue

        # B) Rolling caption: prev item ning boshlanishi bo'lsa (masalan prev="Drive", item="Drive Jimmy!")
        if item['text'].lower().startswith(prev['text'].lower()) and (item['start'] - prev['start'] < 3.5):
            item['start'] = prev['start']
            item['duration'] = round(item['end'] - item['start'], 2)
            deduped[-1] = item
            continue

        # C) Rolling caption: item prev ning boshlanishi bo'lsa (masalan prev="Drive Jimmy!", item="Drive")
        if prev['text'].lower().startswith(item['text'].lower()) and (item['start'] - prev['start'] < 3.5):
            prev['end'] = max(prev['end'], item['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue

        # D) So'zlar darajasidagi ustma-ustlik (rolling window overlap)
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

    # 3. Mazmuniy va pauzaga sezgir guruhlash
    sentences = []
    c_start = None
    c_end = None
    c_words = []

    for item in deduped:
        if c_start is None:
            c_start = item['start']
            c_end = item['end']
            c_words = [item['text']]
            continue

        text_lower = item['text'].lower()
        starts_new_clause = any(text_lower.startswith(starter) for starter in TRANSITION_STARTERS)
        ends_with_punct = bool(re.search(r'[.!?]$', c_words[-1]))
        gap = item['start'] - c_end
        current_dur = c_end - c_start

        should_split = False
        # Agar asl nutqda 0.65 soniyadan ortiq pauza/sukunat bo'lsa, tarjima oldinga o'tib ketmasligi uchun ajratamiz
        if gap >= 0.65:
            should_split = True
        elif ends_with_punct and current_dur >= 1.2:
            should_split = True
        elif current_dur >= min_dur:
            if starts_new_clause or current_dur >= max_dur:
                should_split = True

        if should_split:
            full_txt = remove_internal_stutters(' '.join(c_words).strip())
            if not sentences or sentences[-1]['text'].lower() != full_txt.lower():
                sentences.append({
                    'start': round(c_start, 2),
                    'end': round(c_end, 2),
                    'duration': round(max(0.6, c_end - c_start), 2),
                    'text': full_txt
                })
            c_start = item['start']
            c_end = item['end']
            c_words = [item['text']]
        else:
            c_words.append(item['text'])
            c_end = max(c_end, item['end'])

    if c_words:
        full_txt = remove_internal_stutters(' '.join(c_words).strip())
        if not sentences or sentences[-1]['text'].lower() != full_txt.lower():
            sentences.append({
                'start': round(c_start, 2),
                'end': round(c_end, 2),
                'duration': round(max(0.6, c_end - c_start), 2),
                'text': full_txt
            })

    # 4. Gap darajasidagi qat'iy deduplikatsiya
    clean_sentences = []
    for s in sentences:
        if not clean_sentences:
            clean_sentences.append(s)
            continue
        prev = clean_sentences[-1]
        # Bir xil ketma-ket gaplarni birlashtirish
        if s['text'].strip().lower() == prev['text'].strip().lower():
            prev['end'] = max(prev['end'], s['end'])
            prev['duration'] = round(prev['end'] - prev['start'], 2)
            continue
        # Biri ikkinchisining ichida bo'lsa va juda yaqin boshlangan bo'lsa
        if (s['text'].strip().lower() in prev['text'].strip().lower()) and (s['start'] - prev['start'] < 1.5):
            continue

        # Ketma-ket gaplar orasidagi so'z takrorini (tail-to-head overlap) tozalash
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

    # 5. Nol-overlap va vaqt aniqligi
    for i in range(len(clean_sentences) - 1):
        if clean_sentences[i]['end'] > clean_sentences[i + 1]['start']:
            clean_sentences[i]['end'] = clean_sentences[i + 1]['start']
            clean_sentences[i]['duration'] = round(max(0.5, clean_sentences[i]['end'] - clean_sentences[i]['start']), 2)

    # 6. Nutq moslashuvi (Speech Alignment) va pauzalarni hisoblash
    for i in range(len(clean_sentences)):
        dur = round(max(0.5, clean_sentences[i]['end'] - clean_sentences[i]['start']), 2)
        clean_sentences[i]['duration'] = dur
        if i + 1 < len(clean_sentences):
            pause_after = round(max(0.0, clean_sentences[i + 1]['start'] - clean_sentences[i]['end']), 2)
        else:
            pause_after = 0.0
        clean_sentences[i]['pause_after'] = pause_after
        clean_sentences[i]['max_window'] = round(dur + pause_after, 2)

    return [s for s in clean_sentences if s.get('text') and re.search(r'[\w\u0400-\u04FF]', s['text'])]


def get_video_subtitles(video_id: str, preferred_lang: str = "en") -> List[Dict]:
    """
    Video ID bo'yicha dunyoning istalgan tilidagi (ingliz, rus, turk, nemis, ispan, arab va barcha)
    subtitrlarini oladi, manba tilini aniqlaydi va diskda keshlaydi.
    """
    cache_file = os.path.join(TRANSCRIPT_CACHE_DIR, f"{video_id}.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if cached and isinstance(cached, list):
                # Keshdagi fayllarni ham qat'iy dublikat va rolling-cuelardan tozalash
                cleaned_cached = clean_and_semantic_group(cached)
                c_lang = cached[0].get("source_lang", "auto") if (cached and isinstance(cached[0], dict)) else "auto"
                for s in cleaned_cached:
                    s["source_lang"] = c_lang
                if cleaned_cached:
                    return cleaned_cached
        except Exception:
            pass

    raw_snippets = []
    detected_lang = "auto"

    # 1. YouTubeTranscriptApi orqali har qanday tildagi subtitrni topish
    try:
        ytt = YouTubeTranscriptApi()
        transcript_list = ytt.list(video_id)

        transcript = None
        priority_langs = [preferred_lang, 'en', 'ru', 'tr', 'es', 'de', 'fr', 'ar', 'zh', 'ja', 'ko', 'hi', 'it', 'pt', 'uz', 'id']
        try:
            transcript = transcript_list.find_transcript(priority_langs)
        except Exception:
            # Agar ustuvor tillar bo'lmasa, mavjud birinchi subtitrni (hatto avto-generatsiya bo'lsa ham) olamiz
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
        print(f"[Transcriber] YouTubeTranscriptApi: {e}")

    # 2. Fallback: yt-dlp orqali dunyodagi barcha tillardagi subtitrlarni qidirish
    if not raw_snippets:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_tmpl = os.path.join(tmpdir, "sub")
            url = f"https://www.youtube.com/watch?v={video_id}"
            cmd = [
                "yt-dlp",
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
                subprocess.run(cmd, capture_output=True, text=True, timeout=8.0)
            except Exception:
                pass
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
                with open(vtt_file, "r", encoding="utf-8", errors="ignore") as vf:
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
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(segments, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    return segments
