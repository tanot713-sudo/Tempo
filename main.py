"""จุดเริ่มต้นของโปรแกรม (ใช้เป็น entry ของ PyInstaller)"""
import sys


def selftest(out_path):
    """ตรวจว่า exe ที่ build มีไฟล์/ไลบรารีครบ: python main.py --selftest ผลลัพธ์.txt"""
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
        with tempfile.TemporaryDirectory() as td:
            res = planner.generate(options_for(default_project(), 2027, td), {d: n for d, n in hol})
            lines.append("generate: %d files, %d rows, zip=%s" % (len(res.files), res.total_rows, res.zip_path.exists()))
            ok &= len(res.files) == 24 and res.total_rows > 1000
        r, info = ocr_ready()
        lines.append("ocr: %s (%s)" % (r, info))
        ok &= r
        import customtkinter, pypdfium2  # noqa: F401
        lines.append("gui libs: ok")
    except Exception as e:
        ok = False
        lines.append("ERROR: %r" % e)
    lines.append("SELFTEST OK" if ok else "SELFTEST FAILED")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    from tempo.app import main
    main()
