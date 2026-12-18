"""ข้อมูลของตารางแผน PM (หน้าแรก): คอลัมน์ = วัน PM จริงของ Phase นั้นทั้งปี, แถว = เครื่องในแผนหลัก
ใช้ร่วมกันระหว่างหน้าจอ (plan_grid) และไฟล์ส่งออกแผน PM (plan_export) จึงไม่มีโค้ดหน้าจอในไฟล์นี้"""
from dataclasses import dataclass, field

from . import planner, projects

SKIPS = ("skip", "mskip")


@dataclass
class Col:
    month: int
    n: int              # ลำดับวัน PM ที่ใช้ได้ของเดือน (1..)  0 = คอลัมน์ที่ข้าม
    old: object         # วันประจำเดิม
    new: object         # วันที่ใช้จริง (None = ข้าม)
    kind: str           # ok | shift | manual | skip | mskip
    why: str = ""

    @property
    def day(self):
        return self.new or self.old

    @property
    def skipped(self):
        return self.kind in SKIPS


@dataclass
class Row:
    code: str
    title: str
    equipment: list
    tokens: list
    cells: list = field(default_factory=list)      # ป้ายต่อคอลัมน์: "" | W | M | M3 | Y  (แผนรายวัน: จำนวนจุด)
    tips: list = None                                # แผนรายวัน: รายชื่อจุดต่อคอลัมน์


@dataclass
class Plan:
    phase: str
    year: int
    cols: list
    rows: list
    totals: list                                     # จำนวนรายการ (อุปกรณ์ x Policy) ต่อคอลัมน์  None = ข้าม
    changes: list                                    # คอลัมน์ที่ไม่ใช่ ok เรียงตามวัน
    error: str = ""
    kind: str = "weekly"                             # weekly (แบบ DLT) | daily (แผนรายวันแยกทีม)

    def month_cols(self, month):
        return [i for i, c in enumerate(self.cols) if month is None or c.month == month]


def reason(c):
    """เหตุผลที่แสดงบนจอ/ไฟล์ส่งออก ตามภาษาหน้าจอ (ค่าที่เก็บเป็นไทยเสมอ)"""
    from .holidays_src import display_name
    from .i18n import t
    why = c.why or ""
    if why in (planner.MANUAL_MOVE, planner.MANUAL_SKIP):
        return ""
    if why == "สัปดาห์สงกรานต์":
        return t("wk_songkran")
    if why == "สัปดาห์สิ้นปี":
        return t("wk_yearend")
    if c.kind in ("shift", "skip"):
        return display_name(c.old, why)
    return why


def cell_label(rule, month, n):
    """ป้ายของช่อง: ระดับสูงสุดของงานในวันนั้น (ตรรกะเดียวกับ planner.events_for)"""
    if not n:
        return ""
    txt = rule["cells"].get((month, n), "") if n <= rule.get("weeks", 4) else ""
    if txt in ("M", "M1"):
        return "M"
    if txt == "M3":
        return "M3"
    if txt == "Y1":
        return "Y"
    return "W" if "W1" in rule["tokens"] else ""


def build_daily(p, year, closed, source):
    """แผนรายวัน: แถว = ทีม/ไฟล์, คอลัมน์ = วันจันทร์-ศุกร์ (วันหยุด = คอลัมน์ข้าม), ช่อง = จำนวนจุดวันนั้น"""
    from . import daily
    from .i18n import t
    import calendar
    import datetime as dt
    try:
        grp = daily.groups(p, source)
    except Exception as e:
        return Plan(source, year, [], [], [], [], str(e), kind="daily")
    cols, data, count = [], {}, {}
    for m in range(1, 13):
        work = daily.work_days(year, m, closed)
        rank = {d: i + 1 for i, d in enumerate(work)}
        by = {}
        for g, eq, d in daily.assignments(p, source, year, m, closed):
            by.setdefault(d, {}).setdefault(g, []).append(eq)
            if m == 1:
                count[g] = count.get(g, 0) + 1
        for i in range(1, calendar.monthrange(year, m)[1] + 1):
            d = dt.date(year, m, i)
            if d.weekday() >= 5:
                continue
            if d in rank:
                cols.append(Col(m, rank[d], d, d, "ok"))
                data[len(cols) - 1] = by.get(d, {})
            else:
                cols.append(Col(m, 0, d, None, "skip", closed.get(d, "") if hasattr(closed, "get") else ""))
    rows = []
    for g, title in grp:
        tips = [data.get(ci, {}).get(g, []) for ci in range(len(cols))]
        rows.append(Row(g, title, [], [t("n_points", n=count.get(g, 0))], [str(len(x)) if x else "" for x in tips], tips))
    totals = [None if c.skipped else sum(len(v) for v in data.get(ci, {}).values()) for ci, c in enumerate(cols)]
    changes = [c for c in cols if c.skipped]
    return Plan(source, year, cols, rows, totals, changes, "", kind="daily")


def build(project, year, closed, phase):
    p = project
    if p.get("kind") == "daily":
        return build_daily(p, year, closed, phase)
    cfg = p["phases"][phase]
    try:
        rules = planner.read_master(projects.master_for(p, phase), p.get("layout"))
    except Exception as e:                                   # แผนหลักเปิดไม่ได้: แสดงวันได้ แต่ไม่มีแถว
        rules, err = {}, str(e)
    else:
        err = ""
    data = planner.preview(year, {phase: cfg}, closed, p.get("skip_songkran", True), p.get("skip_year_end", True),
                           projects.overrides_for(p, year), projects.notes_for(p, year))[phase]
    cols, used = [], {}
    for m in range(1, 13):
        n = 0
        used[m] = []
        for old, new, kind, why in data[m]:
            if kind in SKIPS:
                cols.append(Col(m, 0, old, None, kind, why))
            else:
                n += 1
                used[m].append(new)
                cols.append(Col(m, n, old, new, kind, why))
    for c in cols:                    # ลำดับตามวันจริง เหมือนตอนสร้างไฟล์ (ย้ายวันเองอาจสลับลำดับได้)
        if not c.skipped:
            c.n = sorted(used[c.month]).index(c.new) + 1
    by_code = {}
    for eq, wi in cfg.get("equipment", []):
        by_code.setdefault(wi.upper(), []).append(eq)
    rows = []
    for code, rule in rules.items():                         # เรียงตามแผนหลัก
        if code not in by_code:
            continue
        rows.append(Row(code, str(rule.get("title") or code).strip(), by_code[code], rule["tokens"],
                        [cell_label(rule, c.month, c.n) for c in cols]))
    missing = [c for c in by_code if c not in rules]
    if missing and not err:
        err = ", ".join(missing)
    totals = []
    events = {}
    for m in range(1, 13):
        for eq, wi in cfg.get("equipment", []):
            rule = rules.get(wi.upper())
            if rule:
                for _, d in planner.events_for(rule, m, sorted(used[m]), [], eq):
                    events[d] = events.get(d, 0) + 1
    for c in cols:
        totals.append(None if c.skipped else events.get(c.new, 0))
    changes = sorted((c for c in cols if c.kind != "ok"), key=lambda c: c.old)
    return Plan(phase, year, cols, rows, totals, changes, err)
