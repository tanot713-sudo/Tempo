"""โครงการแบบ "แผนรายวัน" (แยกทีม) — ต่างจากแบบ DLT ที่เป็นรายสัปดาห์ตาม Phase

ต้นแบบ 2 อย่าง (เก็บสำเนาไว้ในโฟลเดอร์ข้อมูลของโปรแกรม ต้นฉบับย้าย/ลบได้):
- แผนส่งลูกค้า: ชีตแบบ "22" (No | Equipment | Description | วันที่ 1-31 ใส่ตัวอักษรทีม A-G/O ในวันที่ทำ)
- ไฟล์ CMMS ของเดือนต้นแบบ: Plan_PM_<ทีม>.xlsx หลายไฟล์ (Equipment No | Policy No | Plan Start)
ทั้งสองแบบเดินแยกกัน: จุดที่อยู่วันทำงานลำดับที่ n ของเดือนต้นแบบ -> วันทำงานลำดับที่ n ของเดือนนั้น
(วันทำงาน = จันทร์-ศุกร์ ที่ไม่ใช่วันหยุดในแถบวันหยุด; เดือนที่วันทำงานน้อยกว่า = ไปอยู่วันทำงานสุดท้าย)"""
import calendar
import datetime as dt
import hashlib
import re
import shutil
import zipfile
from copy import copy
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

from .config import settings_dir
from .thai_dates import THAI_MONTHS

KIND = "daily"
SOURCES = ("report", "cmms")
TH_WD = ["จ", "อ", "พ", "พฤ", "ศ", "ส", "อา"]
MON_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FIRST_DAY_COL, HEAD_ROWS = 4, 4                 # วันที่ 1 อยู่คอลัมน์ D, ข้อมูลเริ่มแถว 5


class DailyError(Exception):
    pass


def is_daily(p):
    return bool(p) and p.get("kind") == KIND


def new_project(name, pid):
    return {"id": pid, "kind": KIND, "name": name, "phases": {}, "out": "", "report": "", "cmms": "", "rev": 2}


def template_dir(pid):
    return settings_dir() / "templates" / pid


def month_folder(year, month):
    return "%02d.%s_%02d" % (month, MON_EN[month - 1], year % 100)


def work_days(year, month, closed):
    n = calendar.monthrange(year, month)[1]
    return [d for d in (dt.date(year, month, i) for i in range(1, n + 1)) if d.weekday() < 5 and d not in closed]


def _place(rank, days):
    return days[min(rank, len(days)) - 1] if days else None


# ------------------------------------------------------------------ แผนส่งลูกค้า (ชีตแบบ 22)
def _looks_like_report(ws):
    b3 = str(ws.cell(3, 2).value or "").strip().lower()
    return b3.startswith("equipment") and ws.cell(4, FIRST_DAY_COL).value in (1, "1")


def import_report(src, dest_dir, sheet=None):
    """คัดเฉพาะชีตแผน (ชื่อ sheet หรือชีตสุดท้ายที่เป็นแบบ 22) ออกมาเป็นไฟล์เล็ก ๆ ไว้ใช้เป็นต้นแบบ"""
    wb = openpyxl.load_workbook(src)
    cands = [ws for ws in wb.worksheets if (sheet and ws.title == sheet) or (not sheet and _looks_like_report(ws))]
    if not cands:
        raise DailyError("ไม่พบชีตแผน (หัวตาราง No | Equipment | Description | วันที่ 1-31) ในไฟล์นี้")
    keep = cands[-1]
    for ws in list(wb.worksheets):
        if ws is not keep:
            wb.remove(ws)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / "report.xlsx"
    wb.save(out)
    _CACHE.pop(str(out), None)
    return out


@dataclass
class Report:
    path: str
    title: str
    year: int
    month: int
    days: list                       # วันที่ (ตัวเลข) ที่มีงานในเดือนต้นแบบ เรียงแล้ว
    rows: list                       # (แถว, equipment, description, ทีม, วันที่ในเดือนต้นแบบ)
    last_row: int
    groups: list = field(default_factory=list)


_CACHE = {}


def _cached(path, fn):
    p = Path(path)
    st = p.stat()
    key = (st.st_mtime_ns, st.st_size)
    hit = _CACHE.get(str(p))
    if hit and hit[0] == key:
        return hit[1]
    val = fn(p)
    _CACHE[str(p)] = (key, val)
    return val


def _report_month(ws, marked):
    """เดือน/ปีของต้นแบบ: จากข้อความแถว 2 (…ธันวาคม 2569) ถ้าไม่มี ดูจากวันในสัปดาห์ของแถว 3"""
    txt = str(ws.cell(2, 1).value or "")
    found = [(txt.rfind(m), i + 1) for i, m in enumerate(THAI_MONTHS) if m in txt]
    y = re.findall(r"(25\d\d|20\d\d)", txt)
    if found and y:
        year = int(y[-1])
        return (year - 543 if year > 2400 else year), max(found)[1]
    first = str(ws.cell(3, FIRST_DAY_COL).value or "").strip()
    today = dt.date.today()
    for k in range(0, 36):
        yy, mm = divmod(today.year * 12 + today.month - 1 - k, 12)
        if TH_WD[dt.date(yy, mm + 1, 1).weekday()] == first:
            return yy, mm + 1
    return today.year, today.month


def read_report(path):
    def load(p):
        ws = openpyxl.load_workbook(p).worksheets[0]
        rows, groups = [], []
        last = HEAD_ROWS
        for r in range(HEAD_ROWS + 1, ws.max_row + 1):
            eq = ws.cell(r, 2).value
            if eq in (None, ""):
                continue
            last = r
            for c in range(FIRST_DAY_COL, FIRST_DAY_COL + 31):
                v = ws.cell(r, c).value
                if v not in (None, ""):
                    team = str(v).strip()
                    rows.append((r, str(eq).strip(), str(ws.cell(r, 3).value or "").strip(), team, c - FIRST_DAY_COL + 1))
                    if team not in groups:
                        groups.append(team)
                    break
        if not rows:
            raise DailyError("ชีตแผนไม่มีจุดที่ใส่ทีมไว้ในช่องวันที่")
        days = sorted({d for *_, d in rows})
        year, month = _report_month(ws, days)
        return Report(str(p), ws.title, year, month, days, rows, last, sorted(groups, key=lambda g: (len(g) > 1, g == "O", g)))
    return _cached(path, load)


def report_dates(rep, year, month, closed):
    """{แถว: (ทีม, วันที่ใหม่)}"""
    days = work_days(year, month, closed)
    rank = {d: i + 1 for i, d in enumerate(rep.days)}
    return {r: (team, _place(rank[d], days)) for r, _, _, team, d in rep.rows}


def _fill_report_sheet(ws, base, rep, year, month, closed):
    n = calendar.monthrange(year, month)[1]
    marked = set(rep.days)
    col = lambda d: FIRST_DAY_COL + d - 1
    work_src = col(rep.days[0])
    off_days = [d for d in range(1, 32) if d not in marked and base.cell(4, col(d)).value not in (None, "")]
    off_src = col(off_days[0]) if off_days else work_src
    blank = {}                                            # แถว -> คอลัมน์วันทำงานต้นแบบที่ช่องว่าง (รูปแบบช่องว่าง)
    team_style = {}
    for r in range(HEAD_ROWS + 1, rep.last_row + 1):
        for d in rep.days:
            v = base.cell(r, col(d)).value
            if v in (None, ""):
                blank.setdefault(r, col(d))
            else:
                team_style.setdefault(str(v).strip(), base.cell(r, col(d))._style)
    widths = lambda days: [base.column_dimensions[get_column_letter(col(d))].width for d in days]
    w_work = min(widths(rep.days) or [3.6], key=lambda w: (w or 99))
    w_off = min(widths(off_days) or [w_work], key=lambda w: (w or 99))
    new = report_dates(rep, year, month, closed)
    for d in range(1, n + 1):
        day = dt.date(year, month, d)
        off = day.weekday() >= 5 or day in closed
        src = off_src if off else work_src
        c = col(d)
        for r in (3, 4):
            ws.cell(r, c)._style = copy(base.cell(r, src)._style)
        ws.cell(3, c).value = TH_WD[day.weekday()]
        ws.cell(4, c).value = d
        for r in range(HEAD_ROWS + 1, rep.last_row + 1):
            s = off_src if off else blank.get(r, work_src)
            cell = ws.cell(r, c)
            cell._style = copy(base.cell(r, s)._style)
            cell.value = None
        ws.column_dimensions[get_column_letter(c)].width = w_off if off else w_work
    for r, (team, day) in new.items():
        if day:
            cell = ws.cell(r, col(day.day))
            cell.value = team
            if team in team_style:
                cell._style = copy(team_style[team])
    th = THAI_MONTHS[month - 1]
    ws.cell(2, 1).value = "ประจำเดือน %s ระหว่างวันที่ 1-%d %s %d" % (th, n, th, year + 543)
    last_col = col(n)
    if n < 31:
        for rng in list(ws.merged_cells.ranges):
            if rng.max_col >= col(n + 1):
                ws.unmerge_cells(str(rng))
        ws.delete_cols(col(n + 1), 31 - n)
        for r in (1, 2):
            if base.cell(r, 1).value is not None:
                ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last_col)
    ws.print_area = "A1:%s%d" % (get_column_letter(last_col), rep.last_row)
    ws.print_title_rows = base.print_title_rows or "1:4"
    ws.freeze_panes = base.freeze_panes
    ws.page_setup.orientation = base.page_setup.orientation
    ws.page_setup.paperSize = base.page_setup.paperSize
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = copy(base.page_margins)


def write_report(project, year, months, closed, out_dir, name):
    """แผนส่งลูกค้าแบบชีต 22: หนึ่งชีตต่อเดือน (ชื่อชีต เช่น Jan 27)"""
    rep = read_report(project["report"])
    wb = openpyxl.load_workbook(rep.path)
    base = wb.worksheets[0]
    for m in months:
        ws = wb.copy_worksheet(base)
        ws.title = "%s %02d" % (MON_EN[m - 1], year % 100)
        for rng in base.merged_cells.ranges:                 # copy_worksheet คัดลอกการรวมเซลล์แล้ว ส่วนนี้กันพลาด
            if str(rng) not in {str(x) for x in ws.merged_cells.ranges}:
                ws.merge_cells(str(rng))
        ws.conditional_formatting = copy(base.conditional_formatting)
        _fill_report_sheet(ws, base, rep, year, m, closed)
    wb.remove(base)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (name + ".xlsx")
    wb.save(path)
    return path


# ------------------------------------------------------------------ CMMS (Plan_PM_<ทีม>.xlsx)
def import_cmms(src, dest_dir):
    """รับ zip / โฟลเดอร์ / รายการไฟล์ .xlsx ของเดือนต้นแบบ -> คัดลอกไว้ที่ dest_dir/cmms"""
    dest = Path(dest_dir) / "cmms"
    tmp = Path(dest_dir) / "cmms.new"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    n = 0
    srcs = [Path(x) for x in src] if isinstance(src, (list, tuple)) else [Path(src)]
    for s in srcs:
        if s.is_dir():
            for f in sorted(s.rglob("*.xlsx")):
                if not f.name.startswith("~$"):
                    shutil.copy2(f, tmp / f.name)
                    n += 1
        elif s.suffix.lower() == ".zip":
            with zipfile.ZipFile(s) as z:
                for info in z.infolist():
                    base = Path(info.filename).name             # ชื่อไฟล์อย่างเดียว ไม่สนโฟลเดอร์ใน zip
                    if base.lower().endswith(".xlsx") and not base.startswith("~$") and not info.is_dir():
                        (tmp / base).write_bytes(z.read(info))
                        n += 1
        elif s.suffix.lower() == ".xlsx":
            shutil.copy2(s, tmp / s.name)
            n += 1
    if not n:
        shutil.rmtree(tmp, ignore_errors=True)
        raise DailyError("ไม่พบไฟล์ .xlsx ของ CMMS")
    try:
        read_cmms(tmp)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    _CACHE.pop(str(dest), None)
    return dest


@dataclass
class CmmsFile:
    name: str                        # ชื่อไฟล์ เช่น Plan_PM_A.xlsx
    group: str                       # ส่วนท้ายชื่อ เช่น A, Air
    rows: list                       # (แถว, equipment, policy, วันที่ต้นแบบ)


@dataclass
class Cmms:
    path: str
    year: int
    month: int
    days: list                       # วันที่ที่มีงานในเดือนต้นแบบ (ทุกไฟล์รวมกัน)
    files: list


def _group_of(name):
    stem = Path(name).stem
    m = re.match(r"(?i)plan_pm_(.+)$", stem)
    return m.group(1) if m else stem


def read_cmms(path):
    def load(p):
        files, months = [], {}
        for f in sorted(Path(p).glob("*.xlsx"), key=lambda x: (len(_group_of(x.name)) > 1, _group_of(x.name))):
            ws = openpyxl.load_workbook(f).worksheets[0]
            rows = []
            for r in range(2, ws.max_row + 1):
                eq, pol, d = ws.cell(r, 1).value, ws.cell(r, 2).value, ws.cell(r, 3).value
                if eq in (None, "") or not isinstance(d, (dt.date, dt.datetime)):
                    continue
                d = d.date() if isinstance(d, dt.datetime) else d
                rows.append((r, str(eq).strip(), pol, d))
                months[(d.year, d.month)] = months.get((d.year, d.month), 0) + 1
            if rows:
                files.append(CmmsFile(f.name, _group_of(f.name), rows))
        if not files:
            raise DailyError("ไฟล์ CMMS ไม่มีแถวที่มีวันที่ (Equipment No | Policy No | Plan Start)")
        (year, month), _ = max(months.items(), key=lambda kv: kv[1])
        days = sorted({d.day for f in files for *_, d in f.rows if (d.year, d.month) == (year, month)})
        return Cmms(str(p), year, month, days, files)
    return _cached(path, load)


def cmms_dates(cm, year, month, closed):
    """{ชื่อไฟล์: [(แถว, equipment, policy, วันที่ใหม่)]}"""
    days = work_days(year, month, closed)
    rank = {d: i + 1 for i, d in enumerate(cm.days)}
    out = {}
    for f in cm.files:
        out[f.name] = [(r, eq, pol, _place(rank.get(d.day, len(cm.days)), days)) for r, eq, pol, d in f.rows]
    return out


@dataclass
class DailyResult:
    out_dir: Path
    zip_path: Path = None
    check_path: Path = None
    files: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    total_rows: int = 0
    log: list = field(default_factory=list)
    summary: list = field(default_factory=list)


def write_cmms(project, year, months, closed, out_dir, progress=None):
    """ไฟล์นำเข้า CMMS แบบเดียวกับไฟล์ต้นแบบ: <ปี>/<12.Dec_26>/Plan_PM_<ทีม>.xlsx + <12.Dec_26>.zip ต่อเดือน"""
    cm = read_cmms(project["cmms"])
    root = Path(out_dir) / str(year)
    root.mkdir(parents=True, exist_ok=True)
    res = DailyResult(out_dir=root)
    check = []
    for i, m in enumerate(months):
        folder = root / month_folder(year, m)
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        new = cmms_dates(cm, year, m, closed)
        for f in cm.files:
            wb = openpyxl.load_workbook(Path(cm.path) / f.name)
            ws = wb.worksheets[0]
            for r, eq, pol, d in new[f.name]:
                cell = ws.cell(r, 3)
                cell.value = dt.datetime(d.year, d.month, d.day)
                check.append((month_folder(year, m), f.group, eq, pol, d))
            path = folder / f.name
            wb.save(path)
            res.files.append(path)
            res.total_rows += len(new[f.name])
        zp = root / (folder.name + ".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.glob("*.xlsx")):
                z.write(p, "%s/%s" % (folder.name, p.name))
        res.zip_path = zp if len(months) == 1 else None
        res.summary.append((m, len(work_days(year, m, closed))))
        if progress:
            progress(i + 1, len(months), m)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "check"
    ws.append(["เดือน", "ไฟล์/ทีม", "Equipment No", "Policy No", "Plan Start"])
    for row in check:
        ws.append(list(row[:4]) + [dt.datetime(row[4].year, row[4].month, row[4].day)])
        ws.cell(ws.max_row, 5).number_format = "dd/mm/yyyy"
    for c, w in zip("ABCDE", (12, 10, 26, 10, 12)):
        ws.column_dimensions[c].width = w
    tag = month_folder(year, months[0]) if len(months) == 1 else str(year)
    res.check_path = root / ("ตรวจสอบ CMMS %s.xlsx" % tag)
    wb.save(res.check_path)
    return res


# ------------------------------------------------------------------ ใช้ร่วมกับหน้าจอ
def check(project):
    """ข้อความผิดพลาดของต้นแบบ ("" = ใช้ได้)"""
    if not project.get("report") or not Path(project["report"]).exists():
        return "ยังไม่ได้เลือกไฟล์แผนส่งลูกค้า (แบบชีต 22)"
    if not project.get("cmms") or not Path(project["cmms"]).exists():
        return "ยังไม่ได้เลือกไฟล์ CMMS ของเดือนต้นแบบ"
    try:
        read_report(project["report"])
        read_cmms(project["cmms"])
    except Exception as e:
        return str(e)
    return ""


def templates_sha(project):
    h = hashlib.sha1()
    for p in [project.get("report") or ""] + sorted(str(x) for x in Path(project.get("cmms") or ".").glob("*.xlsx")
                                                    if project.get("cmms")):
        try:
            h.update(Path(p).read_bytes())
        except Exception:
            h.update(p.encode())
    return h.hexdigest()


def groups(project, source):
    if source == "report":
        rep = read_report(project["report"])
        return [(g, "ทีม %s" % g if len(g) == 1 else g) for g in rep.groups]
    cm = read_cmms(project["cmms"])
    return [(f.group, f.name) for f in cm.files]


def assignments(project, source, year, month, closed):
    """[(กลุ่ม, equipment, วันที่)] ของเดือนนั้น"""
    if source == "report":
        rep = read_report(project["report"])
        new = report_dates(rep, year, month, closed)
        return [(team, eq, new[r][1]) for r, eq, _, team, _ in rep.rows]
    cm = read_cmms(project["cmms"])
    new = cmms_dates(cm, year, month, closed)
    return [(f.group, eq, d) for f in cm.files for _, eq, _, d in new[f.name]]


def html_report(project, year, months, closed):
    """แผนส่งลูกค้าแบบตาราง (สำหรับพิมพ์เป็น PDF)"""
    import html as H
    rep = read_report(project["report"])
    out = []
    for m in months:
        n = calendar.monthrange(year, m)[1]
        new = report_dates(rep, year, m, closed)
        days = [dt.date(year, m, d) for d in range(1, n + 1)]
        th = THAI_MONTHS[m - 1]
        head = "".join("<th class='%s'>%s<br>%d</th>" % ("off" if d.weekday() >= 5 or d in closed else "", TH_WD[d.weekday()], d.day)
                       for d in days)
        body = []
        for k, (r, eq, desc, team, _) in enumerate(rep.rows, 1):
            day = new[r][1]
            cells = "".join("<td class='%s'>%s</td>" % (("off" if d.weekday() >= 5 or d in closed else "") +
                                                       (" t t%s" % H.escape(team) if day == d else ""),
                                                       H.escape(team) if day == d else "") for d in days)
            body.append("<tr><td>%d</td><td class='l'>%s</td><td class='l'>%s</td>%s</tr>" % (k, H.escape(eq), H.escape(desc), cells))
        out.append("<section><h1>%s</h1><h2>ประจำเดือน %s ระหว่างวันที่ 1-%d %s %d</h2><table><thead><tr><th>No</th><th>Equipment</th>"
                   "<th>Description</th>%s</tr></thead><tbody>%s</tbody></table></section>"
                   % (H.escape(project["name"]), th, n, th, year + 543, head, "".join(body)))
    css = ("*{box-sizing:border-box}body{font-family:'Leelawadee UI',Tahoma,'Noto Sans Thai',sans-serif;font-size:7.5px;margin:0;"
           "-webkit-print-color-adjust:exact;print-color-adjust:exact}@page{size:A4 portrait;margin:7mm}"
           "section{page-break-after:always}section:last-child{page-break-after:auto}h1{font-size:11px;margin:0 0 2px;text-align:center}"
           "h2{font-size:9.5px;margin:0 0 6px;text-align:center;font-weight:600}table{border-collapse:collapse;width:100%}"
           "th,td{border:.5px solid #9aa4b2;padding:1px 2px;text-align:center}th{background:#eef1f5}thead{display:table-header-group}"
           "tr{page-break-inside:avoid}td.l{text-align:left;white-space:nowrap;max-width:240px;overflow:hidden;text-overflow:ellipsis}"
           ".off{background:#e3e6ea}.t{font-weight:700}.tA{background:#ffff00}.tB{background:#92d050}.tC{background:#9dc3e6}"
           ".tD{background:#b48ad8}.tE{background:#f4b183}.tF{background:#a9d08e}.tG{background:#ffd966}.tO{background:#ff66ff}")
    return "<!doctype html><html lang='th'><head><meta charset='utf-8'><style>%s</style></head><body>%s</body></html>" % (css, "".join(out))
