import os
import shutil
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR / "src"
BUILD_DIR = BASE_DIR / "build"
JAR_PATH = BUILD_DIR / "ThunderAxe.jar"
MODS_DIR = Path(os.path.expandvars(r"%APPDATA%\.minecraft\mods"))

BUILD_DIR.mkdir(exist_ok=True)

with zipfile.ZipFile(JAR_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
    for file_path in SRC_DIR.rglob("*"):
        if file_path.is_file():
            arc_name = file_path.relative_to(SRC_DIR).as_posix()
            zf.write(file_path, arc_name)

print(f"Собран: {JAR_PATH}")

if MODS_DIR.exists():
    shutil.copy2(JAR_PATH, MODS_DIR / JAR_PATH.name)
    print(f"Скопирован в: {MODS_DIR / JAR_PATH.name}")
else:
    print("Папка .minecraft/mods не найдена — скопируй build/ThunderAxe.jar вручную.")
