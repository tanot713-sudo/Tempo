@echo off
REM build exe บนเครื่องตัวเอง (ไม่ต้องรอ GitHub)  ต้องมี Python 3.12 ติดตั้งไว้
REM ถ้าอยากให้ OCR ใช้ได้ในตัว exe ให้วาง tesseract.exe + dll + tessdata\ (eng, tha) ไว้ที่ vendor\tesseract ก่อน
python -m pip install -r requirements-dev.txt
python -m pytest -q || exit /b 1
pyinstaller --noconfirm --clean Tempo.spec
echo.
echo เสร็จแล้ว: dist\Tempo.exe
pause
