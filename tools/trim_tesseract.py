"""ลบ DLL ที่ tesseract.exe ไม่ได้ใช้ออกจากโฟลเดอร์ (ชุดติดตั้งของ Windows ใส่ DLL ของเครื่องมือฝึกโมเดลมาด้วย)

python tools/trim_tesseract.py vendor/tesseract
ไล่ตาม import table ของ tesseract.exe ทีละชั้น เก็บเฉพาะ DLL ในโฟลเดอร์ที่ถูกเรียกใช้จริง ที่เหลือลบทิ้ง
"""
import sys
from pathlib import Path

import pefile


def imports_of(path):
    pe = pefile.PE(str(path), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                           pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
    names = set()
    for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
        for entry in getattr(pe, attr, []):
            names.add(entry.dll.decode("ascii", "ignore").lower())
    pe.close()
    return names


def needed(folder, exe="tesseract.exe"):
    local = {p.name.lower(): p for p in folder.glob("*.dll")}
    keep, todo = set(), [folder / exe]
    while todo:
        for name in imports_of(todo.pop()):
            if name in local and name not in keep:
                keep.add(name)
                todo.append(local[name])
    return keep, local


def main(folder):
    folder = Path(folder)
    keep, local = needed(folder)
    mb = lambda ps: sum(p.stat().st_size for p in ps) / 2 ** 20
    drop = [p for n, p in local.items() if n not in keep]
    print("::notice title=tesseract dlls::keep %d (%.1f MB), drop %d (%.1f MB)"
          % (len(keep), mb(local[n] for n in keep), len(drop), mb(drop)))
    for p in drop:
        p.unlink()


if __name__ == "__main__":
    main(sys.argv[1])
