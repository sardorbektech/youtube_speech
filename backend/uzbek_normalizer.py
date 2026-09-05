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


def clean_uzbek_text(text: str) -> str:
    if not text:
        return ""
    text = transliterate_cyrillic(text)
    text = normalize_numbers(text)
    text = text.replace("'", "ʻ").replace('’', "ʻ").replace('‘', "ʻ").replace('ʼ', "ʻ").replace('\n', " ").replace('`', "ʻ").replace('»', "ʻ").replace('«', "ʻ").replace('”', "ʻ").replace('“', "ʻ").replace("—", "-").replace("• ", "")
    text = re.sub(r'\s+', ' ', text).strip()
    return text
