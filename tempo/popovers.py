"""หน้าต่างเด้งเล็กใต้ปุ่ม: เลือกเดือน/ปี และย้าย/ข้ามวัน PM  (คลิกนอกกรอบหรือกด Esc = ปิด)"""
import datetime as dt
import tkinter as tk

import customtkinter as ctk

from . import i18n, theme as T
from .i18n import t


class Popover(tk.Toplevel):
    def __init__(self, master, fonts, x, y, width):
        super().__init__(master)
        self.F = fonts
        self.wm_overrideredirect(True)
        self.configure(bg=T.SURFACE, highlightthickness=1, highlightbackground=T.LINE_STRONG, highlightcolor=T.LINE_STRONG)
        try:
            self.attributes("-topmost", True)
        except Exception:
            pass
        self.body = ctk.CTkFrame(self, fg_color=T.SURFACE, corner_radius=0, width=width)
        self.body.pack(fill="both", expand=True, padx=12, pady=12)
        self._anchor = (x, y)
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<ButtonPress>", self._outside, add="+")

    def open(self):
        self.update_idletasks()
        x, y = self._anchor
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = max(4, min(x, sw - w - 4))
        if y + h > sh - 40:
            y = max(4, y - h - 44)
        self.wm_geometry("+%d+%d" % (x, y))
        self.after(30, self._grab)

    def _grab(self):
        try:
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            self.after(50, self._grab)

    def _outside(self, e):
        x, y = e.x_root, e.y_root
        if not (self.winfo_rootx() <= x < self.winfo_rootx() + self.winfo_width()
                and self.winfo_rooty() <= y < self.winfo_rooty() + self.winfo_height()):
            self.close()

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    # ส่วนประกอบที่ใช้ซ้ำ
    def nav(self, parent, text, cmd):
        return ctk.CTkButton(parent, text=text, width=30, height=30, corner_radius=T.R_SM, font=self.F(15),
                             fg_color=T.INSET, hover_color=T.LINE, text_color=T.INK2, command=cmd)

    def cell(self, parent, text, cmd, on=False, mark=False, state="normal", height=36, font=None):
        return ctk.CTkButton(parent, text=text, height=height, width=80, corner_radius=T.R_MD, font=font or self.F(13, "bold" if on else "normal"),
                             fg_color=T.ACCENT if on else "transparent", hover_color=T.ACCENT_H if on else T.INSET,
                             text_color="#FFFFFF" if on else (T.ACCENT_INK if mark else T.INK), border_width=0 if on or not mark else 2,
                             border_color=T.ACCENT, text_color_disabled=T.INK4, state=state, command=cmd)


class PeriodPicker(Popover):
    """เลือกปี (‹ ›) แล้วเลือกเดือน หรือทั้งปี  on_pick(year, month|None)"""

    def __init__(self, master, fonts, x, y, year, month, on_pick):
        super().__init__(master, fonts, x, y, 280)
        self.year, self.month, self.on_pick = year, month, on_pick
        self.picked_year = year
        top = ctk.CTkFrame(self.body, fg_color="transparent")
        top.pack(fill="x")
        self.nav(top, "‹", lambda: self._step(-1)).pack(side="left")
        self.nav(top, "›", lambda: self._step(1)).pack(side="right")
        self.y_lbl = ctk.CTkLabel(top, text="", font=self.F(15, "bold"), text_color=T.INK)
        self.y_lbl.pack(side="left", expand=True)
        self.grid_box = ctk.CTkFrame(self.body, fg_color="transparent")
        self.grid_box.pack(fill="x", pady=(10, 0))
        self._draw()
        self.open()

    def _step(self, d):
        self.year += d
        self._draw()

    def _draw(self):
        self.y_lbl.configure(text=t("year_label", y=self.year, be=self.year + 543))
        for w in self.grid_box.winfo_children():
            w.destroy()
        for c in range(3):
            self.grid_box.grid_columnconfigure(c, weight=1, uniform="m")
        sel_year = self.year == self.picked_year
        allb = ctk.CTkButton(self.grid_box, text=t("whole_year"), height=34, corner_radius=T.R_MD, font=self.F(13),
                             fg_color=T.ACCENT if self.month is None and sel_year else T.INSET,
                             hover_color=T.ACCENT_H if self.month is None and sel_year else T.LINE,
                             text_color="#FFFFFF" if self.month is None and sel_year else T.INK,
                             command=lambda: self._pick(None))
        allb.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        today = dt.date.today()
        for m in range(1, 13):
            on = self.month == m and sel_year
            b = self.cell(self.grid_box, i18n.month_name(m), lambda mm=m: self._pick(mm), on=on,
                          mark=(today.year == self.year and today.month == m and not on), font=self.F(12, "bold" if on else "normal"))
            b.grid(row=1 + (m - 1) // 3, column=(m - 1) % 3, sticky="ew", padx=2, pady=2)

    def _pick(self, m):
        y = self.year
        self.close()
        self.on_pick(y, m)


class DayEditor(Popover):
    """ย้าย/ข้ามวัน PM หนึ่งวัน
    on_save(value, note): value = date (ย้ายไป) | "skip" | None (คืนตามแผน) | "keep" (แก้หมายเหตุอย่างเดียว)"""

    def __init__(self, master, fonts, x, y, phase, col, closed, taken, overridden, note, on_save):
        super().__init__(master, fonts, x, y, 320)
        self.col, self.closed, self.taken, self.on_save = col, closed, taken, on_save
        self.overridden, self.note0 = overridden, note or ""
        self.current = col.new
        self.pick = None
        base = col.new or col.old
        self.week = base - dt.timedelta(days=base.weekday())
        head = ctk.CTkFrame(self.body, fg_color="transparent")
        head.pack(fill="x")
        ctk.CTkLabel(head, text="%s %d %s" % (i18n.weekday(base.weekday()), base.day, i18n.month_name(base.month)),
                     font=self.F(14, "bold"), text_color=T.INK).pack(side="left")
        tag = t("g_skip") if col.skipped else "W%d" % col.n
        ctk.CTkLabel(head, text=" %s · %s " % (phase, tag), font=self.F(10, "bold"), text_color=T.INK2, fg_color=T.INSET,
                     corner_radius=T.R_SM, height=20).pack(side="left", padx=8)
        if col.kind in ("shift", "manual") and col.old != col.new:
            ctk.CTkLabel(self.body, text=t("de_from", day="%s %d %s" % (i18n.weekday(col.old.weekday(), True), col.old.day,
                                                                     i18n.month_short(col.old.month))),
                         font=self.F(11), text_color=T.INK3, anchor="w").pack(fill="x", pady=(2, 0))
        ctk.CTkLabel(self.body, text=t("de_move"), font=self.F(11), text_color=T.INK3, anchor="w").pack(fill="x", pady=(10, 4))
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x")
        self.prev = self.nav(row, "‹", lambda: self._week(-7))
        self.prev.configure(width=22, fg_color="transparent")
        self.prev.pack(side="left")
        self.days = ctk.CTkFrame(row, fg_color="transparent")
        self.days.pack(side="left", fill="x", expand=True)
        self.next = self.nav(row, "›", lambda: self._week(7))
        self.next.configure(width=22, fg_color="transparent")
        self.next.pack(side="right")
        self.note = ctk.CTkEntry(self.body, height=34, corner_radius=T.R_MD, font=self.F(12), fg_color=T.SURFACE,
                                 border_color=T.LINE_STRONG, border_width=1, text_color=T.INK, placeholder_text=t("de_note"))
        self.note.pack(fill="x", pady=(12, 0))
        if self.note0:
            self.note.insert(0, self.note0)
        self.note.bind("<KeyRelease>", lambda e: self._refresh())
        self.note.bind("<Return>", lambda e: self._ok())
        foot = ctk.CTkFrame(self.body, fg_color="transparent")
        foot.pack(fill="x", pady=(12, 0))
        links = ctk.CTkFrame(foot, fg_color="transparent")
        links.pack(side="left")
        if not col.skipped:
            self._link(links, t("de_skip"), lambda: self._save("skip")).pack(anchor="w")
        if overridden:
            self._link(links, t("de_restore"), lambda: self._save(None)).pack(anchor="w")
        self.ok = T.solid_button(foot, "", self._ok, self.F(12, "bold"), height=32)
        self.ok.pack(side="right")
        T.outline_button(foot, t("cancel"), self.close, self.F(12), height=32).pack(side="right", padx=6)
        self._draw_week()
        self._refresh()
        self.open()

    def _link(self, parent, text, cmd):
        return ctk.CTkButton(parent, text=text, command=cmd, height=24, width=0, fg_color="transparent", hover_color=T.INSET,
                             text_color=T.INK2, font=self.F(11), corner_radius=T.R_SM)

    def _in_month(self, monday):
        return any((monday + dt.timedelta(days=i)).month == self.col.month for i in range(5))

    def _week(self, d):
        nw = self.week + dt.timedelta(days=d)
        if self._in_month(nw):
            self.week = nw
            self._draw_week()

    def _valid(self, d):
        return d.month == self.col.month and d.weekday() < 5 and d not in self.closed and (d not in self.taken or d == self.current)

    def _draw_week(self):
        for w in self.days.winfo_children():
            w.destroy()
        for i in range(5):
            self.days.grid_columnconfigure(i, weight=1, uniform="d")
            d = self.week + dt.timedelta(days=i)
            ok = self._valid(d)
            on = d == self.pick
            cur = d == self.current and not on
            txt = "%s\n%d" % (i18n.weekday(i, short=True), d.day)
            b = ctk.CTkButton(self.days, text=txt, height=48, width=40, corner_radius=T.R_MD, font=self.F(13, "bold"),
                              fg_color=T.ACCENT if on else (T.SURFACE if cur else T.INSET),
                              hover_color=T.ACCENT_H if on else T.LINE, border_width=2 if cur else 0, border_color=T.LINE_STRONG,
                              text_color="#FFFFFF" if on else T.INK, text_color_disabled=T.INK4,
                              state="normal" if ok else "disabled", command=lambda dd=d: self._choose(dd))
            b.grid(row=0, column=i, sticky="ew", padx=2)
            why = self.closed.get(d) if d.month == self.col.month else None
            if why:
                T.Tooltip(b, why, self.F.tk(9))
        self.prev.configure(state="normal" if self._in_month(self.week - dt.timedelta(days=7)) else "disabled")
        self.next.configure(state="normal" if self._in_month(self.week + dt.timedelta(days=7)) else "disabled")

    def _choose(self, d):
        self.pick = None if d == self.current else d
        self._draw_week()
        self._refresh()

    def _value(self):
        note = self.note.get().strip()
        if self.pick:
            return self.pick
        if note != self.note0 and self.col.kind in ("manual", "mskip"):
            return "keep"
        return False

    def _refresh(self):
        v = self._value()
        on = dict(state="normal", fg_color=T.ACCENT, text_color="#FFFFFF")
        if isinstance(v, dt.date):
            self.ok.configure(text=t("de_move_to", day="%s %d" % (i18n.weekday(v.weekday(), True), v.day)), **on)
        elif v == "keep":
            self.ok.configure(text=t("save"), **on)
        else:
            self.ok.configure(text=t("de_pick"), state="disabled", fg_color=T.INSET, text_color_disabled=T.INK3)

    def _ok(self):
        v = self._value()
        if v is not False:
            self._save(v)

    def _save(self, value):
        note = self.note.get().strip()
        self.close()
        self.on_save(value, note)
