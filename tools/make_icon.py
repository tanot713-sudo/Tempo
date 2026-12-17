"""สร้างไอคอนโปรแกรม Tempo (assets/icon.ico และ assets/icon.png)  รัน: python tools/make_icon.py"""
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 1024
OUT = Path(__file__).resolve().parent.parent / "assets"


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def build():
    # พื้นหลังไล่สี กรมท่า -> เขียวน้ำทะเล
    bg = Image.new("RGBA", (S, S))
    px = ImageDraw.Draw(bg)
    top, bot = (23, 48, 107), (19, 163, 168)
    for y in range(S):
        px.line([(0, y), (S, y)], fill=lerp(top, bot, y / (S - 1)) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=230, fill=255)
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    base.paste(bg, (0, 0), mask)

    # เงาใบปฏิทิน
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([196, 290, 828, 850], radius=80, fill=(0, 20, 50, 120))
    base = Image.alpha_composite(base, shadow.filter(ImageFilter.GaussianBlur(26)))

    d = ImageDraw.Draw(base)
    # ใบปฏิทิน
    d.rounded_rectangle([190, 250, 834, 830], radius=80, fill=(255, 255, 255, 255))
    # แถบหัว
    head = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(head)
    hd.rounded_rectangle([190, 250, 834, 830], radius=80, fill=(14, 124, 134, 255))
    cut = Image.new("L", (S, S), 0)
    ImageDraw.Draw(cut).rectangle([190, 250, 834, 410], fill=255)
    head.putalpha(ImageChops.multiply(head.split()[3], cut))
    base = Image.alpha_composite(base, head)
    d = ImageDraw.Draw(base)
    # ห่วงสันปฏิทิน
    for cx in (338, 686):
        d.rounded_rectangle([cx - 30, 190, cx + 30, 330], radius=30, fill=(226, 232, 240, 255),
                            outline=(12, 40, 80, 255), width=10)
    # ตารางวัน (จุด)
    for r in range(3):
        for c in range(4):
            cx, cy = 292 + c * 146, 500 + r * 108
            if (r, c) == (1, 2):
                continue
            d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=(203, 213, 225, 255))
    # วันที่ถูกเลือก + เครื่องหมายถูก
    cx, cy = 292 + 2 * 146, 500 + 108
    d.ellipse([cx - 56, cy - 56, cx + 56, cy + 56], fill=(245, 158, 11, 255))
    pts = [(cx - 28, cy + 2), (cx - 8, cy + 24), (cx + 30, cy - 22)]
    d.line(pts, fill="white", width=20, joint="curve")
    for p in (pts[0], pts[-1]):
        d.ellipse([p[0] - 10, p[1] - 10, p[0] + 10, p[1] + 10], fill="white")
    return base


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    img = build()
    img.resize((512, 512), Image.LANCZOS).save(OUT / "icon.png")
    img.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("saved", OUT)
