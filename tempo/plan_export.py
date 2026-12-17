"""ส่งออกแผน PM (ตารางเดียวกับหน้าแรก) เป็น Excel หรือ PDF — แยกจากไฟล์ Import PM ที่ใช้นำเข้า CMMS
PDF: เขียนเป็น HTML แล้วให้ Edge/Chrome แบบไม่เปิดหน้าต่างพิมพ์เป็น PDF (ตัวอักษรไทยถูกต้อง ไม่ต้องแถมฟอนต์)
ไม่พบเบราว์เซอร์ = เปิด HTML ให้สั่งพิมพ์เอง"""
import datetime as dt
import html
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import i18n, plan_model, projects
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
def write_xlsx(project, year, closed, out_dir, month=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (base_name(project, year, month) + ".xlsx")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    thin = Side(style="thin", color=LINE)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for plan, vis in plans(project, year, closed, month):
        ws = wb.create_sheet(plan.phase)
        ws["A1"] = _title(project, plan, month)
        ws["A1"].font = Font(size=14, bold=True)
        ws["A2"] = t("x_made", when=dt.datetime.now().strftime("%d/%m/%Y %H:%M"))
        ws["A2"].font = Font(size=9, color="6B788C")
        h1, h2, first = 4, 5, 4
        for i, key in enumerate(("g_eq", "g_code", "g_per")):
            ws.cell(h1, i + 1, t(key))
            ws.merge_cells(start_row=h1, start_column=i + 1, end_row=h2, end_column=i + 1)
        k = 0
        while k < len(vis):
            m = plan.cols[vis[k]].month
            j = k
            while j < len(vis) and plan.cols[vis[j]].month == m:
                j += 1
            ws.cell(h1, first + k, i18n.month_name(m))
            if j - k > 1:
                ws.merge_cells(start_row=h1, start_column=first + k, end_row=h1, end_column=first + j - 1)
            k = j
        for k, ci in enumerate(vis):
            c = plan.cols[ci]
            cell = ws.cell(h2, first + k, "%d\n%s" % (c.day.day, _sub(c)))
            bg, fg = HEAD.get(c.kind, (HEADBG, "101828"))
            cell.fill, cell.font = PatternFill("solid", fgColor=bg), Font(bold=True, color=fg, strike=c.skipped)
        for row in ws.iter_rows(min_row=h1, max_row=h2, max_col=first + len(vis) - 1):
            for cell in row:
                cell.alignment, cell.border = center, box
                if cell.row == h1 or cell.column < first:
                    cell.fill, cell.font = PatternFill("solid", fgColor=HEADBG), Font(bold=True, color="475467")
        r = h2 + 1
        for row in plan.rows:
            ws.cell(r, 1, "%s\n%s" % (row.title, ", ".join(row.equipment))).alignment = Alignment(vertical="center", wrap_text=True)
            ws.cell(r, 2, row.code).alignment = center
            ws.cell(r, 3, " ".join(row.tokens)).alignment = center
            for k, ci in enumerate(vis):
                c, lab = plan.cols[ci], ("" if plan.cols[ci].skipped else row.cells[ci])
                cell = ws.cell(r, first + k, lab)
                cell.alignment = center
                if lab:
                    bg, fg = CHIP[lab]
                    cell.fill, cell.font = PatternFill("solid", fgColor=bg), Font(bold=True, color=fg)
                else:
                    cell.fill = PatternFill("solid", fgColor=EMPTY)
            for col in range(1, first + len(vis)):
                ws.cell(r, col).border = box
            ws.row_dimensions[r].height = 30
            r += 1
        ws.cell(r, 1, t("g_total")).font = Font(bold=True)
        for k, ci in enumerate(vis):
            tot = plan.totals[ci]
            cell = ws.cell(r, first + k, "–" if tot is None else tot)
            cell.alignment, cell.font = center, Font(bold=True)
        for col in range(1, first + len(vis)):
            ws.cell(r, col).border = box
            ws.cell(r, col).fill = PatternFill("solid", fgColor=HEADBG)
        r += 2
        ch = [c for c in plan.changes if c.month in {plan.cols[i].month for i in vis}]
        if ch:
            ws.cell(r, 1, t("changes_title")).font = Font(bold=True, size=12)
            r += 1
            for c in ch:
                old, new, kind, why = _change_text(c)
                ws.cell(r, 1, "%s → %s" % (old, new))
                ws.cell(r, 2, kind)
                ws.cell(r, 4, why)
                r += 1
        ws.cell(r + 1, 1, "  ".join("%s = %s" % (k, t("lv_" + k)) for k in ("W", "M", "M3", "Y"))).font = Font(size=9, color="6B788C")
        ws.column_dimensions["A"].width = 34
        ws.column_dimensions["B"].width = 8
        ws.column_dimensions["C"].width = 13
        for k in range(len(vis)):
            ws.column_dimensions[get_column_letter(first + k)].width = 7
        ws.row_dimensions[h2].height = 32
        ws.freeze_panes = ws.cell(h2 + 1, first)
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1 if month else 0, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_cols = "A:C"
        ws.print_title_rows = "%d:%d" % (h1, h2)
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
