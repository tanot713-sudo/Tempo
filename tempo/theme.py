"""โทนสีและขนาดของหน้าต่าง PM Plan
แนวคิด: โต๊ะทำงานวางแผนบำรุงรักษา เย็น เรียบ ข้อมูลเป็นพระเอก  สีเน้นมีสีเดียว (เขียวน้ำทะเลตามไอคอน)
เหลืองอำพันใช้เฉพาะ 'เลื่อนวัน/ควรตรวจ' และแดงใช้เฉพาะ 'ลบ/ผิดพลาด' เท่านั้น
"""
import tkinter.font as tkfont

import customtkinter as ctk
from PIL import Image

from .config import resource_path

# พื้นผิว (ไล่ระดับเบามาก)  canvas -> surface -> inset
CANVAS, SURFACE, INSET = "#F4F6F9", "#FFFFFF", "#EEF1F5"
# เส้น
LINE, LINE_STRONG = "#E4E8EE", "#CFD6DF"
# ตัวอักษร 4 ระดับ
INK, INK2, INK3, INK4 = "#0F1B2D", "#445267", "#76849A", "#A9B3C1"
# สีเน้น
ACCENT, ACCENT_H, ACCENT_SOFT = "#0E7C86", "#0B6A73", "#E1F0F2"
GHOST_H = "#E9EDF2"
WARN, WARN_BG = "#9A6A12", "#FFF3D6"
DANGER = "#B42318"

R_SM, R_MD, R_LG = 6, 10, 14      # รัศมีมุม: ปุ่ม/ช่อง, การ์ด, หน้าต่างย่อย

_ICONS = {}


def icon(name, tint="", size=18):
    """ไอคอนเส้นจาก assets/icons (วาดจาก SVG ด้วย tools/make_icon.py)  tint: "" เทา | "-w" ขาว | "-a" สีเน้น"""
    key = (name, tint, size)
    if key not in _ICONS:
        try:
            img = Image.open(resource_path("assets", "icons", "%s%s.png" % (name, tint)))
            _ICONS[key] = ctk.CTkImage(light_image=img, size=(size, size))
        except Exception:
            _ICONS[key] = None
    return _ICONS[key]


def pick_font():
    have = set(tkfont.families())
    for f in ("Leelawadee UI", "Tahoma", "Noto Sans Thai", "Loma", "Segoe UI"):
        if f in have:
            return f
    return "TkDefaultFont"


class Fonts:
    def __init__(self):
        self.family = pick_font()

    def __call__(self, size=13, weight="normal"):
        return ctk.CTkFont(family=self.family, size=size, weight=weight)

    def tk(self, size=10, weight="normal"):
        return (self.family, size, weight)


def ghost_button(parent, text, command, font, width=0, img=None, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=32,
                         image=icon(img) if img else None, compound="left",
                         corner_radius=R_SM, fg_color="transparent", hover_color=GHOST_H, text_color=INK2, **kw)


def solid_button(parent, text, command, font, width=0, height=32, img=None, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=height,
                         image=icon(img, "-w") if img else None, compound="left",
                         corner_radius=R_SM, fg_color=ACCENT, hover_color=ACCENT_H, text_color="white", **kw)


def soft_button(parent, text, command, font, width=0, img=None, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=32,
                         image=icon(img, "-a") if img else None, compound="left",
                         corner_radius=R_SM, fg_color=INSET, hover_color=LINE, text_color=INK, **kw)


def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=R_MD, border_width=1, border_color=LINE, **kw)


class Tooltip:
    """ป้ายชื่อเล็กๆ ของปุ่มไอคอน (โผล่หลังชี้ค้าง 0.5 วิ)"""

    def __init__(self, widget, text_fn, font):
        self.w, self.text_fn, self.font, self.tip, self.job = widget, text_fn, font, None, None
        widget.bind("<Enter>", self._arm, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _arm(self, _e=None):
        self._hide()
        self.job = self.w.after(500, self._show)

    def _show(self):
        import tkinter as tk
        text = self.text_fn() if callable(self.text_fn) else self.text_fn
        if not text or not self.w.winfo_exists():
            return
        self.tip = tk.Toplevel(self.w)
        self.tip.wm_overrideredirect(True)
        tk.Label(self.tip, text=text, bg=INK, fg="white", font=self.font, padx=8, pady=3).pack()
        self.tip.update_idletasks()
        x = self.w.winfo_rootx() + self.w.winfo_width() // 2 - self.tip.winfo_width() // 2
        self.tip.wm_geometry("+%d+%d" % (max(0, x), self.w.winfo_rooty() + self.w.winfo_height() + 6))

    def _hide(self, _e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None
