"""หน้าต่างแก้ไขโครงการ (ชื่อ, แผนหลัก, Phase/วันประจำ/อุปกรณ์, รูปแบบชื่อไฟล์)"""
import copy
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from openpyxl.utils import column_index_from_string, get_column_letter

from . import planner, projects, theme as T
from .config import DEFAULT_HEADERS, DEFAULT_LAYOUT, DEFAULT_PATTERNS, MONTH_FILE
from .thai_dates import THAI_WEEKDAYS

WD5 = THAI_WEEKDAYS[:5]


def parse_days(text):
    out = []
    for tok in [t for t in text.replace("、", ",").replace(" ", ",").split(",") if t.strip()]:
        tok = tok.strip()
        if tok not in WD5:
            raise ValueError("ไม่รู้จักวัน '%s' (ใช้ จันทร์ อังคาร พุธ พฤหัสบดี ศุกร์)" % tok)
        out.append(WD5.index(tok))
    return out


def parse_equipment(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.replace("\t", ",").split(",") if p.strip()]
        if len(parts) != 2:
            raise ValueError("บรรทัดที่ %d: ต้องเป็น  รหัสอุปกรณ์, แถวงาน  เช่น  AEP-CAR1, WI01" % i)
        out.append([parts[0], parts[1].upper()])
    return out


class ProjectEditor(ctk.CTkToplevel):
    def __init__(self, app, project, on_save):
        super().__init__(app, fg_color=T.CANVAS)
        self.app, self.F, self.on_save = app, app.F, on_save
        self.p = copy.deepcopy(project)
        self.title("โครงการ")
        self.geometry("760x720")
        self.minsize(700, 600)
        self.transient(app)
        self.after(200, self.grab_set)
        self.phase_w = {}
        self.master_rows = []
        self._build()
        self._check_master()

    # ---------------------------------------------------------------- โครง
    def _section(self, parent, title, hint=""):
        ctk.CTkLabel(parent, text=title, font=self.F(14, "bold"), text_color=T.INK).pack(anchor="w", padx=4, pady=(18, 0))
        if hint:
            ctk.CTkLabel(parent, text=hint, font=self.F(11), text_color=T.INK3, justify="left", anchor="w",
                         wraplength=640).pack(anchor="w", padx=4, pady=(0, 6))
        c = T.card(parent)
        c.pack(fill="x", pady=(4, 0))
        return c

    def _entry(self, parent, var, width=0, **kw):
        return ctk.CTkEntry(parent, textvariable=var, height=34, font=self.F(13), corner_radius=T.R_SM,
                            fg_color=T.INSET, border_width=0, text_color=T.INK, width=width, **kw)

    def _build(self):
        foot = ctk.CTkFrame(self, fg_color=T.SURFACE, corner_radius=0, height=60)
        foot.pack(side="bottom", fill="x")
        T.solid_button(foot, "บันทึก", self.save, self.F(13, "bold"), 110, 38).pack(side="right", padx=(8, 20), pady=11)
        T.soft_button(foot, "ยกเลิก", self.destroy, self.F(13), 90).pack(side="right", pady=11)
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(4, 0))

        # 1 ข้อมูลหลัก
        c = self._section(body, "โครงการ")
        c.grid_columnconfigure(1, weight=1)
        self.name_var = tk.StringVar(value=self.p["name"])
        self.master_var = tk.StringVar(value=projects.master_of(self.p))
        ctk.CTkLabel(c, text="ชื่อ", font=self.F(12), text_color=T.INK2).grid(row=0, column=0, sticky="w", padx=14, pady=(14, 4))
        self._entry(c, self.name_var).grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 14), pady=(14, 4))
        ctk.CTkLabel(c, text="แผนหลัก", font=self.F(12), text_color=T.INK2).grid(row=1, column=0, sticky="w", padx=14, pady=4)
        self._entry(c, self.master_var, state="readonly").grid(row=1, column=1, sticky="ew", pady=4)
        T.soft_button(c, "เลือกไฟล์…", self.pick_master, self.F(12), 96).grid(row=1, column=2, padx=14, pady=4)
        self.master_info = ctk.CTkLabel(c, text="", font=self.F(11), text_color=T.INK3, anchor="w", justify="left", wraplength=620)
        self.master_info.grid(row=2, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 12))

        # 2 Phase
        c = self._section(body, "Phase และอุปกรณ์")
        bar = ctk.CTkFrame(c, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(12, 0))
        T.soft_button(bar, "＋ Phase", self.add_phase, self.F(12), 84).pack(side="left")
        T.ghost_button(bar, "ลบ Phase นี้", self.del_phase, self.F(12), 100).pack(side="left", padx=6)
        self.tabs = ctk.CTkTabview(c, fg_color="transparent", height=330, segmented_button_selected_color=T.ACCENT,
                                   segmented_button_selected_hover_color=T.ACCENT_H, text_color=T.INK,
                                   segmented_button_unselected_color=T.INSET,
                                   segmented_button_unselected_hover_color=T.LINE)
        self.tabs.pack(fill="x", padx=8, pady=(0, 10))
        for ph, cfg in self.p["phases"].items():
            self._phase_tab(ph, cfg)

        # 3 กติกา
        c = self._section(body, "กติกา")
        self.skip_s = tk.BooleanVar(value=self.p.get("skip_songkran", True))
        self.skip_y = tk.BooleanVar(value=self.p.get("skip_year_end", True))
        ctk.CTkSwitch(c, text="ข้ามสัปดาห์สงกรานต์", variable=self.skip_s, font=self.F(13),
                      progress_color=T.ACCENT).pack(anchor="w", padx=14, pady=(14, 6))
        ctk.CTkSwitch(c, text="ข้ามสัปดาห์สิ้นปี", variable=self.skip_y, font=self.F(13),
                      progress_color=T.ACCENT).pack(anchor="w", padx=14, pady=(0, 14))

        # 4 ขั้นสูง
        self.adv_open = False
        self.adv_btn = T.ghost_button(body, "▸ ขั้นสูง", self.toggle_adv, self.F(13, "bold"), anchor="w")
        self.adv_btn.pack(anchor="w", pady=(14, 0))
        self.adv = T.card(body)
        self._build_adv(self.adv)

    def _phase_tab(self, ph, cfg):
        tab = self.tabs.add(ph)
        tab.grid_columnconfigure(1, weight=1)
        wd = tk.StringVar(value=THAI_WEEKDAYS[cfg.get("weekday", 2)])
        fb = tk.StringVar(value=", ".join(THAI_WEEKDAYS[d] for d in cfg.get("fallback", [])))
        ctk.CTkLabel(tab, text="วันประจำสัปดาห์", font=self.F(12), text_color=T.INK2).grid(row=0, column=0, sticky="w", pady=4)
        ctk.CTkOptionMenu(tab, values=WD5, variable=wd, width=140, height=32, font=self.F(13), corner_radius=T.R_SM,
                          fg_color=T.INSET, button_color=T.INSET, button_hover_color=T.LINE, text_color=T.INK,
                          dropdown_font=self.F(13)).grid(row=0, column=1, sticky="w", padx=10, pady=4)
        ctk.CTkLabel(tab, text="วันสำรอง", font=self.F(12), text_color=T.INK2).grid(row=1, column=0, sticky="w", pady=4)
        self._entry(tab, fb).grid(row=1, column=1, sticky="ew", padx=10, pady=4)
        ctk.CTkLabel(tab, text="อุปกรณ์ · รหัส, แถวงาน", font=self.F(12), text_color=T.INK2).grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 2))
        box = ctk.CTkTextbox(tab, height=170, font=self.F(12), corner_radius=T.R_SM, fg_color=T.INSET, text_color=T.INK)
        box.grid(row=3, column=0, columnspan=2, sticky="ew")
        box.insert("1.0", "\n".join("%s, %s" % (e, w) for e, w in cfg.get("equipment", [])))
        T.ghost_button(tab, "ดึงจากแผนหลัก", lambda b=box: self.fill_from_master(b), self.F(12), anchor="w"
                       ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.phase_w[ph] = {"wd": wd, "fb": fb, "box": box}

    def _build_adv(self, c):
        lay = dict(DEFAULT_LAYOUT, **self.p.get("layout", {}))
        self.v_file = tk.StringVar(value=self.p.get("file_pattern", DEFAULT_PATTERNS["file"]))
        self.v_folder = tk.StringVar(value=self.p.get("folder_pattern", DEFAULT_PATTERNS["folder"]))
        self.v_zip = tk.StringVar(value=self.p.get("zip_pattern", DEFAULT_PATTERNS["zip"]))
        self.v_head = tk.StringVar(value=", ".join(self.p.get("headers", DEFAULT_HEADERS)))
        self.v_row = tk.StringVar(value=str(lay["first_row"]))
        self.v_col = tk.StringVar(value=get_column_letter(int(lay["first_col"])))
        self.v_weeks = tk.StringVar(value=str(lay["weeks"]))
        self.v_prefix = tk.StringVar(value=str(lay["code_prefix"]))
        c.grid_columnconfigure(1, weight=1)
        rows = (("ชื่อไฟล์รายเดือน", self.v_file), ("โฟลเดอร์ย่อย", self.v_folder), ("ชื่อไฟล์ zip", self.v_zip),
                ("หัวคอลัมน์ (4 ช่อง)", self.v_head))
        for i, (t, v) in enumerate(rows):
            ctk.CTkLabel(c, text=t, font=self.F(12), text_color=T.INK2).grid(row=i, column=0, sticky="w", padx=14, pady=(12 if i == 0 else 4, 4))
            self._entry(c, v).grid(row=i, column=1, sticky="ew", padx=(0, 14), pady=(12 if i == 0 else 4, 4))
        self.example = ctk.CTkLabel(c, text="", font=self.F(11), text_color=T.INK3, anchor="w")
        self.example.grid(row=4, column=0, columnspan=2, sticky="w", padx=14)
        for v in (self.v_file, self.v_folder, self.v_zip):
            v.trace_add("write", lambda *a: self._example())
        self._example()
        ctk.CTkLabel(c, text="{year}  {phase}  {n}  {mon}", font=self.F(11),
                     text_color=T.INK3).grid(row=5, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 10))
        sep = ctk.CTkFrame(c, fg_color=T.LINE, height=1)
        sep.grid(row=6, column=0, columnspan=2, sticky="ew", padx=14)
        lay_f = ctk.CTkFrame(c, fg_color="transparent")
        lay_f.grid(row=7, column=0, columnspan=2, sticky="ew", padx=10, pady=12)
        for t, v, w in (("แถวแรก", self.v_row, 60), ("คอลัมน์ ม.ค. W1", self.v_col, 60),
                        ("สัปดาห์/เดือน", self.v_weeks, 60), ("คำนำหน้ารหัส", self.v_prefix, 70)):
            f = ctk.CTkFrame(lay_f, fg_color="transparent")
            f.pack(side="left", padx=4)
            ctk.CTkLabel(f, text=t, font=self.F(11), text_color=T.INK2).pack(anchor="w")
            self._entry(f, v, width=w).pack(anchor="w")

    def _example(self):
        try:
            fn = self.v_file.get().format(n=1, mon=MONTH_FILE[0], phase="PH1", year=2027)
            fo = self.v_folder.get().format(year=2027, phase="PH1")
            self.example.configure(text="%s/%s" % (fo, fn), text_color=T.INK3)
        except Exception:
            self.example.configure(text="รูปแบบไม่ถูกต้อง (ใช้ได้เฉพาะ {year} {phase} {n} {mon})", text_color=T.DANGER)

    def toggle_adv(self):
        self.adv_open = not self.adv_open
        if self.adv_open:
            self.adv.pack(fill="x", pady=(4, 20))
            self.adv_btn.configure(text="▾ ขั้นสูง")
        else:
            self.adv.pack_forget()
            self.adv_btn.configure(text="▸ ขั้นสูง")

    # ---------------------------------------------------------------- แผนหลัก / Phase
    def _layout(self):
        try:
            return {"first_row": int(self.v_row.get()), "first_col": column_index_from_string(self.v_col.get().strip().upper()),
                    "weeks": int(self.v_weeks.get()), "code_prefix": self.v_prefix.get().strip() or "WI"}
        except Exception:
            return dict(DEFAULT_LAYOUT)

    def _check_master(self):
        path = self.master_var.get()
        self.master_rows = []
        if not path:
            self.master_info.configure(text="ยังไม่เลือกแผนหลัก", text_color=T.WARN)
            return
        try:
            rules = planner.read_master(path, self._layout())
            self.master_rows = [(c, r["title"], r["tokens"]) for c, r in rules.items()]
            self.master_info.configure(
                text="%d แถวงาน:  %s" % (len(rules), "   ".join("%s %s" % (c, "/".join(t)) for c, _, t in self.master_rows)),
                text_color=T.ACCENT_H)
        except Exception as e:
            self.master_info.configure(text="อ่านแผนหลักไม่ได้: %s" % e, text_color=T.DANGER)

    def pick_master(self):
        p = filedialog.askopenfilename(parent=self, title="เลือกไฟล์แผนหลัก", filetypes=[("Excel", "*.xlsx *.xlsm")])
        if p:
            self.master_var.set(p)
            self.p["bundled_master"] = False
            self._check_master()

    def fill_from_master(self, box):
        self._check_master()
        if not self.master_rows:
            messagebox.showinfo("Tempo", "เลือกไฟล์แผนหลักที่อ่านได้ก่อน", parent=self)
            return
        if box.get("1.0", "end").strip() and not messagebox.askyesno("Tempo", "แทนที่รายการอุปกรณ์เดิม?", parent=self):
            return
        box.delete("1.0", "end")
        box.insert("1.0", "\n".join("%s, %s" % (c, c) for c, _, _ in self.master_rows))

    def add_phase(self):
        name = ctk.CTkInputDialog(text="ชื่อ Phase ใหม่ (เช่น PH3)", title="เพิ่ม Phase").get_input()
        name = (name or "").strip()
        if not name:
            return
        if name in self.phase_w:
            messagebox.showwarning("Tempo", "มี Phase ชื่อนี้แล้ว", parent=self)
            return
        self._phase_tab(name, {"weekday": 2, "fallback": [1, 4, 0], "equipment": []})
        self.tabs.set(name)

    def del_phase(self):
        if len(self.phase_w) <= 1:
            messagebox.showinfo("Tempo", "ต้องมีอย่างน้อย 1 Phase", parent=self)
            return
        name = self.tabs.get()
        if messagebox.askyesno("Tempo", "ลบ Phase %s ?" % name, parent=self):
            self.tabs.delete(name)
            self.phase_w.pop(name, None)

    # ---------------------------------------------------------------- บันทึก
    def save(self):
        p = copy.deepcopy(self.p)
        p["name"] = self.name_var.get().strip()
        mp = self.master_var.get().strip()
        if mp and mp != projects.master_of(self.p):
            p["master"], p["bundled_master"] = mp, False
        phases = {}
        try:
            for ph, w in self.phase_w.items():
                wd = WD5.index(w["wd"].get())
                fb = [d for d in parse_days(w["fb"].get()) if d != wd]
                phases[ph] = {"weekday": wd, "fallback": fb, "equipment": parse_equipment(w["box"].get("1.0", "end"))}
        except ValueError as e:
            messagebox.showwarning("Tempo", "Phase %s: %s" % (ph, e), parent=self)
            self.tabs.set(ph)
            return
        p["phases"] = phases
        p["skip_songkran"], p["skip_year_end"] = self.skip_s.get(), self.skip_y.get()
        p["file_pattern"], p["folder_pattern"], p["zip_pattern"] = self.v_file.get(), self.v_folder.get(), self.v_zip.get()
        p["headers"] = [h.strip() for h in self.v_head.get().split(",")]
        p["layout"] = self._layout()
        errs = projects.validate(p)
        try:
            p["file_pattern"].format(n=1, mon="Jan", phase="P", year=2000)
            p["folder_pattern"].format(phase="P", year=2000)
            p["zip_pattern"].format(year=2000)
        except Exception:
            errs.append("รูปแบบชื่อไฟล์/โฟลเดอร์/zip ใช้ได้เฉพาะ {year} {phase} {n} {mon}")
        if errs:
            messagebox.showwarning("Tempo", "\n".join(errs), parent=self)
            return
        if self.master_rows:
            known = {c for c, _, _ in self.master_rows}
            miss = sorted({w for cfg in phases.values() for _, w in cfg["equipment"] if w not in known})
            if miss and not messagebox.askyesno("Tempo", "ไม่พบแถวงานเหล่านี้ในแผนหลัก: %s\nบันทึกต่อหรือไม่?" % ", ".join(miss), parent=self):
                return
        self.on_save(p)
        self.destroy()
