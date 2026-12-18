"""แกนสร้างไฟล์ Import PM รายเดือน (PH1/PH2) จากแผนหลัก + วันหยุด"""
import copy
import datetime as dt
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from .config import DEFAULT_HEADERS, DEFAULT_LAYOUT, DEFAULT_PATTERNS, MONTH_FILE
from .thai_dates import THAI_WEEKDAYS
from .i18n import t

MANUAL_MOVE, MANUAL_SKIP = "ย้ายเอง", "ข้ามเอง"     # เหตุผลในไฟล์ตรวจสอบ (เนื้อหาไฟล์เป็นไทยเสมอ)


@dataclass
class Options:
    year: int
    master_path: str
    out_dir: str
    phases: dict
    skip_songkran: bool = True
    skip_year_end: bool = True
    make_zip: bool = True
    layout: dict = None
    file_pattern: str = DEFAULT_PATTERNS["file"]
    folder_pattern: str = DEFAULT_PATTERNS["folder"]
    zip_pattern: str = DEFAULT_PATTERNS["zip"]
    headers: list = None
    project_name: str = ""
    overrides: dict = None          # {phase: {"YYYY-MM-DD" วันเดิม: "YYYY-MM-DD" วันใหม่ | "skip"}}
    split: str = "month"            # month | year | both
    year_pattern: str = DEFAULT_PATTERNS["year"]
    masters: dict = None            # {phase: แผนหลักของ Phase นั้น} (ไม่มี = master_path)
    notes: dict = None              # {phase: {"YYYY-MM-DD" วันเดิม: หมายเหตุของการย้าย/ข้ามเอง}}


@dataclass
class Result:
    out_dir: Path
    zip_path: Path = None
    check_path: Path = None
    files: list = field(default_factory=list)
    log: list = field(default_factory=list)       # (phase, วันเดิม, วันใหม่|None, การดำเนินการ, เหตุผล)
    summary: list = field(default_factory=list)   # (phase, เดือน, จำนวนรายการ, วันที่ใช้)
    warnings: list = field(default_factory=list)
    total_rows: int = 0


class PlanError(Exception):
    pass


# ------------------------------------------------------------------ แผนหลัก
_MASTER_CACHE = {}


def read_master(path, layout=None):
    """อ่านแผนหลัก (จำผลไว้ตามไฟล์ + เวลาแก้ไข: เปิดไฟล์ Excel ใหม่เฉพาะเมื่อไฟล์เปลี่ยน)"""
    lay = dict(DEFAULT_LAYOUT, **(layout or {}))
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size, tuple(sorted((k, str(v)) for k, v in lay.items())))
    except OSError:
        key = None
    if key in _MASTER_CACHE:
        return copy.deepcopy(_MASTER_CACHE[key])
    rules = _read_master(path, lay)
    if key:
        if len(_MASTER_CACHE) > 16:
            _MASTER_CACHE.clear()
        _MASTER_CACHE[key] = copy.deepcopy(rules)
    return rules


def _read_master(path, lay):
    first_row, first_col, weeks = int(lay["first_row"]), int(lay["first_col"]), int(lay["weeks"])
    prefix = str(lay["code_prefix"]).upper()
    try:
        ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    except Exception as e:
        raise PlanError(t("p_open_fail", e=e))
    rules = {}
    for r in range(first_row, ws.max_row + 1):
        code = ws.cell(r, 1).value
        if not code or not str(code).strip().upper().startswith(prefix):
            continue
        code = str(code).strip().upper()
        period = str(ws.cell(r, 4).value or "")
        tokens = [t.upper() for t in re.split(r"[,\s]+", period) if t.strip()]
        cells = {}
        for m in range(1, 13):
            for sl in range(1, weeks + 1):
                v = ws.cell(r, first_col + (m - 1) * weeks + (sl - 1)).value
                v = str(v).strip().upper() if v else ""
                if v:
                    cells[(m, sl)] = v
        rules[code] = {"title": ws.cell(r, 2).value, "tokens": tokens, "cells": cells, "weeks": weeks}
    if not rules:
        raise PlanError(t("p_no_rows", prefix=prefix))
    return rules


# ------------------------------------------------------------------ วันที่
def skip_weeks(year, skip_songkran, skip_year_end):
    weeks = {}
    if skip_songkran:
        for day in (13, 14, 15):
            weeks[dt.date(year, 4, day).isocalendar()[:2]] = "สัปดาห์สงกรานต์"
    if skip_year_end:
        weeks[dt.date(year, 12, 31).isocalendar()[:2]] = "สัปดาห์สิ้นปี"
    return weeks


def valid_target(d, month, closed):
    return d.month == month and d.weekday() < 5 and d not in closed


def month_slots(year, month, weekday, fallback, closed, skipw, overrides=None, notes=None):
    """ทุกวันประจำสัปดาห์ของเดือน -> [(วันเดิม, วันใหม่|None, kind, เหตุผล)]
    kind: ok | shift | skip | manual (ผู้ใช้ย้ายเอง) | mskip (ผู้ใช้ข้ามเอง)
    overrides: {"YYYY-MM-DD": "YYYY-MM-DD" | "skip"} ของ Phase นี้ — ค่าที่ใช้ไม่ได้แล้ว (เช่นวันใหม่กลายเป็นวันหยุด) ถูกข้ามไป"""
    out = _auto_slots(year, month, weekday, fallback, closed, skipw)
    if not overrides:
        return out
    notes = notes or {}
    taken = {new for _, new, _, _ in out if new}
    res = []
    for old, new, kind, why in out:
        ov = overrides.get(old.isoformat())
        note = notes.get(old.isoformat())
        if ov == "skip":
            res.append((old, None, "mskip", note or MANUAL_SKIP))
            taken.discard(new)
            continue
        if ov:
            try:
                target = dt.date.fromisoformat(ov)
            except ValueError:
                target = None
            if target and target != new and valid_target(target, month, closed) and target not in taken:
                taken.discard(new)
                taken.add(target)
                res.append((old, target, "manual", note or MANUAL_MOVE))
                continue
        res.append((old, new, kind, why))
    return res


def _auto_slots(year, month, weekday, fallback, closed, skipw):
    d = dt.date(year, month, 1)
    out = []
    while d.month == month:
        if d.weekday() == weekday:
            wk = d.isocalendar()[:2]
            if wk in skipw:
                out.append((d, None, "skip", skipw[wk]))
            elif d not in closed:
                out.append((d, d, "ok", ""))
            else:
                new = None
                for wd in fallback:
                    cand = d + dt.timedelta(days=wd - weekday)
                    if cand.month == month and cand.weekday() < 5 and cand not in closed:
                        new = cand
                        break
                if new:
                    out.append((d, new, "shift", closed[d]))
                else:
                    out.append((d, None, "skip", closed[d]))
        d += dt.timedelta(days=1)
    return out


def month_dates(year, month, weekday, fallback, closed, skipw, log, phase, overrides=None, notes=None):
    """วันประจำสัปดาห์ของเดือนนั้น หลังเลี่ยงวันหยุด/ข้ามสัปดาห์/ที่ผู้ใช้ย้ายเอง"""
    out = []
    for old, new, kind, why in month_slots(year, month, weekday, fallback, closed, skipw, overrides, notes):
        if kind == "ok":
            out.append(new)
        elif kind in ("shift", "manual"):
            out.append(new)
            log.append((phase, old, new, "เลื่อน" if kind == "shift" else MANUAL_MOVE, why))
        elif kind == "mskip":
            log.append((phase, old, None, MANUAL_SKIP, why))
        else:
            log.append((phase, old, None, "ข้าม" if why in ("สัปดาห์สงกรานต์", "สัปดาห์สิ้นปี") else "ข้าม (ไม่มีวันว่างในสัปดาห์)", why))
    return sorted(out)


def preview(year, phases, closed, skip_songkran=True, skip_year_end=True, overrides=None, notes=None):
    """พรีวิวทั้งปีโดยไม่เขียนไฟล์: {phase: {เดือน: [slots]}}"""
    skipw = skip_weeks(year, skip_songkran, skip_year_end)
    ov, nt = overrides or {}, notes or {}
    return {ph: {m: month_slots(year, m, cfg["weekday"], cfg["fallback"], closed, skipw, ov.get(ph), nt.get(ph)) for m in range(1, 13)}
            for ph, cfg in phases.items()}


def events_for(rule, month, dates, warn, label):
    """คืน [(policy_no, date)] ของอุปกรณ์หนึ่งตัวในหนึ่งเดือน"""
    pol = {t: i + 1 for i, t in enumerate(rule["tokens"])}
    out = []
    if "W1" in pol:
        out += [(pol["W1"], d) for d in dates]
    for slot in range(1, rule.get("weeks", 4) + 1):
        txt = rule["cells"].get((month, slot), "")
        if txt in ("", "W1"):
            continue
        if slot > len(dates):
            warn.append(t("p_slot", label=label, m=month, slot=slot, n=len(dates)))
            continue
        d = dates[slot - 1]
        if txt in ("M", "M1"):
            lv = ["M1"]
        elif txt == "M3":
            lv = ["M1", "M3"]
        elif txt == "Y1":
            lv = ["M1"] + (["M3"] if month % 3 == 0 else []) + ["Y1"]
        else:
            warn.append(t("p_token", label=label, m=month, slot=slot, txt=txt))
            lv = []
        for lvl in lv:
            if lvl in pol:
                out.append((pol[lvl], d))
    return sorted(set(out))


# ------------------------------------------------------------------ เขียนไฟล์
def write_month_xlsx(path, rows, headers=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(list(headers or DEFAULT_HEADERS))
    for eq, pol, d in rows:
        dd = dt.datetime(d.year, d.month, d.day)
        ws.append([eq, pol, dd, dd])
    for r in range(2, ws.max_row + 1):
        ws.cell(r, 3).number_format = "mm-dd-yy"
        ws.cell(r, 4).number_format = "mm-dd-yy"
    ws.column_dimensions["A"].width = 21.7
    ws.column_dimensions["C"].width = 10.7
    ws.column_dimensions["D"].width = 10.7
    wb.save(path)


def write_check_xlsx(path, res, closed, sources):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "วันที่ถูกเลื่อน-ข้าม"
    ws.append(["Phase", "วันประจำเดิม", "วัน", "วันที่ใหม่", "วัน (ใหม่)", "การดำเนินการ", "เหตุผล"])
    for ph, old, new, act, why in sorted(res.log, key=lambda x: (x[0], x[1])):
        ws.append([ph, old, THAI_WEEKDAYS[old.weekday()], new, THAI_WEEKDAYS[new.weekday()] if new else "", act, why])
    for row in ws.iter_rows(min_row=2):
        row[1].number_format = row[3].number_format = "dd/mm/yyyy"
    ws2 = wb.create_sheet("วันหยุดที่ใช้")
    ws2.append(["วันที่", "วัน", "ชื่อวันหยุด", "ที่มา"])
    for d in sorted(closed):
        ws2.append([d, THAI_WEEKDAYS[d.weekday()], closed[d], (sources or {}).get(d, "")])
        ws2.cell(ws2.max_row, 1).number_format = "dd/mm/yyyy"
    ws3 = wb.create_sheet("สรุปรายเดือน")
    ws3.append(["Phase", "เดือน", "จำนวนรายการ", "วันประจำสัปดาห์ที่ใช้"])
    for s in res.summary:
        ws3.append(list(s))
    if res.warnings:
        ws4 = wb.create_sheet("คำเตือน")
        for w in res.warnings:
            ws4.append([w])
    for w_ in wb.worksheets:
        for col, wd in zip("ABCDEFG", (10, 16, 18, 16, 18, 26, 60)):
            w_.column_dimensions[col].width = wd
    wb.save(path)


def generate(opts, closed, sources=None, progress=None):
    """closed: {date: ชื่อวันหยุด} (เฉพาะรายการที่เปิดใช้)  progress(i, total, msg)"""
    year = opts.year
    cache = {}

    def rules_for(ph):
        path = str((opts.masters or {}).get(ph) or opts.master_path)
        if path not in cache:
            cache[path] = read_master(path, opts.layout)
        return cache[path]
    skipw = skip_weeks(year, opts.skip_songkran, opts.skip_year_end)
    out_dir = Path(opts.out_dir)
    res = Result(out_dir=out_dir)
    total_steps = len(opts.phases) * 12
    step = 0
    for ph, cfg in opts.phases.items():
        folder = opts.folder_pattern.format(year=year, phase=ph)
        (out_dir / folder).mkdir(parents=True, exist_ok=True)
        year_rows = []
        rules = rules_for(ph)
        for m in range(1, 13):
            dates = month_dates(year, m, cfg["weekday"], cfg["fallback"], closed, skipw, res.log, ph,
                                (opts.overrides or {}).get(ph), (opts.notes or {}).get(ph))
            rows = []
            for eq, wi in cfg["equipment"]:
                if wi.upper() not in rules:
                    raise PlanError(t("p_missing", wi=wi, eq=eq, ph=ph))
                for pol, d in events_for(rules[wi.upper()], m, dates, res.warnings, eq):
                    rows.append((eq, pol, d))
            for _, _, d in rows:
                assert d.weekday() < 5 and d not in closed, "วันที่ไม่ถูกต้อง %s" % d
            year_rows += rows
            if opts.split != "year":
                fn = opts.file_pattern.format(n=m, mon=MONTH_FILE[m - 1], phase=ph, year=year)
                p = out_dir / folder / fn
                write_month_xlsx(p, rows, opts.headers)
                res.files.append((p, "%s/%s" % (folder, fn)))
            res.total_rows += len(rows)
            res.summary.append((ph, m, len(rows), ", ".join(d.strftime("%d/%m (%a)") for d in dates)))
            step += 1
            if progress:
                progress(step, total_steps, t("p_progress", ph=ph, m=m))
        if opts.split in ("year", "both"):              # ไฟล์เดียวทั้งปี รูปแบบเดียวกับไฟล์รายเดือน เรียง ม.ค. -> ธ.ค.
            fn = opts.year_pattern.format(phase=ph, year=year)
            p = out_dir / folder / fn
            write_month_xlsx(p, year_rows, opts.headers)
            res.files.append((p, "%s/%s" % (folder, fn)))
    if opts.make_zip:
        res.zip_path = out_dir / opts.zip_pattern.format(year=year)
        with zipfile.ZipFile(res.zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for p, arc in res.files:
                z.write(p, arc)
    res.check_path = out_dir / ("%d_check.xlsx" % year)
    write_check_xlsx(res.check_path, res, closed, sources)
    return res
