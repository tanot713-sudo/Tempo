import re
import string

import pytest

from tempo import config, i18n
from tempo.editor import parse_days


def fields(s):
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def test_every_key_translated_with_same_placeholders():
    th, en = i18n.S["th"], i18n.S["en"]
    assert set(th) == set(en)
    for k in th:
        assert fields(th[k]) == fields(en[k]), k


def test_english_has_no_thai():
    thai = re.compile("[\u0e00-\u0e7f]")
    assert [k for k, v in i18n.S["en"].items() if thai.search(v)] == []


def test_t_formats_and_keeps_literal_patterns():
    i18n.set_lang("en")
    try:
        assert i18n.t("year_whole", y=2027) == "All of 2027" and i18n.month_name(5) == "May"
        assert "{year}" in i18n.t("v_patterns")          # ตัวอย่างรูปแบบในข้อความต้องไม่หาย
        assert i18n.weekday(2) == "Wednesday" and i18n.month_short(7) == "Jul"
    finally:
        i18n.set_lang("th")
    assert i18n.t("year_whole", y=2027) == "ทั้งปี 2027"
    assert i18n.t("no_such_key") == "no_such_key"


def test_parse_days_accepts_thai_and_english():
    assert parse_days("อังคาร, ศุกร์, จันทร์") == [1, 4, 0]
    assert parse_days("Tue, Friday, mon") == [1, 4, 0]
    with pytest.raises(ValueError):
        parse_days("Saturday")


def test_portable_dir_next_to_app(tmp_path, monkeypatch):
    monkeypatch.delenv("TEMPO_DATA", raising=False)
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    assert config.portable_dir() is None
    (tmp_path / config.PORTABLE_DIR).mkdir()
    assert config.portable_dir() == tmp_path / config.PORTABLE_DIR
    assert config.settings_dir() == tmp_path / config.PORTABLE_DIR
    assert config.default_out_root() == tmp_path / config.PORTABLE_DIR / "output"


def test_old_tempo_settings_are_copied(tmp_path, monkeypatch):
    monkeypatch.delenv("TEMPO_DATA", raising=False)
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path / "app")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))     # Linux/macOS
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))             # Windows
    old = tmp_path / "cfg" / "Tempo"
    old.mkdir(parents=True)
    (old / "projects.json").write_text("{}", encoding="utf-8")
    d = config.settings_dir()
    assert d.name == "PM Plan" and (d / "projects.json").exists()
