@echo off
setlocal
title EDITH setup
cd /d "%~dp0"

rem ---- Find Python (3.12 works best; 3.10 to 3.13 work, 3.14 is too new) ------
if exist ".venv\Scripts\python.exe" goto :havepython
set "PY="
for %%V in (3.12 3.11 3.13 3.10) do (
  if not defined PY (
    py -%%V -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) else 1)" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo  EDITH needs Python 3.10 to 3.13, and it wasn't found.
  echo  Python 3.14 is too new: the voice parts can't be installed on it yet.
  echo  1. Download Python 3.12 from https://www.python.org/downloads/
  echo  2. In the installer, tick "Add python.exe to PATH".
  echo  3. Double-click "Start EDITH.bat" again.
  echo.
  pause
  exit /b 1
)
:havepython

rem ---- First run: create a private Python environment for EDITH --------------
if not exist ".venv\installed-v2.1.txt" (
  echo.
  echo  Setting up EDITH. The first time takes a few minutes ^(about 300 MB of downloads^)...
  echo.
  if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 goto :venvfail
  )
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip
  echo  [1/4] Core...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pypdf==6.17.0 "keyring>=24,<27" psutil==7.2.2
  if errorlevel 1 goto :pipfail
  echo  [2/4] Voice ^(listening and speaking^)...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q faster-whisper==1.2.1 kokoro-onnx==0.6.1 sounddevice==0.5.6
  if errorlevel 1 echo        Voice didn't install. You can retry later in EDITH: Settings, Components.
  echo  [3/4] Desktop ^(tray icon, shortcut key, app window^)...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pystray==0.19.5 "pillow>=12,<14" pynput==1.8.2
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q "pywebview>=6,<7"
  if errorlevel 1 echo        The app window didn't install. EDITH will open in an Edge or Chrome window instead.
  echo  [4/4] Chrome control...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q playwright==1.63.0
  if errorlevel 1 echo        Chrome control didn't install. You can retry later in EDITH: Settings, Components.
  echo done> ".venv\installed-v2.1.txt"
)
if not exist ".venv\installed-hw.txt" (
  echo  Adding hardware support ^(Arduino over USB^)...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pyserial==3.5
  if not errorlevel 1 echo done> ".venv\installed-hw.txt"
)

rem ---- Check, then start EDITH without a console window ----------------------
".venv\Scripts\python.exe" edith.py --check >nul 2>"%TEMP%\edith-check.txt"
if errorlevel 1 (
  echo.
  echo  EDITH couldn't start. Details:
  type "%TEMP%\edith-check.txt"
  echo.
  echo  Try deleting the .venv folder and running this file again.
  pause
  exit /b 1
)
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" edith.py %*
) else (
  start "" ".venv\Scripts\python.exe" edith.py %*
)
exit /b 0

:venvfail
echo.
echo  Couldn't create EDITH's Python environment. Try running this file again,
echo  or reinstall Python 3.12 from https://www.python.org/downloads/
pause
exit /b 1

:pipfail
echo.
echo  Couldn't install EDITH's packages. Check your internet connection and run this file again.
rmdir /s /q .venv >nul 2>nul
pause
exit /b 1
