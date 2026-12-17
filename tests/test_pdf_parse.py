import datetime as dt

from tempo.pdf_import import detect_doc_year, parse_announcement

D = dt.date

TEXT = """ประกาศสำนักนายกรัฐมนตรี
เรื่อง วันหยุดราชการประจำปี พ.ศ. ๒๕๗๐
1. วันศุกร์ที่ 1 มกราคม 2570 วันขึ้นปีใหม่
2. วัน อังคาร ที่ 13 - วัน พฤหัสบดี ที่ 15 เมษายน 2570 วัน สงกรานต์
3. วันพุธที่ 28 กรกฎาคม 2570
เฉลิมพระชนมพรรษาพระบาทสมเด็จพระเจ้าอยู่หัว
4. วันศุกร์ที่ 2 มกราคม 2570 วันหยุดพิเศษ
5. วันศุกร์ที่ 31 ธันวาคม 2569 วันสิ้นปี
เหตุผลประกอบ ครม. มีมติเมื่อ 12 พฤศจิกายน เห็นชอบ
"""


def test_doc_year_buddhist():
    assert detect_doc_year(TEXT) == 2027


def test_parse_basic_range_and_nextline_name():
    rows, doc_year, notes = parse_announcement(TEXT, 2027)
    by = {r.date: r for r in rows}
    assert doc_year == 2027
    assert by[D(2027, 1, 1)].name == "วันขึ้นปีใหม่" and by[D(2027, 1, 1)].enabled
    assert [d for d in by if d.month == 4] == [D(2027, 4, 13), D(2027, 4, 14), D(2027, 4, 15)]
    assert "สงกรานต์" in by[D(2027, 4, 14)].name
    assert "เฉลิมพระชนมพรรษา" in by[D(2027, 7, 28)].name          # ชื่อตกบรรทัดถัดไป
    assert any("ปีอื่น" in n for n in notes)                       # 31 ธ.ค. 2569 ถูกข้าม


def test_weekday_mismatch_warns():
    rows, _, _ = parse_announcement(TEXT, 2027)
    r = [x for x in rows if x.date == D(2027, 1, 2)][0]            # 2 ม.ค. 2027 เป็นวันเสาร์ ไม่ใช่ศุกร์
    assert "ปฏิทินเป็นวันเสาร์" in r.warn


def test_ocr_noise_month_name_fuzzy():
    rows, _, _ = parse_announcement("วันศุกร์ที่ 1 มกราคม วันขึ้นปีใหม่\nวันพุธที่ 14 เมษาบน วันสงกรานต์", 2027)
    assert {r.date for r in rows} == {D(2027, 1, 1), D(2027, 4, 14)}


def test_abbreviated_months_and_no_dot():
    rows, _, _ = parse_announcement("วันจันทร์ที่ 22 ก.พ. วันหยุดชดเชยวันมาฆบูชา\nวันอังคารที่ 6 เม ย วันจักรี", 2027)
    assert {r.date for r in rows} == {D(2027, 2, 22), D(2027, 4, 6)}
