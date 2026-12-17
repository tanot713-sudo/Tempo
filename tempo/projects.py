"""โครงการ (Project) = ชุดกติกาของแผน PM หนึ่งงาน: แผนหลัก, Phase/วันประจำสัปดาห์, รายการอุปกรณ์, รูปแบบชื่อไฟล์"""
import copy
import json
import re
import uuid
from pathlib import Path

from .config import (DEFAULT_HEADERS, DEFAULT_LAYOUT, DEFAULT_PATTERNS, DEFAULT_PHASES, default_master,
                     settings_dir)


def default_project():
    return {
        "id": "plate", "name": "แผ่นป้ายทะเบียน (DLT MA)", "bundled_master": True, "master": "",
        "layout": dict(DEFAULT_LAYOUT), "phases": copy.deepcopy(DEFAULT_PHASES),
        "skip_songkran": True, "skip_year_end": True,
        "file_pattern": DEFAULT_PATTERNS["file"], "folder_pattern": DEFAULT_PATTERNS["folder"],
        "zip_pattern": DEFAULT_PATTERNS["zip"], "headers": list(DEFAULT_HEADERS), "out": "",
    }


def blank_project(name="โครงการใหม่"):
    p = default_project()
    p.update(id=uuid.uuid4().hex[:8], name=name, bundled_master=False, master="")
    p["phases"] = {"PH1": {"weekday": 2, "fallback": [1, 4, 0], "equipment": []}}
    return p


def master_of(p):
    return p.get("master") or (str(default_master()) if p.get("bundled_master") else "")


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "project"


def validate(p):
    """คืนลิสต์ข้อความผิดพลาด (ว่าง = ใช้ได้)"""
    err = []
    if not p.get("name", "").strip():
        err.append("ต้องตั้งชื่อโครงการ")
    if not p.get("phases"):
        err.append("ต้องมีอย่างน้อย 1 Phase")
    for ph, cfg in p.get("phases", {}).items():
        if not cfg.get("equipment"):
            err.append("Phase %s ยังไม่มีรายการอุปกรณ์" % ph)
        if cfg.get("weekday") not in range(5):
            err.append("Phase %s: วันประจำสัปดาห์ต้องเป็นจันทร์-ศุกร์" % ph)
    fp, dp = p.get("file_pattern", ""), p.get("folder_pattern", "")
    if "{phase}" not in fp + dp:
        err.append("รูปแบบชื่อไฟล์/โฟลเดอร์ต้องมี {phase}")
    if "{n}" not in fp and "{mon}" not in fp:
        err.append("รูปแบบชื่อไฟล์ต้องมี {n} หรือ {mon} เพื่อไม่ให้ชื่อซ้ำ")
    if len(p.get("headers", [])) != 4:
        err.append("หัวคอลัมน์ต้องมี 4 ช่อง")
    return err


def options_for(p, year, out_dir):
    from .planner import Options
    return Options(year=year, master_path=master_of(p), out_dir=str(out_dir), phases=p["phases"],
                   skip_songkran=p.get("skip_songkran", True), skip_year_end=p.get("skip_year_end", True),
                   layout=p.get("layout"), file_pattern=p.get("file_pattern", DEFAULT_PATTERNS["file"]),
                   folder_pattern=p.get("folder_pattern", DEFAULT_PATTERNS["folder"]),
                   zip_pattern=p.get("zip_pattern", DEFAULT_PATTERNS["zip"]), headers=p.get("headers"),
                   project_name=p.get("name", ""))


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
        p.update(id=uuid.uuid4().hex[:8], name=p["name"] + " (สำเนา)", out="")
        if p.get("bundled_master"):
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
        p["master"] = master_of(p)
        Path(path).write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")

    def import_project(self, path):
        p = json.loads(Path(path).read_text(encoding="utf-8"))
        p["id"] = uuid.uuid4().hex[:8]
        p["bundled_master"] = False
        p.setdefault("layout", dict(DEFAULT_LAYOUT))
        errs = validate(p)
        if errs:
            raise ValueError("; ".join(errs))
        return p
