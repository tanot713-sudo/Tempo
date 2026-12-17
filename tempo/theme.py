"""โทนสีและขนาดของหน้าต่าง Tempo
แนวคิด: โต๊ะทำงานวางแผนบำรุงรักษา เย็น เรียบ ข้อมูลเป็นพระเอก  สีเน้นมีสีเดียว (เขียวน้ำทะเลตามไอคอน)
เหลืองอำพันใช้เฉพาะ 'เลื่อนวัน/ควรตรวจ' และแดงใช้เฉพาะ 'ลบ/ผิดพลาด' เท่านั้น
"""
import tkinter.font as tkfont

import customtkinter as ctk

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

THAI_MONTH_SHORT = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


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


def ghost_button(parent, text, command, font, width=0, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=32,
                         corner_radius=R_SM, fg_color="transparent", hover_color=GHOST_H, text_color=INK2, **kw)


def solid_button(parent, text, command, font, width=0, height=32, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=height,
                         corner_radius=R_SM, fg_color=ACCENT, hover_color=ACCENT_H, text_color="white", **kw)


def soft_button(parent, text, command, font, width=0, **kw):
    return ctk.CTkButton(parent, text=text, command=command, font=font, width=width, height=32,
                         corner_radius=R_SM, fg_color=INSET, hover_color=LINE, text_color=INK, **kw)


def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=R_MD, border_width=1, border_color=LINE, **kw)
