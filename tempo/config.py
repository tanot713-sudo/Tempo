"""ค่าเริ่มต้นของกติกาแผน PM + ตำแหน่งไฟล์ + การเก็บค่าที่ผู้ใช้ตั้งไว้"""
import copy
import json
import os
import sys
from pathlib import Path

MON, TUE, WED, THU, FRI = 0, 1, 2, 3, 4

# กติกาของแต่ละ Phase  (แก้ได้โดยวางไฟล์ phases.json ในโฟลเดอร์ตั้งค่า ดู README)
#   weekday   : วันประจำสัปดาห์ (0=จันทร์ ... 4=ศุกร์)
#   fallback  : ลำดับวันสำรองเมื่อวันประจำตรงวันหยุด
#   equipment : [รหัสอุปกรณ์, แถว WI ในแผนหลักที่ใช้กติกา]  ลำดับนี้คือลำดับแถวในไฟล์ Import
DEFAULT_PHASES = {
    "PH1": {
        "weekday": WED,
        "fallback": [TUE, FRI, MON],
        "equipment": [
            ["AEP-CAR1", "WI01"], ["HOTS-CAR1", "WI02"], ["OCR-CAR1", "WI03"], ["PACK-CAR1", "WI04"],
            ["AIRC1", "WI05"], ["SMDB1", "WI07"], ["UPS1", "WI06"],
            ["AEP-MOTO1", "WI01"], ["HOTS-MOTO1", "WI02"], ["OCR-MOTO1", "WI03"], ["PACK-MOTO1", "WI04"],
        ],
    },
    "PH2": {
        "weekday": THU,
        "fallback": [FRI, TUE, MON],
        "equipment": [
            ["AEP-CAR2", "WI01"], ["HOTS-CAR2", "WI02"], ["OCR-CAR2", "WI03"], ["PACK-CAR2", "WI04"],
            ["STRETCH-CAR2", "WI02"],            # STRETCH ใช้กติกาเดียวกับ HOTS (W1, M3, Y1)
            ["AIRC2", "WI05"], ["SMDB2", "WI07"], ["UPS2", "WI06"],
            ["AEP-MOTO2", "WI01"], ["HOTS-MOTO2", "WI02"], ["OCR-MOTO2", "WI03"], ["PACK-MOTO2", "WI04"],
            ["STRETCH-MOTO2", "WI02"],
        ],
    },
}

DEFAULT_LAYOUT = {"first_row": 4, "first_col": 5, "weeks": 4, "code_prefix": "WI"}
DEFAULT_PATTERNS = {"file": "{n}.Import PM  file {phase} {mon}.xlsx", "folder": "{year}/{phase}", "zip": "{year}.zip"}
DEFAULT_HEADERS = ["Equipment No", "Policy No", "Plan Start", "Plan Finish"]

MONTH_FILE = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "July", "Aug", "Sep", "Oct", "Nov", "Dec"]
MASTER_NAME = "PM_PLAN_DLT_MA_PHASE-I__12_Month_.xlsx"


def resource_path(*parts):
    """ตำแหน่งไฟล์ที่มากับโปรแกรม (ทั้งตอนรันด้วย python และตอนเป็น exe)"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def settings_dir():
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home()))
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = root / "Tempo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_master():
    return resource_path("assets", MASTER_NAME)


def load_settings():
    p = settings_dir() / "settings.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data):
    try:
        (settings_dir() / "settings.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
