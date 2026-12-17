"""ปฏิทินรายเดือน (วาดบน tk.Canvas): วันหยุด + วัน PM ของทุก Phase  คลิกวัน PM เพื่อย้าย/ข้าม/คืนค่า"""
import calendar
import datetime as dt
import tkinter as tk

from . import i18n, theme as T
from .i18n import t

CHIP = {  # kind -> (พื้น, ตัวอักษร, ขีดฆ่า)
    "ok": ("ACCENT_SOFT", "ACCENT_INK", False),
    "shift": ("WARN_BG", "WARN", False),
    "manual": ("ACCENT", None, False),
    "skip": (None, "INK4", True),
    "mskip": (None, "INK4", True),
}


def day_label(d):
    return "%s %d %s" % (i18n.weekday(d.weekday()), d.day, i18n.month_short(d.month))


class MonthCalendar(tk.Canvas):
    """on_slot(ph, old, new, kind, x_root, y_root) เรียกเมื่อคลิกวัน PM  on_hover(text) แสดงข้อความใต้ปฏิทิน"""

    def __init__(self, parent, font, on_slot, on_hover, width=320):
        super().__init__(parent, bg=T.SURFACE, highlightthickness=0, bd=0, width=width, height=360, cursor="arrow")
        self.F, self.on_slot, self.on_hover = font, on_slot, on_hover
        self.hits, self.tips = [], []
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self.on_hover(""))
        self.bind("<Configure>", lambda e: self._redraw())
        self._args = None

    def show(self, year, month, phases, data, closed):
        self._args = (year, month, phases, data, closed)
        self._redraw()

    def _redraw(self):
        if not self._args:
            return
        year, month, phases, data, closed = self._args
        self.delete("all")
        self.hits, self.tips = [], []
        w = max(self.winfo_width(), 280)
        cw = w / 7
        head = 22
        weeks = calendar.Calendar(0).monthdatescalendar(year, month)
        names = list(phases)
        show = names[:3]
        need = 22 + 15 * len(show)
        ch = max(need, min(84, (self.winfo_height() - head - 4) / len(weeks)))   # ยืดเต็มกล่อง แต่ไม่สูงเกิน
        for i in range(7):
            self.create_text(cw * i + cw / 2, 10, text=i18n.weekday(i, short=True), fill=T.INK3, font=self.F(8))
        by_day = {}
        for ph in names:
            for old, new, kind, why in data[ph][month]:
                at = new if new else old
                by_day.setdefault(at, []).append((ph, old, new, kind, why))
        today = dt.date.today()
        for r, wk in enumerate(weeks):
            for c, d in enumerate(wk):
                x0, y0 = cw * c + 2, head + ch * r + 2
                x1, y1 = x0 + cw - 4, y0 + ch - 4
                inside = d.month == month
                hol = closed.get(d) if inside else None
                fill = T.HOLIDAY_BG if hol else (T.INSET if inside and d.weekday() >= 5 else T.SURFACE)
                self.create_rectangle(x0, y0, x1, y1, fill=fill, outline=T.LINE if inside else T.SURFACE)
                if not inside:
                    continue
                color = T.HOLIDAY_INK if hol else (T.INK4 if d.weekday() >= 5 else T.INK2)
                self.create_text(x0 + 5, y0 + 3, text=str(d.day), anchor="nw", fill=color,
                                 font=self.F(9, "bold" if d == today else "normal"))
                if hol:
                    self.tips.append(((x0, y0, x1, y1), t("cal_hint_holiday", day=day_label(d), name=hol)))
                slots = sorted(by_day.get(d, []), key=lambda s: names.index(s[0]))
                for k, (ph, old, new, kind, why) in enumerate(slots[:3]):
                    self._chip(x0 + 3, y0 + 19 + k * 15, x1 - 3, ph, kind)
                    self.hits.append(((x0 + 3, y0 + 18 + k * 15, x1 - 3, y0 + 32 + k * 15), (ph, old, new, kind, why)))
                if len(slots) > 3:
                    self.create_text(x1 - 3, y0 + 3, text="+%d" % (len(slots) - 3), anchor="ne", fill=T.INK3, font=self.F(7))

    def _chip(self, x0, y, x1, ph, kind):
        bg, fg, strike = CHIP[kind]
        bgc = getattr(T, bg) if bg else ""
        fgc = getattr(T, fg) if fg else "#FFFFFF"
        if bg:
            self.create_rectangle(x0, y, x1, y + 13, fill=bgc, outline=bgc)
        else:
            self.create_rectangle(x0, y, x1, y + 13, outline=T.LINE_STRONG, dash=(2, 2))
        tid = self.create_text((x0 + x1) / 2, y + 6.5, text=ph[:5], fill=fgc, font=self.F(7, "bold"))
        if strike:
            bx = self.bbox(tid)
            if bx:
                self.create_line(bx[0], y + 7, bx[2], y + 7, fill=fgc)

    def _find(self, items, x, y):
        for (x0, y0, x1, y1), v in items:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return v
        return None

    def _click(self, e):
        hit = self._find(self.hits, e.x, e.y)
        if hit:
            self.on_slot(*hit[:4], e.x_root, e.y_root)

    def _motion(self, e):
        hit = self._find(self.hits, e.x, e.y)
        if hit:
            ph, old, new, kind, why = hit
            self.configure(cursor="hand2")
            label = day_label(new or old)
            if kind in ("shift", "manual"):
                label = "%s ← %s" % (label, day_label(old))
            self.on_hover("%s%s" % (t("slot_title", ph=ph, day=label), (" · " + why) if why else ""))
            return
        self.configure(cursor="arrow")
        self.on_hover(self._find(self.tips, e.x, e.y) or "")


def move_targets(old, new, month, closed, taken):
    """วันที่ย้ายไปได้: จ.-ศ. ในสัปดาห์เดียวกับวันเดิม เดือนเดียวกัน ไม่ใช่วันหยุด ไม่ซ้ำวัน PM อื่นของ Phase เดียวกัน"""
    monday = old - dt.timedelta(days=old.weekday())
    out = []
    for i in range(5):
        d = monday + dt.timedelta(days=i)
        if d.month == month and d not in closed and d != new and d not in taken:
            out.append(d)
    return out
