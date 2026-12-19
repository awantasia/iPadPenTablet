@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=python"
if exist "C:\Users\pc\AppData\Local\Python\pythoncore-3.14-64\python.exe" (
    set "PYTHON_EXE=C:\Users\pc\AppData\Local\Python\pythoncore-3.14-64\python.exe"
)

echo [1/2] iPadPenHost.exe derleniyor (PyInstaller)...
"%PYTHON_EXE%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --name iPadPenHost ^
    --distpath "..\dist" ^
    --workpath "build\windows" ^
    --specpath "build" ^
    --hidden-import zeroconf ^
    --hidden-import zeroconf._utils.ipaddress ^
    --hidden-import zeroconf._handlers.answers ^
    --hidden-import backends.windows_ink ^
    --hidden-import backends.macos_tablet ^
    --hidden-import backends.base ^
    main.py

if errorlevel 1 (
    echo HATA: Derleme basarisiz oldu.
    exit /b 1
)

echo [2/2] Tamamlandi: ..\dist\iPadPenHost.exe
endlocal
