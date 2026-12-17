"""ใช้งานแบบบรรทัดคำสั่ง:  python -m tempo.cli 2027 [--pdf ประกาศ.pdf] [--out output]"""
import argparse
import sys

from . import planner
from .projects import Store, master_of, options_for
from .holidays_src import library_holidays
from .pdf_import import import_document
from .thai_dates import be_to_ce, fmt


def main(argv=None):
    ap = argparse.ArgumentParser(description="สร้างไฟล์ Import PM รายเดือน PH1/PH2")
    ap.add_argument("year", type=int)
    ap.add_argument("--project", help="ชื่อหรือ id โครงการ (ค่าเริ่มต้น: โครงการที่เลือกล่าสุด)")
    ap.add_argument("--out", default="output")
    ap.add_argument("--pdf", help="ไฟล์ประกาศวันหยุด (PDF/รูป) ใช้แทนไลบรารี")
    ap.add_argument("--no-songkran-skip", action="store_true")
    ap.add_argument("--no-year-end-skip", action="store_true")
    a = ap.parse_args(argv)
    year = be_to_ce(a.year)

    closed, sources = {}, {}
    if a.pdf:
        r = import_document(a.pdf, year, progress=lambda m: print(m, file=sys.stderr))
        for h in r.holidays:
            if h.enabled:
                closed[h.date], sources[h.date] = h.name, "PDF"
            if h.warn:
                print("  ! %s %s: %s" % (fmt(h.date), h.name, h.warn), file=sys.stderr)
        print("อ่านจาก PDF (%s) ได้ %d รายการ" % (r.method, len(r.holidays)))
    else:
        for d, n in library_holidays(year):
            closed[d], sources[d] = n, "ไลบรารี"
    store = Store()
    proj = next((p for p in store.projects if a.project in (p["id"], p["name"])), None) if a.project else store.get()
    if proj is None:
        sys.exit("ไม่พบโครงการ: %s" % a.project)
    opts = options_for(proj, year, a.out)
    opts.skip_songkran, opts.skip_year_end = not a.no_songkran_skip, not a.no_year_end_skip
    res = planner.generate(opts, closed, sources)
    print("สร้างเสร็จ: %s (%d รายการ)" % (res.zip_path, res.total_rows))
    for ph, old, new, act, why in sorted(res.log, key=lambda x: (x[0], x[1])):
        print("  [%s] %s %s -> %s  (%s)" % (ph, fmt(old), act, new.strftime("%d/%m/%Y %a") if new else "-", why))


if __name__ == "__main__":
    main()
