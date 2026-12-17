"""เก็บรายการวันหยุดที่ผู้ใช้ตรวจ/แก้แล้วแยกตามปี (ไม่ต้อง OCR ใหม่ทุกครั้งที่เปิดโปรแกรม)"""
import datetime as dt
import json

from .config import settings_dir


def _path(year):
    d = settings_dir() / "holidays"
    d.mkdir(parents=True, exist_ok=True)
    return d / ("%d.json" % year)


def load_year(year):
    try:
        data = json.loads(_path(year).read_text(encoding="utf-8"))
        return [dict(r, date=dt.date.fromisoformat(r["date"])) for r in data]
    except Exception:
        return None


def save_year(year, rows):
    try:
        data = [dict(date=r.date.isoformat(), name=r.name, source=r.source, enabled=r.enabled, note=r.note)
                for r in rows]
        _path(year).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def clear_year(year):
    try:
        _path(year).unlink()
    except Exception:
        pass
