"""
Kengaytma piktogrammalarini (16/32/48/128 px) yaratish skripti.

Logotip `extension/icons/logo.svg` bilan bir xil: bayroq ranglaridagi (moviy → yashil)
yumaloq kvadrat fon, oq nutq pufakchasi va ichida ovoz to'lqini.
Silliq qirralar uchun rasm 16x katta o'lchamda chiziladi va LANCZOS bilan kichraytiriladi.
16 px versiyada to'lqin 3 ta qalin ustunga soddalashtiriladi (kichik o'lchamda o'qilishi uchun).
"""

import os

from PIL import Image, ImageChops, ImageDraw

ICONS_DIR = os.path.join(os.path.dirname(__file__), "extension", "icons")
SIZES = (16, 32, 48, 128)
SUPERSAMPLE = 16

COLOR_START = (14, 165, 233)   # #0EA5E9 — moviy
COLOR_END = (16, 185, 129)     # #10B981 — yashil

# Barcha koordinatalar logo.svg dagi 128x128 viewBox bo'yicha
BARS_FULL = [(35, 55, 16), (49, 45, 36), (63, 39, 48), (77, 47, 32), (91, 56, 14)]
BARS_SMALL = [(38, 50, 26), (58, 40, 46), (78, 50, 26)]


def _diagonal_gradient(px: int) -> Image.Image:
    """Chap-yuqoridan o'ng-pastga (moviy → yashil) gradient rasmi."""
    horizontal = Image.linear_gradient("L").rotate(90).resize((px, px))
    vertical = Image.linear_gradient("L").resize((px, px))
    mask = ImageChops.add(horizontal, vertical, scale=2.0)
    return Image.composite(
        Image.new("RGBA", (px, px), COLOR_END + (255,)),
        Image.new("RGBA", (px, px), COLOR_START + (255,)),
        mask,
    )


def render_icon(size: int) -> Image.Image:
    """Berilgan o'lchamdagi piktogrammani yaratish."""
    px = size * SUPERSAMPLE
    s = px / 128.0
    gradient = _diagonal_gradient(px)

    # 1. Gradientli yumaloq kvadrat fon
    bg_mask = Image.new("L", (px, px), 0)
    ImageDraw.Draw(bg_mask).rounded_rectangle([4 * s, 4 * s, 124 * s, 124 * s], radius=30 * s, fill=255)
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    img.paste(gradient, (0, 0), bg_mask)

    # 2. Oq nutq pufakchasi (dumi chap-pastda)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([18 * s, 30 * s, 110 * s, 92 * s], radius=14 * s, fill=(255, 255, 255, 255))
    draw.polygon([(40 * s, 88 * s), (64 * s, 88 * s), (40 * s, 108 * s)], fill=(255, 255, 255, 255))

    # 3. Gradient rangidagi ovoz to'lqini ustunlari
    bars = BARS_SMALL if size <= 16 else BARS_FULL
    bar_w = 12 if size <= 16 else 8
    bar_mask = Image.new("L", (px, px), 0)
    bar_draw = ImageDraw.Draw(bar_mask)
    for x, y, h in bars:
        bar_draw.rounded_rectangle([x * s, y * s, (x + bar_w) * s, (y + h) * s], radius=(bar_w / 2) * s, fill=255)
    img.paste(gradient, (0, 0), bar_mask)

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    os.makedirs(ICONS_DIR, exist_ok=True)
    for size in SIZES:
        path = os.path.join(ICONS_DIR, f"icon{size}.png")
        render_icon(size).save(path, "PNG", optimize=True)
        print(f"Yaratildi: {path}")


if __name__ == "__main__":
    main()
