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
    "light": dict(CANVAS="#F5F7FA", SURFACE="#FFFFFF", SURFACE2="#F8FAFC", INSET="#EDF0F4", LINE="#E4E8EE",
                  LINE_STRONG="#D3DAE3", INK="#101828", INK2="#475467", INK3="#6B788C", INK4="#A9B3C1",
                  ACCENT="#0E7C86", ACCENT_H="#0B6A73", ACCENT_SOFT="#E3F3F4", ACCENT_INK="#0B6A73",
                  GHOST_H="#E9EDF2", WARN="#8A4B00", WARN_BG="#FFF4E0", WARN_HEAD="#FFE7BF", DANGER="#B42318",
                  HOLIDAY_BG="#FCE8E6", HOLIDAY_INK="#A3271C", MANUAL_BG="#D7EEF0",
                  EMPTY="#F2F4F7", EMPTY2="#EEF1F4", ZEBRA="#FBFCFD", TIP_BG="#101828",
                  CHIP_W="#E3E8EE", CHIP_W_INK="#3D4A5C", CHIP_M="#0E7C86", CHIP_Q="#2F5FB3", CHIP_Y="#E07B00"),
    "dark": dict(CANVAS="#0E1319", SURFACE="#151B23", SURFACE2="#1A212B", INSET="#202833", LINE="#26303C",
                 LINE_STRONG="#334051", INK="#E7EBF0", INK2="#B0BAC7", INK3="#8592A3", INK4="#5E6C7B",
                 ACCENT="#14868F", ACCENT_H="#1A9AA4", ACCENT_SOFT="#123238", ACCENT_INK="#5CCAD2",
                 GHOST_H="#222B36", WARN="#F3C27A", WARN_BG="#2A2213", WARN_HEAD="#3A2C12", DANGER="#F97066",
                 HOLIDAY_BG="#3B1E1E", HOLIDAY_INK="#F3A59D", MANUAL_BG="#14424A",
                 EMPTY="#181F28", EMPTY2="#1A222C", ZEBRA="#171D26", TIP_BG="#2A3441",
                 CHIP_W="#2A3441", CHIP_W_INK="#C3CCD8", CHIP_M="#1597A1", CHIP_Q="#4677D0", CHIP_Y="#E58A1A"),
}
ICON_TINTS = {"light": {"": "", "-a": "-a", "-w": "-w"}, "dark": {"": "-d", "-a": "-ad", "-w": "-w"}}
MODE = "light"
CANVAS = SURFACE = SURFACE2 = INSET = LINE = LINE_STRONG = INK = INK2 = INK3 = INK4 = None   # ตั้งโดย apply_mode
ACCENT = ACCENT_H = ACCENT_SOFT = ACCENT_INK = GHOST_H = WARN = WARN_BG = WARN_HEAD = DANGER = None
HOLIDAY_BG = HOLIDAY_INK = MANUAL_BG = EMPTY = EMPTY2 = ZEBRA = TIP_BG = None
CHIP_W = CHIP_W_INK = CHIP_M = CHIP_Q = CHIP_Y = None


def apply_mode(mode):
    global MODE
    MODE = mode if mode in PALETTES else "light"
    globals().update(PALETTES[MODE])
    ctk.set_appearance_mode(MODE)


apply_mode("light")

# ชุดเดียวทั้งแอป: มุม 6 = ชิป/ปุ่มในราง, 8 = ปุ่ม/ช่องกรอก, 12 = การ์ด/หน้าต่างเด้ง  ปุ่มหลักสูง 36
R_SM, R_MD, R_LG = 6, 8, 12
H = 36


def chip_colors(label):
    """พื้น/ตัวอักษรของชิปในตารางแผน PM (ตัวเลข = จำนวนจุดของแผนรายวัน ใช้สีเดียวกับ W)"""
    if str(label).isdigit():
        return CHIP_W, CHIP_W_INK
    return {"W": (CHIP_W, CHIP_W_INK), "M": (CHIP_M, "#FFFFFF"), "M3": (CHIP_Q, "#FFFFFF"),
            "Y": (CHIP_Y, "#FFFFFF")}.get(label, (EMPTY, INK3))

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


def solid_button(parent, text, command, font, width=0, height=H, img=None, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=height,
                         image=icon(img, "-w") if img else None, compound="left",
                         corner_radius=R_MD, fg_color=ACCENT, hover_color=ACCENT_H, text_color="white", **kw)


def soft_button(parent, text, command, font, width=0, img=None, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=32,
                         image=icon(img, "-a") if img else None, compound="left",
                         corner_radius=R_MD, fg_color=INSET, hover_color=LINE, text_color=INK, **kw)


def outline_button(parent, text, command, font, width=0, height=H, img=None, **kw):
    """ปุ่มรอง: พื้นการ์ด ขอบบาง สูงเท่าปุ่มหลัก"""
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=height,
                         image=icon(img) if img else None, compound="left", corner_radius=R_MD, fg_color=SURFACE,
                         hover_color=SURFACE2 if MODE == "light" else GHOST_H, border_width=1, border_color=LINE_STRONG,
                         text_color=INK, **kw)


def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=R_LG, border_width=1, border_color=LINE, **kw)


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
        tk.Label(self.tip, text=text, bg=TIP_BG, fg="white", font=self.font, padx=9, pady=5, justify="left",
                 wraplength=320).pack()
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
