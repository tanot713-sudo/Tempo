"""หน้าต่างแก้ไขโครงการ (ชื่อ, แผนหลัก, Phase/วันประจำ/อุปกรณ์, รูปแบบชื่อไฟล์)"""
import copy
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from openpyxl.utils import column_index_from_string, get_column_letter

from . import APP_NAME, i18n, planner, projects, theme as T
from .config import DEFAULT_HEADERS, DEFAULT_LAYOUT, DEFAULT_PATTERNS, MONTH_FILE, SPLITS
from .i18n import t


def wd5():
    return [i18n.weekday(i) for i in range(5)]


def parse_days(text):
    out = []
    names = {}
    for lang in i18n.LANGS:                       # รับได้ทั้งชื่อไทยและอังกฤษ (ตัวเต็ม/ตัวย่อ)
        for i in range(5):
            names[i18n.WEEKDAYS[lang][i].lower()] = i
            names[i18n.WEEKDAYS_SHORT[lang][i].lower().rstrip(".")] = i
    for tok in [x for x in text.replace("、", ",").replace(" ", ",").split(",") if x.strip()]:
        key = tok.strip().lower().rstrip(".")
        if key not in names:
            raise ValueError(t("e_bad_day", tok=tok.strip()))
        out.append(names[key])
    return out


def parse_equipment(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.replace("\t", ",").split(",") if p.strip()]
        if len(parts) != 2:
            raise ValueError(t("e_bad_eq", i=i))
        out.append([parts[0], parts[1].upper()])
    return out


class ProjectEditor(ctk.CTkToplevel):
    def __init__(self, app, project, on_save):
        super().__init__(app, fg_color=T.CANVAS)
        self.app, self.F, self.on_save = app, app.F, on_save
        self.p = copy.deepcopy(project)
        self.title(t("e_title"))
        self.geometry("760x720")
        self.minsize(700, 600)
        self.transient(app)
        self.after(200, self.grab_set)
        self.bind("<Escape>", lambda e: self.destroy())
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
        T.solid_button(foot, t("ok"), self.save, self.F(13, "bold"), 110, 38).pack(side="right", padx=(8, 20), pady=11)
        T.soft_button(foot, t("cancel"), self.destroy, self.F(13), 90).pack(side="right", pady=11)
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(4, 0))

        # 1 ข้อมูลหลัก
        c = self._section(body, t("e_title"))
        c.grid_columnconfigure(1, weight=1)
        self.name_var = tk.StringVar(value=self.p["name"])
        self.master_var = tk.StringVar(value=projects.master_of(self.p))
        ctk.CTkLabel(c, text=t("e_name"), font=self.F(12), text_color=T.INK2).grid(row=0, column=0, sticky="w", padx=14, pady=(14, 4))
        self._entry(c, self.name_var).grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 14), pady=(14, 4))
        ctk.CTkLabel(c, text=t("e_master"), font=self.F(12), text_color=T.INK2).grid(row=1, column=0, sticky="w", padx=14, pady=4)
        self._entry(c, self.master_var, state="readonly").grid(row=1, column=1, sticky="ew", pady=4)
        T.soft_button(c, t("e_pick"), self.pick_master, self.F(12), 96, img="folder").grid(row=1, column=2, padx=14, pady=4)
        self.master_info = ctk.CTkLabel(c, text="", font=self.F(11), text_color=T.INK3, anchor="w", justify="left", wraplength=620)
        self.master_info.grid(row=2, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 12))

        # 2 Phase
        c = self._section(body, t("e_phases"))
        bar = ctk.CTkFrame(c, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(12, 0))
        T.soft_button(bar, t("e_add_phase"), self.add_phase, self.F(12), 84, img="plus").pack(side="left")
        T.ghost_button(bar, t("e_del_phase"), self.del_phase, self.F(12), 100).pack(side="left", padx=6)
        self.tabs = ctk.CTkTabview(c, fg_color="transparent", height=330, segmented_button_selected_color=T.SURFACE,
                                   segmented_button_selected_hover_color=T.SURFACE, text_color=T.INK,
                                   segmented_button_fg_color=T.INSET, segmented_button_unselected_color=T.INSET,
                                   segmented_button_unselected_hover_color=T.LINE)
        self.tabs.pack(fill="x", padx=8, pady=(0, 10))
        for ph, cfg in self.p["phases"].items():
            self._phase_tab(ph, cfg)

        # 3 กติกา
        c = self._section(body, t("e_rules"))
        self.skip_s = tk.BooleanVar(value=self.p.get("skip_songkran", True))
        self.skip_y = tk.BooleanVar(value=self.p.get("skip_year_end", True))
        ctk.CTkSwitch(c, text=t("e_songkran"), variable=self.skip_s, font=self.F(13),
                      progress_color=T.ACCENT).pack(anchor="w", padx=14, pady=(14, 6))
        ctk.CTkSwitch(c, text=t("e_yearend"), variable=self.skip_y, font=self.F(13),
                      progress_color=T.ACCENT).pack(anchor="w", padx=14, pady=(0, 14))

        # 4 ขั้นสูง
        self.adv_open = False
        self.adv_btn = T.ghost_button(body, "▸  " + t("e_adv"), self.toggle_adv, self.F(13, "bold"), anchor="w")
        self.adv_btn.pack(anchor="w", pady=(14, 0))
        self.adv = T.card(body)
        self._build_adv(self.adv)

    def _phase_tab(self, ph, cfg):
        tab = self.tabs.add(ph)
        tab.grid_columnconfigure(1, weight=1)
        wd = tk.StringVar(value=i18n.weekday(cfg.get("weekday", 2)))
        fb = tk.StringVar(value=", ".join(i18n.weekday(d) for d in cfg.get("fallback", [])))
        ctk.CTkLabel(tab, text=t("e_weekday"), font=self.F(12), text_color=T.INK2).grid(row=0, column=0, sticky="w", pady=4)
        ctk.CTkOptionMenu(tab, values=wd5(), variable=wd, width=140, height=32, font=self.F(13), corner_radius=T.R_SM,
                          fg_color=T.INSET, button_color=T.INSET, button_hover_color=T.LINE, text_color=T.INK,
                          dropdown_font=self.F(13)).grid(row=0, column=1, sticky="w", padx=10, pady=4)
        ctk.CTkLabel(tab, text=t("e_fallback"), font=self.F(12), text_color=T.INK2).grid(row=1, column=0, sticky="w", pady=4)
        self._entry(tab, fb).grid(row=1, column=1, sticky="ew", padx=10, pady=4)
        ctk.CTkLabel(tab, text=t("e_equipment"), font=self.F(12), text_color=T.INK2).grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 2))
        box = ctk.CTkTextbox(tab, height=170, font=self.F(12), corner_radius=T.R_SM, fg_color=T.INSET, text_color=T.INK)
        box.grid(row=3, column=0, columnspan=2, sticky="ew")
        box.insert("1.0", "\n".join("%s, %s" % (e, w) for e, w in cfg.get("equipment", [])))
        T.ghost_button(tab, t("e_from_master"), lambda b=box: self.fill_from_master(b), self.F(12), img="sheet", anchor="w"
                       ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.phase_w[ph] = {"wd": wd, "fb": fb, "box": box}

    def _build_adv(self, c):
        lay = dict(DEFAULT_LAYOUT, **self.p.get("layout", {}))
        self.v_file = tk.StringVar(value=self.p.get("file_pattern", DEFAULT_PATTERNS["file"]))
        self.v_folder = tk.StringVar(value=self.p.get("folder_pattern", DEFAULT_PATTERNS["folder"]))
        self.v_zip = tk.StringVar(value=self.p.get("zip_pattern", DEFAULT_PATTERNS["zip"]))
        self.v_year = tk.StringVar(value=self.p.get("year_pattern", DEFAULT_PATTERNS["year"]))
        self.split = self.p.get("split", "month")
        self.v_head = tk.StringVar(value=", ".join(self.p.get("headers", DEFAULT_HEADERS)))
        self.v_row = tk.StringVar(value=str(lay["first_row"]))
        self.v_col = tk.StringVar(value=get_column_letter(int(lay["first_col"])))
        self.v_weeks = tk.StringVar(value=str(lay["weeks"]))
        self.v_prefix = tk.StringVar(value=str(lay["code_prefix"]))
        c.grid_columnconfigure(1, weight=1)
        labels = {k: t("split_" + k) for k in SPLITS}
        ctk.CTkLabel(c, text=t("e_split"), font=self.F(12), text_color=T.INK2).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 4))
        seg = ctk.CTkSegmentedButton(c, values=[labels[k] for k in SPLITS], height=28, font=self.F(12),
                                     command=lambda v: self._set_split(next(k for k in SPLITS if labels[k] == v)),
                                     selected_color=T.SURFACE, selected_hover_color=T.SURFACE, unselected_color=T.INSET,
                                     unselected_hover_color=T.LINE, text_color=T.INK, fg_color=T.INSET)
        seg.set(labels.get(self.split, labels["month"]))
        seg.grid(row=0, column=1, sticky="w", pady=(12, 4))
        rows = ((t("e_file"), self.v_file), (t("e_year_file"), self.v_year), (t("e_folder"), self.v_folder),
                (t("e_zip"), self.v_zip), (t("e_headers"), self.v_head))
        self.pat_rows = {}
        for i, (label, v) in enumerate(rows, start=1):
            lb = ctk.CTkLabel(c, text=label, font=self.F(12), text_color=T.INK2)
            lb.grid(row=i, column=0, sticky="w", padx=14, pady=4)
            en = self._entry(c, v)
            en.grid(row=i, column=1, sticky="ew", padx=(0, 14), pady=4)
            self.pat_rows[str(v)] = (lb, en)
        self.example = ctk.CTkLabel(c, text="", font=self.F(11), text_color=T.INK3, anchor="w", justify="left")
        self.example.grid(row=6, column=0, columnspan=2, sticky="w", padx=14)
        for v in (self.v_file, self.v_year, self.v_folder, self.v_zip):
            v.trace_add("write", lambda *a: self._example())
        self._set_split(self.split)
        ctk.CTkLabel(c, text="{year}  {phase}  {n}  {mon}", font=self.F(11),
                     text_color=T.INK3).grid(row=7, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 10))
        sep = ctk.CTkFrame(c, fg_color=T.LINE, height=1)
        sep.grid(row=8, column=0, columnspan=2, sticky="ew", padx=14)
        lay_f = ctk.CTkFrame(c, fg_color="transparent")
        lay_f.grid(row=9, column=0, columnspan=2, sticky="ew", padx=10, pady=12)
        for label, v, w in ((t("e_first_row"), self.v_row, 60), (t("e_first_col"), self.v_col, 60),
                        (t("e_weeks"), self.v_weeks, 60), (t("e_prefix"), self.v_prefix, 70)):
            f = ctk.CTkFrame(lay_f, fg_color="transparent")
            f.pack(side="left", padx=4)
            ctk.CTkLabel(f, text=label, font=self.F(11), text_color=T.INK2).pack(anchor="w")
            self._entry(f, v, width=w).pack(anchor="w")

    def _set_split(self, split):
        """ซ่อนช่องชื่อไฟล์ที่ไม่ได้ใช้ (รายเดือน/รายปี)"""
        self.split = split
        for v, on in ((self.v_file, split != "year"), (self.v_year, split != "month")):
            for w in self.pat_rows[str(v)]:
                w.grid() if on else w.grid_remove()
        self._example()

    def _example(self):
        try:
            fo = self.v_folder.get().format(year=2027, phase="PH1")
            names = []
            if self.split != "year":
                names.append(self.v_file.get().format(n=1, mon=MONTH_FILE[0], phase="PH1", year=2027))
            if self.split != "month":
                names.append(self.v_year.get().format(phase="PH1", year=2027))
            self.example.configure(text="\n".join("%s/%s" % (fo, fn) for fn in names), text_color=T.INK3)
        except Exception:
            self.example.configure(text=t("e_bad_pattern"), text_color=T.DANGER)

    def toggle_adv(self):
        self.adv_open = not self.adv_open
        if self.adv_open:
            self.adv.pack(fill="x", pady=(4, 20))
            self.adv_btn.configure(text="▾  " + t("e_adv"))
        else:
            self.adv.pack_forget()
            self.adv_btn.configure(text="▸  " + t("e_adv"))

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
            self.master_info.configure(text=t("e_no_master"), text_color=T.WARN)
            return
        try:
            rules = planner.read_master(path, self._layout())
            self.master_rows = [(c, r["title"], r["tokens"]) for c, r in rules.items()]
            text = t("e_master_rows", n=len(rules), rows="   ".join("%s %s" % (c, "/".join(tk_)) for c, _, tk_ in self.master_rows))
            if path == projects.master_of(self.p):        # Phase ที่มีแผนหลักของตัวเอง (เปลี่ยนได้ที่หน้าแผนงาน PM)
                own = [(ph, projects.master_for(self.p, ph)) for ph in self.p.get("phases", {})]
                own = ["%s: %s" % (ph, Path(m).name) for ph, m in own if m and m != path]
                if own:
                    text += "\n" + t("e_phase_master", list=", ".join(own))
            self.master_info.configure(text=text, text_color=T.ACCENT_INK)
        except Exception as e:
            self.master_info.configure(text=t("e_master_fail", e=e), text_color=T.DANGER)

    def pick_master(self):
        p = filedialog.askopenfilename(parent=self, title=t("e_pick_title"), filetypes=[("Excel", "*.xlsx *.xlsm")])
        if p:
            self.master_var.set(p)
            self.p["bundled_master"] = False
            self._check_master()

    def fill_from_master(self, box):
        self._check_master()
        if not self.master_rows:
            messagebox.showinfo(APP_NAME, t("e_need_master"), parent=self)
            return
        if box.get("1.0", "end").strip() and not messagebox.askyesno(APP_NAME, t("e_replace"), parent=self):
            return
        box.delete("1.0", "end")
        box.insert("1.0", "\n".join("%s, %s" % (c, c) for c, _, _ in self.master_rows))

    def add_phase(self):
        name = ctk.CTkInputDialog(text=t("e_new_phase"), title=t("e_new_phase_title")).get_input()
        name = (name or "").strip()
        if not name:
            return
        if name in self.phase_w:
            messagebox.showwarning(APP_NAME, t("e_dup_phase"), parent=self)
            return
        self._phase_tab(name, {"weekday": 2, "fallback": [1, 4, 0], "equipment": []})
        self.tabs.set(name)

    def del_phase(self):
        if len(self.phase_w) <= 1:
            messagebox.showinfo(APP_NAME, t("e_keep_phase"), parent=self)
            return
        name = self.tabs.get()
        if messagebox.askyesno(APP_NAME, t("e_confirm_del_phase", name=name), parent=self):
            self.tabs.delete(name)
            self.phase_w.pop(name, None)

    # ---------------------------------------------------------------- บันทึก
    def save(self):
        p = copy.deepcopy(self.p)
        p["name"] = self.name_var.get().strip()
        mp = self.master_var.get().strip()
        new_master = bool(mp and mp != projects.master_of(self.p))
        if new_master:                      # เลือกแผนหลักใหม่ = ใช้กับทุก Phase
            p["master"], p["bundled_master"] = mp, False
        phases = {}
        try:
            for ph, w in self.phase_w.items():
                wd = wd5().index(w["wd"].get())
                fb = [d for d in parse_days(w["fb"].get()) if d != wd]
                phases[ph] = {"weekday": wd, "fallback": fb, "equipment": parse_equipment(w["box"].get("1.0", "end"))}
                keep = (self.p.get("phases", {}).get(ph) or {}).get("master")
                if keep and not new_master:
                    phases[ph]["master"] = keep
        except ValueError as e:
            messagebox.showwarning(APP_NAME, t("e_phase_err", ph=ph, e=e), parent=self)
            self.tabs.set(ph)
            return
        p["phases"] = phases
        p["skip_songkran"], p["skip_year_end"] = self.skip_s.get(), self.skip_y.get()
        p["file_pattern"], p["folder_pattern"], p["zip_pattern"] = self.v_file.get(), self.v_folder.get(), self.v_zip.get()
        p["split"], p["year_pattern"] = self.split, self.v_year.get()
        p["headers"] = [h.strip() for h in self.v_head.get().split(",")]
        p["layout"] = self._layout()
        errs = projects.validate(p)
        try:
            p["file_pattern"].format(n=1, mon="Jan", phase="P", year=2000)
            p["folder_pattern"].format(phase="P", year=2000)
            p["zip_pattern"].format(year=2000)
            p["year_pattern"].format(phase="P", year=2000)
        except Exception:
            errs.append(t("v_patterns"))
        if errs:
            messagebox.showwarning(APP_NAME, "\n".join(errs), parent=self)
            return
        if self.master_rows:
            known = {c for c, _, _ in self.master_rows}
            miss = sorted({w for cfg in phases.values() for _, w in cfg["equipment"] if w not in known})
            if miss and not messagebox.askyesno(APP_NAME, t("e_missing_rows", rows=", ".join(miss)), parent=self):
                return
        self.on_save(p)
        self.destroy()
