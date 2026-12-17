"""ส่งออกแผน PM (ตารางเดียวกับหน้าแรก) เป็น Excel หรือ PDF — แยกจากไฟล์ Import PM ที่ใช้นำเข้า CMMS
PDF: เขียนเป็น HTML แล้วให้ Edge/Chrome แบบไม่เปิดหน้าต่างพิมพ์เป็น PDF (ตัวอักษรไทยถูกต้อง ไม่ต้องแถมฟอนต์)
ไม่พบเบราว์เซอร์ = เปิด HTML ให้สั่งพิมพ์เอง"""
import datetime as dt
import html
import io
import os
import shutil
import subprocess
import sys
import tempfile
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import i18n, plan_model, planner, projects
from .config import DEFAULT_LAYOUT
from .i18n import t

# สีพิมพ์ (โหมดสว่างเสมอ)
CHIP = {"W": ("E3E8EE", "3D4A5C"), "M": ("0E7C86", "FFFFFF"), "M3": ("2F5FB3", "FFFFFF"), "Y": ("E07B00", "FFFFFF")}
HEAD = {"shift": ("FFE7BF", "8A4B00"), "manual": ("E3F3F4", "0B6A73"), "skip": ("F2F4F7", "A9B3C1"), "mskip": ("F2F4F7", "A9B3C1")}
EMPTY, LINE, HEADBG = "F2F4F7", "D3DAE3", "F8FAFC"


def plans(project, year, closed, month=None):
    out = []
    for ph in project["phases"]:
        p = plan_model.build(project, year, closed, ph)
        out.append((p, p.month_cols(month)))
    return out


def base_name(project, year, month):
    tail = "%d-%02d" % (year, month) if month else str(year)
    return "%s PM plan %s" % (projects.safe_name(project["name"]), tail)


def _title(project, plan, month):
    wd = i18n.weekday(project["phases"][plan.phase]["weekday"])
    when = ("%s %d" % (i18n.month_name(month), plan.year)) if month else t("year_whole", y=plan.year)
    return "%s · %s %s · %s" % (project["name"], plan.phase, wd, when)


def _sub(c):
    if c.skipped:
        return t("g_skip")
    if c.kind in ("shift", "manual"):
        return "W%d %s" % (c.n, i18n.weekday(c.new.weekday(), True))
    return "W%d" % c.n


def _change_text(c):
    old = "%s %d %s" % (i18n.weekday(c.old.weekday(), True), c.old.day, i18n.month_short(c.old.month))
    new = ("%s %d %s" % (i18n.weekday(c.new.weekday(), True), c.new.day, i18n.month_short(c.new.month))) if c.new else t("skip_week_lbl")
    kind = t("tag_manual") if c.kind in ("manual", "mskip") else ""
    return old, new, kind, plan_model.reason(c)


# ---------------------------------------------------------------------- Excel
# ไฟล์ Excel ของแผน PM = แบบฟอร์มแผนหลักของ Phase นั้น (PM PLAN DLT MA PHASE-I / II (12 Month)) ทุกอย่าง
# คัดลอกค่า สี ฟอนต์ ขนาดคอลัมน์ โลโก้ และการตั้งหน้าพิมพ์มาจากไฟล์แผนหลัก แล้วใส่วันที่จริงของปีนั้นเพิ่ม 1 แถวใต้ W1-W4
# เดือนที่มีวัน PM 5 วันได้คอลัมน์ที่ 5 (งาน W1) · สัปดาห์ที่ข้าม = คอลัมน์สีเทา · วันที่เลื่อน/ย้ายเอง = ช่องวันที่มีสี
X_SHIFT, X_MANUAL, X_SKIP = "FFE7BF", "CDEFF1", "D9D9D9"


def _copy_style(src, dst):
    if src is None or not src.has_style:
        return
    dst.font, dst.fill, dst.border = copy(src.font), copy(src.fill), copy(src.border)
    dst.alignment, dst.number_format, dst.protection = copy(src.alignment), src.number_format, copy(src.protection)


def _short_date(d):
    return "%d %s" % (d.day, i18n.month_short(d.month))


def _master_sheet(wb, project, plan, vis, month):
    src = openpyxl.load_workbook(projects.master_for(project, plan.phase)).worksheets[0]
    lay = dict(DEFAULT_LAYOUT, **(project.get("layout") or {}))
    fr, fc, weeks = int(lay["first_row"]), int(lay["first_col"]), int(lay["weeks"])
    hr = fr - 1                                                # แถว W1-W4
    end_src = fc + 12 * weeks                                  # คอลัมน์แรกหลังเดือน ธ.ค. ในแผนหลัก
    months = [m for m in range(1, 13) if month in (None, m)]
    per = {m: [plan.cols[i] for i in vis if plan.cols[i].month == m] for m in months}
    start, col = {}, fc
    for m in months:
        start[m] = col
        col += max(len(per[m]), 1)
    end_new = col
    last_src = max(src.max_column, end_src - 1)

    def src_col(m, k):                                        # คอลัมน์ต้นแบบของช่องที่ k (0..) ในเดือน m
        return fc + (m - 1) * weeks + min(k, weeks - 1)

    def map_col(c):                                           # คอลัมน์ของแผนหลัก -> คอลัมน์ในไฟล์ใหม่
        if c < fc:
            return c
        if c >= end_src:
            return end_new + (c - end_src)
        m, k = (c - fc) // weeks + 1, (c - fc) % weeks
        if m not in start:
            return start[months[0]] if m < months[0] else end_new - 1
        return start[m] + min(k, len(per[m]) - 1)

    def map_row(r):
        return r if r <= hr else r + 1

    ws = wb.create_sheet(plan.phase)
    codes = {}
    for r in range(fr, src.max_row + 1):
        v = src.cell(r, 1).value
        if v and str(v).strip().upper().startswith(str(lay["code_prefix"]).upper()):
            codes[r] = str(v).strip().upper()
    rules = planner.read_master(projects.master_for(project, plan.phase), project.get("layout"))
    for r in range(1, src.max_row + 1):
        nr = map_row(r)
        for c in list(range(1, fc)) + list(range(end_src, last_src + 1)):
            s_cell = src.cell(r, c)
            d = ws.cell(nr, map_col(c), s_cell.value)
            _copy_style(s_cell, d)
        for m in months:
            for k, cl in enumerate(per[m] or [None]):
                sc = src_col(m, k)
                s_cell = src.cell(r, sc)
                val = s_cell.value
                if r == hr:
                    val = t("g_skip") if cl and cl.skipped else ("W%d" % cl.n if cl else val)
                elif r in codes and cl is not None:
                    rule = rules.get(codes[r], {})
                    if cl.skipped:
                        val = None
                    elif cl.n <= weeks:
                        s_cell = src.cell(r, fc + (m - 1) * weeks + cl.n - 1)
                        val = s_cell.value
                    else:                                       # วัน PM วันที่ 5 ของเดือน: มีแต่งาน W1
                        val = "W1" if "W1" in rule.get("tokens", []) else None
                        for j in range(weeks):                  # ใช้รูปแบบจากช่องที่มีค่าเดียวกันในเดือนนั้น
                            cand = src.cell(r, fc + (m - 1) * weeks + j)
                            if (str(cand.value or "").strip().upper() or None) == val:
                                s_cell = cand
                                break
                elif r >= fr and r not in codes:
                    val = s_cell.value if k < weeks else None
                d = ws.cell(nr, start[m] + k, val)
                _copy_style(s_cell, d)
                if cl is not None and cl.skipped and r >= fr and r in codes:
                    d.fill = PatternFill("solid", fgColor=X_SKIP)
    # แถววันที่จริง (ใต้ W1-W4)
    dr = hr + 1
    for c in range(1, fc):
        _copy_style(src.cell(hr, c), ws.cell(dr, c))
    for m in months:
        for k, cl in enumerate(per[m]):
            d = ws.cell(dr, start[m] + k, _short_date(cl.day) if not cl.skipped else _short_date(cl.old))
            _copy_style(src.cell(hr, src_col(m, k)), d)
            d.alignment = copy(d.alignment)
            d.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True, text_rotation=0 if month else 90)
            if cl.skipped:
                d.fill = PatternFill("solid", fgColor=X_SKIP)
                d.font = Font(name=d.font.name, sz=d.font.sz, strike=True, color="7F7F7F")
            elif cl.kind == "shift":
                d.fill = PatternFill("solid", fgColor=X_SHIFT)
            elif cl.kind == "manual":
                d.fill = PatternFill("solid", fgColor=X_MANUAL)
    # รวมเซลล์ตามแผนหลัก
    for rng in src.merged_cells.ranges:
        r1, r2, c1, c2 = rng.min_row, rng.max_row, rng.min_col, rng.max_col
        n1, n2 = map_row(r1), map_row(r2) + (1 if r1 < fr <= r2 + 1 and r2 == hr else 0)
        if c1 < fc and c2 >= end_src - 1:                     # ทั้งแถว (หัวกระดาษ)
            k1, k2 = c1, map_col(c2) if c2 >= end_src else end_new - 1
        elif c1 >= fc and c2 < end_src and r2 < fr:          # ชื่อเดือน
            m = (c1 - fc) // weeks + 1
            if m not in start:
                continue
            k1, k2 = start[m], start[m] + max(len(per[m]), 1) - 1
        else:
            k1, k2 = map_col(c1), map_col(c2)
        if (n1, k1) != (n2, k2):
            ws.merge_cells(start_row=n1, start_column=k1, end_row=n2, end_column=k2)
    # ขนาดคอลัมน์/แถว
    for c in range(1, fc):
        w = src.column_dimensions[get_column_letter(c)].width
        if w:
            ws.column_dimensions[get_column_letter(c)].width = w
    for m in months:
        for k in range(max(len(per[m]), 1)):
            w = src.column_dimensions[get_column_letter(src_col(m, k))].width or 16
            if month:                                          # เดือนเดียว: ขยายคอลัมน์ให้หัวกระดาษไม่ล้น
                w = max(w, 400 / max(len(per[m]), 1))
            ws.column_dimensions[get_column_letter(start[m] + k)].width = w
    for c in range(end_src, last_src + 1):
        w = src.column_dimensions[get_column_letter(c)].width
        if w:
            ws.column_dimensions[get_column_letter(map_col(c))].width = w
    for r, dim in src.row_dimensions.items():
        if dim.height:
            ws.row_dimensions[map_row(r)].height = dim.height
    ws.row_dimensions[dr].height = src.row_dimensions[hr].height and src.row_dimensions[hr].height * 1.6 or 60
    # ชื่อเรื่อง + ปี
    top = ws.cell(1, 1)
    when = "%s %d" % (i18n.month_name(month), plan.year) if month else t("year_label", y=plan.year, be=plan.year + 543)
    top.value = "%s\n%s" % (str(top.value or project["name"]).strip(), when)
    top.alignment = Alignment(horizontal=top.alignment.horizontal or "center", vertical="center", wrap_text=True)
    # โลโก้
    for im in getattr(src, "_images", []):
        try:
            from openpyxl.drawing.image import Image as XLImage
            new = XLImage(io.BytesIO(im._data()))
            new.width, new.height = im.width, im.height
            f, to = im.anchor._from, getattr(im.anchor, "to", None)
            if to is not None:                                  # ขนาดที่แสดงจริงในแผนหลัก (ยึด 2 เซลล์)
                cw = sum((src.column_dimensions[get_column_letter(c + 1)].width or 8.43) * 7 for c in range(f.col, to.col))
                rh = sum((src.row_dimensions[r + 1].height or 15) * 96 / 72 for r in range(f.row, to.row))
                w = cw + (to.colOff - f.colOff) / 9525
                h = rh + (to.rowOff - f.rowOff) / 9525
                if w > 0 and h > 0:
                    new.width, new.height = w, h
            f = im.anchor._from                                 # ยึดมุมบนซ้าย ขนาดเดิม (ไม่ยืดตามคอลัมน์)
            ws.add_image(new, "%s%d" % (get_column_letter(map_col(f.col + 1)), map_row(f.row + 1)))
        except Exception:
            pass
    # วันที่เลื่อน / ข้าม ต่อท้ายหมายเหตุของแผนหลัก
    note_src = next((src.cell(r, c) for r in range(src.max_row, fr - 1, -1) for c in range(1, fc + 1)
                     if r not in codes and src.cell(r, c).value), None)
    r = ws.max_row + 2
    note_col = note_src.column if note_src is not None else fc - 1
    font = copy(note_src.font) if note_src is not None else Font(size=14)
    ch = [c for c in plan.changes if c.month in months]
    if ch:
        cell = ws.cell(r, note_col, "%s %d" % (t("changes_title"), plan.year))
        cell.font = Font(name=font.name, sz=font.sz, bold=True)
        r += 1
        for c in ch:
            old, new_, kind, why = _change_text(c)
            txt = "%s  →  %s" % (old, new_) + ("   (%s)" % kind if kind else "") + ("   %s" % why if why else "")
            cell = ws.cell(r, note_col, txt)
            cell.font = Font(name=font.name, sz=font.sz)
            r += 1
        r += 1
    # คำอธิบายสี (ในแผนหลักเป็นรูปวาด คัดลอกไม่ได้ จึงทำจากช่องตาราง) ไว้มุมซ้ายล่างเหมือนแผนหลัก
    level_fill = {}
    for r in codes:
        for c in range(fc, end_src):
            v = str(src.cell(r, c).value or "").strip().upper()
            v = "M1" if v == "M" else v
            if v and v not in level_fill and src.cell(r, c).fill.fill_type:
                level_fill[v] = copy(src.cell(r, c).fill)
    thin = Side(style="thin", color="000000")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    first_note = min((map_row(r) for r in range(fr, src.max_row + 1) if r not in codes
                      and any(src.cell(r, c).value for c in range(1, fc + 1))), default=ws.max_row + 2)
    lr = first_note
    items = [(level_fill.get(k), "= " + k) for k in ("W1", "M1", "M3", "Y1")]
    items += [(PatternFill("solid", fgColor=f), "= " + t(k)) for f, k in
              ((X_SHIFT, "legend_shift"), (X_MANUAL, "legend_manual"), (X_SKIP, "g_skip"))]
    for fill, text in items:
        sw = ws.cell(lr, 1)
        sw.border = box
        if fill is not None:
            sw.fill = fill
        lab = ws.cell(lr, 2)
        lab.value, lab.data_type = text, "s"                  # "= W1" เป็นข้อความ ไม่ใช่สูตร
        lab.font, lab.alignment = Font(name=font.name, sz=font.sz), Alignment(vertical="center")
        need = (font.sz or 11) * 1.5
        if (ws.row_dimensions[lr].height or 15) < need:
            ws.row_dimensions[lr].height = need
        lr += 1
    # หน้าพิมพ์
    ps, ws_ps = src.page_setup, ws.page_setup
    ws_ps.orientation, ws_ps.paperSize = ps.orientation or "landscape", ps.paperSize or ws.PAPERSIZE_A4
    ws_ps.fitToWidth, ws_ps.fitToHeight = 1, 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = copy(src.page_margins)
    ws.print_area = "A1:%s%d" % (get_column_letter(max(end_new - 1, ws.max_column)), ws.max_row)
    ws.sheet_view.zoomScale = src.sheet_view.zoomScale or 25
    ws.freeze_panes = ws.cell(dr + 1, fc)
    return ws


def write_xlsx(project, year, closed, out_dir, month=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (base_name(project, year, month) + ".xlsx")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for plan, vis in plans(project, year, closed, month):
        _master_sheet(wb, project, plan, vis, month)
    wb.save(path)
    return path


# ---------------------------------------------------------------------- HTML / PDF
CSS = """
*{box-sizing:border-box}body{font-family:"Leelawadee UI","Tahoma","Noto Sans Thai",sans-serif;color:#101828;margin:0;font-size:10px;
-webkit-print-color-adjust:exact;print-color-adjust:exact}
@page{size:A4 landscape;margin:9mm}
section{page-break-after:always}section:last-child{page-break-after:auto}
h1{font-size:15px;margin:0 0 2px}.sub{color:#6B788C;margin:0 0 8px;font-size:9px}
table{border-collapse:collapse;table-layout:fixed}th,td{border:1px solid #D3DAE3;text-align:center;padding:0;height:20px}
thead th{background:#F8FAFC;color:#475467;font-weight:700}th.n b{display:block;font-size:12px;color:#101828}
th.n small{display:block;font-size:8px;color:#6B788C;font-weight:600}
th.shift{background:#FFE7BF}th.shift b,th.shift small{color:#8A4B00}th.manual{background:#E3F3F4}th.manual b,th.manual small{color:#0B6A73}
th.skip b{color:#A9B3C1;text-decoration:line-through}th.skip small{color:#A9B3C1}
td.eq{text-align:left;padding:1px 6px;height:27px;line-height:1.15}td.eq b{display:block;font-size:9.5px}td.eq span{font-size:7.5px;color:#6B788C}
td.e{background:#F2F4F7}td.x{background:repeating-linear-gradient(135deg,#F2F4F7 0 4px,#E4E8EE 4px 5px)}
.c{display:inline-block;min-width:22px;padding:1px 3px;border-radius:4px;font-weight:700;font-size:8.5px}
.W{background:#E3E8EE;color:#3D4A5C}.M{background:#0E7C86;color:#fff}.M3{background:#2F5FB3;color:#fff}.Y{background:#E07B00;color:#fff}
tr.tot td{background:#F8FAFC;font-weight:700}
.leg{margin-top:6px;color:#475467;font-size:9px}.leg .c{margin:0 3px 0 10px}
.ch{margin-top:10px;columns:2;font-size:9px}.ch div{break-inside:avoid;padding:2px 0}.ch s{color:#8892A3}.ch i{color:#6B788C;font-style:normal}
.part{margin-bottom:8px}
"""


def write_html(project, year, closed, out_dir, month=None):
    e = html.escape
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (base_name(project, year, month) + ".html")
    out = ['<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>'
           % (i18n.get_lang(), e(base_name(project, year, month)), CSS)]
    for plan, vis in plans(project, year, closed, month):
        out.append("<section><h1>%s</h1><p class='sub'>%s</p>" % (
            e(_title(project, plan, month)), e(t("x_made", when=dt.datetime.now().strftime("%d/%m/%Y %H:%M")))))
        halves = [[ci for ci in vis if plan.cols[ci].month <= 6], [ci for ci in vis if plan.cols[ci].month > 6]]
        parts = [h for h in halves if h] or [[]]          # ทั้งปี = ม.ค.-มิ.ย. / ก.ค.-ธ.ค. ในหน้าเดียว
        for part in parts:
            out.append("<div class='part'><table><colgroup><col style='width:150px'><col style='width:40px'><col style='width:62px'>%s"
                       "</colgroup><thead><tr><th rowspan=2>%s</th><th rowspan=2>%s</th><th rowspan=2>%s</th>"
                       % ("<col style='width:30px'>" * len(part), e(t("g_eq")), e(t("g_code")), e(t("g_per"))))
            k = 0
            while k < len(part):
                m = plan.cols[part[k]].month
                j = k
                while j < len(part) and plan.cols[part[j]].month == m:
                    j += 1
                name = i18n.month_name(m) if j - k >= 3 else i18n.month_short(m)
                out.append("<th colspan=%d>%s</th>" % (j - k, e(name)))
                k = j
            out.append("</tr><tr>")
            for ci in part:
                c = plan.cols[ci]
                cls = "skip" if c.skipped else c.kind
                out.append("<th class='n %s'><b>%d</b><small>%s</small></th>" % (cls, c.day.day, e(_sub(c))))
            out.append("</tr></thead><tbody>")
            for row in plan.rows:
                out.append("<tr><td class='eq'><b>%s</b><span>%s</span></td><td>%s</td><td>%s</td>" % (
                    e(row.title), e(", ".join(row.equipment)), e(row.code), e(" ".join(row.tokens))))
                for ci in part:
                    c = plan.cols[ci]
                    lab = "" if c.skipped else row.cells[ci]
                    if c.skipped:
                        out.append("<td class='x'></td>")
                    elif lab:
                        out.append("<td><span class='c %s'>%s</span></td>" % (lab, lab))
                    else:
                        out.append("<td class='e'></td>")
                out.append("</tr>")
            out.append("<tr class='tot'><td colspan=3 style='text-align:left;padding-left:6px'>%s</td>%s</tr></tbody></table></div>" % (
                e(t("g_total")), "".join("<td>%s</td>" % ("–" if plan.totals[ci] is None else plan.totals[ci]) for ci in part)))
        out.append("<div class='leg'>%s</div>" % "".join("<span class='c %s'>%s</span>%s" % (k, k, e(t("lv_" + k)))
                                                        for k in ("W", "M", "M3", "Y")))
        ch = [c for c in plan.changes if c.month in {plan.cols[i].month for i in vis}]
        if ch:
            out.append("<div class='ch'><b>%s</b>" % e(t("changes_title")))
            for c in ch:
                old, new, kind, why = _change_text(c)
                out.append("<div><s>%s</s> → <b>%s</b> %s <i>%s</i></div>" % (e(old), e(new), e(kind), e(why)))
            out.append("</div>")
        out.append("</section>")
    out.append("</body></html>")
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def find_browser():
    """Edge (มีในทุก Windows 10/11) หรือ Chrome/Chromium"""
    cands = []
    if sys.platform.startswith("win"):
        for env in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            base = os.environ.get(env)
            if base:
                cands += [Path(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          Path(base, "Google", "Chrome", "Application", "chrome.exe")]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                  Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        w = shutil.which(name)
        if w:
            cands.append(Path(w))
    cands.append(Path("/opt/pw-browsers/chromium"))
    for c in cands:
        if c.is_file():
            return str(c)
        if c.is_dir():                          # โฟลเดอร์เบราว์เซอร์ของ Playwright
            for x in sorted(c.glob("chrome-linux*/chrome")):
                return str(x)
    return None


def html_to_pdf(page, pdf, browser=None, timeout=90):
    """คืน True เมื่อได้ไฟล์ PDF"""
    exe = browser or find_browser()
    if not exe:
        return False
    pdf = Path(pdf)
    try:
        pdf.unlink()
    except OSError:
        pass
    prof = tempfile.mkdtemp(prefix="pmplan-pdf-")      # โปรไฟล์แยก: ไม่ไปชน Edge ที่ผู้ใช้เปิดอยู่
    args = [exe, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--no-sandbox",
            "--disable-background-networking", "--disable-component-update", "--disable-sync",
            "--user-data-dir=" + prof, "--no-pdf-header-footer", "--print-to-pdf-no-header",
            "--print-to-pdf=" + str(pdf), Path(page).resolve().as_uri()]
    flags = 0x08000000 if sys.platform.startswith("win") else 0      # CREATE_NO_WINDOW
    try:
        subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, creationflags=flags)
    except Exception:
        return False
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    return pdf.exists() and pdf.stat().st_size > 0


def write_pdf(project, year, closed, out_dir, month=None):
    """คืน (pdf หรือ None, html)"""
    page = write_html(project, year, closed, out_dir, month)
    pdf = page.with_suffix(".pdf")
    return (pdf if html_to_pdf(page, pdf) else None), page
