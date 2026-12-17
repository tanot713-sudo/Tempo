# -*- mode: python ; coding: utf-8 -*-
# build:  pyinstaller --noconfirm --clean PMPlan.spec     (ได้ dist/PMPlan.exe ไฟล์เดียว)
import os
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [("assets", "assets")], [], []
for pkg in ("customtkinter", "holidays", "pypdfium2", "pypdfium2_raw", "tkinterdnd2"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass
if os.path.isdir(os.path.join("vendor", "tesseract")):      # Tesseract OCR (ภาษาไทย) ที่ CI เตรียมไว้
    datas.append((os.path.join("vendor", "tesseract"), "tesseract"))

a = Analysis(["main.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hiddenimports + ["tempo.i18n"],
             excludes=["pytest", "matplotlib", "numpy.tests", "cairosvg"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="PMPlan", debug=False, strip=False, upx=False,
          console=False, icon="assets/icon.ico", runtime_tmpdir=None, version="version_info.txt")
