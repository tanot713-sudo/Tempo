"""ตัวช่วยเรื่องวันที่/เดือน/วันในสัปดาห์แบบไทย"""
import datetime as dt

THAI_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
               "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
# ตัวย่อ (ไม่มีจุด) -> เลขเดือน
THAI_MONTH_ABBR = {"มค": 1, "กพ": 2, "มีค": 3, "เมย": 4, "พค": 5, "มิย": 6,
                   "กค": 7, "สค": 8, "กย": 9, "ตค": 10, "พย": 11, "ธค": 12}
# รูปแบบ regex ของตัวย่อ ยอมให้มี/ไม่มีจุด
THAI_MONTH_ABBR_RE = [r"ม\.?ค\.?", r"ก\.?พ\.?", r"มี\.?ค\.?", r"เม\.?ย\.?", r"พ\.?ค\.?", r"มิ\.?ย\.?",
                      r"ก\.?ค\.?", r"ส\.?ค\.?", r"ก\.?ย\.?", r"ต\.?ค\.?", r"พ\.?ย\.?", r"ธ\.?ค\.?"]
THAI_WEEKDAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
THAI_WEEKDAYS_SHORT = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."]

_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")


def to_ascii_digits(s):
    return s.translate(_DIGITS)


def be_to_ce(y):
    return y - 543 if y > 2400 else y


def fmt(d):
    return d.strftime("%d/%m/%Y")


def weekday_th(d):
    return THAI_WEEKDAYS[d.weekday()]


def parse_ddmmyyyy(s):
    """รับ dd/mm/yyyy (ค.ศ. หรือ พ.ศ.) คืน date หรือ None"""
    s = to_ascii_digits(s.strip())
    for sep in ("/", "-", "."):
        parts = s.split(sep)
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            try:
                d, m, y = (int(p) for p in parts)
                return dt.date(be_to_ce(y), m, d)
            except ValueError:
                return None
    return None
