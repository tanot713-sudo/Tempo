"""จุดเริ่มต้นของโปรแกรม (ใช้เป็น entry ของ PyInstaller)"""
import sys
from pathlib import Path


def _selftest_daily(daily, td, lines):
    """แผนรายวันด้วยต้นแบบจำลอง: อ่านต้นแบบ, ส่งออกแบบชีต 22 และไฟล์ CMMS ของ ม.ค. 2027"""
    import datetime as dt
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(2, 1, "ประจำเดือน ธันวาคม ระหว่างวันที่ 1-31 ธันวาคม 2569")
    ws.cell(3, 2, "Equipment")
    for d in range(1, 32):
        ws.cell(4, daily.FIRST_DAY_COL + d - 1, d)
    for i, d in enumerate((1, 2, 3)):
        ws.cell(5 + i, 2, "EQ-%d" % i)
        ws.cell(5 + i, daily.FIRST_DAY_COL + d - 1, "A")
    wb.save(td / "rep.xlsx")
    (td / "c").mkdir()
    wb = openpyxl.Workbook()
    wb.active.append(["Equipment No", "Policy No", "Plan Start"])
    wb.active.append(["EQ-0", 1, dt.datetime(2026, 12, 1)])
    wb.save(td / "c" / "Plan_PM_A.xlsx")
    p = daily.new_project("t", "t")
    p["report"] = str(daily.import_report(td / "rep.xlsx", td / "tpl"))
    p["cmms"] = str(daily.import_cmms(td / "c", td / "tpl"))
    closed = {dt.date(2027, 1, 1): "x"}
    rep = daily.write_report(p, 2027, [1], closed, td / "out", "plan")
    res = daily.write_cmms(p, 2027, [1], closed, td / "out")
    got = openpyxl.load_workbook(res.files[0]).active.cell(2, 3).value
    lines.append("daily: report=%s cmms=%d files zip=%s first=%s" % (rep.exists(), len(res.files), res.zip_path.exists(), got))
    return rep.exists() and res.zip_path.exists() and got == dt.datetime(2027, 1, 4)


def selftest(out_path, sample=None):
    """ตรวจว่า exe ที่ build มีไฟล์/ไลบรารีครบ: python main.py --selftest ผลลัพธ์.txt [ไฟล์ประกาศ.pdf]
    ถ้าให้ไฟล์ประกาศมาด้วย จะอ่านจริงด้วย OCR เพื่อตรวจว่า Tesseract ที่ตัดแต่งแล้วยังทำงานครบ"""
    import tempfile
    lines, ok = [], True
    try:
        from tempo import planner
        from tempo.projects import default_project, master_of, options_for
        from tempo.holidays_src import library_holidays
        from tempo.pdf_import import ocr_ready
        from tempo.projects import Store, validate  # noqa: F401
        m = master_of(default_project())
        lines.append("master: %s exists=%s" % (m, __import__("os").path.exists(m)))
        ok &= __import__("os").path.exists(m)
        hol = library_holidays(2027)
        thai = any("\u0e00" <= ch <= "\u0e7f" for _, n in hol for ch in n)
        lines.append("holidays 2027: %d rows, thai_names=%s" % (len(hol), thai))
        ok &= len(hol) >= 15 and thai
        hol_en = library_holidays(2027, language="en_US")
        eng = sum(not any("\u0e00" <= ch <= "\u0e7f" for ch in n) for _, n in hol_en)
        lines.append("holidays 2027 en: %d of %d names in English" % (eng, len(hol_en)))
        ok &= eng == len(hol_en)
        with tempfile.TemporaryDirectory() as td:
            res = planner.generate(options_for(default_project(), 2027, td), {d: n for d, n in hol})
            lines.append("generate: %d files, %d rows, zip=%s" % (len(res.files), res.total_rows, res.zip_path.exists()))
            ok &= len(res.files) == 24 and res.total_rows > 1000
        r, info = ocr_ready()
        lines.append("ocr: %s (%s)" % (r, info))
        ok &= r
        import customtkinter, pypdfium2  # noqa: F401
        lines.append("gui libs: ok")
        from tempo import i18n
        from tempo.config import portable_dir, settings_dir
        for k in ("th", "en"):
            i18n.set_lang(k)
            ok &= bool(i18n.t("generate_tip", year=2027)) and "{" not in i18n.t("generate_tip", year=2027)
        icons = len(list(__import__("tempo.config", fromlist=["x"]).resource_path("assets", "icons").glob("*.png")))
        lines.append("i18n: ok  icons: %d" % icons)
        ok &= icons >= 30
        lines.append("data dir: %s  portable=%s" % (settings_dir(), bool(portable_dir())))
        from tempo import plan_export
        from tempo.projects import set_override
        import datetime as _dt
        proj = default_project()
        set_override(proj, 2027, "PH1", _dt.date(2027, 6, 9), _dt.date(2027, 6, 11))
        with tempfile.TemporaryDirectory() as td:
            xl = plan_export.write_xlsx(proj, 2027, {d: n for d, n in hol}, td)
            pdf, page = plan_export.write_pdf(proj, 2027, {d: n for d, n in hol}, td)
            lines.append("plan export: xlsx=%s pdf=%s browser=%s" % (xl.exists(), bool(pdf), plan_export.find_browser()))
            ok &= xl.exists() and page.exists()
        from tempo import daily
        with tempfile.TemporaryDirectory() as td:
            ok &= _selftest_daily(daily, Path(td), lines)
        import tkinter as tk
        from tkinterdnd2 import TkinterDnD               # ลากไฟล์มาวาง: ต้องโหลด tkdnd ของระบบนี้ได้
        root = tk.Tk()
        root.withdraw()
        lines.append("dnd: tkdnd %s" % TkinterDnD._require(root))
        root.destroy()
        if sample:
            from tempo.pdf_import import import_document
            found = import_document(sample, 2027)
            lines.append("ocr sample: %s, %d holidays" % (found.method, len(found.holidays)))
            ok &= found.method == "ocr" and len(found.holidays) >= 15
    except Exception as e:
        ok = False
        lines.append("ERROR: %r" % e)
    lines.append("SELFTEST OK" if ok else "SELFTEST FAILED")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    from tempo.app import main
    main()
