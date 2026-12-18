"""หน้าต่างหลักของ PM Plan: แถบโครงการ (ซ้าย) + วันหยุด + ภาพรวม/ปฏิทิน (ขวา) ในหน้าเดียว"""
import copy
import datetime as dt
import difflib
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from dataclasses import dataclass, replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image

from . import APP_NAME, __version__, daily, holidays_store, i18n, plan_export, plan_model, planner, projects, theme as T
from .plan_grid import PlanGrid
from .popovers import DayEditor, PeriodPicker
from .config import default_out_root, load_settings, portable_dir, resource_path, save_settings
from .daily_setup import DailySetup
from .editor import ProjectEditor
from .holidays_src import display_name, library_available, library_holidays
from .i18n import t
from .pdf_import import IMAGE_EXT, OcrUnavailable, import_document
from .thai_dates import parse_ddmmyyyy

try:                                    # ลากไฟล์มาวาง (ไม่มีไลบรารี = ใช้ปุ่มแนบอย่างเดียว)
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _DnDBase = TkinterDnD.DnDWrapper
except Exception:                       # pragma: no cover
    TkinterDnD, DND_FILES = None, None
    _DnDBase = object


@dataclass
class HolidayRow:
    date: dt.date
    name: str
    source: str            # ค่าที่บันทึก (ไทยเสมอ): "ไลบรารี" | "PDF" | "PDF + ไลบรารี" | "กำหนดเอง"
    enabled: bool = True
    note: str = ""


SRC_KEY = {"ไลบรารี": "src_lib", "PDF": "src_pdf", "PDF + ไลบรารี": "src_both", "กำหนดเอง": "src_own"}
LANG_LABEL = {"th": "ไทย", "en": "EN"}
DOC_EXT = {".pdf"} | IMAGE_EXT
UNDO_MS = 8000


def open_path(path):
    path = str(path)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror(APP_NAME, t("open_fail", e=e))


def fmt_when(iso):
    try:
        d = dt.datetime.fromisoformat(iso)
    except Exception:
        return iso
    return "%d %s %s" % (d.day, i18n.month_short(d.month), d.strftime("%H:%M"))


class App(ctk.CTk, _DnDBase):
    def __init__(self):
        self.settings = load_settings()
        T.apply_mode(self.settings.get("mode", "light"))
        ctk.set_default_color_theme("blue")
        super().__init__(fg_color=T.CANVAS)
        self.dnd = False
        if TkinterDnD:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd = True
            except Exception:
                pass
        self.F = T.Fonts()
        i18n.set_lang(self.settings.get("lang", "th"))
        self.title(APP_NAME)
        self.geometry("1300x800")
        self.minsize(1160, 700)
        self._set_icon()
        self.store = projects.Store()
        self.rows, self.year, self.project = {}, None, None
        self.last_text, self.master_err = "", ""
        self.result, self.busy = None, False
        self._banner = (lambda: "", False)
        self._notice, self._notice_job = None, None
        self.phase = self.settings.get("phase", "PH2")
        self.plan_month = self.settings.get("month")
        self.tab = self.settings.get("tab", "plan") if self.settings.get("tab") in ("plan", "holidays", "history") else "plan"
        self.plan = None
        self.q = queue.Queue()
        self.hide_weekend = tk.BooleanVar(value=self.settings.get("hide_weekend", True))
        self._build()
        today = dt.date.today()
        self.set_year(self.settings.get("year") or (today.year + 1 if today.month >= 9 else today.year), initial=True)
        self.select_project(self.store.active)
        self.refresh_table()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_keys()

    # ------------------------------------------------------------ พื้นฐาน
    def _build(self, style=True):
        """หน้าจอทั้งหมดอยู่ในกรอบเดียว (self.shell) เพื่อให้สร้างชุดใหม่ซ้อนไว้ข้างใต้แล้วสลับทีเดียวได้"""
        if style:
            self.configure(fg_color=T.CANVAS)
            self._style_tree()
        self.shell = ctk.CTkFrame(self, fg_color=T.CANVAS, corner_radius=0)
        self.shell.place(x=0, y=0, relwidth=1, relheight=1)
        self._build_sidebar()
        self._build_main()

    def _rebuild(self):
        """วาดหน้าจอใหม่ (หลังสลับภาษา/ธีม) โดยคงรายการวันหยุด ปี และแถบแจ้งเดิม
        สร้างชุดใหม่ไว้ใต้ชุดเดิมจนวาดเสร็จ แล้วค่อยเอาชุดเดิมออก หน้าจอจึงไม่ว่างหรือกระพริบระหว่างทาง"""
        notice, old = self._notice, self.shell
        for w in self.winfo_children():
            if isinstance(w, tk.Toplevel):
                w.destroy()
        if self._notice_job:
            self.after_cancel(self._notice_job)
        self._notice_job = None
        self._build(style=False)                       # สีตาราง (ttk) ใช้ร่วมกันทั้งแอป เปลี่ยนตอนสลับจริง
        self.shell.lower(old)
        self._apply_year_ui()
        self.select_project(self.store.active, check_stale=False)
        if notice:
            self.show_notice(*notice)
        self.refresh_table()
        self.update_idletasks()
        self.configure(fg_color=T.CANVAS)
        self._style_tree()
        old.destroy()

    def _set_icon(self):
        ico = resource_path("assets", "icon.ico")
        try:
            if sys.platform.startswith("win") and ico.exists():
                self.iconbitmap(str(ico))
            else:
                from PIL import ImageTk
                self._icon_img = ImageTk.PhotoImage(Image.open(resource_path("assets", "icon.png")))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _bind_keys(self):
        def unless_typing(fn):
            def h(_e):
                if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
                    return None
                fn()
                return "break"
            return h
        self.bind("<Control-o>", lambda e: self.import_pdf())
        self.bind("<Control-Return>", lambda e: self.generate())
        self.bind("<Control-g>", lambda e: self.generate())
        self.bind("<Control-p>", lambda e: self.export_plan("pdf"))
        self.bind("<Control-e>", lambda e: self.export_plan("xlsx"))
        self.bind("<Control-z>", unless_typing(self.undo))
        self.bind("<Control-Left>", unless_typing(lambda: self.step_year(-1)))
        self.bind("<Control-Right>", unless_typing(lambda: self.step_year(1)))

    def _style_tree(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        try:
            sc = self._get_window_scaling()
        except Exception:
            sc = 1.0
        st.layout("T.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("T.Treeview", background=T.SURFACE, fieldbackground=T.SURFACE, foreground=T.INK,
                     rowheight=int(30 * sc), font=self.F.tk(10), borderwidth=0, relief="flat")
        st.configure("T.Treeview.Heading", background=T.SURFACE, foreground=T.INK3, relief="flat",
                     font=self.F.tk(9), padding=(6, 6), borderwidth=0)
        st.map("T.Treeview", background=[("selected", T.ACCENT_SOFT)], foreground=[("selected", T.INK)])
        st.map("T.Treeview.Heading", background=[("active", T.SURFACE)])

    def _icon_btn(self, parent, img, tip_key, command, size=32):
        b = ctk.CTkButton(parent, text="", image=T.icon(img), width=size, height=size, corner_radius=T.R_SM,
                          fg_color="transparent", hover_color=T.GHOST_H, command=command)
        T.Tooltip(b, lambda: t(tip_key), self.F.tk(9))
        return b

    def _segmented(self, parent, values, command, current, width):
        s = ctk.CTkSegmentedButton(parent, values=values, command=command, height=28, font=self.F(12), width=width,
                                   selected_color=T.SURFACE, selected_hover_color=T.SURFACE, unselected_color=T.INSET,
                                   unselected_hover_color=T.LINE, text_color=T.INK, fg_color=T.INSET)
        s.set(current)
        return s

    # ------------------------------------------------------------ แถบข้าง
    def _build_sidebar(self):
        sb = ctk.CTkFrame(self.shell, fg_color=T.CANVAS, corner_radius=0, width=216)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)
        ctk.CTkFrame(self.shell, fg_color=T.LINE, width=1, corner_radius=0).pack(side="left", fill="y")
        brand = ctk.CTkFrame(sb, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 18))
        try:
            img = ctk.CTkImage(Image.open(resource_path("assets", "icon.png")), size=(34, 34))
            ctk.CTkLabel(brand, image=img, text="").pack(side="left", padx=(0, 10))
        except Exception:
            pass
        ctk.CTkLabel(brand, text=APP_NAME, font=self.F(20, "bold"), text_color=T.INK).pack(side="left")
        ctk.CTkLabel(sb, text=t("projects"), font=self.F(11), text_color=T.INK3).pack(anchor="w", padx=20, pady=(0, 4))
        self.proj_list = ctk.CTkScrollableFrame(sb, fg_color="transparent", corner_radius=0, scrollbar_button_color=T.CANVAS,
                                                scrollbar_button_hover_color=T.LINE_STRONG)
        self.proj_list.pack(fill="both", expand=True, padx=4)
        bottom = ctk.CTkFrame(sb, fg_color="transparent")
        bottom.pack(fill="x", padx=12, pady=(6, 14), side="bottom")
        self.new_btn = T.ghost_button(bottom, t("new_project"), self.new_menu, self.F(13), img="plus", anchor="w")
        self.new_btn.pack(fill="x")
        ctk.CTkFrame(bottom, fg_color=T.LINE, height=1).pack(fill="x", pady=10)
        prefs = ctk.CTkFrame(bottom, fg_color="transparent")
        prefs.pack(fill="x")
        ctk.CTkLabel(prefs, text="", image=T.icon("globe", size=16)).pack(side="left", padx=(8, 6))
        self._segmented(prefs, [LANG_LABEL[x] for x in i18n.LANGS], self._on_lang, LANG_LABEL[i18n.get_lang()], 96).pack(side="left")
        dark = T.MODE == "dark"
        self._icon_btn(prefs, "sun" if dark else "moon", "theme_light" if dark else "theme_dark", self._toggle_theme).pack(side="right")
        ver = ctk.CTkFrame(bottom, fg_color="transparent")
        ver.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(ver, text="v%s" % __version__, font=self.F(10), text_color=T.INK3).pack(side="left", padx=10)
        if portable_dir():
            ctk.CTkLabel(ver, text=" " + t("portable"), image=T.icon("usb", "-a", 14), compound="left",
                         font=self.F(10), text_color=T.ACCENT_INK).pack(side="left")

    def refresh_sidebar(self):
        for w in self.proj_list.winfo_children():
            w.destroy()
        for p in self.store.projects:
            on = p["id"] == self.store.active
            b = ctk.CTkButton(self.proj_list, text=p["name"], anchor="w", height=36, corner_radius=T.R_SM,
                              font=self.F(13, "bold" if on else "normal"),
                              fg_color=T.ACCENT_SOFT if on else "transparent",
                              text_color=T.ACCENT_INK if on else T.INK2, hover_color=T.ACCENT_SOFT if on else T.GHOST_H,
                              command=lambda pid=p["id"]: self.select_project(pid))
            b.pack(fill="x", pady=1)

    def _on_lang(self, label):
        lang = next(k for k, v in LANG_LABEL.items() if v == label)
        if lang == i18n.get_lang():
            return
        i18n.set_lang(lang)
        self.settings["lang"] = lang
        save_settings(self.settings)
        self._rebuild()

    def _toggle_theme(self):
        T.apply_mode("light" if T.MODE == "dark" else "dark")
        self.settings["mode"] = T.MODE
        save_settings(self.settings)
        self._rebuild()

    # ------------------------------------------------------------ พื้นที่หลัก
    def _build_main(self):
        main = ctk.CTkFrame(self.shell, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(3, weight=1)

        top = ctk.CTkFrame(main, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 0))
        top.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(top, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        self.title_lbl = ctk.CTkLabel(left, text="", font=self.F(22, "bold"), text_color=T.INK)
        self.title_lbl.pack(side="left")
        self._icon_btn(left, "edit", "edit_project", self.edit_project).pack(side="left", padx=(8, 0))
        self._icon_btn(left, "more", "more", self.project_menu).pack(side="left")
        right = ctk.CTkFrame(top, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")
        self.exp_btn = T.outline_button(right, t("export_plan") + "  ▾", self.export_menu, self.F(13, "bold"), img="print")
        self.exp_btn.pack(side="left", padx=(0, 10))
        self.gen_btn = T.solid_button(right, t("generate_cmms"), self.generate, self.F(13, "bold"), img="sheet")
        self.gen_btn.pack(side="left")
        T.Tooltip(self.gen_btn, lambda: t("generate_tip", year=self.year), self.F.tk(9))

        self._build_tabs(main)

        self.notice = ctk.CTkFrame(main, fg_color=T.ACCENT_SOFT, corner_radius=T.R_MD)
        self.notice.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 8))
        self.notice_lbl = ctk.CTkLabel(self.notice, text="", font=self.F(12), text_color=T.ACCENT_INK, anchor="w", justify="left")
        self.notice_lbl.pack(side="left", padx=14, pady=8)
        self.notice_btns = ctk.CTkFrame(self.notice, fg_color="transparent")
        self.notice_btns.pack(side="right", padx=8)
        self.notice.grid_remove()

        self.pages = ctk.CTkFrame(main, fg_color="transparent")
        self.pages.grid(row=3, column=0, sticky="nsew", padx=24, pady=(0, 0))
        self.pages.grid_columnconfigure(0, weight=1)
        self.pages.grid_rowconfigure(0, weight=1)
        self.page = {k: ctk.CTkFrame(self.pages, fg_color="transparent") for k in ("plan", "holidays", "history")}
        self._build_plan(self.page["plan"])
        self._build_holidays(self.page["holidays"])
        self._build_history(self.page["history"])
        for f in self.page.values():                   # ซ้อนทุกหน้าไว้ช่องเดียวกัน สลับด้วย tkraise (ไม่ต้องจัดวางใหม่ทุกครั้ง)
            f.grid(row=0, column=0, sticky="nsew")

        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.grid(row=4, column=0, sticky="ew", padx=24, pady=(6, 10))
        ctk.CTkLabel(foot, text=t("save_to"), font=self.F(11), text_color=T.INK3).pack(side="left")
        self.out_btn = ctk.CTkButton(foot, text="", image=T.icon("folder", size=16), compound="left", height=28,
                                     font=self.F(11), fg_color="transparent", hover_color=T.GHOST_H, text_color=T.INK2,
                                     corner_radius=T.R_SM, command=lambda: open_path(self._ensure_out()))
        self.out_btn.pack(side="left", padx=(4, 0))
        T.Tooltip(self.out_btn, lambda: t("open_folder"), self.F.tk(9))
        T.ghost_button(foot, t("change"), self.pick_out, self.F(11), 60).pack(side="left", padx=2)
        self.status = ctk.CTkLabel(foot, text="", font=self.F(11), text_color=T.INK3)
        self.status.pack(side="right")
        self.show_tab(self.tab)

    # ------------------------------------------------------------ แท็บ
    def _build_tabs(self, main):
        bar = ctk.CTkFrame(main, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=24, pady=(10, 12))
        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x")
        self.tab_w = {}
        for key in ("plan", "holidays", "history"):
            box = ctk.CTkFrame(row, fg_color="transparent")
            box.pack(side="left", padx=(0, 22))
            b = ctk.CTkButton(box, text=t("tab_" + key), height=30, width=0, fg_color="transparent", hover_color=T.CANVAS,
                              font=self.F(14, "bold"), text_color=T.INK3, corner_radius=0,
                              command=lambda k=key: self.show_tab(k))
            b.pack(side="left")
            badge = None
            if key == "holidays":
                badge = ctk.CTkLabel(box, text="", font=self.F(10, "bold"), text_color=T.INK2, fg_color=T.INSET,
                                     corner_radius=9, height=18, width=26)
                badge.pack(side="left", padx=(2, 0))
            line = ctk.CTkFrame(box, fg_color="transparent", height=2, corner_radius=0)
            line.place(relx=0, rely=1.0, relwidth=1, anchor="sw")
            self.tab_w[key] = (b, line, badge)
        ctk.CTkFrame(bar, fg_color=T.LINE, height=1, corner_radius=0).pack(fill="x")

    def show_tab(self, key):
        self.tab = key
        for k, (b, line, _) in self.tab_w.items():
            on = k == key
            b.configure(text_color=T.ACCENT_INK if on else T.INK3)
            line.configure(fg_color=T.ACCENT if on else "transparent")
        self.page[key].tkraise()
        if key == "history":
            self.refresh_history()

    # ------------------------------------------------------------ หน้าแผน PM
    def _build_plan(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        bar = ctk.CTkFrame(page, fg_color="transparent")
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        self.phase_seg_box = ctk.CTkFrame(bar, fg_color="transparent")
        self.phase_seg_box.pack(side="left")
        per = ctk.CTkFrame(bar, fg_color=T.INSET, corner_radius=T.R_MD, height=T.H)
        per.pack(side="left", padx=(12, 0))
        nav = dict(width=30, height=30, corner_radius=T.R_SM, font=self.F(15), fg_color="transparent",
                   hover_color=T.LINE, text_color=T.INK2)
        ctk.CTkButton(per, text="‹", command=lambda: self.step_period(-1), **nav).pack(side="left", padx=(3, 1), pady=3)
        self.per_btn = ctk.CTkButton(per, text="", width=168, height=30, corner_radius=T.R_SM, font=self.F(13, "bold"),
                                     fg_color=T.SURFACE, hover_color=T.SURFACE2 if T.MODE == "light" else T.GHOST_H,
                                     text_color=T.INK, command=self.open_period)
        self.per_btn.pack(side="left", pady=3)
        ctk.CTkButton(per, text="›", command=lambda: self.step_period(1), **nav).pack(side="left", padx=(1, 3), pady=3)
        src = ctk.CTkFrame(bar, fg_color="transparent")
        src.pack(side="right")
        self.src_lbl = ctk.CTkLabel(src, text="", font=self.F(12, "bold"), text_color=T.INK2)
        self.src_lbl.pack(side="left")
        T.Tooltip(self.src_lbl, self._source_path, self.F.tk(9))
        ctk.CTkButton(src, text=t("change").rstrip("…."), width=0, height=28, fg_color="transparent", hover_color=T.GHOST_H,
                      text_color=T.ACCENT_INK, font=self.F(12), corner_radius=T.R_SM, command=self.pick_phase_master
                      ).pack(side="left", padx=(4, 0))

        gc = T.card(page)
        gc.grid(row=1, column=0, sticky="nsew")
        gc.grid_columnconfigure(0, weight=1)
        gc.grid_rowconfigure(0, weight=1)
        self.grid_view = PlanGrid(gc, self.F, self._on_day)
        self.grid_view.grid(row=0, column=0, sticky="new", padx=2, pady=(2, 0))
        self.plan_empty = ctk.CTkLabel(gc, text="", font=self.F(12), text_color=T.INK3, fg_color=T.SURFACE)
        ctk.CTkFrame(gc, fg_color=T.LINE, height=1, corner_radius=0).grid(row=1, column=0, sticky="ew", padx=1)
        leg = self.legend = ctk.CTkFrame(gc, fg_color="transparent")
        leg.grid(row=2, column=0, sticky="w", padx=14, pady=10)
        for lab, key in (("W", "lv_W"), ("M", "lv_M"), ("M3", "lv_M3"), ("Y", "lv_Y")):
            bg, fg = T.chip_colors(lab)
            ctk.CTkLabel(leg, text=lab, width=32, height=22, corner_radius=T.R_SM, fg_color=bg, text_color=fg,
                         font=self.F(11, "bold")).pack(side="left")
            ctk.CTkLabel(leg, text=t(key), font=self.F(11), text_color=T.INK2).pack(side="left", padx=(6, 14))
        for txt, bg, fg, key in (("21", T.WARN_HEAD, T.WARN, "legend_shift"), ("14", T.ACCENT_SOFT, T.ACCENT_INK, "legend_manual"),
                                 ("15", T.EMPTY, T.INK4, "legend_skip")):
            ctk.CTkLabel(leg, text=txt, width=30, height=22, corner_radius=T.R_SM, fg_color=bg, text_color=fg,
                         font=self.F(11, "bold")).pack(side="left")
            ctk.CTkLabel(leg, text=t(key), font=self.F(11), text_color=T.INK2).pack(side="left", padx=(6, 14))

        side = T.card(page, width=300)
        side.grid(row=1, column=1, sticky="ns", padx=(14, 0))
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(side, text=t("changes_title"), font=self.F(14, "bold"), text_color=T.INK, anchor="w"
                     ).grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        self.side_list = ctk.CTkScrollableFrame(side, fg_color="transparent", corner_radius=0, scrollbar_button_color=T.SURFACE,
                                                scrollbar_button_hover_color=T.LINE_STRONG)
        self.side_list.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(0, 10))
        self.side_list.grid_columnconfigure(0, weight=1)

    def _phase_seg(self):
        for w in self.phase_seg_box.winfo_children():
            w.destroy()
        phases = self._sources()
        if daily.is_daily(self.project):
            labels = {"report": t("src_report"), "cmms": t("src_cmms")}
        else:
            labels = {ph: "%s · %s" % (ph, i18n.weekday(c["weekday"], short=len(phases) > 2)) for ph, c in phases.items()}
        if self.phase not in phases:
            self.phase = next(iter(phases))
        seg = ctk.CTkSegmentedButton(self.phase_seg_box, values=list(labels.values()), height=T.H, font=self.F(13),
                                     selected_color=T.SURFACE, selected_hover_color=T.SURFACE, unselected_color=T.INSET,
                                     unselected_hover_color=T.LINE, text_color=T.INK, fg_color=T.INSET, corner_radius=T.R_MD,
                                     command=lambda v: self.set_phase(next(p for p, l in labels.items() if l == v)))
        seg.set(labels[self.phase])
        seg.pack(side="left")

    def _source_path(self):
        p = self.project
        if not p:
            return ""
        if daily.is_daily(p):
            return p.get("report_name" if self.phase == "report" else "cmms_name") or ""
        return projects.master_for(p, self.phase)

    def _sources(self):
        """แถบเลือกด้านบนหน้าแผน: Phase (แบบ DLT) หรือ แผนส่งลูกค้า / CMMS (แผนรายวัน)"""
        if daily.is_daily(self.project):
            return {k: {} for k in daily.SOURCES}
        return self.project["phases"]

    def set_phase(self, ph):
        self.phase = ph
        self.render_plan()

    def period_text(self):
        if self.plan_month is None:
            return t("year_whole", y=self.year)
        return "%s %d" % (i18n.month_name(self.plan_month), self.year)

    def step_period(self, d):
        if self.plan_month is None:
            self.step_year(d)
            return
        m = self.plan_month + d
        if 1 <= m <= 12:
            self.plan_month = m
            self.render_plan()
        else:
            self.plan_month = 1 if m > 12 else 12
            self.step_year(d)

    def open_period(self):
        b = self.per_btn
        PeriodPicker(self, self.F, b.winfo_rootx() - 34, b.winfo_rooty() + b.winfo_height() + 8, self.year, self.plan_month,
                     self._pick_period)

    def _pick_period(self, year, month):
        self.plan_month = month
        if year != self.year:
            self.set_year(year)
        else:
            self.render_plan()

    def pick_phase_master(self):
        if daily.is_daily(self.project):
            self.edit_project()
            return
        path = filedialog.askopenfilename(title=t("pick_master", ph=self.phase), filetypes=[("Excel", "*.xlsx *.xlsm")])
        if not path:
            return
        try:
            planner.read_master(path, self.project.get("layout"))
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        projects.set_phase_master(self.project, self.phase, path)
        self.store.upsert(self.project)
        self.select_project(self.project["id"])

    def render_plan(self):
        if not self.project:
            return
        p = self.project
        srcs = self._sources()
        if self.phase not in srcs:
            self.phase = next(iter(srcs))
        self.plan = plan_model.build(p, self.year, self._closed(), self.phase)
        self.per_btn.configure(text=self.period_text() + "  ▾")
        if daily.is_daily(p):
            name = p.get("report_name" if self.phase == "report" else "cmms_name") or ""
            self.legend.grid_remove()
        else:
            name = Path(projects.master_for(p, self.phase)).name
            self.legend.grid()
        self.src_lbl.configure(text=self._short(name, 44))
        self.grid_view.set_plan(self.plan, self.plan_month)
        if not self.plan.rows:
            self.plan_empty.configure(text=self.plan.error if daily.is_daily(p) and self.plan.error else t("plan_empty"))
            self.plan_empty.place(relx=0.5, rely=0.45, anchor="center")
        else:
            self.plan_empty.place_forget()
        self._render_side()
        if getattr(self, "tab", "") == "holidays":
            self._fill_pm_effect()

    def _render_side(self):
        for w in self.side_list.winfo_children():
            w.destroy()
        items = [c for c in self.plan.changes if self.plan_month is None or c.month == self.plan_month]
        if not items:
            ctk.CTkLabel(self.side_list, text=t("changes_none"), font=self.F(12), text_color=T.INK3).grid(row=0, column=0, pady=24)
            return
        for i, c in enumerate(items):
            edge = {"shift": T.CHIP_Y, "manual": T.ACCENT}.get(c.kind, T.INK4)
            box = ctk.CTkFrame(self.side_list, fg_color=T.SURFACE, corner_radius=T.R_MD, border_width=1, border_color=T.LINE)
            box.grid(row=i, column=0, sticky="ew", pady=(0, 8))
            box.grid_columnconfigure(1, weight=1)
            ctk.CTkFrame(box, fg_color=edge, width=3, height=1, corner_radius=0).grid(row=0, column=0, rowspan=2, sticky="ns",
                                                                                     padx=(1, 0), pady=6)
            top = ctk.CTkFrame(box, fg_color="transparent", height=1)
            top.grid(row=0, column=1, sticky="ew", padx=(10, 10), pady=(8, 0))
            old = "%s %d %s" % (i18n.weekday(c.old.weekday(), True), c.old.day, i18n.month_short(c.old.month))
            tk.Label(top, text=old, font=self.F.tk(10) + ("overstrike",), fg=T.INK3, bg=T.SURFACE).pack(side="left")
            if c.new:
                ctk.CTkLabel(top, text="→  %s %d %s" % (i18n.weekday(c.new.weekday(), True), c.new.day, i18n.month_short(c.new.month)),
                             font=self.F(12, "bold"), text_color=T.WARN if c.kind == "shift" else T.ACCENT_INK).pack(side="left", padx=(8, 0))
            else:
                ctk.CTkLabel(top, text=t("off_day_lbl" if self.plan.kind == "daily" else "skip_week_lbl"), font=self.F(12),
                             text_color=T.INK2).pack(side="left", padx=(8, 0))
            if c.kind in ("manual", "mskip"):
                ctk.CTkLabel(top, text=" %s " % t("tag_manual"), font=self.F(10, "bold"), text_color=T.ACCENT_INK,
                             fg_color=T.ACCENT_SOFT, corner_radius=T.R_SM, height=18).pack(side="left", padx=(6, 0))
            why = plan_model.reason(c)
            if why:
                short = why if len(why) <= 34 else why[:33] + "…"
                lb = ctk.CTkLabel(box, text=short, font=self.F(11), text_color=T.INK3, anchor="w")
                lb.grid(row=1, column=1, sticky="ew", padx=10, pady=(0, 8))
                if short != why:
                    T.Tooltip(lb, why, self.F.tk(9))
            else:
                ctk.CTkFrame(box, fg_color="transparent", height=6, width=1).grid(row=1, column=1)
            ci = self.plan.cols.index(c)
            for w in [box, top] + list(top.winfo_children()) + list(box.winfo_children()):
                w.bind("<Button-1>", lambda e, ci=ci, b=box: self._edit_from_side(ci, b), add="+")
                try:
                    w.configure(cursor="hand2")
                except Exception:
                    pass

    def _edit_from_side(self, ci, box):
        self.grid_view.see(ci)
        self._open_day(ci, box.winfo_rootx() - 330, box.winfo_rooty())

    # ------------------------------------------------------------ ย้าย/ข้ามวัน PM เอง
    def _on_day(self, ci, x, y):
        ax, ay = self.grid_view.header_anchor(ci)
        self._open_day(ci, ax - 160, ay + 6)

    def _open_day(self, ci, x, y):
        if self.plan.kind == "daily":                 # แผนรายวัน: วันทำงานคำนวณจากวันหยุด ไม่มีการย้ายวันเอง
            return
        col = self.plan.cols[ci]
        taken = {c.new for c in self.plan.cols if c.month == col.month and c.new and c is not col}
        ov = projects.overrides_for(self.project, self.year).get(self.phase, {})
        note = projects.notes_for(self.project, self.year).get(self.phase, {}).get(col.old.isoformat(), "")
        DayEditor(self, self.F, x, y, self.phase, col, self._closed(), taken, col.old.isoformat() in ov, note,
                  lambda value, note, c=col: self._save_day(c, value, note))

    def _save_day(self, col, value, note):
        p, ph, year = self.project, self.phase, self.year
        before = (copy.deepcopy(p.get("overrides")), copy.deepcopy(p.get("notes")))
        if isinstance(value, dt.date) and value == col.old:
            value = None                               # ย้ายกลับวันประจำเดิม = ไม่ต้องจำ
        if value != "keep":
            projects.set_override(p, year, ph, col.old, value)
        if value is not None:
            projects.set_note(p, year, ph, col.old, note)
        self.store.upsert(p)
        self.render_plan()

        def undo():
            p["overrides"], p["notes"] = before
            self.store.upsert(p)
            self.render_plan()
        if value is None:
            msg = t("day_restored", day=self._day(col.old))
        elif value == "skip":
            msg = t("day_skipped", day=self._day(col.old))
        elif value == "keep":
            msg = t("note_saved")
        else:
            msg = t("day_moved", old=self._day(col.old), new=self._day(value))
        self.offer_undo(lambda: msg, undo)

    def _day(self, d):
        return "%s %d %s" % (i18n.weekday(d.weekday(), True), d.day, i18n.month_short(d.month))

    def clear_moves(self):
        p, year = self.project, self.year
        ov = copy.deepcopy(projects.overrides_for(p, year))
        notes = copy.deepcopy(projects.notes_for(p, year))
        n = sum(len(v) for v in ov.values())
        if not n:
            return
        p.setdefault("overrides", {}).pop(str(year), None)
        p.setdefault("notes", {}).pop(str(year), None)
        self.store.upsert(p)
        self.render_plan()

        def undo():
            p.setdefault("overrides", {})[str(year)] = ov
            if notes:
                p.setdefault("notes", {})[str(year)] = notes
            self.store.upsert(p)
            self.render_plan()
        self.offer_undo(lambda: t("cleared_moves", n=n), undo)

    # ------------------------------------------------------------ หน้าประวัติ
    def _build_history(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        self.hist_box = ctk.CTkScrollableFrame(page, fg_color=T.SURFACE, corner_radius=T.R_LG, border_width=1, border_color=T.LINE,
                                               scrollbar_button_color=T.SURFACE, scrollbar_button_hover_color=T.LINE_STRONG)
        self.hist_box.grid(row=0, column=0, sticky="nsew")

    def refresh_history(self):
        box = self.hist_box
        for w in box.winfo_children():
            w.destroy()
        hist = (self.project or {}).get("history") or []
        if not hist:
            ctk.CTkLabel(box, text=t("history_empty"), font=self.F(12), text_color=T.INK3).pack(pady=40)
        for i, h in enumerate(hist):
            if i:
                ctk.CTkFrame(box, fg_color=T.LINE, height=1).pack(fill="x", padx=10)
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=8)
            txt = ctk.CTkFrame(row, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(txt, text=t("history_row", year=h["year"], files=h["files"], rows="{:,}".format(h["rows"])),
                         font=self.F(13, "bold"), text_color=T.INK, anchor="w").pack(anchor="w")
            exists = Path(h.get("out", "")).exists()
            ctk.CTkLabel(txt, text="%s · %s" % (fmt_when(h["at"]), self._short(h.get("out", ""), 64) if exists else t("missing")),
                         font=self.F(11), text_color=T.INK3 if exists else T.WARN, anchor="w").pack(anchor="w")
            if exists:
                T.ghost_button(row, t("open_check"), lambda c=h.get("check"): open_path(c), self.F(11), img="check").pack(side="right")
                T.ghost_button(row, t("open_folder"), lambda o=h["out"]: open_path(o), self.F(11), img="folder").pack(side="right")

    def _build_holidays(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        c = T.card(page)
        c.grid(row=0, column=0, sticky="nsew")
        c.grid_columnconfigure(0, weight=1)
        c.grid_rowconfigure(2, weight=1)
        self.h_card = c
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        self.h_title = ctk.CTkLabel(head, text="", font=self.F(15, "bold"), text_color=T.INK)
        self.h_title.pack(side="left")
        self.count_lbl = ctk.CTkLabel(head, text="", font=self.F(12), text_color=T.INK3)
        self.count_lbl.pack(side="left", padx=10)
        self._icon_btn(head, "more", "more", self.holiday_menu).pack(side="right")
        T.ghost_button(head, t("add"), self.add_row, self.F(12), img="plus").pack(side="right")
        T.soft_button(head, t("attach_pdf"), self.import_pdf, self.F(12, "bold"), img="pdf").pack(side="right", padx=6)
        self.banner = ctk.CTkFrame(c, fg_color=T.INSET, corner_radius=T.R_SM)
        self.banner.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 6))
        self.banner_lbl = ctk.CTkLabel(self.banner, text="", font=self.F(11), text_color=T.INK2, anchor="w", justify="left",
                                       wraplength=900, compound="left")
        self.banner_lbl.pack(fill="x", padx=10, pady=6)
        wrap = ctk.CTkFrame(c, fg_color="transparent")
        wrap.grid(row=2, column=0, sticky="nsew", padx=(10, 6), pady=(0, 12))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        cols = ("use", "date", "dow", "name", "pm", "src", "note")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="T.Treeview", selectmode="extended")
        for col, key, w, a in (("use", "col_use", 50, "center"), ("date", "col_date", 74, "center"), ("dow", "col_dow", 96, "w"),
                               ("name", "col_name", 300, "w"), ("pm", "col_pm", 220, "w"), ("src", "col_src", 90, "center"),
                               ("note", "col_note", 140, "w")):
            self.tree.heading(col, text=t(key), anchor="center")
            self.tree.column(col, width=w, minwidth=w if col in ("use", "date", "src", "dow") else 90, anchor=a,
                             stretch=col in ("name", "note", "pm"))
        sbar = ctk.CTkScrollbar(wrap, command=self.tree.yview, width=10)
        self.tree.configure(yscrollcommand=sbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.empty_lbl = ctk.CTkLabel(wrap, text="", font=self.F(12), text_color=T.INK3, fg_color=T.SURFACE)
        self.tree.tag_configure("off", foreground=T.INK4)
        self.tree.tag_configure("warn", background=T.WARN_BG, foreground=T.INK)
        self.tree.bind("<Button-1>", self._tree_click)
        self.tree.bind("<Double-1>", self._tree_dbl)
        self.tree.bind("<Button-3>", self._tree_menu)
        self.tree.bind("<space>", lambda e: (self.toggle_rows(), "break")[1])
        self.tree.bind("<Return>", lambda e: self._edit_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_rows())
        if self.dnd:
            for w in (c, self.tree, self.banner, self.banner_lbl):
                try:
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<DropEnter>>", self._drag_enter)
                    w.dnd_bind("<<DropLeave>>", self._drag_leave)
                    w.dnd_bind("<<Drop>>", self._drop)
                except Exception:
                    pass

    # ------------------------------------------------------------ โครงการ
    def select_project(self, pid, keep_notice=False, check_stale=True):
        self.store.active = pid
        self.store.save()
        self.project = p = self.store.get()
        self.refresh_sidebar()
        self.title_lbl.configure(text=p["name"])
        self._phase_seg()
        self.out_dir = p.get("out") or str(default_out_root() / projects.safe_name(p["name"]))
        self.out_btn.configure(text=self._short(self.out_dir))
        self.master_err = self._master_error(p)
        if not keep_notice:
            self.hide_notice()
        if self.master_err:
            self.show_notice(lambda: "⚠ %s" % self.master_err, kind="warn", buttons=[("edit_project", self.edit_project, "edit")])
        elif check_stale:
            self.check_stale()
        self.render_plan()
        if self.tab == "history":
            self.refresh_history()

    def _master_error(self, p):
        """ตรวจว่าเปิดแผนหลักของทุก Phase ได้ไหม จำผลไว้จนกว่าไฟล์หรือรูปแบบจะเปลี่ยน (เปิด Excel ทุกครั้งทำให้ช้า)"""
        if daily.is_daily(p):
            return daily.check(p)
        paths = sorted(set(projects.masters_of(p).values()))
        try:
            key = tuple((x, os.stat(x).st_mtime_ns, os.stat(x).st_size) if x else ("",) for x in paths) + (
                repr(p.get("layout")), repr(p.get("phases")), i18n.get_lang())
        except OSError:
            key = None
        cache = getattr(self, "_master_cache", None)
        if key and cache and cache[0] == key:
            return cache[1]
        err = ""
        for ph in p.get("phases", {}):
            path = projects.master_for(p, ph)
            try:
                rules = planner.read_master(path, p.get("layout"))
            except Exception as e:
                err = ("%s: %s" % (ph, e)) if path else t("no_master")
                break
            miss = sorted({wi.upper() for _, wi in p["phases"][ph].get("equipment", [])} - set(rules))
            if miss:
                err = t("p_missing_rows", ph=ph, wi=", ".join(miss), file=Path(path).name)
                break
        self._master_cache = (key, err)
        return err

    def check_stale(self):
        """เตือนเมื่อแผนหลัก (หรือวันหยุด/วัน PM) เปลี่ยนหลังการสร้างไฟล์ครั้งล่าสุดของปีนี้"""
        rec, why = projects.staleness(self.project, self.year, self._closed())
        if not why:
            return
        when, year = rec["at"], self.year
        key = "stale_master" if why == "master" else "stale_inputs"
        self.show_notice(lambda: t(key, year=year, when=fmt_when(when)), kind="warn" if why == "master" else "ok",
                         buttons=[("regenerate", self.generate, "sheet")])

    def edit_project(self):
        if daily.is_daily(self.project):
            DailySetup(self, self.project, self._save_project)
        else:
            ProjectEditor(self, self.project, self._save_project)

    def _save_project(self, p):
        self.store.upsert(p)
        self.select_project(p["id"])

    def _popup(self, items, x=None, y=None):
        m = tk.Menu(self, tearoff=0, font=self.F.tk(10), bg=T.SURFACE, fg=T.INK, activebackground=T.ACCENT_SOFT,
                    activeforeground=T.INK, disabledforeground=T.INK4, selectcolor=T.INK, bd=1, relief="solid")
        for it in items:
            if it is None:
                m.add_separator()
            elif it[0] == "check":
                m.add_checkbutton(label=it[1], variable=it[2], command=it[3])
            elif it[0] == "label":
                m.add_command(label=it[1], state="disabled")
            else:
                label, cmd, *rest = it
                m.add_command(label=label, command=cmd, state=rest[0] if rest else "normal")
        m.tk_popup(self.winfo_pointerx() if x is None else x, self.winfo_pointery() if y is None else y)

    def new_menu(self):
        b = self.new_btn
        self._popup([(t("new_blank"), self.new_blank), (t("new_daily"), self.new_daily), (t("new_copy"), self.duplicate_project), None,
                     (t("new_import"), self.import_project)], b.winfo_rootx(), b.winfo_rooty() - 120)

    def new_daily(self):
        DailySetup(self, None, self._save_project)

    def new_blank(self):
        ProjectEditor(self, projects.blank_project(), self._save_project)

    def duplicate_project(self):
        dup = self.store.duplicate(self.project["id"])
        (DailySetup if daily.is_daily(dup) else ProjectEditor)(self, dup, self._save_project)

    def project_menu(self):
        has_moves = bool(projects.overrides_for(self.project, self.year))
        self._popup([(t("edit_project"), self.edit_project), (t("clear_moves"), self.clear_moves, "normal" if has_moves else "disabled"),
                     None, (t("export"), self.export_project), None, (t("delete_project"), self.delete_project)])

    def export_project(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile=projects.safe_name(self.project["name"]) + ".json",
                                            filetypes=[(t("ft_project"), "*.json")])
        if path:
            self.store.export_project(self.project["id"], path)
            self.show_notice(lambda: t("exported", path=path))

    def import_project(self):
        path = filedialog.askopenfilename(filetypes=[(t("ft_project"), "*.json")])
        if not path:
            return
        try:
            p = self.store.import_project(path)
        except Exception as e:
            messagebox.showerror(APP_NAME, t("import_fail", e=e))
            return
        self._save_project(p)

    def delete_project(self):
        if len(self.store.projects) <= 1:
            messagebox.showinfo(APP_NAME, t("keep_one"))
            return
        if messagebox.askyesno(APP_NAME, t("confirm_delete", name=self.project["name"])):
            self.store.delete(self.project["id"])
            self.select_project(self.store.active)

    # ------------------------------------------------------------ ปี / วันหยุด
    def _short(self, path, n=58):
        return path if len(path) <= n else "…" + path[-(n - 1):]

    def _closed(self):
        return {d: r.name for d, r in self.rows.items() if r.enabled}

    def step_year(self, d):
        self.set_year((self.year or dt.date.today().year) + d)

    def set_year(self, y, initial=False):
        self.year = y
        self.rows = {}
        self.last_text = ""
        saved = holidays_store.load_year(y)
        if saved:
            for r in saved:
                self.rows[r["date"]] = HolidayRow(r["date"], r["name"], r["source"], r["enabled"], r.get("note", ""))
            self._banner = (lambda: t("b_saved"), False)
        else:
            for d, n in library_holidays(y):
                self.rows[d] = HolidayRow(d, n, "ไลบรารี")
            ok = library_available()
            self._banner = (lambda: t("b_library") if ok else "⚠ " + t("b_nolib"), not ok)
        self._apply_year_ui()
        if not initial:
            self.hide_notice()
            if self.master_err:
                self.show_notice(lambda: "⚠ %s" % self.master_err, kind="warn", buttons=[("edit_project", self.edit_project, "edit")])
            else:
                self.check_stale()
            self.refresh_table()

    def _apply_year_ui(self):
        y = self.year
        self.h_title.configure(text=t("holidays_of", year=y))
        self.set_banner(*self._banner)

    def _persist(self):
        holidays_store.save_year(self.year, [self.rows[d] for d in sorted(self.rows)])

    def set_banner(self, text_fn, warn=False):
        self._banner = (text_fn, warn)
        self.banner.configure(fg_color=T.WARN_BG if warn else T.INSET)
        self.banner_lbl.configure(text=text_fn(), text_color=T.WARN if warn else T.INK2, image=None)

    def refresh_table(self):
        sel = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        on = shown = 0
        for d in sorted(self.rows):
            r = self.rows[d]
            on += r.enabled
            if self.hide_weekend.get() and d.weekday() >= 5:
                continue
            shown += 1
            tags = ["off"] if not r.enabled else (["warn"] if r.note.startswith("⚠") else [])
            self.tree.insert("", "end", iid=d.isoformat(), tags=tags, values=(
                "☑" if r.enabled else "☐", d.strftime("%d/%m"), i18n.weekday(d.weekday()), display_name(d, r.name), "",
                t(SRC_KEY.get(r.source, r.source)), r.note))
        keep = [i for i in sel if self.tree.exists(i)]
        if keep:
            self.tree.selection_set(keep)
        if shown:
            self.empty_lbl.place_forget()
        else:
            self.empty_lbl.configure(text=t("empty"))
            self.empty_lbl.place(relx=0.5, rely=0.4, anchor="center")
        self.count_lbl.configure(text=t("n_days", n=on))
        self.tab_w["holidays"][2].configure(text=str(on))
        self.render_plan()
        self._fill_pm_effect()

    def _fill_pm_effect(self):
        """คอลัมน์ 'ผลต่อวัน PM' ของตารางวันหยุด: วันหยุดนี้ทำให้วัน PM ของ Phase ไหนเลื่อน/ข้าม"""
        p = self.project
        if not p:
            return
        if daily.is_daily(p):
            for iid in self.tree.get_children():
                d = dt.date.fromisoformat(iid)
                on = iid in {x.isoformat() for x in self._closed()}
                self.tree.set(iid, "pm", t("pm_daily_shift") if on and d.weekday() < 5 else "")
            return
        data = planner.preview(self.year, p["phases"], self._closed(), p.get("skip_songkran", True), p.get("skip_year_end", True),
                               projects.overrides_for(p, self.year), projects.notes_for(p, self.year))
        hit = {}
        for ph in p["phases"]:
            for m in range(1, 13):
                for old, new, kind, _ in data[ph][m]:
                    if old in self.rows and kind != "ok":
                        txt = ("%s → %s" % (ph, self._day(new))) if new else ("%s %s" % (ph, t("g_skip")))
                        hit.setdefault(old.isoformat(), []).append(txt)
        for iid in self.tree.get_children():
            self.tree.set(iid, "pm", "  ·  ".join(hit.get(iid, [])))

    # ------------------------------------------------------------ ตารางวันหยุด
    def _row(self, iid):
        return self.rows[dt.date.fromisoformat(iid)]

    def _tree_click(self, ev):
        if self.tree.identify_region(ev.x, ev.y) != "cell" or self.tree.identify_column(ev.x) != "#1":
            return
        iid = self.tree.identify_row(ev.y)
        if iid:
            r = self._row(iid)
            r.enabled = not r.enabled
            self._persist()
            self.refresh_table()
            return "break"

    def _tree_dbl(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid and self.tree.identify_column(ev.x) != "#1":
            self.edit_row(self._row(iid))

    def _edit_selected(self):
        sel = self.tree.selection()
        if sel:
            self.edit_row(self._row(sel[0]))

    def _tree_menu(self, ev):
        iid = self.tree.identify_row(ev.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        self._popup([(t("toggle_row"), self.toggle_rows), (t("edit_row"), self._edit_selected), None,
                     (t("delete_rows"), self.delete_rows)])

    def toggle_rows(self):
        sel = self.tree.selection()
        if not sel:
            return
        turn_on = not all(self._row(i).enabled for i in sel)
        for i in sel:
            self._row(i).enabled = turn_on
        self._persist()
        self.refresh_table()

    def holiday_menu(self):
        has_moves = bool(projects.overrides_for(self.project, self.year))
        self._popup([("check", t("hide_weekend"), self.hide_weekend, self.refresh_table), None,
                     (t("fill_lib"), self.reload_library),
                     (t("show_text"), self.show_text, "normal" if self.last_text else "disabled"), None,
                     (t("delete_rows"), self.delete_rows, "normal" if self.tree.selection() else "disabled"),
                     (t("clear_moves"), self.clear_moves, "normal" if has_moves else "disabled"),
                     (t("reset_year"), self.reset_year)])

    def reload_library(self):
        added = 0
        for d, n in library_holidays(self.year):
            if d not in self.rows:
                self.rows[d] = HolidayRow(d, n, "ไลบรารี")
                added += 1
        self._persist()
        self.refresh_table()
        self.set_banner(lambda: t("b_filled", n=added) if added else t("b_nofill"))

    def _snapshot(self):
        return {d: replace(r) for d, r in self.rows.items()}, self._banner, self.last_text

    def _restore(self, snap, year):
        def undo():
            if self.year != year:
                self.set_year(year)
            rows, banner, text = snap
            self.rows = {d: replace(r) for d, r in rows.items()}
            self.last_text = text
            self._persist()
            self.set_banner(*banner)
            self.refresh_table()
        return undo

    def reset_year(self):
        snap, year = self._snapshot(), self.year
        holidays_store.clear_year(self.year)
        self.set_year(self.year)
        self.offer_undo(lambda: t("reset_done", year=year), self._restore(snap, year))

    def delete_rows(self):
        sel = self.tree.selection()
        if not sel:
            return
        snap, year = self._snapshot(), self.year
        for iid in sel:
            self.rows.pop(dt.date.fromisoformat(iid), None)
        self._persist()
        self.refresh_table()
        n = len(sel)
        self.offer_undo(lambda: t("deleted_rows", n=n), self._restore(snap, year))

    def add_row(self):
        self.edit_row(None)

    def edit_row(self, row):
        win = ctk.CTkToplevel(self, fg_color=T.CANVAS)
        win.title(t("edit_holiday") if row else t("add_holiday"))
        win.geometry("420x260")
        win.resizable(False, False)
        win.transient(self)
        win.after(150, win.grab_set)
        dv = tk.StringVar(value=row.date.strftime("%d/%m/%Y") if row else "")
        nv = tk.StringVar(value=row.name if row else "")
        first = None
        for label, var, pad in ((t("f_date"), dv, (20, 2)), (t("f_name"), nv, (12, 2))):
            ctk.CTkLabel(win, text=label, font=self.F(12), text_color=T.INK2).pack(anchor="w", padx=24, pady=pad)
            e = ctk.CTkEntry(win, textvariable=var, height=36, font=self.F(13), corner_radius=T.R_SM, fg_color=T.INSET,
                             text_color=T.INK, border_width=0,
                             placeholder_text="12/08/%d" % self.year if var is dv else None)
            e.pack(fill="x", padx=24)
            first = first or e
        win.after(200, first.focus_set)
        msg = ctk.CTkLabel(win, text="", font=self.F(11), text_color=T.DANGER, anchor="w")
        msg.pack(anchor="w", padx=24, pady=(4, 0))

        def ok():
            d = parse_ddmmyyyy(dv.get())
            if d is None or d.year != self.year:
                msg.configure(text=t("bad_date", year=self.year))
                return
            if row and row.date != d:
                self.rows.pop(row.date, None)
            keep = row if row and row.date == d else None
            self.rows[d] = HolidayRow(d, nv.get().strip() or t("default_name"), keep.source if keep else "กำหนดเอง", True,
                                      keep.note if keep else "")
            self._persist()
            win.destroy()
            self.refresh_table()

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=24, pady=(0, 18))
        T.solid_button(btns, t("ok"), ok, self.F(13, "bold"), 100, 38).pack(side="right")
        T.soft_button(btns, t("cancel"), win.destroy, self.F(13), 84).pack(side="right", padx=8)
        win.bind("<Return>", lambda e: ok())
        win.bind("<Escape>", lambda e: win.destroy())

    # ------------------------------------------------------------ แนบ PDF / ลากมาวาง
    def _drag_enter(self, e):
        self.banner.configure(fg_color=T.ACCENT_SOFT)
        self.banner_lbl.configure(text=t("drop_here"), text_color=T.ACCENT_INK, image=T.icon("drop", "-a", 16))
        return e.action

    def _drag_leave(self, e):
        self.set_banner(*self._banner)
        return e.action

    def _drop(self, e):
        self.set_banner(*self._banner)
        files = [f for f in self.tk.splitlist(e.data) if f]
        doc = next((f for f in files if Path(f).suffix.lower() in DOC_EXT), None)
        if not doc:
            self.set_banner(lambda: "⚠ " + t("drop_bad"), warn=True)
            return e.action
        self.import_pdf(doc)
        return e.action

    def import_pdf(self, path=None):
        if self.busy:
            return
        if not path:
            path = filedialog.askopenfilename(title=t("pdf_title"),
                                              filetypes=[(t("ft_doc"), "*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp"),
                                                         (t("ft_all"), "*.*")])
        if not path:
            return
        self._set_busy(True, t("reading"))
        year = self.year

        def work():
            try:
                self.q.put(("pdf_done", import_document(path, year, progress=lambda m: self.q.put(("msg", m)))))
            except OcrUnavailable as e:
                self.q.put(("err", t("ocr_fail", e=e)))
            except Exception as e:
                self.q.put(("err", t("read_fail", e=e)))

        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    def _apply_pdf(self, res):
        snap, year = self._snapshot(), self.year
        lib = {d for d, r in self.rows.items() if r.source in ("ไลบรารี", "PDF + ไลบรารี")}
        pdf_dates, same, new = set(), 0, 0
        for h in res.holidays:
            pdf_dates.add(h.date)
            note = ("⚠ " + h.warn) if h.warn else ""
            r = self.rows.get(h.date)
            if r and r.source in ("ไลบรารี", "PDF + ไลบรารี", "PDF"):
                keep = r.source != "PDF" and difflib.SequenceMatcher(None, r.name, h.name).ratio() >= 0.72
                r.name = r.name if keep else h.name
                r.source, r.enabled, r.note = "PDF + ไลบรารี", h.enabled, note
                same += 1
            else:
                self.rows[h.date] = HolidayRow(h.date, h.name, "PDF", h.enabled, note)
                new += 1
        only_lib = 0
        for d in lib - pdf_dates:
            r = self.rows[d]
            if r.source == "ไลบรารี":
                r.enabled, r.note = False, t("not_in_pdf")
                only_lib += 1
        self.last_text = res.text
        self._persist()
        self.refresh_table()
        bad = sum(1 for h in res.holidays if h.warn)
        how = "PDF" if res.method == "text" else "OCR"
        notes = [n for n in res.notes if n != t("o_scanned")]
        total = len(res.holidays)

        def text():
            lines = [t("b_pdf", how=how, n=total, same=same, new=new, off=only_lib)]
            if bad:
                lines.append(t("b_check", n=bad))
            if notes:
                lines.append(" · ".join(notes))
            return "\n".join(lines)
        self.set_banner(text, warn=bool(bad))
        self.offer_undo(lambda: t("b_pdf", how=how, n=total, same=same, new=new, off=only_lib), self._restore(snap, year))

    def show_text(self):
        win = ctk.CTkToplevel(self, fg_color=T.CANVAS)
        win.title(t("text_title"))
        win.geometry("700x560")
        win.transient(self)
        box = ctk.CTkTextbox(win, font=self.F(12), wrap="word", fg_color=T.SURFACE, text_color=T.INK)
        box.pack(fill="both", expand=True, padx=14, pady=14)
        box.insert("1.0", self.last_text or t("no_text"))
        box.configure(state="disabled")
        win.bind("<Escape>", lambda e: win.destroy())

    # ------------------------------------------------------------ สร้างไฟล์ / สรุป
    def _ensure_out(self):
        try:
            Path(self.out_dir).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return self.out_dir

    def pick_out(self):
        p = filedialog.askdirectory(title=t("pick_out"))
        if p:
            self.out_dir = p
            self.project["out"] = p
            self.store.upsert(self.project)
            self.out_btn.configure(text=self._short(p))

    def export_menu(self):
        b = self.exp_btn
        self._popup([(t("export_xlsx"), lambda: self.export_plan("xlsx")), (t("export_pdf"), lambda: self.export_plan("pdf"))],
                    b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4)

    def export_plan(self, kind):
        """ส่งออกแผน PM ตามที่เห็น (ทั้งปีหรือเดือนที่เลือก) ทุก Phase — คนละไฟล์กับไฟล์นำเข้า CMMS"""
        if not self.project or self.busy:
            return
        project, year, closed, month, out = self.project, self.year, self._closed(), self.plan_month, self._ensure_out()
        if daily.is_daily(project):
            self._export_daily(kind, project, year, closed, month, out)
            return
        if kind == "xlsx":
            try:
                path = plan_export.write_xlsx(project, year, closed, out, month)
            except Exception as e:
                messagebox.showerror(APP_NAME, t("error", e=e))
                return
            self.show_notice(lambda: t("exported_plan", name=path.name),
                             buttons=[("open_file", lambda: open_path(path), "sheet"), ("open_folder", lambda: open_path(out), "folder")])
            return
        self._set_busy(True, t("making_pdf"))

        def work():
            try:
                self.q.put(("pdf_ready", plan_export.write_pdf(project, year, closed, out, month)))
            except Exception as e:
                self.q.put(("err", t("error", e=e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    def _export_daily(self, kind, project, year, closed, month, out):
        months = [month] if month else list(range(1, 13))
        name = plan_export.base_name(project, year, month)
        self._set_busy(True, t("making_pdf") if kind == "pdf" else "")

        def work():
            try:
                if kind == "xlsx":
                    self.q.put(("plan_ready", daily.write_report(project, year, months, closed, out, name)))
                else:
                    page = Path(out) / (name + ".html")
                    page.write_text(daily.html_report(project, year, months, closed), encoding="utf-8")
                    pdf = page.with_suffix(".pdf")
                    self.q.put(("pdf_ready", ((pdf if plan_export.html_to_pdf(page, pdf, timeout=240) else None), page)))
            except Exception as e:
                self.q.put(("err", t("error", e=e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    def _plan_ready(self, path):
        out = str(path.parent)
        self.show_notice(lambda: t("exported_plan", name=path.name),
                         buttons=[("open_file", lambda: open_path(path), "sheet"), ("open_folder", lambda: open_path(out), "folder")])

    def _pdf_ready(self, res):
        pdf, page = res
        out = str(page.parent)
        if pdf:
            self.show_notice(lambda: t("exported_plan", name=pdf.name),
                             buttons=[("open_file", lambda: open_path(pdf), "pdf"), ("open_folder", lambda: open_path(out), "folder")])
            open_path(pdf)
        else:                                     # ไม่มีเบราว์เซอร์ให้แปลง: เปิดหน้าเว็บให้สั่งพิมพ์เป็น PDF เอง
            self.show_notice(lambda: t("pdf_fallback"), kind="warn",
                             buttons=[("open_print", lambda: webbrowser.open(page.resolve().as_uri()), "print")])
            webbrowser.open(page.resolve().as_uri())

    def generate(self):
        if self.busy:
            return
        if self.master_err:
            self.show_notice(lambda: "⚠ %s" % self.master_err, kind="warn", buttons=[("edit_project", self.edit_project, "edit")])
            return
        closed = self._closed()
        srcs = {d: r.source for d, r in self.rows.items() if r.enabled}
        if not closed and not messagebox.askyesno(APP_NAME, t("confirm_none")):
            return
        flagged = sum(1 for r in self.rows.values() if r.enabled and r.note.startswith("⚠"))
        if flagged and not messagebox.askyesno(APP_NAME, t("confirm_flagged", n=flagged)):
            return
        is_daily = daily.is_daily(self.project)
        opts = None if is_daily else projects.options_for(self.project, self.year, self.out_dir)
        months = [self.plan_month] if self.plan_month else list(range(1, 13))
        out_dir = self.out_dir
        try:
            Path(self.out_dir).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror(APP_NAME, t("mkdir_fail", e=e))
            return
        self.hide_notice()
        self._set_busy(True, "")
        project, year = self.project, self.year

        def work():
            try:
                prog = lambda i, n, m: self.q.put(("prog", (i, n, m)))
                if is_daily:
                    res = daily.write_cmms(project, year, months, closed, out_dir,
                                           progress=lambda i, n, m: prog(i, n, i18n.month_name(m)))
                else:
                    res = planner.generate(opts, closed, srcs, progress=prog)
                projects.record_generation(project, year, res, closed)
                self.q.put(("gen_done", res))
            except planner.PlanError as e:
                self.q.put(("err", str(e)))
            except Exception as e:
                self.q.put(("err", t("error", e=e)))

        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    # ------------------------------------------------------------ แถบแจ้ง / เลิกทำ / สถานะ
    def show_notice(self, text_fn, kind="ok", buttons=()):
        """text_fn: ฟังก์ชันคืนข้อความ (แปลใหม่ได้ตอนสลับภาษา)  buttons: [(คีย์ข้อความ, คำสั่ง[, ไอคอน])]"""
        if self._notice_job:
            self.after_cancel(self._notice_job)
            self._notice_job = None
        self._notice = (text_fn, kind, buttons)
        warn = kind == "warn"
        self.notice.configure(fg_color=T.WARN_BG if warn else T.ACCENT_SOFT)
        self.notice_lbl.configure(text=text_fn(), text_color=T.WARN if warn else T.ACCENT_INK)
        for w in self.notice_btns.winfo_children():
            w.destroy()
        for key, cmd, *img in buttons:
            ctk.CTkButton(self.notice_btns, text=t(key), command=cmd, height=28, corner_radius=T.R_SM, font=self.F(12, "bold"),
                          image=T.icon(img[0], "-a", 16) if img else None, compound="left",
                          fg_color=T.SURFACE, hover_color=T.GHOST_H, text_color=T.WARN if warn else T.ACCENT_INK
                          ).pack(side="left", padx=3, pady=6)
        self.notice.grid()

    def hide_notice(self):
        if self._notice_job:
            self.after_cancel(self._notice_job)
            self._notice_job = None
        self._notice = None
        self.notice.grid_remove()

    def offer_undo(self, text_fn, undo_fn):
        """ทำไปแล้วทันที + ปุ่มเลิกทำในแถบแจ้ง 8 วินาที (Ctrl+Z ก็ได้)"""
        self._undo = undo_fn

        def do_undo():
            fn, self._undo = self._undo, None
            if fn:
                fn()
                self.show_notice(lambda: t("undone"))
                self._notice_job = self.after(3000, self.hide_notice)
        self.show_notice(text_fn, buttons=[("undo", do_undo, "undo")])
        self._undo_cb = do_undo

        def expire():
            self._notice_job = None
            self._undo = None
            self.hide_notice()
        self._notice_job = self.after(UNDO_MS, expire)

    def undo(self):
        cb = getattr(self, "_undo_cb", None)
        if cb and getattr(self, "_undo", None):
            cb()

    def _show_result(self, res):
        self.result = res
        self.store.upsert(self.project)
        if self.tab == "history":
            self.refresh_history()
        target = str(res.zip_path or res.out_dir)
        self.show_notice(lambda: t("done", files=len(res.files), rows="{:,}".format(res.total_rows), target=self._short(target, 44)),
                         buttons=[("open_folder", lambda: open_path(res.out_dir), "folder"),
                                  ("open_check", lambda: open_path(res.check_path), "check")])
        if res.warnings:
            w = res.warnings[:3]
            self.set_banner(lambda: "⚠ " + " | ".join(w), warn=True)

    def _set_busy(self, busy, msg=""):
        self.busy = busy
        self.gen_btn.configure(state="disabled" if busy else "normal")
        self.exp_btn.configure(state="disabled" if busy else "normal")
        self.status.configure(text=msg)

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "msg":
                    self.status.configure(text=data)
                elif kind == "prog":
                    i, n, m = data
                    self.gen_btn.configure(text=t("generating", i=i, n=n))
                    self.status.configure(text="%s" % m)
                elif kind == "plan_ready":
                    self._set_busy(False)
                    self._plan_ready(data)
                elif kind == "pdf_ready":
                    self._set_busy(False)
                    self._pdf_ready(data)
                elif kind == "pdf_done":
                    self._set_busy(False)
                    self._apply_pdf(data)
                elif kind == "gen_done":
                    self._set_busy(False)
                    self.gen_btn.configure(text=t("generate_cmms"))
                    self._show_result(data)
                elif kind == "err":
                    self._set_busy(False)
                    self.gen_btn.configure(text=t("generate_cmms"))
                    messagebox.showerror(APP_NAME, data)
        except queue.Empty:
            pass
        if self.busy:
            self.after(100, self._poll)

    def _on_close(self):
        self.settings.update(year=self.year, hide_weekend=self.hide_weekend.get(), lang=i18n.get_lang(), mode=T.MODE,
                             phase=self.phase, month=self.plan_month, tab=self.tab)
        save_settings(self.settings)
        self.store.save()
        self.destroy()


def main():
    App().mainloop()
