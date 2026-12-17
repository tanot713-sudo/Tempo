import datetime as dt
import tempfile
from pathlib import Path

import openpyxl

from tempo import planner
from tempo.projects import default_project, master_of, options_for

D = dt.date
# วันหยุดปี 2026 ที่เกี่ยวข้อง (ตรึงไว้ในเทสต์ ไม่พึ่งไลบรารี)
HOL_2026 = {D(2026, 1, 1): "ปีใหม่", D(2026, 4, 13): "สงกรานต์", D(2026, 4, 14): "สงกรานต์", D(2026, 4, 15): "สงกรานต์",
            D(2026, 6, 3): "วันเฉลิมฯ", D(2026, 7, 28): "วันเฉลิมฯ", D(2026, 7, 29): "อาสาฬหบูชา",
            D(2026, 7, 30): "เข้าพรรษา", D(2026, 8, 12): "วันแม่", D(2026, 12, 10): "รัฐธรรมนูญ",
            D(2026, 12, 31): "สิ้นปี"}


def run(year, closed):
    td = tempfile.mkdtemp()
    return planner.generate(options_for(default_project(), year, td), closed)


def rows_of(res, ph, month, eq):
    name = "%d.Import PM  file %s %s.xlsx" % (month, ph, ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "July", "Aug", "Sep", "Oct", "Nov", "Dec"][month - 1])
    ws = openpyxl.load_workbook(Path(res.out_dir) / str(res.files[0][1]).split("/")[0] / ph / name).active
    return [(r[1], r[2].date()) for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == eq]


def test_file_count_and_no_bad_days():
    res = run(2026, HOL_2026)
    assert len(res.files) == 24
    assert res.zip_path.exists() and res.check_path.exists()
    for p, _ in res.files:
        for r in openpyxl.load_workbook(p).active.iter_rows(min_row=2, values_only=True):
            d = r[2].date()
            assert d.weekday() < 5 and d not in HOL_2026


def test_holiday_shift_rules_2026():
    res = run(2026, HOL_2026)
    log = {(ph, old): (new, act) for ph, old, new, act, _ in res.log}
    assert log[("PH1", D(2026, 6, 3))] == (D(2026, 6, 2), "เลื่อน")      # พุธ -> อังคาร
    assert log[("PH1", D(2026, 7, 29))][0] == D(2026, 7, 31)              # อังคารเป็นวันหยุดด้วย -> ศุกร์
    assert log[("PH2", D(2026, 12, 10))][0] == D(2026, 12, 11)            # พฤหัส -> ศุกร์
    assert log[("PH1", D(2026, 4, 15))][1] == "ข้าม"                      # สัปดาห์สงกรานต์
    assert log[("PH2", D(2026, 12, 31))][1] == "ข้าม"                     # สัปดาห์สิ้นปี


def test_policy_levels_follow_master():
    res = run(2026, HOL_2026)
    jun = rows_of(res, "PH1", 6, "AEP-CAR1")           # มิ.ย.: W1 x4 + M1 + M3 ในสัปดาห์ที่ 3 (17 มิ.ย.)
    assert (2, D(2026, 6, 17)) in jun and (3, D(2026, 6, 17)) in jun and (4, D(2026, 6, 17)) not in jun
    jul = rows_of(res, "PH1", 7, "AEP-CAR1")           # ก.ค.: Y1 (policy 4) ที่ 15 ก.ค. ไม่มี M3
    assert (4, D(2026, 7, 15)) in jul and not any(p == 3 for p, _ in jul)
    airc = rows_of(res, "PH1", 1, "AIRC1")             # อุปกรณ์สนับสนุน: เดือนละครั้งสัปดาห์ที่ 2
    assert airc == [(1, D(2026, 1, 14))]
    hots = rows_of(res, "PH2", 6, "HOTS-CAR2")         # PH2 ใช้แผนหลัก Phase II: HOTS มิ.ย. = M3, Y1 อยู่ ส.ค.
    assert {p for p, _ in hots} == {1, 2}
    assert {p for p, _ in rows_of(res, "PH2", 8, "HOTS-CAR2")} == {1, 3}
    stretch = rows_of(res, "PH2", 9, "STRETCH-CAR2")   # STRETCH ใช้แถว WI08 ของ Phase II: Y1 ก.ย. (เดือนไตรมาส จึงมี M3 ด้วย)
    assert {p for p, _ in stretch} == {1, 2, 3}


def test_year_2027_runs_clean():
    hol = {D(2027, 1, 1): "x", D(2027, 4, 13): "x", D(2027, 4, 14): "x", D(2027, 4, 15): "x", D(2027, 7, 28): "x"}
    res = run(2027, hol)
    assert res.total_rows > 1000 and not res.warnings
