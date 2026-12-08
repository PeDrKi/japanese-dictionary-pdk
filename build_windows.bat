@echo off
setlocal
rem ============================================================
rem  build_windows.bat - dong goi app thanh phan mem Windows (.exe)
rem  Chay tren Windows co cai Python 3.10+ (tick "Add Python to PATH").
rem  Ket qua:
rem    dist\JapaneseDictionary\JapaneseDictionary.exe   (chay thang, khong can cai Python)
rem    dist\JapaneseDictionary-portable.zip             (ban mang di, co portable.txt)
rem    dist\JapaneseDictionary-Setup-3.92.exe           (bo cai, neu may co Inno Setup 6)
rem ============================================================
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found in PATH. Install Python 3.10+ from python.org and tick "Add Python to PATH".
  pause & exit /b 1
)

if not exist .venv-build\Scripts\python.exe (
  echo Creating build environment ...
  python -m venv .venv-build
  if errorlevel 1 goto :fail
)
call .venv-build\Scripts\activate.bat
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

echo.
echo ===== Running tests =====
python -m pytest -q
if errorlevel 1 (
  echo [WARNING] Some tests failed. The build continues - check the output above.
)

echo.
echo ===== Building exe =====
if exist build rmdir /s /q build
if exist dist\JapaneseDictionary rmdir /s /q dist\JapaneseDictionary
pyinstaller packaging\JapaneseDictionary.spec --noconfirm --distpath dist --workpath build
if errorlevel 1 goto :fail
if not exist dist\JapaneseDictionary\JapaneseDictionary.exe goto :fail

echo.
echo ===== Portable zip =====
rem the zip contains an extra empty portable.txt (data stays next to the exe); the installed copy does not have it
if exist dist\portable-tmp rmdir /s /q dist\portable-tmp
mkdir dist\portable-tmp
xcopy /e /i /q dist\JapaneseDictionary dist\portable-tmp\JapaneseDictionary >nul
type nul > dist\portable-tmp\JapaneseDictionary\portable.txt
if exist dist\JapaneseDictionary-portable.zip del /q dist\JapaneseDictionary-portable.zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\portable-tmp\JapaneseDictionary' -DestinationPath 'dist\JapaneseDictionary-portable.zip'"
rmdir /s /q dist\portable-tmp

echo.
echo ===== Installer (optional) =====
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if defined ISCC (
  "%ISCC%" packaging\installer.iss
  if errorlevel 1 goto :fail
) else (
  echo Inno Setup 6 not found - skipped. Install it from jrsoftware.org to also get a Setup .exe.
)

echo.
echo [OK] Done. See the dist folder.
explorer dist
pause
exit /b 0

:fail
echo.
echo [ERROR] Build failed. Read the message above.
pause
exit /b 1
