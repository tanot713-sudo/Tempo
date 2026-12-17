# -*- mode: python ; coding: utf-8 -*-
# build:  pyinstaller --noconfirm --clean PMPlan.spec     (ได้ dist/PMPlan.exe ไฟล์เดียว)
import os
import sys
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


def _wanted(dest):
    """ตัดไฟล์ที่ไม่ได้ใช้: คำแปลวันหยุดของประเทศอื่น และ tkdnd ของระบบอื่น"""
    d = dest.replace("\\", "/")
    if d.startswith("holidays/") and d.endswith(".py"):     # ซอร์สซ้ำกับตัวที่คอมไพล์แล้วใน PYZ
        return False
    if d.startswith("holidays/locale/"):
        return d.endswith("/TH.mo")
    if d.startswith("tkinterdnd2/tkdnd/"):
        plat = d.split("/")[2]
        want = {"win32": "win-x64", "darwin": "osx-"}.get(sys.platform, "linux-x64")
        return plat.startswith(want)
    return True


datas = [x for x in datas if _wanted(x[1] + "/" + os.path.basename(x[0]))]
binaries = [x for x in binaries if _wanted(x[1] + "/" + os.path.basename(x[0]))]
if os.path.isdir(os.path.join("vendor", "tesseract")):      # Tesseract OCR (ภาษาไทย) ที่ CI เตรียมไว้
    datas.append((os.path.join("vendor", "tesseract"), "tesseract"))

a = Analysis(["main.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hiddenimports + ["tempo.i18n"],
             excludes=["pytest", "matplotlib", "numpy", "cairosvg", "unittest", "pydoc", "doctest", "lib2to3",
                       "tkinter.test", "test", "xmlrpc", "pdb",
                       # ส่วนของ Pillow ที่ไม่ได้ใช้ (รูป AVIF/WebP, โปรไฟล์สี)
                       "PIL._avif", "PIL.AvifImagePlugin", "PIL._webp", "PIL.WebPImagePlugin",
                       "PIL._imagingcms", "PIL.ImageCms", "PIL._imagingmath", "PIL.ImageMath"], noarchive=False)
# PyInstaller ไล่ dependency ของ DLL ใน vendor/tesseract แล้วก๊อปซ้ำไปไว้ที่ชั้นบนสุดอีกชุด
# tesseract.exe หา DLL ในโฟลเดอร์ของตัวเองอยู่แล้ว จึงตัดชุดซ้ำออก (ราว 35 MB)
_tess = os.path.abspath(os.path.join("vendor", "tesseract")).lower()
a.binaries = [b for b in a.binaries
              if not (os.path.abspath(b[1]).lower().startswith(_tess) and not b[0].replace("\\", "/").startswith("tesseract/"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="PMPlan", debug=False, strip=False, upx=False,
          console=False, icon="assets/icon.ico", runtime_tmpdir=None, version="version_info.txt")
