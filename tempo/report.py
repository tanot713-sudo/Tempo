"""ตารางสรุปทั้งปีสำหรับพิมพ์: {year}_summary.xlsx (หน้าเดียว แนวนอน) + {year}_summary.html (เปิดในเบราว์เซอร์แล้วสั่งพิมพ์/บันทึกเป็น PDF)
ข้อความหัวตารางตามภาษาหน้าจอตอนกดส่งออก"""
import datetime as dt
import html
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from . import i18n, planner
from .i18n import t

KIND_FILL = {"shift": "FFF3D6", "manual": "D7EEF0"}


def build(project, year, closed):
    phases = project["phases"]
    from .projects import overrides_for
    data = planner.preview(year, phases, closed, project.get("skip_songkran", True), project.get("skip_year_end", True),
                           overrides_for(project, year))
    changes = []
    for ph in phases:
        for m in range(1, 13):
            for old, new, kind, why in data[ph][m]:
                if kind != "ok":
                    changes.append((ph, old, new, kind, why))
    return data, sorted(changes, key=lambda c: (c[1], c[0]))


def _kind_label(kind):
    return {"shift": t("r_shift"), "manual": t("r_manual"), "skip": t("r_skip"), "mskip": t("r_mskip")}[kind]


def _fmt(d):
    return "%d %s" % (d.day, i18n.month_short(d.month))


def write(project, year, closed, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data, changes = build(project, year, closed)
    title = t("r_title", name=project["name"], year=year)
    xlsx, page = out_dir / ("%d_summary.xlsx" % year), out_dir / ("%d_summary.html" % year)
    _xlsx(xlsx, title, project, year, data, changes, closed)
    _html(page, title, project, year, data, changes, closed)
    return xlsx, page


def _xlsx(path, title, project, year, data, changes, closed):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = t("r_sheet")
    thin = Side(style="thin", color="CFD6DF")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.append([title])
    ws["A1"].font = Font(size=14, bold=True)
    ws.append([t("r_made", when=dt.datetime.now().strftime("%d/%m/%Y %H:%M"))])
    ws.append([])
    phases = list(project["phases"])
    ws.append([t("r_month")] + ["%s · %s" % (ph, i18n.weekday(project["phases"][ph]["weekday"])) for ph in phases])
    for c in ws[4]:
        c.font, c.border = Font(bold=True), box
        c.fill = PatternFill("solid", fgColor="EEF1F5")
    for m in range(1, 13):
        row = [i18n.month_short(m)]
        for ph in phases:
            parts = []
            for old, new, kind, _ in data[ph][m]:
                parts.append(("(%d)" % old.day) if new is None else ("%d*" % new.day if kind in ("shift", "manual") else str(new.day)))
            row.append("  ".join(parts))
        ws.append(row)
        for c in ws[ws.max_row]:
            c.border, c.alignment = box, Alignment(vertical="center")
    ws.append([t("r_key")])
    ws.append([])
    ws.append([t("r_changes")])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.append(["Phase", t("r_from"), t("r_to"), t("r_what"), t("r_why")])
    for c in ws[ws.max_row]:
        c.font, c.border = Font(bold=True), box
    for ph, old, new, kind, why in changes:
        ws.append([ph, "%s %s" % (i18n.weekday(old.weekday(), True), _fmt(old)),
                   "%s %s" % (i18n.weekday(new.weekday(), True), _fmt(new)) if new else "—", _kind_label(kind), why])
        for c in ws[ws.max_row]:
            c.border = box
            if kind in KIND_FILL:
                c.fill = PatternFill("solid", fgColor=KIND_FILL[kind])
    ws.append([])
    ws.append([t("r_holidays", n=len(closed))])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for d in sorted(closed):
        ws.append(["", "%s %s" % (i18n.weekday(d.weekday(), True), _fmt(d)), closed[d]])
    for col, w in zip("ABCDEF", (14, 34, 34, 18, 40, 20)):
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "4:4"
    wb.save(path)


CSS = """
*{box-sizing:border-box} body{font-family:"Leelawadee UI","Tahoma","Noto Sans Thai",sans-serif;color:#0F1B2D;margin:24px;font-size:13px}
h1{font-size:20px;margin:0 0 2px} .sub{color:#445267;margin:0 0 16px} h2{font-size:15px;margin:22px 0 8px}
table{border-collapse:collapse;width:100%} th,td{border:1px solid #CFD6DF;padding:5px 8px;text-align:left;vertical-align:top}
th{background:#EEF1F5;font-weight:600} td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.d{display:inline-block;min-width:24px;padding:1px 4px;margin:1px 2px;border-radius:4px;text-align:center}
.shift{background:#FFF3D6;color:#7A5208;font-weight:600} .manual{background:#D7EEF0;color:#0B5961;font-weight:600}
.skip,.mskip{color:#76849A;text-decoration:line-through} .key{color:#445267;margin-top:6px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:24px}
@media print{body{margin:10mm} .noprint{display:none} @page{size:A4 landscape;margin:8mm}}
.noprint{position:fixed;top:12px;right:16px} button{font:inherit;padding:6px 14px;border:0;border-radius:6px;background:#0E7C86;color:#fff;cursor:pointer}
"""


def _html(path, title, project, year, data, changes, closed):
    e = html.escape
    phases = list(project["phases"])
    out = ['<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>'
           % (i18n.get_lang(), e(title), CSS),
           '<div class="noprint"><button onclick="window.print()">%s</button></div>' % e(t("r_print")),
           "<h1>%s</h1><p class='sub'>%s</p>" % (e(title), e(t("r_made", when=dt.datetime.now().strftime("%d/%m/%Y %H:%M")))),
           "<table><tr><th>%s</th>%s</tr>" % (e(t("r_month")), "".join(
               "<th>%s · %s</th>" % (e(ph), e(i18n.weekday(project["phases"][ph]["weekday"]))) for ph in phases))]
    for m in range(1, 13):
        cells = []
        for ph in phases:
            spans = []
            for old, new, kind, why in data[ph][m]:
                day = (new or old).day
                tip = "" if kind == "ok" else ' title="%s"' % e("%s: %s" % (_kind_label(kind), why))
                spans.append('<span class="d %s"%s>%d</span>' % (kind, tip, day))
            cells.append("<td class='n'>%s</td>" % "".join(spans))
        out.append("<tr><th>%s</th>%s</tr>" % (e(i18n.month_short(m)), "".join(cells)))
    out.append("</table><p class='key'><span class='d shift'>12</span> %s &nbsp; <span class='d manual'>12</span> %s &nbsp; "
               "<span class='d skip'>12</span> %s</p>" % (e(t("r_shift")), e(t("r_manual")), e(t("r_skip"))))
    out.append("<div class='cols'><div><h2>%s</h2><table><tr><th>Phase</th><th>%s</th><th>%s</th><th>%s</th></tr>"
               % (e(t("r_changes")), e(t("r_from")), e(t("r_to")), e(t("r_why"))))
    for ph, old, new, kind, why in changes:
        out.append("<tr><td>%s</td><td class='n'>%s %s</td><td class='n'><span class='d %s'>%s</span></td><td>%s</td></tr>" % (
            e(ph), e(i18n.weekday(old.weekday(), True)), e(_fmt(old)), kind,
            e("%s %s" % (i18n.weekday(new.weekday(), True), _fmt(new))) if new else "—", e(why or _kind_label(kind))))
    out.append("</table></div><div><h2>%s</h2><table>" % e(t("r_holidays", n=len(closed))))
    for d in sorted(closed):
        out.append("<tr><td class='n'>%s %s</td><td>%s</td></tr>" % (e(i18n.weekday(d.weekday(), True)), e(_fmt(d)), e(closed[d])))
    out.append("</table></div></div></body></html>")
    Path(path).write_text("\n".join(out), encoding="utf-8")
