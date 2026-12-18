"""โครงการแผนรายวัน: ใช้ต้นแบบจำลอง (ไม่ใช้ไฟล์ของลูกค้า)"""
import datetime as dt
import zipfile

import openpyxl
import pytest

from tempo import daily, plan_model

D = dt.date
# ธ.ค. 2026: วันที่ 1 = อังคาร; จุดอยู่วันที่ 1, 2, 3, 8 (วันทำงานลำดับ 1, 2, 3, 6 ถ้าไม่มีวันหยุด แต่ลำดับนับจากวันที่มีงาน)
REPORT_ROWS = [("EQ-1", "จุดหนึ่ง", "A", 1), ("EQ-2", "จุดสอง", "A", 2), ("EQ-3", "จุดสาม", "B", 3),
               ("EQ-4", "จุดสี่", "O", 8)]


def make_report(path, extra_sheet=True):
    wb = openpyxl.Workbook()
    if extra_sheet:
        wb.active.title = "สรุป"
        ws = wb.create_sheet("22")
    else:
        ws = wb.active
    ws.cell(1, 1, "แผนการทำความสะอาด โครงการทดสอบ")
    ws.cell(2, 1, "ประจำเดือน ธันวาคม ระหว่างวันที่ 1-31 ธันวาคม 2569")
    ws.merge_cells("A1:AH1")
    ws.merge_cells("A2:AH2")
    ws.cell(3, 1, "No")
    ws.cell(3, 2, "Equipment")
    ws.cell(3, 3, "Description")
    for d in range(1, 32):
        ws.cell(3, daily.FIRST_DAY_COL + d - 1, daily.TH_WD[D(2026, 12, d).weekday()])
        ws.cell(4, daily.FIRST_DAY_COL + d - 1, d)
    for i, (eq, desc, team, day) in enumerate(REPORT_ROWS):
        r = daily.HEAD_ROWS + 1 + i
        ws.cell(r, 1, i + 1)
        ws.cell(r, 2, eq)
        ws.cell(r, 3, desc)
        ws.cell(r, daily.FIRST_DAY_COL + day - 1, team)
    wb.save(path)


def make_cmms(folder):
    """Plan_PM_A / Plan_PM_Air: วันที่ 1, 2, 4 ธ.ค. 2026 (ลำดับ 1, 2, 3)"""
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in (("Plan_PM_A.xlsx", [("EQ-1", 1), ("EQ-2", 2)]), ("Plan_PM_Air.xlsx", [("AIR-1", 4)])):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Equipment No", "Policy No", "Plan Start"])
        for eq, d in rows:
            ws.append([eq, 1, dt.datetime(2026, 12, d)])
            ws.cell(ws.max_row, 3).number_format = "mm-dd-yy"
        wb.save(folder / name)


@pytest.fixture
def project(tmp_path):
    make_report(tmp_path / "src.xlsx")
    make_cmms(tmp_path / "Dec")
    with zipfile.ZipFile(tmp_path / "12.Dec_26.zip", "w") as z:
        for f in sorted((tmp_path / "Dec").glob("*.xlsx")):
            z.write(f, "12.Dec_26/" + f.name)
    p = daily.new_project("ทดสอบ", "t1")
    p["report"] = str(daily.import_report(tmp_path / "src.xlsx", tmp_path / "tpl"))
    p["cmms"] = str(daily.import_cmms(tmp_path / "12.Dec_26.zip", tmp_path / "tpl"))
    return p


def test_import_and_read(project):
    assert daily.check(project) == ""
    rep = daily.read_report(project["report"])
    assert (rep.year, rep.month) == (2026, 12)
    assert rep.days == [1, 2, 3, 8]
    assert rep.groups == ["A", "B", "O"]
    assert len(openpyxl.load_workbook(project["report"]).worksheets) == 1
    cm = daily.read_cmms(project["cmms"])
    assert (cm.year, cm.month, cm.days) == (2026, 12, [1, 2, 4])
    assert [f.group for f in cm.files] == ["A", "Air"]


def test_import_rejects_wrong_files(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.cell(1, 1, "อื่น ๆ")
    wb.save(tmp_path / "x.xlsx")
    with pytest.raises(daily.DailyError):
        daily.import_report(tmp_path / "x.xlsx", tmp_path / "tpl")
    with pytest.raises(daily.DailyError):
        daily.import_cmms(tmp_path / "x.xlsx", tmp_path / "tpl")
    assert not (tmp_path / "tpl" / "cmms").exists()


def test_template_month_reproduces_itself(project):
    rep = daily.read_report(project["report"])
    got = {r: d.day for r, (_, d) in daily.report_dates(rep, 2026, 12, {}).items()}
    assert sorted(got.values()) == [1, 2, 3, 4]           # ลำดับ 1-4 = วันทำงาน 1, 2, 3, 4 ธ.ค.


def test_nth_working_day_mapping(project):
    rep = daily.read_report(project["report"])
    closed = {D(2027, 1, 1): "ปีใหม่"}
    new = daily.report_dates(rep, 2027, 1, closed)
    # ม.ค. 2027: 1 หยุด, 2-3 เสาร์อาทิตย์ -> วันทำงาน 4, 5, 6, 7
    assert [new[r][1] for r in sorted(new)] == [D(2027, 1, 4), D(2027, 1, 5), D(2027, 1, 6), D(2027, 1, 7)]
    assert [new[r][0] for r in sorted(new)] == ["A", "A", "B", "O"]


def test_rank_beyond_month_goes_to_last_working_day():
    assert daily._place(30, [D(2027, 2, 1), D(2027, 2, 26)]) == D(2027, 2, 26)
    assert daily._place(1, []) is None


def test_write_report_sheet_per_month(project, tmp_path):
    closed = {D(2027, 1, 1): "ปีใหม่"}
    path = daily.write_report(project, 2027, [1, 2], closed, tmp_path / "out", "plan")
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Jan 27", "Feb 27"]
    jan, feb = wb["Jan 27"], wb["Feb 27"]
    col = lambda d: daily.FIRST_DAY_COL + d - 1
    assert jan.cell(5, col(4)).value == "A" and jan.cell(8, col(7)).value == "O"
    assert jan.cell(5, col(1)).value is None
    assert jan.cell(3, col(4)).value == "จ"
    assert "มกราคม" in jan.cell(2, 1).value and "1-31" in jan.cell(2, 1).value and "2570" in jan.cell(2, 1).value
    assert feb.cell(4, col(28)).value == 28 and feb.cell(4, col(29)).value is None
    assert "1-28" in feb.cell(2, 1).value
    assert jan.cell(5, 2).value == "EQ-1"


def test_write_cmms_same_form(project, tmp_path):
    closed = {D(2027, 1, 1): "ปีใหม่"}
    res = daily.write_cmms(project, 2027, [1], closed, tmp_path / "out")
    folder = tmp_path / "out" / "2027" / "01.Jan_27"
    assert sorted(p.name for p in folder.glob("*.xlsx")) == ["Plan_PM_A.xlsx", "Plan_PM_Air.xlsx"]
    ws = openpyxl.load_workbook(folder / "Plan_PM_A.xlsx").active
    assert [c.value for c in ws[1]] == ["Equipment No", "Policy No", "Plan Start"]
    assert ws.cell(2, 3).value == dt.datetime(2027, 1, 4) and ws.cell(3, 3).value == dt.datetime(2027, 1, 5)
    assert ws.cell(2, 3).number_format == "mm-dd-yy"
    assert ws.cell(2, 2).value == 1
    air = openpyxl.load_workbook(folder / "Plan_PM_Air.xlsx").active
    assert air.cell(2, 3).value == dt.datetime(2027, 1, 6)
    assert res.zip_path == tmp_path / "out" / "2027" / "01.Jan_27.zip"
    with zipfile.ZipFile(res.zip_path) as z:
        assert sorted(z.namelist()) == ["01.Jan_27/Plan_PM_A.xlsx", "01.Jan_27/Plan_PM_Air.xlsx"]
    assert res.total_rows == 3 and res.check_path.exists()


def test_write_cmms_whole_year(project, tmp_path):
    res = daily.write_cmms(project, 2027, list(range(1, 13)), {}, tmp_path / "out")
    assert res.zip_path is None
    assert len(list((tmp_path / "out" / "2027").glob("*.zip"))) == 12
    assert res.total_rows == 36


def test_plan_model_daily(project):
    closed = {D(2027, 1, 1): "ปีใหม่"}
    plan = plan_model.build_daily(project, 2027, closed, "report")
    assert plan.kind == "daily" and plan.error == ""
    assert [r.code for r in plan.rows] == ["A", "B", "O"]
    jan = [plan.cols[i] for i in plan.month_cols(1)]
    assert jan[0].skipped and jan[0].old == D(2027, 1, 1)      # วันหยุดเป็นคอลัมน์ข้าม
    assert all(c.old.weekday() < 5 for c in plan.cols)
    i4 = next(i for i, c in enumerate(plan.cols) if c.old == D(2027, 1, 4))
    a = plan.rows[0]
    assert a.cells[i4] == "1" and a.tips[i4] == ["EQ-1"]
    assert plan.totals[i4] == 1 and plan.totals[plan.cols.index(jan[0])] is None
    cm = plan_model.build_daily(project, 2027, closed, "cmms")
    assert [r.code for r in cm.rows] == ["A", "Air"]


def test_month_folder():
    assert daily.month_folder(2026, 12) == "12.Dec_26"
    assert daily.month_folder(2027, 1) == "01.Jan_27"
