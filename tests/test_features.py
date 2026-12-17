import datetime as dt
import json
import pytest

from tempo import planner, projects, report
from tempo.calendar_view import move_targets
from tempo.projects import default_project, options_for, record_generation, set_override, staleness

D = dt.date
HOL = {D(2026, 6, 3): "วันเฉลิมฯ", D(2026, 7, 28): "วันเฉลิมฯ", D(2026, 7, 29): "อาสาฬหบูชา"}


def slots(p, closed, year=2026):
    return planner.preview(year, p["phases"], closed, overrides=projects.overrides_for(p, year))


def test_events_for_warning_does_not_crash():
    rule = {"tokens": ["W1", "M1"], "cells": {(1, 5): "M1"}, "weeks": 5}
    warn = []
    planner.events_for(rule, 1, [D(2026, 1, 7)], warn, "X")
    assert warn and "W5" in warn[0]


def test_manual_move_and_skip_and_restore():
    p = default_project()
    set_override(p, 2026, "PH1", D(2026, 6, 10), D(2026, 6, 12))          # พุธ -> ศุกร์
    set_override(p, 2026, "PH1", D(2026, 6, 17), "skip")
    jun = {o: (n, k) for o, n, k, _ in slots(p, HOL)["PH1"][6]}
    assert jun[D(2026, 6, 10)] == (D(2026, 6, 12), "manual")
    assert jun[D(2026, 6, 17)] == (None, "mskip")
    assert jun[D(2026, 6, 3)][1] == "shift"                               # อัตโนมัติยังทำงาน
    set_override(p, 2026, "PH1", D(2026, 6, 10), None)
    set_override(p, 2026, "PH1", D(2026, 6, 17), None)
    assert "2026" not in p.get("overrides", {})                          # ล้างหมดแล้วไม่เหลือค่าว่าง


def test_override_onto_holiday_is_ignored():
    p = default_project()
    set_override(p, 2026, "PH1", D(2026, 7, 22), D(2026, 7, 28))          # 28 ก.ค. เป็นวันหยุด
    jul = {o: k for o, n, k, _ in slots(p, HOL)["PH1"][7]}
    assert jul[D(2026, 7, 22)] == "ok"


def test_generate_uses_overrides(tmp_path):
    p = default_project()
    set_override(p, 2026, "PH1", D(2026, 6, 10), D(2026, 6, 11))
    res = planner.generate(options_for(p, 2026, tmp_path), HOL)
    assert any(ph == "PH1" and old == D(2026, 6, 10) and new == D(2026, 6, 11) and act == planner.MANUAL_MOVE
               for ph, old, new, act, _ in res.log)
    assert "11/06" in [s for s in res.summary if s[0] == "PH1" and s[1] == 6][0][3]


def test_move_targets_same_week_free_days():
    closed = {D(2026, 6, 3): "x"}
    got = move_targets(D(2026, 6, 3), D(2026, 6, 2), 6, closed, taken=set())
    assert got == [D(2026, 6, 1), D(2026, 6, 4), D(2026, 6, 5)]           # ไม่รวมวันหยุดและวันปัจจุบัน
    assert D(2026, 6, 4) not in move_targets(D(2026, 6, 3), D(2026, 6, 2), 6, closed, taken={D(2026, 6, 4)})


def test_history_and_staleness(tmp_path):
    master = tmp_path / "m.xlsx"
    master.write_bytes((projects.default_master()).read_bytes())
    p = default_project()
    p.update(master=str(master), bundled_master=False)
    res = planner.generate(options_for(p, 2026, tmp_path / "out"), HOL)
    record_generation(p, 2026, res, HOL)
    assert staleness(p, 2026, HOL)[1] is None
    assert staleness(p, 2026, {**HOL, D(2026, 8, 12): "วันแม่"})[1] == "inputs"
    master.write_bytes(master.read_bytes() + b"\0")
    assert staleness(p, 2026, HOL)[1] == "master"
    assert staleness(p, 2027, HOL) == (None, None)
    assert p["history"][0]["files"] == 24


def test_export_drops_history(tmp_path):
    st = projects.Store(tmp_path / "projects.json")
    st.projects[0]["history"] = [{"year": 2026}]
    st.export_project(st.active, tmp_path / "x.json")
    assert "history" not in json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))


def test_summary_report(tmp_path):
    p = default_project()
    set_override(p, 2026, "PH2", D(2026, 6, 11), D(2026, 6, 12))
    xlsx, page = report.write(p, 2026, HOL, tmp_path)
    html = page.read_text(encoding="utf-8")
    assert xlsx.exists() and "class=\"d manual\"" in html and "class=\"d shift\"" in html and "วันเฉลิมฯ" in html


def _sheet(path):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    rows = [tuple(c.value for c in r) for r in ws.iter_rows()]
    fmts = {ws.cell(r, c).number_format for r in range(2, ws.max_row + 1) for c in (3, 4)}
    return wb.sheetnames, rows, fmts


@pytest.mark.parametrize("split", ["month", "year", "both"])
def test_yearly_file_has_the_monthly_format(tmp_path, split):
    """ไฟล์รายปีต้องเหมือนไฟล์รายเดือนทุกอย่าง (Sheet1, หัวคอลัมน์, mm-dd-yy) แค่รวม ม.ค.-ธ.ค. ไว้ในไฟล์เดียว"""
    p = projects.default_project()
    p["split"] = split
    res = planner.generate(projects.options_for(p, 2026, tmp_path), HOL)
    names = sorted(a for _, a in res.files)
    monthly = [a for a in names if "Import PM  file PH1 " in a and not a.endswith("2026.xlsx")]
    yearly = [a for a in names if a.endswith("Import PM  file PH1 2026.xlsx")]
    assert len(monthly) == (0 if split == "year" else 12)
    assert len(yearly) == (0 if split == "month" else 1)
    assert len(res.files) == {"month": 24, "year": 2, "both": 26}[split]
    if split == "both":
        sheets, yrows, fmts = _sheet(tmp_path / yearly[0])
        assert sheets == ["Sheet1"] and fmts == {"mm-dd-yy"}
        assert yrows[0] == ("Equipment No", "Policy No", "Plan Start", "Plan Finish")
        expect = []
        for m in range(1, 13):
            f = next(a for a in monthly if a.split("/")[-1].startswith("%d." % m))
            expect += _sheet(tmp_path / f)[1][1:]
        assert yrows[1:] == expect
        assert sum(len(_sheet(tmp_path / a)[1]) - 1 for a in names if "/PH" in a and a.endswith("2026.xlsx")) == res.total_rows


def test_bundled_tesseract_zip_is_unpacked_once(tmp_path, monkeypatch):
    import os
    import zipfile
    from tempo import pdf_import
    exe = "tesseract.exe" if os.name == "nt" else "tesseract"
    z = tmp_path / "tesseract.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(exe, "x")
        f.writestr("tessdata/tha.traineddata", "y")
    monkeypatch.setattr(pdf_import, "resource_path", lambda *parts: tmp_path.joinpath(*parts))
    monkeypatch.setattr(pdf_import.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    path, td = pdf_import.find_tesseract()
    assert path and path.endswith(exe) and td.endswith("tessdata")
    marker = os.path.join(os.path.dirname(path), "ok")
    first = os.path.getmtime(marker)
    assert pdf_import.find_tesseract()[0] == path and os.path.getmtime(marker) == first   # ใช้ของเดิม ไม่แตกซ้ำ
