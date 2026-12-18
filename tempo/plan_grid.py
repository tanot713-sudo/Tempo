"""ตารางแผน PM ทั้งปี (วาดบน tk.Canvas): ซ้าย = เครื่อง/รหัส/รอบ (ตรึงไว้), ขวา = วัน PM จริงทุกสัปดาห์ เลื่อนดูด้านข้างได้
ชี้ = คำอธิบาย  คลิกหัววันที่ = ย้าย/ข้ามวันนั้น (on_day)"""
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from . import i18n, theme as T
from .plan_model import reason
from .i18n import t

LEVEL_KEY = {"W": "lv_W", "M": "lv_M", "M3": "lv_M3", "Y": "lv_Y"}


def day_text(d, short=True):
    return "%s %d %s" % (i18n.weekday(d.weekday(), short=short), d.day,
                         i18n.month_short(d.month) if short else i18n.month_name(d.month))


def col_tip(c):
    why = reason(c)
    if c.kind == "shift":
        return t("tip_shift", old=day_text(c.old, False), why=why, new=day_text(c.new, False))
    if c.kind == "manual":
        return t("tip_manual", old=day_text(c.old, False), new=day_text(c.new, False)) + ("\n" + why if why else "")
    if c.skipped:
        return t("tip_skip", day=day_text(c.old, False), why=why).rstrip()
    return ""


class PlanGrid(tk.Frame):
    """set_plan(plan, month=None) วาดใหม่  on_day(index ของคอลัมน์, x_root, y_root)"""

    def __init__(self, parent, fonts, on_day):
        super().__init__(parent, bg=T.SURFACE, highlightthickness=0, bd=0)
        self.F, self.on_day = fonts, on_day
        try:
            self.sc = ctk.ScalingTracker.get_widget_scaling(parent)
        except Exception:
            self.sc = 1.0
        s = self.sc
        self.W_EQ, self.W_CODE, self.W_PER = int(220 * s), int(62 * s), int(96 * s)
        self.LW = self.W_EQ + self.W_CODE + self.W_PER
        self.CW, self.RH, self.H_MON, self.H_DAY, self.TH = int(52 * s), int(52 * s), int(30 * s), int(46 * s), int(38 * s)
        self.HH = self.H_MON + self.H_DAY
        self.left = tk.Canvas(self, bg=T.SURFACE, highlightthickness=0, bd=0, width=self.LW)
        self.right = tk.Canvas(self, bg=T.SURFACE, highlightthickness=0, bd=0)
        self.hbar = ctk.CTkScrollbar(self, orientation="horizontal", command=self._xview, height=12,
                                     fg_color=T.SURFACE, button_color=T.LINE_STRONG, button_hover_color=T.INK4)
        self.vbar = ctk.CTkScrollbar(self, orientation="vertical", command=self._yview, width=12,
                                     fg_color=T.SURFACE, button_color=T.LINE_STRONG, button_hover_color=T.INK4)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.left.grid(row=0, column=0, sticky="ns")
        self.right.grid(row=0, column=1, sticky="nsew")
        self.right.configure(xscrollcommand=self._on_x)
        self.f_n = tkfont.Font(font=fonts.tk(13, "bold"))
        self.f_b = tkfont.Font(font=fonts.tk(10, "bold"))
        self.f_r = tkfont.Font(font=fonts.tk(10))
        self.f_s = tkfont.Font(font=fonts.tk(8))
        self.f_sb = tkfont.Font(font=fonts.tk(8, "bold"))
        self.f_chip = tkfont.Font(font=fonts.tk(9, "bold"))
        self.plan, self.vis, self.tips, self.hover_hdr, self.month = None, [], {}, None, None
        self._tip = None
        for c in (self.left, self.right):
            c.bind("<Motion>", self._motion)
            c.bind("<Leave>", lambda e: self._leave())
            c.bind("<Button-1>", self._click)
            c.bind("<MouseWheel>", self._wheel)
            c.bind("<Shift-MouseWheel>", lambda e: self._wheel(e, horizontal=True))
            c.bind("<Button-4>", lambda e: self._wheel(e, delta=120))
            c.bind("<Button-5>", lambda e: self._wheel(e, delta=-120))
        self.right.bind("<Configure>", self._on_resize)
        self.base_cw = self.CW
        self._last_w = 0

    # ---------------------------------------------------------------- วาด
    def set_plan(self, plan, month=None):
        self.plan, self.month = plan, month
        self.vis = plan.month_cols(month) if plan else []
        self.redraw()

    def redraw(self):
        L, R = self.left, self.right
        L.delete("all")
        R.delete("all")
        self.tips = {}
        self.hover_hdr = None
        plan = self.plan
        if not plan:
            return
        n = len(self.vis)
        avail = self.right.winfo_width()
        self.CW = self.base_cw                        # เดือนเดียว: ยืดคอลัมน์ให้เต็มกว้าง (ไม่เกิน 3 เท่า)
        if self.month and n and avail > 1:
            self.CW = max(self.base_cw, min(avail // n, self.base_cw * 3))
        CW, RH, HH = self.CW, self.RH, self.HH
        body_h = HH + RH * len(plan.rows) + self.TH
        width = max(n * CW, 1)
        # ---- ซ้าย: หัว + ชื่อเครื่อง
        xs = (0, self.W_EQ, self.W_EQ + self.W_CODE, self.LW)
        daily = plan.kind == "daily"
        for i, key in enumerate(("g_team", "g_code", "g_count") if daily else ("g_eq", "g_code", "g_per")):
            self._rect(L, xs[i], 0, xs[i + 1], HH, T.SURFACE2, ("hdr",))
            L.create_text((xs[i] + xs[i + 1]) / 2, HH / 2, text=t(key), font=self.f_b, fill=T.INK2, tags=("hdr",))
        for r, row in enumerate(plan.rows):
            y = HH + r * RH
            bg = T.ZEBRA if r % 2 else T.SURFACE
            for i in range(3):
                self._rect(L, xs[i], y, xs[i + 1], y + RH, bg)
            pad = int(12 * self.sc)
            title, cut = self._fit(row.title, self.f_b, self.W_EQ - 2 * pad)
            eqs, cut2 = self._fit(", ".join(row.equipment), self.f_s, self.W_EQ - 2 * pad)
            if eqs:
                L.create_text(pad, y + RH * 0.36, text=title, anchor="w", font=self.f_b, fill=T.INK)
                L.create_text(pad, y + RH * 0.70, text=eqs, anchor="w", font=self.f_s, fill=T.INK3)
            else:
                L.create_text(pad, y + RH / 2, text=title, anchor="w", font=self.f_b, fill=T.INK)
            if cut or cut2:
                self.tips[("L", "eq", r)] = (0, y, self.W_EQ, y + RH, "%s\n%s" % (row.title, ", ".join(row.equipment)))
            L.create_text((xs[1] + xs[2]) / 2, y + RH / 2, text=row.code, font=self.f_b, fill=T.INK2)
            per, cut = self._fit(" ".join(row.tokens), self.f_r, self.W_PER - 8)
            L.create_text((xs[2] + xs[3]) / 2, y + RH / 2, text=per, font=self.f_r, fill=T.INK2)
            if cut:
                self.tips[("L", "per", r)] = (xs[2], y, xs[3], y + RH, " ".join(row.tokens))
        ty = HH + RH * len(plan.rows)
        self._rect(L, 0, ty, self.LW, ty + self.TH, T.SURFACE2)
        L.create_text(int(12 * self.sc), ty + self.TH / 2, text=t("g_total"), anchor="w", font=self.f_b, fill=T.INK2)
        L.create_line(self.LW - 1, 0, self.LW - 1, body_h, fill=T.LINE_STRONG, width=2, tags=("edge",))
        # ---- ขวา: เดือน / วัน / ช่อง
        runs, start = [], 0
        for k in range(1, n + 1):
            if k == n or plan.cols[self.vis[k]].month != plan.cols[self.vis[start]].month:
                runs.append((start, k))
                start = k
        for a, b in runs:
            m = plan.cols[self.vis[a]].month
            self._rect(R, a * CW, 0, b * CW, self.H_MON, T.SURFACE if m % 2 else T.SURFACE2, ("hdr",))
            name = i18n.month_name(m) if (b - a) * CW > self.f_b.measure(i18n.month_name(m)) + 8 else i18n.month_short(m)
            R.create_text((a + b) * CW / 2, self.H_MON / 2, text=name, font=self.f_b, fill=T.INK, tags=("hdr",))
        ty = HH + RH * len(plan.rows)
        for r in range(len(plan.rows)):                   # พื้นแถว (สลับสี) ทีละแถว แทนทีละช่อง
            R.create_rectangle(0, HH + r * RH, width, HH + (r + 1) * RH, fill=T.ZEBRA if r % 2 else T.SURFACE, outline="")
        R.create_rectangle(0, ty, width, ty + self.TH, fill=T.SURFACE2, outline="")
        chips = []
        for k, ci in enumerate(self.vis):
            c = plan.cols[ci]
            x0, x1 = k * CW, (k + 1) * CW
            self._day_header(R, k, c, x0, x1)
            col_bg = {"shift": T.WARN_BG, "manual": T.ACCENT_SOFT}.get(c.kind)
            if c.skipped:
                R.create_rectangle(x0, HH, x1, ty, fill=T.EMPTY, outline="")
                R.create_image(x0, HH, image=self._hatch_img(x1 - x0 - 1, ty - HH), anchor="nw")
            elif col_bg:
                R.create_rectangle(x0, HH, x1, ty, fill=col_bg, outline="")
            for r, row in enumerate(plan.rows):
                if c.skipped:
                    continue
                y0 = HH + r * RH
                lab = row.cells[ci]
                if lab:
                    chips.append(((x0 + x1) / 2, y0 + RH / 2, lab, col_bg or (T.ZEBRA if r % 2 else T.SURFACE)))
                    if row.tips is not None:                    # แผนรายวัน: รายชื่อจุดของวันนั้น
                        names = row.tips[ci]
                        what = "\n".join(names[:12]) + ("\n" + t("more_points", n=len(names) - 12) if len(names) > 12 else "")
                    else:
                        what = t(LEVEL_KEY.get(lab, "lv_W"))
                    self.tips[("R", ci, r)] = (x0, y0, x1, y0 + RH, "%s · %s\n%s" % (row.title, day_text(c.new), what))
                elif not col_bg:
                    R.create_rectangle(x0, y0, x1, y0 + RH, fill=T.EMPTY2 if r % 2 else T.EMPTY, outline="")
            tot = plan.totals[ci]
            R.create_text((x0 + x1) / 2, ty + self.TH / 2, text="–" if tot is None else str(tot), font=self.f_b, fill=T.INK)
        for k in range(1, n + 1):                         # เส้นตาราง: เส้นละคอลัมน์/แถว ไม่ใช่ทุกช่อง
            R.create_line(k * CW - 1, HH, k * CW - 1, ty + self.TH, fill=T.LINE)
        for r in range(1, len(plan.rows) + 2):
            y = HH + r * RH - 1 if r <= len(plan.rows) else ty + self.TH - 1
            R.create_line(0, y, width, y, fill=T.LINE)
        for cx, cy, lab, under in chips:
            self._chip(R, cx, cy, lab, under)
        self.hl = R.create_rectangle(-10, -10, -5, -5, outline=T.ACCENT, width=2)
        R.configure(scrollregion=(0, 0, width, body_h), height=body_h)
        L.configure(height=body_h)
        L.configure(scrollregion=(0, 0, self.LW, body_h))
        L.tag_raise("hdr")
        R.tag_raise("hdr")
        self.body_h = body_h
        self.after_idle(self._bars)

    def _day_header(self, R, k, c, x0, x1):
        y0, y1 = self.H_MON, self.HH
        if c.kind == "shift":
            bg, ink, sub = T.WARN_HEAD, T.WARN, T.WARN
        elif c.kind == "manual":
            bg, ink, sub = T.ACCENT_SOFT, T.ACCENT_INK, T.ACCENT_INK
        elif c.skipped:
            bg, ink, sub = T.EMPTY, T.INK4, T.INK4
        else:
            bg, ink, sub = T.SURFACE2 if c.month % 2 == 0 else T.SURFACE, T.INK, T.INK3
        tag = "d%d" % k
        self._rect(R, x0, y0, x1, y1, bg, ("hdr", tag, tag + "bg"))
        mid = (x0 + x1) / 2
        tid = R.create_text(mid, y0 + (y1 - y0) * 0.40, text=str(c.day.day), font=self.f_n, fill=ink, tags=("hdr", tag))
        daily = self.plan.kind == "daily"
        if c.skipped:
            bx = R.bbox(tid)
            if bx:
                R.create_line(bx[0] - 1, (bx[1] + bx[3]) / 2, bx[2] + 1, (bx[1] + bx[3]) / 2, fill=ink, tags=("hdr", tag))
            label = t("g_off") if daily else t("g_skip")
        elif daily:
            label = i18n.weekday(c.new.weekday(), short=True)
        elif c.kind in ("shift", "manual"):
            label = "W%d %s" % (c.n, i18n.weekday(c.new.weekday(), short=True))
        else:
            label = "W%d" % c.n
        R.create_text(mid, y0 + (y1 - y0) * 0.78, text=label, font=self.f_sb if c.kind != "ok" else self.f_s, fill=sub,
                      tags=("hdr", tag))
        if daily:
            tip = t("tip_off", day=day_text(c.old, False), why=reason(c)).rstrip() if c.skipped else ""
        else:
            tip = col_tip(c)
        self.tips[("H", k)] = (x0, y0, x1, y1, tip)

    def _rect(self, cv, x0, y0, x1, y1, fill, tags=()):
        cv.create_rectangle(x0, y0, x1, y1, fill=fill, outline="", tags=tags)
        cv.create_line(x1 - 1, y0, x1 - 1, y1, fill=T.LINE, tags=tags)
        cv.create_line(x0, y1 - 1, x1, y1 - 1, fill=T.LINE, tags=tags)

    _IMG = {}                                           # ภาพที่วาดไว้แล้ว (ลายข้าม / ชิป) ใช้ซ้ำ วาดบนจอเร็วกว่ารูปทรงเวกเตอร์มาก

    def _hatch_img(self, w, h):
        key = ("hatch", w, h, T.LINE, T.EMPTY)
        if key not in self._IMG:                            # ภาพทึบ (ไม่มีโปร่งใส) = วาดบนจอแค่คัดลอก ไม่ต้องผสมสี
            from PIL import Image, ImageDraw, ImageTk
            im = Image.new("RGB", (max(w, 1), max(h, 1)), T.EMPTY)
            d = ImageDraw.Draw(im)
            step = max(int(8 * self.sc), 4)
            for i in range(-h, w, step):
                d.line([(i, h), (i + h, 0)], fill=T.LINE, width=1)
            self._IMG[key] = ImageTk.PhotoImage(im, master=self)
        return self._IMG[key]

    def _chip_img(self, lab, under):
        bg, fg = T.chip_colors(lab)
        w, h, r = int(34 * self.sc), int(26 * self.sc), int(6 * self.sc)
        key = ("chip", bg, under, w, h, r)
        if key not in self._IMG:
            from PIL import Image, ImageDraw, ImageTk
            k = 4                                           # วาดใหญ่แล้วย่อ = ขอบมนเนียน
            im = Image.new("RGB", (w * k, h * k), under)
            ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=bg)
            self._IMG[key] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS), master=self)
        return self._IMG[key], fg

    def _chip(self, cv, cx, cy, lab, under):
        img, fg = self._chip_img(lab, under)
        cv.create_image(cx, cy, image=img)
        cv.create_text(cx, cy, text=lab, font=self.f_chip, fill=fg)

    def _fit(self, text, font, width):
        if font.measure(text) <= width:
            return text, False
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip(", ") + "…", True

    def _on_resize(self, e):
        if self.month and abs(e.width - self._last_w) > 2:
            self._last_w = e.width
            self.redraw()
        else:
            self._last_w = e.width
            self._bars()

    # ---------------------------------------------------------------- เลื่อน
    def _xview(self, *a):
        self.right.xview(*a)

    def _yview(self, *a):
        self.left.yview(*a)
        self.right.yview(*a)
        self._pin_header()

    def _on_x(self, lo, hi):
        self.hbar.set(lo, hi)

    def _pin_header(self):
        for cv in (self.left, self.right):
            top = cv.canvasy(0)
            bx = cv.bbox("hdr")
            if bx:
                cv.move("hdr", 0, top - bx[1])
            cv.tag_raise("hdr")

    def _bars(self):
        if not self.plan or self.right.winfo_height() <= 1:      # ยังไม่ได้วาดบนจอ: รอ <Configure>
            return
        need_x = len(self.vis) * self.CW > self.right.winfo_width() + 1
        need_y = getattr(self, "body_h", 0) > self.right.winfo_height() + 1
        if need_x != getattr(self, "_need_x", None):
            self._need_x = need_x
            if need_x:
                self.hbar.grid(row=1, column=1, sticky="ew", pady=(2, 0))
            else:
                self.hbar.grid_forget()
                self.right.xview_moveto(0)
        if need_y != getattr(self, "_need_y", None):
            self._need_y = need_y
            if need_y:
                self.vbar.grid(row=0, column=2, sticky="ns", padx=(2, 0))
                self.right.configure(yscrollcommand=self.vbar.set)
            else:
                self.vbar.grid_forget()
                self.right.configure(yscrollcommand="")
                self.left.yview_moveto(0)
                self.right.yview_moveto(0)
                self._pin_header()

    def _wheel(self, e, horizontal=False, delta=None):
        d = delta if delta is not None else e.delta
        step = -1 if d > 0 else 1
        if not horizontal and getattr(self, "_need_y", False):
            self._yview("scroll", step, "units")
        elif getattr(self, "_need_x", False):
            self.right.xview("scroll", step * 3, "units")
        return "break"

    def see(self, ci):
        """เลื่อนให้เห็นคอลัมน์ index ci"""
        if ci not in self.vis:
            return
        k = self.vis.index(ci)
        total = max(len(self.vis) * self.CW, 1)
        view = self.right.winfo_width()
        x = max(0, k * self.CW - view / 2 + self.CW / 2)
        self.right.xview_moveto(x / total)

    def header_anchor(self, ci):
        """ตำแหน่งบนจอใต้หัววันที่ของคอลัมน์ ci (กลางคอลัมน์, ขอบล่างหัวตาราง)"""
        R = self.right
        k = self.vis.index(ci) if ci in self.vis else 0
        x = R.winfo_rootx() + int(k * self.CW + self.CW / 2 - R.canvasx(0))
        return x, R.winfo_rooty() + self.HH

    # ---------------------------------------------------------------- ชี้ / คลิก
    def _hit(self, cv, e):
        side = "L" if cv is self.left else "R"
        x, y = cv.canvasx(e.x), cv.canvasy(e.y)
        if side == "R" and y < cv.canvasy(0) + self.HH and y >= cv.canvasy(0) + self.H_MON:
            k = int(x // self.CW)
            if 0 <= k < len(self.vis):
                return ("H", k), self.tips.get(("H", k))
        if y < cv.canvasy(0) + self.HH:
            return None, None
        for key, v in self.tips.items():
            if key[0] == side and key[0] != "H" and v[0] <= x < v[2] and v[1] <= y < v[3]:
                return key, v
        return None, None

    def _motion(self, e):
        cv = e.widget
        key, v = self._hit(cv, e)
        self._set_hover_header(key[1] if key and key[0] == "H" else None)
        if cv is self.right and key and key[0] == "R":
            self.right.coords(self.hl, v[0] + 1, v[1] + 1, v[2] - 2, v[3] - 2)
            self.right.tag_raise(self.hl)
        else:
            self.right.coords(self.hl, -10, -10, -5, -5)
        cv.configure(cursor="hand2" if key and key[0] == "H" else "")
        text = v[4] if v else ""
        if text:
            self._show_tip(cv, key, v, text)
        else:
            self._hide_tip()

    def _set_hover_header(self, k):
        if k == self.hover_hdr:
            return
        if self.hover_hdr is not None:
            c = self.plan.cols[self.vis[self.hover_hdr]]
            self.right.itemconfigure("d%dbg" % self.hover_hdr, fill=self._hdr_bg(c))
        self.hover_hdr = k
        if k is not None:
            for it in self.right.find_withtag("d%dbg" % k)[:1]:
                self.right.itemconfigure(it, fill=T.ACCENT_SOFT)

    def _hdr_bg(self, c):
        if c.kind == "shift":
            return T.WARN_HEAD
        if c.kind == "manual":
            return T.ACCENT_SOFT
        if c.skipped:
            return T.EMPTY
        return T.SURFACE2 if c.month % 2 == 0 else T.SURFACE

    def _leave(self):
        self._set_hover_header(None)
        self.right.coords(self.hl, -10, -10, -5, -5) if self.plan else None
        self._hide_tip()

    def _click(self, e):
        key, _ = self._hit(e.widget, e)
        if key and key[0] == "H":
            self._hide_tip()
            self.on_day(self.vis[key[1]], e.x_root, e.y_root)

    def _show_tip(self, cv, key, v, text):
        if self._tip and self._tip[0] == key:
            return
        self._hide_tip()
        tip = tk.Toplevel(self)
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(tip, text=text, bg=T.TIP_BG, fg="#FFFFFF", font=self.F.tk(9), justify="left", padx=9, pady=5,
                 wraplength=int(300 * self.sc)).pack()
        tip.update_idletasks()
        x = cv.winfo_rootx() + int(v[0] - cv.canvasx(0) + (v[2] - v[0]) / 2) - tip.winfo_width() // 2
        y = cv.winfo_rooty() + int(v[3] - cv.canvasy(0)) + 6
        tip.wm_geometry("+%d+%d" % (max(0, x), y))
        self._tip = (key, tip)

    def _hide_tip(self):
        if self._tip:
            self._tip[1].destroy()
            self._tip = None
