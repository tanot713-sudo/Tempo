"""วันหยุดราชการไทยจากไลบรารี holidays (รวมวันหยุดชดเชย)"""
from functools import lru_cache

try:
    import holidays as _h
except Exception:  # pragma: no cover
    _h = None


def library_available():
    return _h is not None


@lru_cache(maxsize=32)
def _load(year, language):
    try:
        data = _h.country_holidays("TH", years=year, language=language)
    except Exception:
        data = _h.country_holidays("TH", years=year)
    return tuple(sorted(data.items()))


def library_holidays(year, language="th"):
    """คืนลิสต์ [(date, ชื่อวันหยุด)] เรียงตามวันที่  (ค่าที่บันทึก/ใช้สร้างไฟล์เป็นภาษาไทยเสมอ)"""
    if _h is None:
        return []
    return list(_load(year, language))


def display_name(d, name):
    """ชื่อที่แสดงบนจอ: โหมด EN แปลชื่อจากไลบรารีที่ยังไม่ถูกแก้ ชื่อจาก PDF/ที่พิมพ์เองคงเดิม"""
    from .i18n import get_lang
    if get_lang() == "th" or _h is None:
        return name
    th = dict(library_holidays(d.year))
    if th.get(d) != name:
        return name
    return dict(library_holidays(d.year, "en_US")).get(d, name)
