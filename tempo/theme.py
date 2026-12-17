"""โทนสีและขนาดของหน้าต่าง PM Plan
แนวคิด: โต๊ะทำงานวางแผนบำรุงรักษา เย็น เรียบ ข้อมูลเป็นพระเอก  สีเน้นมีสีเดียว (เขียวน้ำทะเลตามไอคอน)
เหลืองอำพันใช้เฉพาะ 'เลื่อนวัน/ควรตรวจ' และแดงใช้เฉพาะ 'ลบ/ผิดพลาด' เท่านั้น
"""
import tkinter.font as tkfont

import customtkinter as ctk
from PIL import Image

from .config import resource_path

# สองชุดสี: สว่าง / มืด  (apply_mode ตั้งค่าตัวแปรระดับโมดูลด้านล่าง — วิดเจ็ตอ่านค่าตอนสร้าง จึงต้องวาดหน้าจอใหม่หลังสลับ)
#   CANVAS -> SURFACE -> INSET : พื้นหน้าต่าง -> การ์ด -> ช่องกรอก/พื้นรอง  (โหมดมืด การ์ดสว่างกว่าพื้นเสมอ)
#   INK..INK4 : ตัวอักษร 4 ระดับ (INK4 ใช้กับของที่ปิดอยู่เท่านั้น)   ACCENT_INK : ตัวอักษรสีเน้นบนพื้นการ์ด/ACCENT_SOFT
PALETTES = {
    "light": dict(CANVAS="#F4F6F9", SURFACE="#FFFFFF", INSET="#EEF1F5", LINE="#E4E8EE", LINE_STRONG="#CFD6DF",
                  INK="#0F1B2D", INK2="#445267", INK3="#6B788C", INK4="#A9B3C1",
                  ACCENT="#0E7C86", ACCENT_H="#0B6A73", ACCENT_SOFT="#E1F0F2", ACCENT_INK="#0B6A73",
                  GHOST_H="#E9EDF2", WARN="#8A5D0C", WARN_BG="#FFF3D6", DANGER="#B42318", HOLIDAY_BG="#FCE8E6",
                  HOLIDAY_INK="#A3271C", MANUAL_BG="#D7EEF0"),
    "dark": dict(CANVAS="#0F161E", SURFACE="#18222D", INSET="#212D39", LINE="#273443", LINE_STRONG="#3A4858",
                 INK="#E7EDF3", INK2="#B8C3CF", INK3="#93A0AF", INK4="#5E6C7B",
                 ACCENT="#0E7C86", ACCENT_H="#0C8F9A", ACCENT_SOFT="#123B40", ACCENT_INK="#6FD6DE",
                 GHOST_H="#24313E", WARN="#F2C46B", WARN_BG="#3A2D10", DANGER="#F97066", HOLIDAY_BG="#3B1E1E",
                 HOLIDAY_INK="#F3A59D", MANUAL_BG="#14424A"),
}
ICON_TINTS = {"light": {"": "", "-a": "-a", "-w": "-w"}, "dark": {"": "-d", "-a": "-ad", "-w": "-w"}}
MODE = "light"
CANVAS = SURFACE = INSET = LINE = LINE_STRONG = INK = INK2 = INK3 = INK4 = None        # ตั้งโดย apply_mode
ACCENT = ACCENT_H = ACCENT_SOFT = ACCENT_INK = GHOST_H = WARN = WARN_BG = DANGER = None
HOLIDAY_BG = HOLIDAY_INK = MANUAL_BG = None


def apply_mode(mode):
    global MODE
    MODE = mode if mode in PALETTES else "light"
    globals().update(PALETTES[MODE])
    ctk.set_appearance_mode(MODE)


apply_mode("light")

R_SM, R_MD, R_LG = 6, 10, 14      # รัศมีมุม: ปุ่ม/ช่อง, การ์ด, หน้าต่างย่อย

_ICONS = {}


def icon(name, tint="", size=18):
    """ไอคอนเส้นจาก assets/icons (วาดจาก SVG ด้วย tools/make_icon.py)  tint: "" เทา | "-w" ขาว | "-a" สีเน้น  (โหมดมืดเลือกสีอ่อนให้เอง)"""
    tint = ICON_TINTS[MODE].get(tint, tint)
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
        tk.Label(self.tip, text=text, bg=PALETTES["light"]["INK"], fg="white", font=self.font, padx=8, pady=3).pack()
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
