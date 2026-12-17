@echo off
setlocal

echo ========================================================
echo   Building DevioFetch Portable Edition (Single .exe)
echo ========================================================
echo.

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" set "PY_EXE=.venv\Scripts\python.exe"
echo [INFO] Using Python: %PY_EXE%

"%PY_EXE%" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [INFO] PyInstaller is not installed. Installing now...
    "%PY_EXE%" -m pip install pyinstaller
    if errorlevel 1 (
        echo [ERROR] Failed to install PyInstaller.
        if /i not "%~1"=="--nopause" pause
        exit /b 1
    )
)

"%PY_EXE%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "DevioFetch_Portable" ^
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
    echo.
    echo [ERROR] Portable build failed. Check the messages above.
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

echo.
echo ========================================================
echo   Build Complete!
echo   Output: dist\DevioFetch_Portable.exe
echo   Upload this file to GitHub Releases for Portable users.
echo ========================================================
if /i not "%~1"=="--nopause" pause
