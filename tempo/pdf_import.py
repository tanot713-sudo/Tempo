"""อ่านประกาศวันหยุดประจำปีจาก PDF/รูปภาพ  (ข้อความใน PDF ก่อน ถ้าไม่ได้ผลค่อย OCR ด้วย Tesseract ภาษาไทย)

ผลลัพธ์เป็นรายการวันหยุดให้ผู้ใช้ตรวจ/แก้ไขก่อนใช้งานจริงเสมอ เพราะ OCR อาจอ่านผิดได้
"""
import datetime as dt
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .config import resource_path
from .thai_dates import (THAI_MONTHS, THAI_MONTH_ABBR, THAI_MONTH_ABBR_RE, THAI_WEEKDAYS,
                         be_to_ce, to_ascii_digits)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

_WD_ALT = "|".join(THAI_WEEKDAYS)
_MON_ALT = "|".join(THAI_MONTHS + THAI_MONTH_ABBR_RE)
_DATE_RE = re.compile(
    r"(?<!\d)(?P<d1>\d{1,2})"
    r"(?:(?:[-–—−~]|ถึง)(?:วัน(?:%s)(?:ที่)?)?(?P<d2>\d{1,2}))?"
    r"(?P<mon>%s)"
    r"(?:พ\.?ศ\.?|ค\.?ศ\.?)?(?P<yr>\d{4})?" % (_WD_ALT, _MON_ALT))
_WD_BEFORE_RE = re.compile(r"วัน(?P<wd>%s)(?:ที่)?$" % _WD_ALT)
_THAI = "\u0E00-\u0E7F"


@dataclass
class ParsedHoliday:
    date: dt.date
    name: str
    enabled: bool = True
    warn: str = ""


@dataclass
class ImportResult:
    holidays: list = field(default_factory=list)
    text: str = ""
    method: str = ""            # 'text' | 'ocr'
    doc_year: int = None
    pages: int = 0
    notes: list = field(default_factory=list)


class OcrUnavailable(Exception):
    pass


# ------------------------------------------------------------------ แยกวันที่จากข้อความ
def _month_no(token):
    token = token.replace(".", "")
    if token in THAI_MONTHS:
        return THAI_MONTHS.index(token) + 1
    return THAI_MONTH_ABBR.get(token)


def _fuzzy_dates(compact):
    """เผื่อ OCR ตกสระ/วรรณยุกต์ในชื่อเดือน: หา <เลข><คำคล้ายชื่อเดือน>"""
    out = []
    for m in re.finditer(r"(?<!\d)(\d{1,2})(?=[%s])" % _THAI, compact):
        pos = m.end()
        best = (0.0, None, 0)
        for i, name in enumerate(THAI_MONTHS):
            for L in range(len(name) - 1, len(name) + 2):
                seg = compact[pos:pos + L]
                if len(seg) < 4:
                    continue
                r = difflib.SequenceMatcher(None, seg, name).ratio()
                if r > best[0]:
                    best = (r, i + 1, L)
        if best[0] >= 0.82:
            out.append((m.start(), pos + best[2], int(m.group(1)), None, best[1], None))
    return out


def _find_dates(compact):
    """คืนลิสต์ (start, end, d1, d2|None, month, year|None) ในข้อความที่ตัดช่องว่างออกแล้ว"""
    found = []
    for m in _DATE_RE.finditer(compact):
        mon = _month_no(m.group("mon"))
        if mon is None:
            continue
        d2 = int(m.group("d2")) if m.group("d2") else None
        yr = int(m.group("yr")) if m.group("yr") else None
        found.append((m.start(), m.end(), int(m.group("d1")), d2, mon, yr))
    return found or _fuzzy_dates(compact)


def _clean_name(s):
    s = re.sub(r"^[\s\-–—:;,.|·•*]+", "", s)
    s = re.sub(r"[\s|·•*:;,\-–—]+$", "", s)
    # OCR มักเว้นวรรคระหว่างพยางค์ไทย -> ตัดช่องว่างระหว่างอักษรไทยด้วยกัน
    s = re.sub(r"(?<=[%s])\s+(?=[%s])" % (_THAI, _THAI), "", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s*\d+\s*$", "", s) if re.search(r"[%s]\s*\d{1,2}$" % _THAI, s) else s
    return s.strip()


def detect_doc_year(text):
    """ปีที่ระบุในหัวเอกสาร (พ.ศ. 25xx) เป็น ค.ศ."""
    compact = re.sub(r"\s+", "", to_ascii_digits(text))
    c = Counter()
    for m in re.finditer(r"(?:พ\.?ศ\.?|ปี)(25\d\d)", compact):
        c[int(m.group(1))] += 1
    if not c:
        for m in re.finditer(r"(?<!\d)(25\d\d)(?!\d)", compact):
            c[int(m.group(1))] += 1
    return be_to_ce(c.most_common(1)[0][0]) if c else None


def parse_announcement(text, default_year):
    """แปลงข้อความประกาศวันหยุด -> (รายการ ParsedHoliday, ปีที่พบในเอกสาร, หมายเหตุ)"""
    text = to_ascii_digits(text)
    doc_year = detect_doc_year(text)
    lines = [ln for ln in text.splitlines()]
    rows = {}
    other_year = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        # ตัดช่องว่างเพื่อจับคู่ แต่เก็บตำแหน่งเดิมไว้ตัดชื่อวันหยุด
        idx = [k for k, ch in enumerate(line) if not ch.isspace()]
        compact = "".join(line[k] for k in idx)
        for start, end, d1, d2, mon, yr in _find_dates(compact):
            year = be_to_ce(yr) if yr else default_year
            if year != default_year:
                other_year += 1
                continue
            days = [d1] if d2 is None or d2 < d1 or d2 - d1 > 6 else list(range(d1, d2 + 1))
            # ชื่อวันหยุด: ข้อความหลังวันที่ในบรรทัดเดียวกัน
            tail_start = idx[end - 1] + 1 if end - 1 < len(idx) else len(line)
            name = _clean_name(line[tail_start:])
            head = _clean_name(line[:idx[start]]) if start < len(idx) else ""
            wd_m = _WD_BEFORE_RE.search(compact[max(0, start - 24):start])
            if not name and i + 1 < len(lines) and lines[i + 1].strip() and not _find_dates(
                    re.sub(r"\s+", "", lines[i + 1])):
                name = _clean_name(lines[i + 1])           # ชื่อตกบรรทัดถัดไป
            if not name:
                name = re.sub(r"วัน(?:%s)(?:ที่)?$" % _WD_ALT, "", re.sub(r"\s+", "", head)) or ""
            for d in days:
                try:
                    date = dt.date(year, mon, d)
                except ValueError:
                    continue
                warn = ""
                enabled = True
                if wd_m and len(days) == 1:
                    want = THAI_WEEKDAYS.index(wd_m.group("wd"))
                    if date.weekday() != want:
                        warn = "ในเอกสารเป็นวัน%s แต่ปฏิทินเป็นวัน%s (OCR อาจอ่านผิด)" % (
                            THAI_WEEKDAYS[want], THAI_WEEKDAYS[date.weekday()])
                elif not wd_m and "วัน" not in name:
                    warn = "ไม่พบชื่อวัน/ชื่อวันหยุดชัดเจน ตรวจว่าใช่วันหยุดหรือไม่"
                    enabled = False
                prev = rows.get(date)
                cand = ParsedHoliday(date, name or "วันหยุด", enabled, warn)
                if prev is None or (not prev.enabled and enabled) or (len(cand.name) > len(prev.name) and enabled == prev.enabled):
                    rows[date] = cand
    notes = []
    if other_year:
        notes.append("ข้าม %d รายการที่เป็นปีอื่น" % other_year)
    if doc_year and doc_year != default_year:
        notes.append("เอกสารระบุปี ค.ศ. %d แต่ปีที่เลือกคือ %d" % (doc_year, default_year))
    return sorted(rows.values(), key=lambda h: h.date), doc_year, notes


# ------------------------------------------------------------------ OCR
def find_tesseract():
    """คืน (path ของ tesseract, tessdata dir | None) หรือ (None, None)"""
    exe = "tesseract.exe" if os.name == "nt" else "tesseract"
    bundled = resource_path("tesseract", exe)
    if bundled.exists():
        td = resource_path("tesseract", "tessdata")
        return str(bundled), (str(td) if td.exists() else None)
    found = shutil.which("tesseract")
    if found:
        return found, None
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            p = Path(base) / "Tesseract-OCR" / "tesseract.exe"
            if p.exists():
                return str(p), None
    return None, None


def _run(cmd, env=None):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, env=env, **kw)


def ocr_ready():
    """คืน (พร้อมหรือไม่, ข้อความอธิบาย)"""
    exe, td = find_tesseract()
    if not exe:
        return False, "ไม่พบ Tesseract OCR (ใน exe ที่ build จาก GitHub จะมีมาให้แล้ว)"
    env = dict(os.environ)
    if td:
        env["TESSDATA_PREFIX"] = td
    try:
        out = _run([exe, "--list-langs"], env).stdout.decode("utf-8", "ignore")
    except Exception as e:
        return False, "เรียก Tesseract ไม่ได้: %s" % e
    if "tha" not in out.split():
        return False, "Tesseract ไม่มีข้อมูลภาษาไทย (tha.traineddata)"
    return True, exe


def _ocr_image(img, exe, env, psm):
    from PIL import ImageOps
    g = ImageOps.autocontrast(img.convert("L"))
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "page.png")
        g.save(p)
        r = _run([exe, p, "stdout", "-l", "tha+eng", "--psm", str(psm)], env)
        return r.stdout.decode("utf-8", "ignore")


def _render_pages(path, scale=3.0, max_pages=20):
    from PIL import Image
    p = Path(path)
    if p.suffix.lower() in IMAGE_EXT:
        yield Image.open(p)
        return
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(p))
    for i in range(min(len(pdf), max_pages)):
        yield pdf[i].render(scale=scale).to_pil()


def ocr_document(path, progress=None, psm=6):
    ok, info = ocr_ready()
    if not ok:
        raise OcrUnavailable(info)
    exe = info
    _, td = find_tesseract()
    env = dict(os.environ)
    if td:
        env["TESSDATA_PREFIX"] = td
    texts, n = [], 0
    for img in _render_pages(path):
        n += 1
        if progress:
            progress("OCR หน้า %d ..." % n)
        texts.append(_ocr_image(img, exe, env, psm))
    return "\n".join(texts), n


def extract_pdf_text(path):
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join((pg.extract_text() or "") for pg in reader.pages), len(reader.pages)
    except Exception:
        return "", 0


def import_document(path, default_year, progress=None):
    """อ่านไฟล์ประกาศ (PDF/รูป) -> ImportResult"""
    path = Path(path)
    res = ImportResult()
    best = None
    if path.suffix.lower() == ".pdf":
        if progress:
            progress("อ่านข้อความใน PDF ...")
        text, res.pages = extract_pdf_text(path)
        hol, dy, notes = parse_announcement(text, default_year)
        if len(hol) >= 3:
            res.text, res.method, res.holidays, res.doc_year, res.notes = text, "text", hol, dy, notes
            return res
        res.notes.append("PDF นี้ไม่มีข้อความที่อ่านได้ (เป็นภาพสแกน) -> ใช้ OCR")
    # OCR
    best_n = -1
    for psm in (6, 4):
        text, pages = ocr_document(path, progress, psm)
        hol, dy, notes = parse_announcement(text, default_year)
        if len(hol) > best_n:
            best_n, best = len(hol), (text, pages, hol, dy, notes)
        if len(hol) >= 8:
            break
    text, pages, hol, dy, notes = best
    res.text, res.method, res.pages = text, "ocr", pages
    res.holidays, res.doc_year = hol, dy
    res.notes += notes
    if len(hol) < 3:
        res.notes.append("อ่านวันหยุดได้น้อยผิดปกติ ลองใช้ไฟล์ที่ชัดขึ้น หรือกดเพิ่มวันเอง")
    return res
