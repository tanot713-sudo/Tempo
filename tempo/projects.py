"""โครงการ (Project) = ชุดกติกาของแผน PM หนึ่งงาน: แผนหลัก, Phase/วันประจำสัปดาห์, รายการอุปกรณ์, รูปแบบชื่อไฟล์"""
import copy
import json
import re
import uuid
from pathlib import Path

from .config import (DEFAULT_HEADERS, DEFAULT_LAYOUT, DEFAULT_PATTERNS, DEFAULT_PHASES, PHASE_MASTERS, default_master,
                     settings_dir)
from .i18n import t


def default_project():
    return {
        "id": "plate", "name": "แผ่นป้ายทะเบียน (DLT MA)", "bundled_master": True, "master": "",
        "layout": dict(DEFAULT_LAYOUT), "phases": copy.deepcopy(DEFAULT_PHASES),
        "skip_songkran": True, "skip_year_end": True,
        "file_pattern": DEFAULT_PATTERNS["file"], "folder_pattern": DEFAULT_PATTERNS["folder"],
        "zip_pattern": DEFAULT_PATTERNS["zip"], "headers": list(DEFAULT_HEADERS), "out": "",
        "split": "month", "year_pattern": DEFAULT_PATTERNS["year"], "rev": PROJECT_REV,
    }


PROJECT_REV = 2      # 2: แผนหลัก Phase II ของตัวเอง + STRETCH ใช้แถว WI08


def blank_project(name=None):
    p = default_project()
    name = name or t("blank_name")
    p.update(id=uuid.uuid4().hex[:8], name=name, bundled_master=False, master="")
    p["phases"] = {"PH1": {"weekday": 2, "fallback": [1, 4, 0], "equipment": []}}
    return p


def master_of(p):
    return p.get("master") or (str(default_master()) if p.get("bundled_master") else "")


def master_for(p, ph):
    """แผนหลักของ Phase หนึ่ง: ที่ตั้งไว้ให้ Phase นั้น > ไฟล์เฉพาะ Phase ที่มากับโปรแกรม > แผนหลักของโครงการ"""
    cfg = (p.get("phases") or {}).get(ph) or {}
    if cfg.get("master"):
        return cfg["master"]
    if p.get("bundled_master") and not p.get("master") and ph in PHASE_MASTERS:
        return str(default_master(ph))
    return master_of(p)


def masters_of(p):
    return {ph: master_for(p, ph) for ph in p.get("phases", {})}


def set_phase_master(p, ph, path):
    p["phases"][ph]["master"] = str(path)


def migrate(p):
    """ปรับโครงการเก่าที่บันทึกไว้ให้เข้ากับรุ่นนี้ (ทำครั้งเดียว)"""
    if p.get("rev", 1) < 2 and p.get("id") == "plate" and p.get("bundled_master") and not p.get("master"):
        for eq in (p.get("phases", {}).get("PH2") or {}).get("equipment", []):
            if eq[0].upper().startswith("STRETCH") and eq[1].upper() == "WI02":
                eq[1] = "WI08"
    p["rev"] = max(p.get("rev", 1), PROJECT_REV)
    return p


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "project"


def validate(p):
    """คืนลิสต์ข้อความผิดพลาด (ว่าง = ใช้ได้)"""
    err = []
    if not p.get("name", "").strip():
        err.append(t("v_name"))
    if not p.get("phases"):
        err.append(t("v_phase"))
    for ph, cfg in p.get("phases", {}).items():
        if not cfg.get("equipment"):
            err.append(t("v_eq", ph=ph))
        if cfg.get("weekday") not in range(5):
            err.append(t("v_wd", ph=ph))
    fp, dp = p.get("file_pattern", ""), p.get("folder_pattern", "")
    if "{phase}" not in fp + dp:
        err.append(t("v_phase_pat"))
    if "{n}" not in fp and "{mon}" not in fp:
        err.append(t("v_n_pat"))
    if p.get("split", "month") != "month" and "{phase}" not in p.get("year_pattern", "") + dp:
        err.append(t("v_phase_pat"))
    if len(p.get("headers", [])) != 4:
        err.append(t("v_headers"))
    return err


def options_for(p, year, out_dir):
    from .planner import Options
    return Options(year=year, master_path=master_of(p), out_dir=str(out_dir), phases=p["phases"],
                   skip_songkran=p.get("skip_songkran", True), skip_year_end=p.get("skip_year_end", True),
                   layout=p.get("layout"), file_pattern=p.get("file_pattern", DEFAULT_PATTERNS["file"]),
                   folder_pattern=p.get("folder_pattern", DEFAULT_PATTERNS["folder"]),
                   zip_pattern=p.get("zip_pattern", DEFAULT_PATTERNS["zip"]), headers=p.get("headers"),
                   project_name=p.get("name", ""), overrides=overrides_for(p, year),
                   split=p.get("split", "month"), year_pattern=p.get("year_pattern", DEFAULT_PATTERNS["year"]),
                   masters=masters_of(p), notes=notes_for(p, year))


def overrides_for(p, year):
    """วัน PM ที่ผู้ใช้ย้าย/ข้ามเองของปีนั้น {phase: {วันเดิม: วันใหม่|"skip"}}"""
    return (p.get("overrides") or {}).get(str(year), {})


def set_override(p, year, phase, old, value):
    """value = date | "skip" | None (คืนค่าอัตโนมัติ)"""
    ys = p.setdefault("overrides", {}).setdefault(str(year), {})
    ph = ys.setdefault(phase, {})
    if value is None:
        ph.pop(old.isoformat(), None)
        set_note(p, year, phase, old, "")
    else:
        ph[old.isoformat()] = value if value == "skip" else value.isoformat()
    if not ph:
        ys.pop(phase)
    if not ys:
        p["overrides"].pop(str(year))


def notes_for(p, year):
    """หมายเหตุของวันที่ย้าย/ข้ามเอง {phase: {วันเดิม: ข้อความ}}"""
    return (p.get("notes") or {}).get(str(year), {})


def set_note(p, year, phase, old, text):
    text = (text or "").strip()
    ys = p.setdefault("notes", {}).setdefault(str(year), {})
    ph = ys.setdefault(phase, {})
    if text:
        ph[old.isoformat()] = text
    else:
        ph.pop(old.isoformat(), None)
    if not ph:
        ys.pop(phase)
    if not ys:
        p["notes"].pop(str(year))


class Store:
    def __init__(self, path=None):
        self.path = Path(path) if path else settings_dir() / "projects.json"
        self.projects, self.active = [], None
        self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.projects = data.get("projects", [])
            self.active = data.get("active")
        except Exception:
            self.projects = []
        if not self.projects:
            self.projects = [default_project()]
        for p in self.projects:
            migrate(p)
        if self.active not in [p["id"] for p in self.projects]:
            self.active = self.projects[0]["id"]

    def save(self):
        try:
            self.path.write_text(json.dumps({"active": self.active, "projects": self.projects},
                                            ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def get(self, pid=None):
        pid = pid or self.active
        return next((p for p in self.projects if p["id"] == pid), self.projects[0])

    def upsert(self, p):
        for i, q in enumerate(self.projects):
            if q["id"] == p["id"]:
                self.projects[i] = p
                break
        else:
            self.projects.append(p)
        self.save()

    def duplicate(self, pid):
        p = copy.deepcopy(self.get(pid))
        p.update(id=uuid.uuid4().hex[:8], name=p["name"] + t("copy_suffix"), out="")
        if p.get("bundled_master"):
            for ph in p["phases"]:
                p["phases"][ph]["master"] = master_for(p, ph)
            p["bundled_master"], p["master"] = False, str(default_master())
        return p

    def delete(self, pid):
        if len(self.projects) <= 1:
            return False
        self.projects = [p for p in self.projects if p["id"] != pid]
        if self.active == pid:
            self.active = self.projects[0]["id"]
        self.save()
        return True

    def export_project(self, pid, path):
        p = copy.deepcopy(self.get(pid))
        for ph in p["phases"]:
            p["phases"][ph]["master"] = master_for(p, ph)
        p["master"] = master_of(p)
        p.pop("history", None)                 # ประวัติเป็นของเครื่องนี้ ไม่ส่งต่อ
        Path(path).write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")

    def import_project(self, path):
        p = json.loads(Path(path).read_text(encoding="utf-8"))
        p["id"] = uuid.uuid4().hex[:8]
        p["bundled_master"] = False
        p.pop("history", None)
        p.setdefault("layout", dict(DEFAULT_LAYOUT))
        p["rev"] = PROJECT_REV
        errs = [] if p.get("kind") == "daily" else validate(p)
        if errs:
            raise ValueError("; ".join(errs))
        return p


# ------------------------------------------------------------------ ประวัติการสร้าง / ตรวจว่าแผนหลักเปลี่ยน
HISTORY_MAX = 30


def file_sha(path):
    import hashlib
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except Exception:
        return ""


def masters_sha(p):
    """ลายนิ้วมือของแผนหลักทุกไฟล์ที่โครงการใช้ (ไฟล์เดียว = เท่ากับ sha ของไฟล์นั้น เข้ากับประวัติเดิม)"""
    import hashlib
    if p.get("kind") == "daily":
        from .daily import templates_sha
        return templates_sha(p)
    paths = sorted(set(masters_of(p).values()) or {master_of(p)})
    if len(paths) == 1:
        return file_sha(paths[0])
    return hashlib.sha1("|".join(file_sha(x) for x in paths).encode()).hexdigest()


def inputs_fingerprint(p, year, closed):
    """ค่าที่ทำให้ผลต่างไป นอกจากแผนหลัก: วันหยุดที่เปิดใช้ + Phase + วันที่ย้ายเอง + กติกา"""
    import hashlib
    data = {"closed": sorted(d.isoformat() for d in closed), "phases": p.get("phases"),
            "ov": overrides_for(p, year), "notes": notes_for(p, year), "s": p.get("skip_songkran", True), "y": p.get("skip_year_end", True),
            "layout": p.get("layout"), "pat": [p.get("file_pattern"), p.get("folder_pattern"), p.get("zip_pattern")],
            "split": [p.get("split", "month"), p.get("year_pattern")], "head": p.get("headers")}
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def record_generation(p, year, res, closed, when=None):
    import datetime as dt
    rec = {"year": year, "at": (when or dt.datetime.now()).isoformat(timespec="minutes"),
           "files": len(res.files), "rows": res.total_rows, "out": str(res.out_dir),
           "zip": str(res.zip_path or ""), "check": str(res.check_path or ""),
           "master_sha": masters_sha(p), "inputs": inputs_fingerprint(p, year, closed)}
    p["history"] = ([rec] + list(p.get("history") or []))[:HISTORY_MAX]
    return rec


def last_generation(p, year):
    return next((h for h in p.get("history") or [] if h.get("year") == year), None)


def staleness(p, year, closed):
    """เทียบกับการสร้างครั้งล่าสุดของปีนั้น -> (record, "master" | "inputs" | None)"""
    rec = last_generation(p, year)
    if not rec:
        return None, None
    if rec.get("master_sha") and masters_sha(p) != rec["master_sha"]:
        return rec, "master"
    if rec.get("inputs") != inputs_fingerprint(p, year, closed):
        return rec, "inputs"
    return rec, None
