@echo off
setlocal EnableDelayedExpansion

echo ========================================================
echo   Building DevioFetch Windows Installer (Setup.exe)
echo ========================================================
echo.

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" set "PY_EXE=.venv\Scripts\python.exe"
echo [INFO] Using Python: !PY_EXE!

"!PY_EXE!" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [INFO] PyInstaller is not installed. Installing now...
    "!PY_EXE!" -m pip install pyinstaller
    if errorlevel 1 (
        echo [ERROR] Failed to install PyInstaller.
        if /i not "%~1"=="--nopause" pause
        exit /b 1
    )
)

echo [1/3] Building fast --onedir bundle with PyInstaller...
"!PY_EXE!" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onedir ^
    --windowed ^
    --name "DevioFetch" ^
    --icon "app_icon.ico" ^
    --add-data "app_icon.ico;." ^
    --add-data "app_icon.png;." ^
    --collect-all customtkinter ^
    --collect-submodules yt_dlp ^
    --collect-data yt_dlp ^
    --hidden-import yt_dlp ^
    --hidden-import requests ^
    --hidden-import PIL._tkinter_finder ^
    --hidden-import views.models ^
    --hidden-import views.downloader_view ^
    --hidden-import views.queue_view ^
    --hidden-import views.history_view ^
    --hidden-import views.settings_view ^
    main.py

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

echo.
echo [2/3] Checking FFmpeg to bundle inside installer (optional)...
set "FFMPEG_EXE="
for /f "delims=" %%F in ('where ffmpeg 2^>nul') do (
    if not defined FFMPEG_EXE set "FFMPEG_EXE=%%F"
)

if defined FFMPEG_EXE (
    echo [INFO] Bundling FFmpeg from: !FFMPEG_EXE!
    if not exist "dist\DevioFetch\bin" mkdir "dist\DevioFetch\bin"
    copy /Y "!FFMPEG_EXE!" "dist\DevioFetch\bin\ffmpeg.exe" >nul
    for %%D in ("!FFMPEG_EXE!") do set "FFMPEG_DIR=%%~dpD"
    if exist "!FFMPEG_DIR!ffprobe.exe" (
        copy /Y "!FFMPEG_DIR!ffprobe.exe" "dist\DevioFetch\bin\ffprobe.exe" >nul
    )
) else (
    echo [WARN] FFmpeg not found on PATH. Installer will build without bundled FFmpeg.
)

echo.
echo [3/3] Compiling Windows Installer with Inno Setup...
set "ISCC_EXE="
for /f "delims=" %%I in ('where ISCC 2^>nul') do (
    if not defined ISCC_EXE set "ISCC_EXE=%%I"
)
if not defined ISCC_EXE if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" (
    set "ISCC_EXE=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
)
if not defined ISCC_EXE if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" (
    set "ISCC_EXE=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)

if not defined ISCC_EXE (
    echo.
    echo [WARN] Inno Setup 6 ISCC.exe was not found.
    echo        Install it with:  winget install JRSoftware.InnoSetup
    echo        Then re-run build_installer.bat to produce dist\DevioFetch_Setup.exe
    echo        Your --onedir app is already ready in dist\DevioFetch\DevioFetch.exe
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

"!ISCC_EXE!" "installer.iss"
if errorlevel 1 (
    echo [ERROR] Inno Setup compilation failed.
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

echo.
echo ========================================================
echo   Installer Build Complete!
echo   Output: dist\DevioFetch_Setup.exe
echo   Upload dist\DevioFetch_Setup.exe and dist\DevioFetch_Portable.exe
echo   to GitHub Releases!
echo ========================================================
if /i not "%~1"=="--nopause" pause
