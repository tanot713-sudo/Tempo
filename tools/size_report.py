"""สรุปขนาดของสิ่งที่ถูกรวมเข้า exe แยกตามกลุ่ม แล้วพิมพ์เป็น annotation ของ GitHub Actions

python tools/size_report.py build/PMPlan dist/PMPlan.exe
"""
import ast
import sys
from collections import Counter
from pathlib import Path


def groups(build_dir):
    toc = Path(build_dir) / "PKG-00.toc"
    entries = ast.literal_eval(toc.read_text(encoding="utf-8"))
    size = Counter()
    items = max((x for x in entries if isinstance(x, list)), key=len) if isinstance(entries, tuple) else entries
    for item in items:
        if not (isinstance(item, tuple) and len(item) >= 3):
            continue
        dest, src = item[0], item[1]
        try:
            n = Path(src).stat().st_size
        except (OSError, TypeError):
            continue
        parts = dest.replace("\\", "/").split("/")
        key = parts[0] if len(parts) > 1 else (dest if n > 2 ** 20 else "(other files)")
        size[key] += n
    return size


def main(build_dir, exe):
    size = groups(build_dir)
    total = sum(size.values())
    top = ", ".join("%s %.1f" % (k, v / 2 ** 20) for k, v in size.most_common(14))
    print("::notice title=bundle (MB, before compression)::total %.1f: %s" % (total / 2 ** 20, top))
    print("::notice title=PMPlan.exe::%.1f MB" % (Path(exe).stat().st_size / 2 ** 20))


if __name__ == "__main__":
    main(*sys.argv[1:3])
