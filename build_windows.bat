@echo off
chcp 65001 >nul
REM build PMPlan.exe บนเครื่องตัวเอง (ไม่ต้องรอ GitHub)  ต้องมี Python 3.12 ติดตั้งไว้
REM ถ้าอยากให้ OCR ใช้ได้ในตัว exe ให้วาง tesseract.exe + dll + tessdata\ (eng, tha) ไว้ที่ vendor\tesseract ก่อน
python -m pip install -r requirements-dev.txt || exit /b 1
python -m pytest -q || exit /b 1
pyinstaller --noconfirm --clean PMPlan.spec || exit /b 1
REM โฟลเดอร์พกพา: exe + PMPlanData (ข้อมูลอยู่กับ exe)
if exist dist\PMPlan-portable rmdir /s /q dist\PMPlan-portable
mkdir dist\PMPlan-portable\PMPlanData
copy /y dist\PMPlan.exe dist\PMPlan-portable\ >nul
copy /y portable_readme.txt dist\PMPlan-portable\README.txt >nul
powershell -NoProfile -Command "Compress-Archive -Path dist\PMPlan-portable -DestinationPath dist\PMPlan-portable.zip -Force"
echo.
echo เสร็จแล้ว:
echo   dist\PMPlan.exe              (ไฟล์เดียว เก็บข้อมูลที่ %%APPDATA%%\PM Plan)
echo   dist\PMPlan-portable.zip     (พกพา เก็บข้อมูลไว้ข้าง exe)
pause
