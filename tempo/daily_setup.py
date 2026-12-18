"""หน้าต่างสร้าง/แก้ไขโครงการแผนรายวัน: ชื่อ + ไฟล์แผนส่งลูกค้า (ชีตแบบ 22) + ไฟล์ CMMS ของเดือนต้นแบบ"""
import copy
import queue
import threading
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import APP_NAME, daily, i18n, theme as T
from .i18n import t


class DailySetup(ctk.CTkToplevel):
    def __init__(self, app, project, on_save):
        super().__init__(app, fg_color=T.CANVAS)
        self.app, self.F, self.on_save = app, app.F, on_save
        self.p = copy.deepcopy(project) if project else daily.new_project(t("ds_title"), uuid.uuid4().hex[:8])
        self.new_report, self.new_cmms = None, None
        self.q = queue.Queue()
        self.title(t("ds_title"))
        self.geometry("640x430")
        self.minsize(560, 400)
        self.transient(app)
        self.after(200, self.grab_set)
        self.bind("<Escape>", lambda e: self.destroy())
        self._build()

    def _build(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=(20, 8))
        lab = dict(font=self.F(13, "bold"), text_color=T.INK, anchor="w")
        ctk.CTkLabel(body, text=t("ds_name"), **lab).pack(fill="x")
        self.name = ctk.StringVar(value=self.p.get("name", ""))
        ctk.CTkEntry(body, textvariable=self.name, height=36, font=self.F(13), corner_radius=T.R_SM, fg_color=T.INSET,
                     border_width=0, text_color=T.INK).pack(fill="x", pady=(4, 16))

        ctk.CTkLabel(body, text=t("ds_report"), **lab).pack(fill="x")
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0))
        self.rep_lbl = ctk.CTkLabel(row, text="", font=self.F(12), text_color=T.INK2, anchor="w")
        self.rep_lbl.pack(side="left", fill="x", expand=True)
        T.outline_button(row, t("ds_pick_file"), self.pick_report, self.F(12)).pack(side="right")
        self.rep_info = ctk.CTkLabel(body, text="", font=self.F(11), text_color=T.INK3, anchor="w")
        self.rep_info.pack(fill="x", pady=(2, 16))

        ctk.CTkLabel(body, text=t("ds_cmms"), **lab).pack(fill="x")
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0))
        self.cm_lbl = ctk.CTkLabel(row, text="", font=self.F(12), text_color=T.INK2, anchor="w")
        self.cm_lbl.pack(side="left", fill="x", expand=True)
        T.outline_button(row, t("ds_pick_folder"), self.pick_cmms_dir, self.F(12)).pack(side="right")
        T.outline_button(row, t("ds_pick_zip"), self.pick_cmms_zip, self.F(12)).pack(side="right", padx=(0, 8))
        self.cm_info = ctk.CTkLabel(body, text="", font=self.F(11), text_color=T.INK3, anchor="w")
        self.cm_info.pack(fill="x", pady=(2, 12))
        ctk.CTkLabel(body, text=t("ds_hint"), font=self.F(11), text_color=T.INK3, anchor="w", justify="left",
                     wraplength=580).pack(fill="x")

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=24, pady=(0, 18))
        self.status = ctk.CTkLabel(foot, text="", font=self.F(12), text_color=T.INK3)
        self.status.pack(side="left")
        self.ok_btn = T.solid_button(foot, t("save"), self.save, self.F(13, "bold"))
        self.ok_btn.pack(side="right")
        T.outline_button(foot, t("cancel"), self.destroy, self.F(13)).pack(side="right", padx=(0, 10))
        self._refresh()

    def _month(self, y, m):
        return "%s %d" % (i18n.month_name(m), y)

    def _refresh(self):
        rep = self.new_report or self.p.get("report_name") or (Path(self.p["report"]).name if self.p.get("report") else "")
        cm = self.new_cmms or self.p.get("cmms_name") or ""
        self.rep_lbl.configure(text=self.app._short(str(rep), 52) if rep else "—")
        self.cm_lbl.configure(text=self.app._short(str(cm), 40) if cm else "—")
        if not self.new_report and self.p.get("report") and Path(self.p["report"]).exists():
            try:
                r = daily.read_report(self.p["report"])
                self.rep_info.configure(text=t("ds_info_report", sheet=r.title, n=len(r.rows), month=self._month(r.year, r.month)))
            except Exception as e:
                self.rep_info.configure(text="⚠ %s" % e)
        if not self.new_cmms and self.p.get("cmms") and Path(self.p["cmms"]).exists():
            try:
                c = daily.read_cmms(self.p["cmms"])
                self.cm_info.configure(text=t("ds_info_cmms", files=len(c.files), n=sum(len(f.rows) for f in c.files),
                                              month=self._month(c.year, c.month)))
            except Exception as e:
                self.cm_info.configure(text="⚠ %s" % e)

    def pick_report(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Excel", "*.xlsx *.xlsm")])
        if path:
            self.new_report = path
            self.rep_info.configure(text="")
            self._refresh()

    def pick_cmms_zip(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Zip", "*.zip"), ("Excel", "*.xlsx")])
        if path:
            self.new_cmms = path
            self.cm_info.configure(text="")
            self._refresh()

    def pick_cmms_dir(self):
        path = filedialog.askdirectory(parent=self)
        if path:
            self.new_cmms = path
            self.cm_info.configure(text="")
            self._refresh()

    def save(self):
        name = self.name.get().strip()
        if not name:
            messagebox.showerror(APP_NAME, t("v_name"), parent=self)
            return
        if not (self.new_report or self.p.get("report")) or not (self.new_cmms or self.p.get("cmms")):
            messagebox.showerror(APP_NAME, t("ds_need"), parent=self)
            return
        self.p["name"] = name
        self.ok_btn.configure(state="disabled")
        self.status.configure(text=t("ds_reading"))
        dest = daily.template_dir(self.p["id"])
        rep, cm = self.new_report, self.new_cmms

        def work():
            try:
                if rep:
                    self.p["report"] = str(daily.import_report(rep, dest))
                    self.p["report_name"] = Path(rep).name
                if cm:
                    self.p["cmms"] = str(daily.import_cmms(cm, dest))
                    self.p["cmms_name"] = Path(cm).name
                daily.read_report(self.p["report"])
                daily.read_cmms(self.p["cmms"])
                self.q.put(("ok", None))
            except Exception as e:
                self.q.put(("err", str(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(100, self._poll)

    def _poll(self):
        try:
            kind, data = self.q.get_nowait()
        except queue.Empty:
            self.after(100, self._poll)
            return
        if kind == "err":
            self.ok_btn.configure(state="normal")
            self.status.configure(text="")
            messagebox.showerror(APP_NAME, data, parent=self)
            return
        p = self.p
        self.destroy()
        self.on_save(p)
