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

from . import APP_NAME, __version__, holidays_store, i18n, planner, projects, report, theme as T
from .calendar_view import MonthCalendar, day_label, move_targets
from .config import default_out_root, load_settings, portable_dir, resource_path, save_settings
from .editor import ProjectEditor
from .holidays_src import display_name, library_available, library_holidays
from .i18n import t
from .pdf_import import IMAGE_EXT, OcrUnavailable, import_document
from .thai_dates import be_to_ce, parse_ddmmyyyy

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
        self.view = self.settings.get("view", "year")
        self.cal_month = dt.date.today().month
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
        self.bind("<Control-p>", lambda e: self.export_summary())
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
        main.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(main, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 6))
        top.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(top, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        self.title_lbl = ctk.CTkLabel(left, text="", font=self.F(22, "bold"), text_color=T.INK)
        self.title_lbl.pack(anchor="w")
        cap = ctk.CTkFrame(left, fg_color="transparent")
        cap.pack(anchor="w", pady=(2, 0))
        self.cap_lbl = ctk.CTkLabel(cap, text="", font=self.F(12), text_color=T.INK3)
        self.cap_lbl.pack(side="left")
        T.ghost_button(cap, t("edit"), self.edit_project, self.F(12), img="edit").pack(side="left", padx=(10, 0))
        T.ghost_button(cap, t("history").rstrip("…"), self.show_history, self.F(12), img="history").pack(side="left")
        self._icon_btn(cap, "more", "more", self.project_menu).pack(side="left")
        right = ctk.CTkFrame(top, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")
        step = ctk.CTkFrame(right, fg_color=T.SURFACE, corner_radius=T.R_MD, border_width=1, border_color=T.LINE)
        step.pack(side="left", padx=(0, 14))
        self._icon_btn(step, "left", "prev_year", lambda: self.step_year(-1), 34).pack(side="left", padx=(4, 0), pady=4)
        self.year_var = tk.StringVar()
        ye = ctk.CTkEntry(step, textvariable=self.year_var, width=64, height=32, justify="center", font=self.F(16, "bold"),
                          border_width=0, fg_color="transparent", text_color=T.INK)
        ye.pack(side="left")
        ye.bind("<Return>", lambda e: self.commit_year())
        ye.bind("<FocusOut>", lambda e: self.commit_year())
        self._icon_btn(step, "right", "next_year", lambda: self.step_year(1), 34).pack(side="left", pady=4)
        self.be_lbl = ctk.CTkLabel(step, text="", font=self.F(11), text_color=T.INK3, width=70)
        self.be_lbl.pack(side="left", padx=(0, 10))
        self.gen_btn = T.solid_button(right, "", self.generate, self.F(14, "bold"), 188, 42, img="sheet")
        self.gen_btn.pack(side="left")

        self.notice = ctk.CTkFrame(main, fg_color=T.ACCENT_SOFT, corner_radius=T.R_MD)
        self.notice.grid(row=1, column=0, sticky="ew", padx=24, pady=(4, 2))
        self.notice_lbl = ctk.CTkLabel(self.notice, text="", font=self.F(12), text_color=T.ACCENT_INK, anchor="w", justify="left")
        self.notice_lbl.pack(side="left", padx=14, pady=8)
        self.notice_btns = ctk.CTkFrame(self.notice, fg_color="transparent")
        self.notice_btns.pack(side="right", padx=8)
        self.notice.grid_remove()

        body = ctk.CTkFrame(main, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=18, pady=(4, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0, minsize=380)
        body.grid_rowconfigure(0, weight=1)
        self._build_holidays(body)
        self._build_preview(body)

        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.grid(row=3, column=0, sticky="ew", padx=24, pady=(4, 10))
        ctk.CTkLabel(foot, text=t("save_to"), font=self.F(11), text_color=T.INK3).pack(side="left")
        self.out_btn = ctk.CTkButton(foot, text="", image=T.icon("folder", size=16), compound="left", height=28,
                                     font=self.F(11), fg_color="transparent", hover_color=T.GHOST_H, text_color=T.INK2,
                                     corner_radius=T.R_SM, command=lambda: open_path(self._ensure_out()))
        self.out_btn.pack(side="left", padx=(4, 0))
        T.Tooltip(self.out_btn, lambda: t("open_folder"), self.F.tk(9))
        T.ghost_button(foot, t("change"), self.pick_out, self.F(11), 60).pack(side="left", padx=2)
        self.status = ctk.CTkLabel(foot, text="", font=self.F(11), text_color=T.INK3)
        self.status.pack(side="right")

    def _build_holidays(self, body):
        c = T.card(body)
        c.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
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
                                       wraplength=540, compound="left")
        self.banner_lbl.pack(fill="x", padx=10, pady=6)
        wrap = ctk.CTkFrame(c, fg_color="transparent")
        wrap.grid(row=2, column=0, sticky="nsew", padx=(10, 6), pady=(0, 12))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        cols = ("use", "date", "dow", "name", "src", "note")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="T.Treeview", selectmode="extended")
        for col, key, w, a in (("use", "col_use", 44, "center"), ("date", "col_date", 70, "center"), ("dow", "col_dow", 92, "w"),
                               ("name", "col_name", 260, "w"), ("src", "col_src", 76, "center"), ("note", "col_note", 110, "w")):
            self.tree.heading(col, text=t(key), anchor=a)
            self.tree.column(col, width=w, minwidth=w if col in ("use", "date", "src", "dow") else 90, anchor=a,
                             stretch=col in ("name", "note"))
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

    def _build_preview(self, body):
        c = T.card(body, width=372)
        c.grid(row=0, column=1, sticky="ns", padx=6, pady=6)
        c.grid_propagate(False)
        c.grid_columnconfigure(0, weight=1)
        c.grid_rowconfigure(2, weight=1)
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=(16, 10), pady=(12, 2))
        self.view_seg = self._segmented(head, [t("view_year"), t("view_month")], self._on_view,
                                        t("view_year") if self.view == "year" else t("view_month"), 150)
        self.view_seg.pack(side="left")
        self._icon_btn(head, "print", "export_summary", self.export_summary).pack(side="right")
        # แถบเลือกเดือน (เฉพาะมุมมองรายเดือน)
        self.mbar = ctk.CTkFrame(c, fg_color="transparent")
        self.mbar.grid(row=1, column=0, sticky="ew", padx=10, pady=(4, 0))
        self._icon_btn(self.mbar, "left", "prev_month", lambda: self.step_month(-1)).pack(side="left")
        self.m_lbl = ctk.CTkLabel(self.mbar, text="", font=self.F(14, "bold"), text_color=T.INK)
        self.m_lbl.pack(side="left", expand=True)
        self._icon_btn(self.mbar, "right", "next_month", lambda: self.step_month(1)).pack(side="right")
        self.pv_box = ctk.CTkFrame(c, fg_color="transparent")
        self.pv_box.grid(row=2, column=0, sticky="nsew", padx=2, pady=(4, 0))
        self.pv = tk.Text(self.pv_box, font=self.F.tk(10), bg=T.SURFACE, fg=T.INK, relief="flat", highlightthickness=0, wrap="none",
                          cursor="arrow", borderwidth=0, padx=14, pady=2, spacing1=3, spacing3=3, height=10, width=10)
        self.pv.tag_configure("hd", foreground=T.INK3, font=self.F.tk(9), spacing3=6)
        self.pv.tag_configure("mo", foreground=T.INK3, font=self.F.tk(10, "bold"))
        self.pv.tag_configure("shift", background=T.WARN_BG, foreground=T.WARN, font=self.F.tk(10, "bold"))
        self.pv.tag_configure("manual", background=T.ACCENT, foreground="#FFFFFF", font=self.F.tk(10, "bold"))
        self.pv.tag_configure("skip", foreground=T.INK4, overstrike=True)
        self.pv.tag_bind("mo", "<Enter>", lambda e: self.pv.configure(cursor="hand2"))
        self.pv.tag_bind("mo", "<Leave>", lambda e: self.pv.configure(cursor="arrow"))
        self.pv.bind("<Key>", lambda e: "break")
        self.cal = MonthCalendar(self.pv_box, self.F.tk, self._slot_menu, self._cal_hover, width=356)
        foot = ctk.CTkFrame(c, fg_color="transparent")
        foot.grid(row=3, column=0, sticky="ew", padx=16, pady=(4, 12))
        self.cal_hint = ctk.CTkLabel(foot, text="", font=self.F(11), text_color=T.INK2, anchor="w", justify="left", wraplength=330)
        self.cal_hint.pack(anchor="w", fill="x")
        self.pv_sum = ctk.CTkLabel(foot, text="", font=self.F(12, "bold"), text_color=T.INK2, anchor="w")
        self.pv_sum.pack(anchor="w")
        leg = ctk.CTkFrame(foot, fg_color="transparent")
        leg.pack(anchor="w", pady=(2, 0))
        self.leg_holiday = ctk.CTkFrame(leg, fg_color="transparent")
        for bg, fg, key, parent in ((T.WARN_BG, T.WARN, "legend_shift", leg), (T.ACCENT, "#FFFFFF", "legend_manual", leg),
                                    (T.HOLIDAY_BG, T.HOLIDAY_INK, "legend_holiday", self.leg_holiday)):
            ctk.CTkLabel(parent, text=" 12 ", font=self.F(10, "bold"), fg_color=bg, text_color=fg,
                         corner_radius=4, height=18).pack(side="left")
            ctk.CTkLabel(parent, text=t(key), font=self.F(10), text_color=T.INK3).pack(side="left", padx=(5, 12))
        tk.Label(leg, text="12", font=self.F.tk(9) + ("overstrike",), fg=T.INK4, bg=T.SURFACE).pack(side="left")
        ctk.CTkLabel(leg, text=t("legend_skip"), font=self.F(10), text_color=T.INK3).pack(side="left", padx=(5, 12))
        self._show_view()

    # ------------------------------------------------------------ มุมมองปี / เดือน
    def _on_view(self, label):
        self.view = "year" if label == t("view_year") else "month"
        self._show_view()
        self.render_preview()

    def _show_view(self):
        self.pv.pack_forget()
        self.cal.pack_forget()
        if self.view == "month":
            self.mbar.grid()
            self.cal.pack(fill="both", expand=True, padx=8)
            self.leg_holiday.pack(side="left")
        else:
            self.mbar.grid_remove()
            self.pv.pack(fill="both", expand=True)
            self.leg_holiday.pack_forget()
        self.cal_hint.configure(text="")

    def step_month(self, d):
        self.cal_month = (self.cal_month - 1 + d) % 12 + 1
        self.render_preview()

    def open_month(self, m):
        self.cal_month = m
        self.view = "month"
        self.view_seg.set(t("view_month"))
        self._show_view()
        self.render_preview()

    def _cal_hover(self, text):
        self.cal_hint.configure(text=text)

    # ------------------------------------------------------------ โครงการ
    def select_project(self, pid, keep_notice=False, check_stale=True):
        self.store.active = pid
        self.store.save()
        self.project = p = self.store.get()
        self.refresh_sidebar()
        self.title_lbl.configure(text=p["name"])
        self.cap_lbl.configure(text=" · ".join("%s %s" % (ph, i18n.weekday(c["weekday"])) for ph, c in p["phases"].items()))
        self.out_dir = p.get("out") or str(default_out_root() / projects.safe_name(p["name"]))
        self.out_btn.configure(text=self._short(self.out_dir))
        self.master_err = self._master_error(p)
        if not keep_notice:
            self.hide_notice()
        if self.master_err:
            self.show_notice(lambda: "⚠ %s" % self.master_err, kind="warn", buttons=[("edit_project", self.edit_project, "edit")])
        elif check_stale:
            self.check_stale()
        self.render_preview()

    def _master_error(self, p):
        """ตรวจว่าเปิดแผนหลักได้ไหม จำผลไว้จนกว่าไฟล์หรือรูปแบบจะเปลี่ยน (เปิด Excel ทุกครั้งทำให้ช้า)"""
        path = projects.master_of(p)
        try:
            st = os.stat(path) if path else None
            key = (str(path), st and st.st_mtime_ns, st and st.st_size, repr(p.get("layout")), i18n.get_lang())
        except OSError:
            key = None
        cache = getattr(self, "_master_cache", None)
        if key and cache and cache[0] == key:
            return cache[1]
        err = ""
        try:
            planner.read_master(path, p.get("layout"))
        except Exception as e:
            err = str(e) if path else t("no_master")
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
        self._popup([(t("new_blank"), self.new_blank), (t("new_copy"), self.duplicate_project), None,
                     (t("new_import"), self.import_project)], b.winfo_rootx(), b.winfo_rooty() - 96)

    def new_blank(self):
        ProjectEditor(self, projects.blank_project(), self._save_project)

    def duplicate_project(self):
        ProjectEditor(self, self.store.duplicate(self.project["id"]), self._save_project)

    def project_menu(self):
        self._popup([(t("history"), self.show_history), (t("export_summary"), self.export_summary), None,
                     (t("export"), self.export_project), None, (t("delete_project"), self.delete_project)])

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

    # ------------------------------------------------------------ ประวัติ
    def show_history(self):
        p = self.project
        win = ctk.CTkToplevel(self, fg_color=T.CANVAS)
        win.title(t("history_title", name=p["name"]))
        win.geometry("620x460")
        win.transient(self)
        win.bind("<Escape>", lambda e: win.destroy())
        box = ctk.CTkScrollableFrame(win, fg_color=T.SURFACE, corner_radius=T.R_MD, border_width=1, border_color=T.LINE,
                                     scrollbar_button_color=T.SURFACE, scrollbar_button_hover_color=T.LINE_STRONG)
        box.pack(fill="both", expand=True, padx=16, pady=(16, 8))
        hist = p.get("history") or []
        if not hist:
            ctk.CTkLabel(box, text=t("history_empty"), font=self.F(12), text_color=T.INK3).pack(pady=40)
        for i, h in enumerate(hist):
            if i:
                ctk.CTkFrame(box, fg_color=T.LINE, height=1).pack(fill="x", padx=6)
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=6, pady=6)
            txt = ctk.CTkFrame(row, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(txt, text=t("history_row", year=h["year"], files=h["files"], rows="{:,}".format(h["rows"])),
                         font=self.F(13, "bold"), text_color=T.INK, anchor="w").pack(anchor="w")
            exists = Path(h.get("out", "")).exists()
            ctk.CTkLabel(txt, text="%s · %s" % (fmt_when(h["at"]), self._short(h.get("out", ""), 48) if exists else t("missing")),
                         font=self.F(11), text_color=T.INK3 if exists else T.WARN, anchor="w").pack(anchor="w")
            if exists:
                T.ghost_button(row, t("open_check"), lambda c=h.get("check"): open_path(c), self.F(11), img="check").pack(side="right")
                T.ghost_button(row, t("open_folder"), lambda o=h["out"]: open_path(o), self.F(11), img="folder").pack(side="right")
        T.soft_button(win, t("close"), win.destroy, self.F(13), 90).pack(side="right", padx=16, pady=(0, 14))

    # ------------------------------------------------------------ ปี / วันหยุด
    def _short(self, path, n=58):
        return path if len(path) <= n else "…" + path[-(n - 1):]

    def _closed(self):
        return {d: r.name for d, r in self.rows.items() if r.enabled}

    def step_year(self, d):
        self.set_year((self.year or dt.date.today().year) + d)

    def commit_year(self):
        try:
            y = be_to_ce(int(self.year_var.get().strip()))
        except ValueError:
            y = None
        if y is None or not 2000 <= y <= 2100:
            self.year_var.set(str(self.year))
            return
        if y != self.year:
            self.set_year(y)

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
        self.year_var.set(str(y))
        self.be_lbl.configure(text=t("be", y=y + 543))
        self.h_title.configure(text=t("holidays_of", year=y))
        self.gen_btn.configure(text=t("generate", year=y))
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
                "☑" if r.enabled else "☐", d.strftime("%d/%m"), i18n.weekday(d.weekday()), display_name(d, r.name),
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
        self.render_preview()

    def _preview_data(self):
        p = self.project
        return planner.preview(self.year, p["phases"], self._closed(), p.get("skip_songkran", True), p.get("skip_year_end", True),
                               projects.overrides_for(p, self.year))

    def render_preview(self):
        if not self.project:
            return
        phases = self.project["phases"]
        data = self._preview_data()
        counts = {"shift": 0, "manual": 0, "skip": 0}
        for ph in phases:
            for m in range(1, 13):
                for _, _, kind, _ in data[ph][m]:
                    if kind != "ok":
                        counts["skip" if kind in ("skip", "mskip") else kind] += 1
        self.pv_sum.configure(text=t("pv_sum2", **counts) if counts["manual"] else t("pv_sum", **counts))
        if self.view == "month":
            self.m_lbl.configure(text="%s %d" % (i18n.month_short(self.cal_month), self.year))
            self.cal.show(self.year, self.cal_month, phases, data, self._closed())
            return
        pv = self.pv
        n = len(phases)
        mw = 44
        colw = max(96, (372 - 32 - mw) // max(1, n))
        pv.configure(state="normal", tabs=tuple(mw + colw * i for i in range(n)))
        pv.delete("1.0", "end")
        pv.insert("end", "\t" + "\t".join("%s · %s" % (ph, i18n.weekday(c["weekday"], short=True)) for ph, c in phases.items()) + "\n", "hd")
        for m in range(1, 13):
            tag = "mo%d" % m
            pv.insert("end", i18n.month_short(m), ("mo", tag))
            pv.tag_bind(tag, "<Button-1>", lambda e, mm=m: self.open_month(mm))
            for ph in phases:
                pv.insert("end", "\t")
                for old, new, kind, why in data[ph][m]:
                    if kind == "ok":
                        pv.insert("end", "%2d" % new.day)
                    elif kind in ("shift", "manual"):
                        pv.insert("end", "%2d" % new.day, kind)
                    else:
                        pv.insert("end", "%2d" % old.day, "skip")
                    pv.insert("end", " ")
            pv.insert("end", "\n")
        pv.configure(state="disabled")

    # ------------------------------------------------------------ ย้ายวัน PM เอง
    def _slot_menu(self, ph, old, new, kind, x, y):
        data = self._preview_data()[ph][old.month]
        taken = {n for o, n, _, _ in data if n and o != old}
        targets = move_targets(old, new, old.month, self._closed(), taken)
        overridden = old.isoformat() in projects.overrides_for(self.project, self.year).get(ph, {})
        items = [("label", t("slot_title", ph=ph, day=day_label(new or old)))]
        items += [(t("move_to", day=day_label(d)), lambda d=d: self._set_override(ph, old, d)) for d in targets]
        if not targets:
            items.append(("label", t("no_target")))
        items.append(None)
        if kind not in ("skip", "mskip"):
            items.append((t("skip_week"), lambda: self._set_override(ph, old, "skip")))
        if overridden:
            items.append((t("restore_auto"), lambda: self._set_override(ph, old, None)))
        self._popup(items, x, y)

    def _set_override(self, ph, old, value):
        if value is not None and not isinstance(value, str) and value == old:
            value = None                               # ย้ายกลับวันประจำเดิม = ไม่ต้องจำ
        projects.set_override(self.project, self.year, ph, old, value)
        self.store.upsert(self.project)
        self.render_preview()

    def clear_moves(self):
        ov = copy.deepcopy(projects.overrides_for(self.project, self.year))
        n = sum(len(v) for v in ov.values())
        if not n:
            return
        self.project.setdefault("overrides", {}).pop(str(self.year), None)
        self.store.upsert(self.project)
        self.render_preview()
        year = self.year

        def undo():
            self.project.setdefault("overrides", {})[str(year)] = ov
            self.store.upsert(self.project)
            self.render_preview()
        self.offer_undo(lambda: t("cleared_moves", n=n), undo)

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

    def export_summary(self):
        if not self.project:
            return
        try:
            xlsx, page = report.write(self.project, self.year, self._closed(), self.out_dir)
        except Exception as e:
            messagebox.showerror(APP_NAME, t("error", e=e))
            return
        self.show_notice(lambda: t("exported_summary", path=self._short(str(page.parent), 48)),
                         buttons=[("open_print", lambda: webbrowser.open(page.resolve().as_uri()), "print"),
                                  ("open_xlsx", lambda: open_path(xlsx), "sheet")])
        webbrowser.open(page.resolve().as_uri())

    def generate(self):
        if self.busy:
            return
        self.commit_year()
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
        opts = projects.options_for(self.project, self.year, self.out_dir)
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
                res = planner.generate(opts, closed, srcs, progress=lambda i, n, m: self.q.put(("prog", (i, n, m))))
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
        target = str(res.zip_path or res.out_dir)
        self.show_notice(lambda: t("done", files=len(res.files), rows="{:,}".format(res.total_rows), target=self._short(target, 44)),
                         buttons=[("open_folder", lambda: open_path(res.out_dir), "folder"),
                                  ("open_check", lambda: open_path(res.check_path), "check"),
                                  ("export_summary", self.export_summary, "print")])
        if res.warnings:
            w = res.warnings[:3]
            self.set_banner(lambda: "⚠ " + " | ".join(w), warn=True)

    def _set_busy(self, busy, msg=""):
        self.busy = busy
        self.gen_btn.configure(state="disabled" if busy else "normal")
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
                elif kind == "pdf_done":
                    self._set_busy(False)
                    self._apply_pdf(data)
                elif kind == "gen_done":
                    self._set_busy(False)
                    self.gen_btn.configure(text=t("generate", year=self.year))
                    self._show_result(data)
                elif kind == "err":
                    self._set_busy(False)
                    self.gen_btn.configure(text=t("generate", year=self.year))
                    messagebox.showerror(APP_NAME, data)
        except queue.Empty:
            pass
        if self.busy:
            self.after(100, self._poll)

    def _on_close(self):
        self.settings.update(year=self.year, hide_weekend=self.hide_weekend.get(), lang=i18n.get_lang(), mode=T.MODE,
                             view=self.view)
        save_settings(self.settings)
        self.store.save()
        self.destroy()


def main():
    App().mainloop()
