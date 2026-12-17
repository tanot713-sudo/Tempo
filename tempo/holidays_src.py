"""วันหยุดราชการไทยจากไลบรารี holidays (รวมวันหยุดชดเชย)"""
try:
    import holidays as _h
except Exception:  # pragma: no cover
    _h = None


def library_available():
    return _h is not None


def library_holidays(year):
    """คืนลิสต์ [(date, ชื่อวันหยุด)] เรียงตามวันที่"""
    if _h is None:
        return []
    try:
        data = _h.country_holidays("TH", years=year, language="th")
    except Exception:
        data = _h.country_holidays("TH", years=year)
    return sorted(data.items())
