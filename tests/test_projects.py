import datetime as dt
import tempfile
from pathlib import Path

import openpyxl
import pytest

from tempo import planner, projects

D = dt.date


def make_master(path):
    """แผนหลักจำลองโครงต่างจากของป้ายทะเบียน: เริ่มแถว 2, ข้อมูลเดือนเริ่มคอลัมน์ E, 5 สัปดาห์/เดือน, รหัสขึ้นต้น T"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(1, 1, "header")
    ws.cell(2, 1, "T01")
    ws.cell(2, 2, "ตรวจกล้อง")
    ws.cell(2, 4, "W1, M1")
    for m in range(1, 13):
        for w in range(1, 6):
            ws.cell(2, 5 + (m - 1) * 5 + (w - 1), "M" if w == 2 else "W1")
    wb.save(path)


def custom_project(master):
    p = projects.blank_project("CCTV")
    p.update(master=str(master), file_pattern="CCTV_{year}_{mon}_{phase}.xlsx", folder_pattern="{phase}",
             zip_pattern="CCTV-{year}.zip", headers=["Asset", "Plan", "Start", "Finish"],
             layout={"first_row": 2, "first_col": 5, "weeks": 5, "code_prefix": "T"})
    p["phases"] = {"A": {"weekday": 1, "fallback": [2, 4], "equipment": [["CAM-1", "T01"], ["CAM-2", "T01"]]}}
    return p


def test_custom_project_generates_with_own_layout_and_names(tmp_path):
    m = tmp_path / "m.xlsx"
    make_master(m)
    p = custom_project(m)
    assert projects.validate(p) == []
    res = planner.generate(projects.options_for(p, 2027, tmp_path / "out"), {D(2027, 1, 1): "x"})
    assert res.zip_path.name == "CCTV-2027.zip"
    assert (tmp_path / "out" / "A" / "CCTV_2027_Jan_A.xlsx").exists()
    ws = openpyxl.load_workbook(tmp_path / "out" / "A" / "CCTV_2027_Mar_A.xlsx").active
    assert [c.value for c in ws[1]] == ["Asset", "Plan", "Start", "Finish"]
    rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == "CAM-1"]
    dates = [r[2].date() for r in rows]
    assert all(d.weekday() == 1 for d in dates)                       # อังคารทุกครั้ง
    assert [r[1] for r in rows].count(2) == 1                         # M1 หนึ่งครั้ง/เดือน (ช่อง W2)
    assert len(dates) == 5 + 1                                        # มี.ค. 2027 มีอังคาร 5 วัน + M1


def test_validate_catches_bad_projects():
    p = projects.blank_project("x")
    assert any("อุปกรณ์" in e for e in projects.validate(p))
    p["phases"]["PH1"]["equipment"] = [["A", "WI01"]]
    p["file_pattern"] = "fixed.xlsx"
    assert any("{phase}" in e or "{n}" in e for e in projects.validate(p))


def test_store_roundtrip_duplicate_export_import(tmp_path):
    st = projects.Store(tmp_path / "projects.json")
    assert st.projects[0]["id"] == "plate"
    dup = st.duplicate("plate")
    assert dup["name"].endswith("(สำเนา)") and not dup["bundled_master"] and Path(dup["master"]).exists()
    st.upsert(dup)
    assert len(projects.Store(tmp_path / "projects.json").projects) == 2
    st.export_project(dup["id"], tmp_path / "e.json")
    imp = st.import_project(tmp_path / "e.json")
    assert imp["id"] != dup["id"] and imp["phases"] == dup["phases"]
    assert st.delete(dup["id"]) and not st.delete("plate")           # ลบโครงการสุดท้ายไม่ได้


def test_preview_matches_generated_dates():
    closed = {D(2027, 7, 28): "x", D(2027, 4, 14): "x"}
    p = projects.default_project()
    pv = planner.preview(2027, p["phases"], closed)
    assert [s[:3] for s in pv["PH1"][7] if s[2] == "shift"] == [(D(2027, 7, 28), D(2027, 7, 27), "shift")]
    assert any(s[2] == "skip" for s in pv["PH1"][4])


def test_old_saved_project_moves_to_phase_ii_master(tmp_path):
    old = projects.default_project()
    old.pop("rev")
    for eq in old["phases"]["PH2"]["equipment"]:
        if eq[0].startswith("STRETCH"):
            eq[1] = "WI02"                                  # ค่าที่รุ่นก่อนบันทึกไว้
    import json
    (tmp_path / "projects.json").write_text(json.dumps({"active": "plate", "projects": [old]}), encoding="utf-8")
    p = projects.Store(tmp_path / "projects.json").get()
    assert [w for e, w in p["phases"]["PH2"]["equipment"] if e.startswith("STRETCH")] == ["WI08", "WI08"]
    assert projects.master_for(p, "PH2").endswith("PHASE-II_12_Month.xlsx")
    assert projects.master_for(p, "PH1").endswith("PHASE-I__12_Month_.xlsx")
