"""สร้างไฟล์ภาพจาก SVG ต้นฉบับ  รัน: python tools/make_icon.py   (ต้อง pip install cairosvg)

assets/icon.svg        -> assets/icon.png (512) + assets/icon.ico (16-256)
assets/icons/*.svg     -> assets/icons/<ชื่อ>.png (เทา) และ <ชื่อ>-w.png (ขาว สำหรับปุ่มสีเน้น), -a (สีเน้น), -d / -ad (โหมดมืด)  ขนาด 48px วาดที่ 20-24px
ไฟล์ png ที่ได้ commit เข้า repo แล้ว โปรแกรมจึงไม่ต้องใช้ cairosvg ตอนรัน
"""
import io
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "assets"
TINTS = {"": "#445267", "-w": "#FFFFFF", "-a": "#0B6A73", "-d": "#B8C3CF", "-ad": "#6FD6DE"}   # -d / -ad = โหมดมืด


def render(svg_bytes, size):
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg_bytes, output_width=size, output_height=size))).convert("RGBA")


def main():
    svg = (ROOT / "icon.svg").read_bytes()
    big = render(svg, 1024)
    big.resize((512, 512), Image.LANCZOS).save(ROOT / "icon.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [render(svg, s) for s in sizes]                 # วาดใหม่ทุกขนาด ภาพเล็กจึงคม
    frames[-1].save(ROOT / "icon.ico", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    for f in sorted((ROOT / "icons").glob("*.svg")):
        src = f.read_text(encoding="utf-8")
        for suffix, color in TINTS.items():
            render(src.replace("currentColor", color).encode(), 48).save(f.with_name(f.stem + suffix + ".png"))
    print("saved", ROOT)


if __name__ == "__main__":
    main()
