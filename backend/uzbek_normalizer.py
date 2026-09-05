import re

CYRILLIC_TO_LATIN = {
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'Yo', 'Ж': 'J', 'З': 'Z',
    'И': 'I', 'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M', 'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R',
    'С': 'S', 'Т': 'T', 'У': 'U', 'Ф': 'F', 'Х': 'X', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Ъ': "'",
    'Ь': '', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya', 'Ў': "O'", 'Қ': 'Q', 'Ғ': "G'", 'Ҳ': 'H',
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo', 'ж': 'j', 'з': 'z',
    'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r',
    'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'x', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'ъ': "'",
    'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya', 'ў': "o'", 'қ': 'q', 'ғ': "g'", 'ҳ': 'h'
}

ONES = {0: "nol", 1: "bir", 2: "ikki", 3: "uch", 4: "to'rt", 5: "besh", 6: "olti", 7: "yetti", 8: "sakkiz", 9: "to'qqiz"}
TENS = {10: "o'n", 20: "yigirma", 30: "o'ttiz", 40: "qirq", 50: "ellik", 60: "oltmish", 70: "yetmish", 80: "sakson", 90: "to'qson"}


def transliterate_cyrillic(text: str) -> str:
    for cyr, lat in CYRILLIC_TO_LATIN.items():
        text = text.replace(cyr, lat)
    return text


def normalize_numbers(text: str) -> str:
    # Raqamlar va tartib qo'shimchalarini so'zga aylantirish
    def replace_num(m):
        num = int(m.group(1))
        is_ordinal = m.group(2) == '-'
        
        if num == 0:
            words = [ONES[0]]
        else:
            words = []
            temp = num
            if temp >= 1000:
                thousands = temp // 1000
                words.append(f"{ONES[thousands]} ming" if thousands > 1 else "bir ming")
                temp %= 1000
            if temp >= 100:
                hundreds = temp // 100
                words.append(f"{ONES[hundreds]} yuz" if hundreds > 1 else "yuz")
                temp %= 100
            if temp >= 10:
                tens = (temp // 10) * 10
                if tens > 0:
                    words.append(TENS[tens])
                temp %= 10
            if temp > 0:
                words.append(ONES[temp])
                
        res = " ".join(words)
        
        if is_ordinal:
            last_char = res[-1]
            if last_char in ['a', 'e', 'i', 'o', 'u', "'"]:
                res += "nchi "
            else:
                res += "inchi "
                
        return res

    return re.sub(r'(\d{1,4})(-?)', replace_num, text)


ORDINAL_NUMBERS = {
    "1": "birinchi", "2": "ikkinchi", "3": "uchinchi", "4": "toʻrtinchi", "5": "beshinchi",
    "6": "oltinchi", "7": "yettinchi", "8": "sakkizinchi", "9": "toʻqqizinchi", "10": "oʻninchi",
    "20": "yigirmanchi", "30": "oʻttizinchi", "40": "qirqinchi", "50": "elliginchi"
}


def normalize_uzbek_for_edge_tts(text: str) -> str:
    """
    Microsoft Edge TTS (uz-UZ-SardorNeural, uz-UZ-MadinaNeural) uchun
    matnni o'zbek tili fonetikasiga to'liq moslashtiruvchi normalizator.
    - O' va G' harflarini Azure TTS eng yaxshi taniydigan U+02BB (ʻ) ga keltirish (stutter/pauza bo'lmaydi).
    - Ch va Sh harflarini (kirill ч/ш, turkcha ç/ş yoki aralash homoglyph lardan) toza lotin ch/sh ga keltirish.
    - Kirill harflarini to'liq lotin alifbosiga o'tkazish (chunki Edge TTS kirillda crash beradi).
    - 1-chi, 2-chi kabi tartib sonlarni va 5-ta birikmalarni tabiiy o'qiladigan so'zlarga aylantirish.
    """
    if not text:
        return ""

    # 1. Kirill harflarini to'liq lotinga o'tkazish (katta va kichik)
    for cyr, lat in CYRILLIC_TO_LATIN.items():
        text = text.replace(cyr, lat)

    # 2. Turkcha / ozarbayjoncha belgilarni o'zbekchaga to'g'rilash (ch, sh, o', g')
    text = text.replace('ç', 'ch').replace('Ç', 'Ch')
    text = text.replace('ş', 'sh').replace('Ş', 'Sh')
    text = text.replace('ğ', 'gʻ').replace('Ğ', 'Gʻ')
    text = text.replace('ö', 'oʻ').replace('Ö', 'Oʻ')

    # 3. O' va G' harflarini Microsoft Azure/Edge TTS eng yaxshi taniydigan U+02BB (ʻ) ga keltirish
    # Apostroflarning barcha turlarini (ASCII ', curly quotes ‘ ’, backtick `, acute ´) tozalash
    text = re.sub(r"[oO]['`´‘’ʼ]+", lambda m: "Oʻ" if m.group(0)[0].isupper() else "oʻ", text)
    text = re.sub(r"[gG]['`´‘’ʼ]+", lambda m: "Gʻ" if m.group(0)[0].isupper() else "gʻ", text)

    # 4. Qolgan so'z ichidagi tutuq belgilarini (ma'no, e'tibor, mo'jiza) to'g'ri apostrofga keltirish
    text = re.sub(r"(?<=[a-zA-Z])['`´‘’](?=[a-zA-Z])", "ʼ", text)

    # 5. Tartib sonlar: 1-chi, 2-chi, 3-chi larni so'zga aylantirish (Edge TTS "chiziqcha" demasligi uchun)
    for num, word in ORDINAL_NUMBERS.items():
        text = re.sub(rf'\b{num}-(?:chi|inchi|nchi)\b', word, text, flags=re.IGNORECASE)

    # 6. Defisli birikmalarni tozalash (masalan: 5-ta -> 5 ta, 10-yil -> 10 yil)
    text = re.sub(r'(\d+)-(ta|yil|kun|oy|soat|daqiqa|soniya)\b', r'\1 \2', text)

    # 7. Ortiqcha belgilarni tozalash
    text = re.sub(r'[\"“”«»]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()

    # 8. Takrorlangan so'z va iboralarni tozalash (Dublyaj duduqlanishi va qaytariqlarini bartaraf etadi)
    text = clean_repeated_phrases(text)
    return text


def clean_repeated_phrases(text: str) -> str:
    """Matn ichidagi takrorlangan so'zlar va iboralarni tozalash (stutter removal)."""
    if not text:
        return ""

    t = re.sub(r'\s+', ' ', text).strip()

    # 1. 2 yoki undan ortiq so'zdan iborat iboralar takrori (1-5 so'z)
    # Masalan: "ertaga kechasi, ertaga kechasi" -> "ertaga kechasi"
    # "Bu qimmat edi. Bu qimmat edi, lekin..." -> "Bu qimmat edi, lekin..."
    for _ in range(3):
        t = re.sub(r'(?i)\b((?:[\w\u02bb\u02bc\']+\s+){1,4}[\w\u02bb\u02bc\']+)[,;.]?\s+\1\b', r'\1', t)
        t = re.sub(r'(?i)\b([\w\u02bb\u02bc\']{2,})[,;.]?\s+\1\b', r'\1', t)

    # 2. 3 va undan ortiq takrorlar (masalan: "qaytarib ol, qaytarib ol, qaytarib ol" -> "qaytarib ol")
    for _ in range(2):
        t = re.sub(r'(?i)\b((?:[\w\u02bb\u02bc\']+\s+){0,3}[\w\u02bb\u02bc\']+)(?:[,;.]?\s+\1\b)+', r'\1', t)

    return re.sub(r'\s+', ' ', t).strip()



def clean_uzbek_text(text: str) -> str:
    if not text:
        return ""
    text = transliterate_cyrillic(text)
    text = normalize_numbers(text)
    text = text.replace("'", "ʻ").replace('’', "ʻ").replace('‘', "ʻ").replace('ʼ', "ʻ").replace('\n', " ").replace('`', "ʻ").replace('»', "ʻ").replace('«', "ʻ").replace('”', "ʻ").replace('“', "ʻ").replace("—", "-").replace("• ", "")
    text = re.sub(r'\s+', ' ', text).strip()
    return text
