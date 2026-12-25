"""
YouTube Uzbek Speaker - Bitta Bosişda Örnatuvçi Skript (install.py)
Uşbu skript butun tizimni (Python venv, kutubxonalar, FFmpeg tekşiruvi, .env, piktogrammalar) avtomatik tayyorlaydi.
"""

import os
import shutil
import subprocess
import sys

PROJECT_DIR = os.path.abspath(os.path.dirname(__file__))
VENV_DIR = os.path.join(PROJECT_DIR, ".venv")
IS_WIN = sys.platform == "win32"
PYTHON_EXE = os.path.join(VENV_DIR, "Scripts", "python.exe") if IS_WIN else os.path.join(VENV_DIR, "bin", "python")
PIP_EXE = os.path.join(VENV_DIR, "Scripts", "pip.exe") if IS_WIN else os.path.join(VENV_DIR, "bin", "pip")


def log(msg, emoji="🔹"):
    print(f"{emoji} {msg}")


def main():
    print("=" * 60)
    print("   YouTube Uzbek Speaker — Avtomatik Örnatuvçi (v7.3)")
    print("=" * 60)

    # 1. Python versiyasini tekşiriş
    major, minor = sys.version_info[:2]
    if major < 3 or (major == 3 and minor < 10):
        log(f"Xatolik: Python 3.10 yoki undan yuqorisi talab qilinadi. Sizda: {major}.{minor}", "❌")
        sys.exit(1)
    log(f"Python versiyasi mos: {major}.{minor}", "✅")

    # 2. Virtual muhitni (.venv) yaratiş
    if not os.path.exists(PYTHON_EXE):
        log("Virtual muhit (.venv) yaratilmoqda...", "⏳")
        subprocess.run([sys.executable, "-m", "venv", VENV_DIR], check=True)
        log("Virtual muhit (.venv) muvaffaqiyatli yaratildi.", "✅")
    else:
        log("Virtual muhit (.venv) mavjud.", "✅")

    # 3. Pip yangilaş va kutubxonalarni örnatiş
    log("Kutubxonalar (requirements.txt) örnatilmoqda...", "⏳")
    req_file = os.path.join(PROJECT_DIR, "requirements.txt")
    subprocess.run([PIP_EXE, "install", "--upgrade", "pip", "setuptools", "wheel"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([PIP_EXE, "install", "-r", req_file], check=True)
    log("Barça Python kutubxonalari örnatildi.", "✅")

    # 3.1. Suxandon va fonni ajratiş modellari (bepul, ~93 MB)
    log("Ovoz ajratiş modellari tekşirilmoqda...", "⏳")
    models = subprocess.run([PYTHON_EXE, os.path.join(PROJECT_DIR, "scripts", "download_models.py")])
    if models.returncode == 0:
        log("Ovoz ajratiş modellari tayyor.", "✅")
    else:
        log("Modellar yuklanmadi: dastur bitta ovozda işlaydi. install.py ni qayta işga tuşiring.", "⚠️")

    # 4. FFmpeg va FFprobe tekşiruvi
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    ffprobe_ok = shutil.which("ffprobe") is not None
    if ffmpeg_ok and ffprobe_ok:
        log("FFmpeg va FFprobe tizimda aniqlandi.", "✅")
    else:
        log("DIQQAT: Tizimda FFmpeg yoki FFprobe topilmadi!", "⚠️")
        log("Audio tezligini millisekund darajasida moslaş uçun FFmpeg kerak.", "ℹ️")
        log("Yuklab oliş: https://ffmpeg.org/download.html yoki 'winget install Gyan.FFmpeg'", "ℹ️")

    # 5. .env faylini sozlaş
    env_file = os.path.join(PROJECT_DIR, ".env")
    env_example = os.path.join(PROJECT_DIR, ".env.example")
    if not os.path.exists(env_file):
        if os.path.exists(env_example):
            shutil.copy(env_example, env_file)
            log(".env fayli yaratildi (.env.example dan nusxalandi).", "✅")
    else:
        log(".env konfiguratsiya fayli mavjud.", "✅")

    # 6. Kengaytma piktogrammalarini çiziş
    icons_dir = os.path.join(PROJECT_DIR, "extension", "icons")
    icon128 = os.path.join(icons_dir, "icon128.png")
    if not os.path.exists(icon128):
        gen_script = os.path.join(PROJECT_DIR, "generate_icons.py")
        if os.path.exists(gen_script):
            log("Kengaytma piktogrammalari yaratilmoqda...", "⏳")
            subprocess.run([PYTHON_EXE, gen_script], check=True)
            log("Piktogrammalar yaratildi.", "✅")

    # 7. Tizim testini ötkaziş
    test_script = os.path.join(PROJECT_DIR, "test_pipeline.py")
    if os.path.exists(test_script):
        log("Tizim integratsiyasi sinovdan ötkazilmoqda...", "⏳")
        res = subprocess.run([PYTHON_EXE, test_script], capture_output=True, text=True)
        if res.returncode == 0:
            log("Integratsiya testi 100% muvaffaqiyatli yakunlandi!", "🎉")
        else:
            log(f"Test ogohlantirişi: {res.stderr[:200]}", "⚠️")

    print("\n" + "=" * 60)
    print("   ÖRNATIŞ MUVAFFAQIYATLI YAKUNLANDI! 🎉")
    print("=" * 60)
    print("\nKeyingi qadamlar:")
    print("1. Serverni işga tuşiring:")
    print("   -> run_backend.bat faylini bosing.")
    print("2. Google Chrome brauzerida kengaytmani qöşing:")
    print("   -> chrome://extensions sahifasini oçing.")
    print("   -> 'Developer mode' (Dasturçi rejimi) ni yoqing.")
    print("   -> 'Load unpacked' orqali loyihadagi 'extension' papkasini tanlang.")
    print("3. YouTube da videoni oçib, 'UZ' tugmasini yoki Alt+U bosing!\n")


if __name__ == "__main__":
    main()
