"""
Kengaytma uchun chiroyli piktogrammalar (icons) yaratish skripti.
O'zbekiston bayrog'i ranglari (ko'k, oq, yashil) va karnay (speaker) belgisi bilan.
"""

import os
from PIL import Image, ImageDraw

ICONS_DIR = os.path.join(os.path.dirname(__file__), "extension", "icons")
os.makedirs(ICONS_DIR, exist_ok=True)

def create_icon(size: int):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Dumaloq fon
    margin = int(size * 0.05)
    r = size - margin * 2
    
    # Gradient/Fon: To'q qora/ko'k fon
    draw.ellipse([margin, margin, size - margin, size - margin], fill=(24, 28, 36, 255))
    
    # 3 ta chiziq (O'zbekiston bayrog'i ranglari: Moviy, Oq, Yashil)
    band_h = max(2, int(size * 0.12))
    center_y = size // 2
    
    # Moviy chiziq
    draw.rectangle([int(size * 0.2), center_y - band_h * 2, int(size * 0.8), center_y - band_h], fill=(0, 153, 230, 240))
    # Oq chiziq
    draw.rectangle([int(size * 0.2), center_y - band_h, int(size * 0.8), center_y], fill=(255, 255, 255, 240))
    # Yashil chiziq
    draw.rectangle([int(size * 0.2), center_y, int(size * 0.8), center_y + band_h], fill=(30, 180, 80, 240))
    
    # Oq hoshiya
    draw.ellipse([margin, margin, size - margin, size - margin], outline=(0, 153, 230, 255), width=max(1, int(size * 0.06)))
    
    # Karnay ramzi (markaziy speaker belgisi)
    # Kichik o'lchamlarda oddiy shakl
    spk_color = (255, 255, 255, 255)
    scale = size / 128.0
    
    # Trapetsiya karnay
    p1 = (int(42 * scale), int(54 * scale))
    p2 = (int(56 * scale), int(54 * scale))
    p3 = (int(74 * scale), int(42 * scale))
    p4 = (int(74 * scale), int(86 * scale))
    p5 = (int(56 * scale), int(74 * scale))
    p6 = (int(42 * scale), int(74 * scale))
    draw.polygon([p1, p2, p3, p4, p5, p6], fill=spk_color)
    
    # Ovoz to'lqinlari (katta o'lchamlarda)
    if size >= 32:
        draw.arc([int(76 * scale), int(50 * scale), int(92 * scale), int(78 * scale)], -60, 60, fill=(0, 220, 255, 255), width=max(1, int(4 * scale)))
    if size >= 48:
        draw.arc([int(82 * scale), int(42 * scale), int(104 * scale), int(86 * scale)], -60, 60, fill=(0, 220, 255, 255), width=max(1, int(4 * scale)))

    icon_path = os.path.join(ICONS_DIR, f"icon{size}.png")
    img.save(icon_path, "PNG")
    print(f"Yaratildi: {icon_path}")

if __name__ == "__main__":
    for s in [16, 48, 128]:
        create_icon(s)
