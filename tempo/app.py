"""หน้าต่างหลักของ Tempo: แถบโครงการ (ซ้าย) + วันหยุด + พรีวิวทั้งปี (ขวา) ในหน้าเดียว"""
import datetime as dt
import difflib
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image

from . import APP_NAME, __version__, holidays_store, planner, projects, theme as T
from .config import load_settings, resource_path, save_settings
from .editor import ProjectEditor
from .holidays_src import library_available, library_holidays
from .pdf_import import OcrUnavailable, import_document
from .thai_dates import THAI_WEEKDAYS, be_to_ce, parse_ddmmyyyy, weekday_th


@dataclass
class HolidayRow:
    date: dt.date
    name: str
    source: str            # "ไลบรารี" | "PDF" | "PDF + ไลบรารี" | "กำหนดเอง"
    enabled: bool = True
    note: str = ""


SRC_SHORT = {"ไลบรารี": "ไลบรารี", "PDF": "PDF", "PDF + ไลบรารี": "PDF ✓", "กำหนดเอง": "เอง"}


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
        messagebox.showerror(APP_NAME, "เปิดไม่ได้: %s" % e)


class App(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        super().__init__(fg_color=T.CANVAS)
        self.F = T.Fonts()
        self.title(APP_NAME)
        self.geometry("1280x780")
        self.minsize(1140, 680)
        self._set_icon()
        self.store = projects.Store()
        self.settings = load_settings()
        self.rows, self.year, self.project = {}, None, None
        self.last_text, self.master_err = "", ""
        self.result, self.busy = None, False
        self.q = queue.Queue()
        self.hide_weekend = tk.BooleanVar(value=self.settings.get("hide_weekend", True))
        self._style_tree()
        self._build_sidebar()
        self._build_main()
        today = dt.date.today()
        self.set_year(self.settings.get("year") or (today.year + 1 if today.month >= 9 else today.year), initial=True)
        self.select_project(self.store.active)
        self.refresh_table()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Delete>", lambda e: self.delete_rows() if self.focus_get() is self.tree else None)

    # ------------------------------------------------------------ พื้นฐาน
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

    def _style_tree(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        try:
            sc = self._get_window_scaling()
        except Exception:
            sc = 1.0
        st.layout("T.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("T.Treeview", background=T.SURFACE, fieldbackground=T.SURFACE, foreground=T.INK,
                     rowheight=int(28 * sc), font=self.F.tk(10), borderwidth=0, relief="flat")
        st.configure("T.Treeview.Heading", background=T.SURFACE, foreground=T.INK3, relief="flat",
                     font=self.F.tk(9), padding=(6, 6), borderwidth=0)
        st.map("T.Treeview", background=[("selected", T.ACCENT_SOFT)], foreground=[("selected", T.INK)])
        st.map("T.Treeview.Heading", background=[("active", T.SURFACE)])

    # ------------------------------------------------------------ แถบข้าง
    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=T.CANVAS, corner_radius=0, width=212)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=T.LINE, width=1, corner_radius=0).pack(side="left", fill="y")
        brand = ctk.CTkFrame(sb, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 18))
        try:
            img = ctk.CTkImage(Image.open(resource_path("assets", "icon.png")), size=(34, 34))
            ctk.CTkLabel(brand, image=img, text="").pack(side="left", padx=(0, 10))
        except Exception:
            pass
        ctk.CTkLabel(brand, text=APP_NAME, font=self.F(20, "bold"), text_color=T.INK).pack(side="left")
        ctk.CTkLabel(sb, text="โครงการ", font=self.F(11), text_color=T.INK3).pack(anchor="w", padx=20, pady=(0, 4))
        self.proj_list = ctk.CTkFrame(sb, fg_color="transparent", corner_radius=0)
        self.proj_list.pack(fill="both", expand=True, padx=8)
        bottom = ctk.CTkFrame(sb, fg_color="transparent")
        bottom.pack(fill="x", padx=12, pady=(6, 14), side="bottom")
        self.new_btn = T.ghost_button(bottom, "＋  โครงการใหม่", self.new_menu, self.F(13), anchor="w")
        self.new_btn.pack(fill="x")
        ctk.CTkLabel(bottom, text="v%s" % __version__, font=self.F(10), text_color=T.INK4).pack(anchor="w", padx=12, pady=(6, 0))

    def refresh_sidebar(self):
        for w in self.proj_list.winfo_children():
            w.destroy()
        for p in self.store.projects:
            on = p["id"] == self.store.active
            b = ctk.CTkButton(self.proj_list, text=p["name"], anchor="w", height=36, corner_radius=T.R_SM,
                              font=self.F(13, "bold" if on else "normal"),
                              fg_color=T.ACCENT_SOFT if on else "transparent",
                              text_color=T.ACCENT_H if on else T.INK2, hover_color=T.ACCENT_SOFT if on else T.GHOST_H,
                              command=lambda pid=p["id"]: self.select_project(pid))
            b.pack(fill="x", pady=1)

    # ------------------------------------------------------------ พื้นที่หลัก
    def _build_main(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(2, weight=1)

        # แถบหัว: ชื่อโครงการ + ปี + ปุ่มสร้าง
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
        T.ghost_button(cap, "แก้ไข", self.edit_project, self.F(12), 48, ).pack(side="left", padx=(8, 0))
        T.ghost_button(cap, "⋯", self.project_menu, self.F(14), 32).pack(side="left")
        right = ctk.CTkFrame(top, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")
        step = ctk.CTkFrame(right, fg_color=T.SURFACE, corner_radius=T.R_MD, border_width=1, border_color=T.LINE)
        step.pack(side="left", padx=(0, 14))
        T.ghost_button(step, "‹", lambda: self.step_year(-1), self.F(16, "bold"), 34).pack(side="left", padx=(4, 0), pady=4)
        self.year_var = tk.StringVar()
        ye = ctk.CTkEntry(step, textvariable=self.year_var, width=64, height=32, justify="center", font=self.F(16, "bold"),
                          border_width=0, fg_color="transparent", text_color=T.INK)
        ye.pack(side="left")
        ye.bind("<Return>", lambda e: self.commit_year())
        ye.bind("<FocusOut>", lambda e: self.commit_year())
        T.ghost_button(step, "›", lambda: self.step_year(1), self.F(16, "bold"), 34).pack(side="left", pady=4)
        self.be_lbl = ctk.CTkLabel(step, text="", font=self.F(11), text_color=T.INK3, width=70)
        self.be_lbl.pack(side="left", padx=(0, 10))
        self.gen_btn = T.solid_button(right, "สร้างไฟล์", self.generate, self.F(14, "bold"), 168, 42)
        self.gen_btn.pack(side="left")

        # แถบแจ้งผล (ซ่อนไว้จนกว่าจะมี)
        self.notice = ctk.CTkFrame(main, fg_color=T.ACCENT_SOFT, corner_radius=T.R_MD)
        self.notice.grid(row=1, column=0, sticky="ew", padx=24, pady=(4, 2))
        self.notice_lbl = ctk.CTkLabel(self.notice, text="", font=self.F(12), text_color=T.ACCENT_H, anchor="w", justify="left")
        self.notice_lbl.pack(side="left", padx=14, pady=8)
        self.notice_btns = ctk.CTkFrame(self.notice, fg_color="transparent")
        self.notice_btns.pack(side="right", padx=8)
        self.notice.grid_remove()

        # เนื้อหา: วันหยุด | พรีวิว
        body = ctk.CTkFrame(main, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=18, pady=(4, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0, minsize=348)
        body.grid_rowconfigure(0, weight=1)
        self._build_holidays(body)
        self._build_preview(body)

        # ท้ายหน้าต่าง
        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.grid(row=3, column=0, sticky="ew", padx=24, pady=(4, 10))
        ctk.CTkLabel(foot, text="บันทึกผลที่", font=self.F(11), text_color=T.INK3).pack(side="left")
        self.out_lbl = ctk.CTkLabel(foot, text="", font=self.F(11), text_color=T.INK2)
        self.out_lbl.pack(side="left", padx=(6, 0))
        T.ghost_button(foot, "เปลี่ยน…", self.pick_out, self.F(11), 60).pack(side="left", padx=4)
        self.status = ctk.CTkLabel(foot, text="", font=self.F(11), text_color=T.INK3)
        self.status.pack(side="right")

    def _build_holidays(self, body):
        c = T.card(body)
        c.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        c.grid_columnconfigure(0, weight=1)
        c.grid_rowconfigure(2, weight=1)
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        self.h_title = ctk.CTkLabel(head, text="วันหยุด", font=self.F(15, "bold"), text_color=T.INK)
        self.h_title.pack(side="left")
        self.count_lbl = ctk.CTkLabel(head, text="", font=self.F(12), text_color=T.INK3)
        self.count_lbl.pack(side="left", padx=10)
        T.ghost_button(head, "⋯", self.holiday_menu, self.F(14), 32).pack(side="right")
        T.ghost_button(head, "＋ เพิ่ม", self.add_row, self.F(12), 64).pack(side="right")
        T.soft_button(head, "แนบ PDF", self.import_pdf, self.F(12, "bold"), 96).pack(side="right", padx=6)
        self.banner = ctk.CTkFrame(c, fg_color=T.INSET, corner_radius=T.R_SM)
        self.banner.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 6))
        self.banner_lbl = ctk.CTkLabel(self.banner, text="", font=self.F(11), text_color=T.INK2, anchor="w", justify="left", wraplength=560)
        self.banner_lbl.pack(fill="x", padx=10, pady=6)
        wrap = ctk.CTkFrame(c, fg_color="transparent")
        wrap.grid(row=2, column=0, sticky="nsew", padx=(10, 6), pady=(0, 12))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        cols = ("use", "date", "dow", "name", "src", "note")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="T.Treeview", selectmode="extended")
        for col, text, w, a in (("use", "ใช้", 44, "center"), ("date", "วันที่", 70, "center"), ("dow", "วัน", 84, "w"),
                                ("name", "ชื่อวันหยุด", 300, "w"), ("src", "ที่มา", 64, "center"), ("note", "หมายเหตุ", 150, "w")):
            self.tree.heading(col, text=text, anchor=a if a != "w" else "w")
            self.tree.column(col, width=w, anchor=a, stretch=col in ("name", "note"))
        sbar = ctk.CTkScrollbar(wrap, command=self.tree.yview, width=10)
        self.tree.configure(yscrollcommand=sbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.tree.tag_configure("off", foreground=T.INK4)
        self.tree.tag_configure("warn", background=T.WARN_BG)
        self.tree.bind("<Button-1>", self._tree_click)
        self.tree.bind("<Double-1>", self._tree_dbl)

    def _build_preview(self, body):
        c = T.card(body, width=336, height=520)
        c.grid(row=0, column=1, sticky="n", padx=6, pady=6)
        c.grid_propagate(False)
        c.grid_columnconfigure(0, weight=1)
        c.grid_rowconfigure(1, weight=1)
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 4))
        ctk.CTkLabel(head, text="ภาพรวมทั้งปี", font=self.F(15, "bold"), text_color=T.INK).pack(side="left")
        self.pv = tk.Text(c, font=self.F.tk(10), bg=T.SURFACE, fg=T.INK, relief="flat", highlightthickness=0, wrap="none",
                          cursor="arrow", borderwidth=0, padx=16, pady=2, spacing1=3, spacing3=3, height=10, width=10)
        self.pv.grid(row=1, column=0, sticky="nsew", padx=2)
        self.pv.tag_configure("hd", foreground=T.INK3, font=self.F.tk(9), spacing3=6)
        self.pv.tag_configure("mo", foreground=T.INK3, font=self.F.tk(10, "bold"))
        self.pv.tag_configure("shift", background=T.WARN_BG, foreground=T.WARN, font=self.F.tk(10, "bold"))
        self.pv.tag_configure("skip", foreground=T.INK4, overstrike=True)
        self.pv.bind("<Key>", lambda e: "break")
        foot = ctk.CTkFrame(c, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 12))
        self.pv_sum = ctk.CTkLabel(foot, text="", font=self.F(12, "bold"), text_color=T.INK2, anchor="w")
        self.pv_sum.pack(anchor="w")
        ctk.CTkLabel(foot, text="เหลือง = เลื่อน  ·  ขีดฆ่า = ข้าม", font=self.F(10), text_color=T.INK3,
                     anchor="w").pack(anchor="w")

    # ------------------------------------------------------------ โครงการ
    def select_project(self, pid):
        self.store.active = pid
        self.store.save()
        self.project = p = self.store.get()
        self.refresh_sidebar()
        self.title_lbl.configure(text=p["name"])
        wd = " · ".join("%s %s" % (ph, THAI_WEEKDAYS[c["weekday"]]) for ph, c in p["phases"].items())
        self.cap_lbl.configure(text=wd)
        self.out_dir = p.get("out") or str(Path.home() / "Documents" / "Tempo" / projects.safe_name(p["name"]))
        self.out_lbl.configure(text=self._short(self.out_dir))
        self.master_err = ""
        try:
            planner.read_master(projects.master_of(p), p.get("layout"))
        except Exception as e:
            self.master_err = str(e) if projects.master_of(p) else "ยังไม่ได้เลือกไฟล์แผนหลัก"
        self.hide_notice()
        if self.master_err:
            self.show_notice("⚠ %s" % self.master_err, kind="warn", buttons=[("แก้ไขโครงการ", self.edit_project)])
        self.render_preview()

    def edit_project(self):
        ProjectEditor(self, self.project, self._save_project)

    def _save_project(self, p):
        self.store.upsert(p)
        self.select_project(p["id"])

    def new_menu(self):
        m = tk.Menu(self, tearoff=0, font=self.F.tk(10))
        m.add_command(label="โครงการว่าง…", command=self.new_blank)
        m.add_command(label="ทำสำเนา…", command=self.duplicate_project)
        m.add_separator()
        m.add_command(label="นำเข้า…", command=self.import_project)
        b = self.new_btn
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 90)

    def new_blank(self):
        ProjectEditor(self, projects.blank_project(), self._save_project)

    def duplicate_project(self):
        ProjectEditor(self, self.store.duplicate(self.project["id"]), self._save_project)

    def project_menu(self):
        m = tk.Menu(self, tearoff=0, font=self.F.tk(10))
        m.add_command(label="ส่งออก…", command=self.export_project)
        m.add_separator()
        m.add_command(label="ลบโครงการ", command=self.delete_project)
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def export_project(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile=projects.safe_name(self.project["name"]) + ".json",
                                            filetypes=[("Tempo project", "*.json")])
        if path:
            self.store.export_project(self.project["id"], path)
            self.show_notice("ส่งออกโครงการแล้ว: %s" % path)

    def import_project(self):
        path = filedialog.askopenfilename(filetypes=[("Tempo project", "*.json")])
        if not path:
            return
        try:
            p = self.store.import_project(path)
        except Exception as e:
            messagebox.showerror(APP_NAME, "นำเข้าไม่ได้: %s" % e)
            return
        self._save_project(p)

    def delete_project(self):
        if len(self.store.projects) <= 1:
            messagebox.showinfo(APP_NAME, "ต้องเหลืออย่างน้อย 1 โครงการ")
            return
        if messagebox.askyesno(APP_NAME, "ลบโครงการ “%s” ?\n(ไฟล์ที่เคยสร้างไว้จะไม่ถูกลบ)" % self.project["name"]):
            self.store.delete(self.project["id"])
            self.select_project(self.store.active)

    # ------------------------------------------------------------ ปี / วันหยุด
    def _short(self, path, n=58):
        return path if len(path) <= n else "…" + path[-(n - 1):]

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
        self.year_var.set(str(y))
        self.be_lbl.configure(text="พ.ศ. %d" % (y + 543))
        self.rows = {}
        self.last_text = ""
        saved = holidays_store.load_year(y)
        if saved:
            for r in saved:
                self.rows[r["date"]] = HolidayRow(r["date"], r["name"], r["source"], r["enabled"], r.get("note", ""))
            msg = "รายการที่บันทึกไว้"
        else:
            for d, n in library_holidays(y):
                self.rows[d] = HolidayRow(d, n, "ไลบรารี")
            msg = ("ตั้งต้นจากไลบรารี · ตรวจกับประกาศจริงก่อนใช้"
                   if library_available() else "⚠ ไม่พบไลบรารีวันหยุด แนบ PDF หรือเพิ่มวันเอง")
        self.h_title.configure(text="วันหยุดปี %d" % y)
        self.set_banner(msg, warn=not library_available() and not saved)
        self.gen_btn.configure(text="สร้างไฟล์ปี %d" % y)
        if not initial:
            self.hide_notice()
            self.refresh_table()

    def _persist(self):
        holidays_store.save_year(self.year, [self.rows[d] for d in sorted(self.rows)])

    def set_banner(self, text, warn=False):
        self.banner.configure(fg_color=T.WARN_BG if warn else T.INSET)
        self.banner_lbl.configure(text=text, text_color=T.WARN if warn else T.INK2)

    def refresh_table(self):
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
                "☑" if r.enabled else "☐", d.strftime("%d/%m"), weekday_th(d), r.name, SRC_SHORT.get(r.source, r.source), r.note))
        hidden = len(self.rows) - shown
        self.count_lbl.configure(text="%d วัน" % on)
        self.render_preview()

    def render_preview(self):
        if not self.project:
            return
        closed = {d: r.name for d, r in self.rows.items() if r.enabled}
        phases = self.project["phases"]
        data = planner.preview(self.year, phases, closed, self.project.get("skip_songkran", True), self.project.get("skip_year_end", True))
        pv = self.pv
        n = len(phases)
        pv.update_idletasks()
        avail = 336 - 36
        mw = 44
        colw = max(96, (avail - mw) // max(1, n))
        pv.configure(state="normal", tabs=tuple(mw + colw * i for i in range(n)))
        pv.delete("1.0", "end")
        pv.insert("end", "\t" + "\t".join("%s · %s" % (ph, THAI_WEEKDAYS[c["weekday"]]) for ph, c in phases.items()) + "\n", "hd")
        nshift = nskip = 0
        for m in range(1, 13):
            pv.insert("end", T.THAI_MONTH_SHORT[m - 1], "mo")
            for ph in phases:
                pv.insert("end", "\t")
                for old, new, kind, why in data[ph][m]:
                    if kind == "ok":
                        pv.insert("end", "%2d" % new.day)
                    elif kind == "shift":
                        nshift += 1
                        pv.insert("end", "%2d" % new.day, "shift")
                    else:
                        nskip += 1
                        pv.insert("end", "%2d" % old.day, "skip")
                    pv.insert("end", " ")
            pv.insert("end", "\n")
        pv.configure(state="disabled")
        self.pv_sum.configure(text="เลื่อน %d  ·  ข้าม %d" % (nshift, nskip))

    def _tree_click(self, ev):
        if self.tree.identify_region(ev.x, ev.y) != "cell" or self.tree.identify_column(ev.x) != "#1":
            return
        iid = self.tree.identify_row(ev.y)
        if iid:
            r = self.rows[dt.date.fromisoformat(iid)]
            r.enabled = not r.enabled
            self._persist()
            self.refresh_table()
            return "break"

    def _tree_dbl(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid and self.tree.identify_column(ev.x) != "#1":
            self.edit_row(self.rows[dt.date.fromisoformat(iid)])

    def holiday_menu(self):
        m = tk.Menu(self, tearoff=0, font=self.F.tk(10))
        m.add_checkbutton(label="ซ่อนเสาร์-อาทิตย์", variable=self.hide_weekend, command=self.refresh_table)
        m.add_separator()
        m.add_command(label="เติมจากไลบรารี", command=self.reload_library)
        m.add_command(label="ดูข้อความที่ OCR อ่านได้", command=self.show_text, state="normal" if self.last_text else "disabled")
        m.add_separator()
        m.add_command(label="ลบแถวที่เลือก", command=self.delete_rows)
        m.add_command(label="ล้างปีนี้", command=self.reset_year)
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def reload_library(self):
        added = 0
        for d, n in library_holidays(self.year):
            if d not in self.rows:
                self.rows[d] = HolidayRow(d, n, "ไลบรารี")
                added += 1
        self._persist()
        self.refresh_table()
        self.set_banner("เติมจากไลบรารี %d วัน" % added if added else "ไม่มีวันใหม่ให้เติม")

    def reset_year(self):
        if messagebox.askyesno(APP_NAME, "ล้างรายการปี %d และเริ่มใหม่จากไลบรารี?" % self.year):
            holidays_store.clear_year(self.year)
            self.set_year(self.year)

    def delete_rows(self):
        sel = self.tree.selection()
        if not sel:
            return
        for iid in sel:
            self.rows.pop(dt.date.fromisoformat(iid), None)
        self._persist()
        self.refresh_table()

    def add_row(self):
        self.edit_row(None)

    def edit_row(self, row):
        win = ctk.CTkToplevel(self, fg_color=T.CANVAS)
        win.title("แก้ไขวันหยุด" if row else "เพิ่มวันหยุด")
        win.geometry("420x250")
        win.resizable(False, False)
        win.transient(self)
        win.after(150, win.grab_set)
        dv = tk.StringVar(value=row.date.strftime("%d/%m/%Y") if row else "")
        nv = tk.StringVar(value=row.name if row else "")
        for label, var, pad in (("วันที่  (วัน/เดือน/ปี)", dv, (20, 2)), ("ชื่อวันหยุด", nv, (12, 2))):
            ctk.CTkLabel(win, text=label, font=self.F(12), text_color=T.INK2).pack(anchor="w", padx=24, pady=pad)
            ctk.CTkEntry(win, textvariable=var, height=36, font=self.F(13), corner_radius=T.R_SM, fg_color=T.INSET,
                         border_width=0).pack(fill="x", padx=24)

        def ok():
            d = parse_ddmmyyyy(dv.get())
            if d is None or d.year != self.year:
                messagebox.showwarning(APP_NAME, "วันที่ไม่ถูกต้อง หรือไม่อยู่ในปี %d  (เช่น 12/08/%d)" % (self.year, self.year), parent=win)
                return
            if row and row.date != d:
                self.rows.pop(row.date, None)
            keep = row if row and row.date == d else None
            self.rows[d] = HolidayRow(d, nv.get().strip() or "วันหยุด", keep.source if keep else "กำหนดเอง", True, keep.note if keep else "")
            self._persist()
            win.destroy()
            self.refresh_table()

        T.solid_button(win, "บันทึก", ok, self.F(13, "bold"), 100, 38).pack(side="right", padx=24, pady=20)
        T.soft_button(win, "ยกเลิก", win.destroy, self.F(13), 84).pack(side="right")
        win.bind("<Return>", lambda e: ok())

    # ------------------------------------------------------------ แนบ PDF
    def import_pdf(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(title="เลือกไฟล์ประกาศวันหยุดประจำปี",
                                          filetypes=[("PDF หรือรูปภาพ", "*.pdf *.png *.jpg *.jpeg *.tif *.tiff"), ("ทุกไฟล์", "*.*")])
        if not path:
            return
        self._set_busy(True, "กำลังอ่านไฟล์ …")
        year = self.year

        def work():
            try:
                self.q.put(("pdf_done", import_document(path, year, progress=lambda m: self.q.put(("msg", m)))))
            except OcrUnavailable as e:
                self.q.put(("err", "ใช้ OCR ไม่ได้: %s" % e))
            except Exception as e:
                self.q.put(("err", "อ่านไฟล์ไม่สำเร็จ: %s" % e))

        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    def _apply_pdf(self, res):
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
                r.enabled, r.note = False, "ไม่อยู่ในประกาศ PDF"
                only_lib += 1
        self.last_text = res.text
        self._persist()
        self.refresh_table()
        bad = sum(1 for h in res.holidays if h.warn)
        msg = "%s อ่านได้ %d วัน · ตรงไลบรารี %d · ใหม่ %d · ปิดไว้ %d" % (
            "PDF" if res.method == "text" else "OCR", len(res.holidays), same, new, only_lib)
        if bad:
            msg += "\n⚠ %d แถวควรตรวจ" % bad
        if res.notes:
            msg += "\n" + " · ".join(n for n in res.notes if "ภาพสแกน" not in n)
        self.set_banner(msg.rstrip(), warn=bool(bad))

    def show_text(self):
        win = ctk.CTkToplevel(self, fg_color=T.CANVAS)
        win.title("ข้อความที่อ่านได้จากไฟล์")
        win.geometry("700x560")
        win.transient(self)
        box = ctk.CTkTextbox(win, font=self.F(12), wrap="word", fg_color=T.SURFACE, text_color=T.INK)
        box.pack(fill="both", expand=True, padx=14, pady=14)
        box.insert("1.0", self.last_text or "(ไม่มีข้อความ)")
        box.configure(state="disabled")

    # ------------------------------------------------------------ สร้างไฟล์
    def pick_out(self):
        p = filedialog.askdirectory(title="เลือกโฟลเดอร์สำหรับบันทึกผล")
        if p:
            self.out_dir = p
            self.project["out"] = p
            self.store.upsert(self.project)
            self.out_lbl.configure(text=self._short(p))

    def generate(self):
        if self.busy:
            return
        self.commit_year()
        if self.master_err:
            self.show_notice("⚠ %s" % self.master_err, kind="warn", buttons=[("แก้ไขโครงการ", self.edit_project)])
            return
        closed = {d: r.name for d, r in self.rows.items() if r.enabled}
        srcs = {d: r.source for d, r in self.rows.items() if r.enabled}
        if not closed and not messagebox.askyesno(APP_NAME, "ยังไม่มีวันหยุดที่เปิดใช้ สร้างต่อหรือไม่?"):
            return
        flagged = sum(1 for r in self.rows.values() if r.enabled and r.note.startswith("⚠"))
        if flagged and not messagebox.askyesno(APP_NAME, "ยังมี %d แถวที่ควรตรวจ (แถบเหลือง) สร้างต่อหรือไม่?" % flagged):
            return
        opts = projects.options_for(self.project, self.year, self.out_dir)
        try:
            Path(self.out_dir).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror(APP_NAME, "สร้างโฟลเดอร์ไม่ได้: %s" % e)
            return
        self.hide_notice()
        self._set_busy(True, "")

        def work():
            try:
                self.q.put(("gen_done", planner.generate(opts, closed, srcs, progress=lambda i, n, m: self.q.put(("prog", (i, n, m))))))
            except planner.PlanError as e:
                self.q.put(("err", str(e)))
            except Exception as e:
                self.q.put(("err", "เกิดข้อผิดพลาด: %s" % e))

        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    # ------------------------------------------------------------ แถบแจ้ง / สถานะ
    def show_notice(self, text, kind="ok", buttons=()):
        warn = kind == "warn"
        self.notice.configure(fg_color=T.WARN_BG if warn else T.ACCENT_SOFT)
        self.notice_lbl.configure(text=text, text_color=T.WARN if warn else T.ACCENT_H)
        for w in self.notice_btns.winfo_children():
            w.destroy()
        for label, cmd in buttons:
            ctk.CTkButton(self.notice_btns, text=label, command=cmd, height=28, corner_radius=T.R_SM, font=self.F(12, "bold"),
                          fg_color=T.SURFACE, hover_color=T.GHOST_H, text_color=T.WARN if warn else T.ACCENT_H).pack(side="left", padx=3, pady=6)
        self.notice.grid()

    def hide_notice(self):
        self.notice.grid_remove()

    def _show_result(self, res):
        self.result = res
        target = res.zip_path or res.out_dir
        self.show_notice("✓  %d ไฟล์ · %s รายการ  →  %s" % (len(res.files), "{:,}".format(res.total_rows), self._short(str(target), 52)),
                         buttons=[("เปิดโฟลเดอร์", lambda: open_path(res.out_dir)), ("ไฟล์ตรวจสอบ", lambda: open_path(res.check_path))])
        if res.warnings:
            self.set_banner("⚠ " + " | ".join(res.warnings[:3]), warn=True)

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
                    self.gen_btn.configure(text="กำลังสร้าง %d/%d" % (i, n))
                    self.status.configure(text="%s" % m)
                elif kind == "pdf_done":
                    self._set_busy(False)
                    self._apply_pdf(data)
                elif kind == "gen_done":
                    self._set_busy(False)
                    self.gen_btn.configure(text="สร้างไฟล์ปี %d" % self.year)
                    self._show_result(data)
                elif kind == "err":
                    self._set_busy(False)
                    self.gen_btn.configure(text="สร้างไฟล์ปี %d" % self.year)
                    messagebox.showerror(APP_NAME, data)
        except queue.Empty:
            pass
        if self.busy:
            self.after(100, self._poll)

    def _on_close(self):
        self.settings.update(year=self.year, hide_weekend=self.hide_weekend.get())
        save_settings(self.settings)
        self.store.save()
        self.destroy()


def main():
    App().mainloop()
