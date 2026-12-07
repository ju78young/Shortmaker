@echo off
rem ============================================================
rem  Shorts Maker v2 - build ShortsMaker.exe with PyInstaller
rem
rem  Double-click this file.
rem  Python 3.12 is found automatically. When it is missing, this
rem  script installs it (winget first, then the official installer
rem  from python.org) and then continues the build in one go.
rem
rem  Output: dist\ShortsMaker\ShortsMaker.exe  (folder build)
rem          + fonts, presets, settings, license_config.json,
rem            THIRD_PARTY_LICENSES.txt, sponsor QR image
rem ============================================================
rem ASCII only on purpose: cmd.exe misreads multi-byte (Korean)
rem text in batch files. All Korean names are handled by the
rem spec file and by the program itself.
setlocal enabledelayedexpansion
cd /d "%~dp0"

call :findpy
if defined PY goto havepy

echo ================================================================
echo  Python was not found on this PC
echo  Installing Python 3.12 automatically (a few minutes)
echo ================================================================
call :installpy
if not defined PY goto nopython

:havepy
echo ================================================================
echo  Building ShortsMaker.exe
echo  Python: %PY%
"%PY%" --version
echo ================================================================
echo.
echo [1/4] Updating pip and installing PyInstaller + runtime libraries
"%PY%" -m pip install --upgrade --disable-pip-version-check pip setuptools wheel
"%PY%" -m pip install --upgrade --disable-pip-version-check ^
  pyinstaller faster-whisper numpy ^
  google-api-python-client google-auth-oauthlib google-auth-httplib2
if errorlevel 1 (
  echo.
  echo [ERROR] pip install failed. Check the internet connection and try again.
  echo         If a proxy or firewall blocks pip, run:
  echo           "%PY%" -m pip install pyinstaller faster-whisper numpy
  pause
  exit /b 1
)

echo.
echo [2/4] Checking tkinter (PyInstaller needs it)
"%PY%" -c "import tkinter" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] This Python has no tkinter, so the window cannot be built.
  echo         Install Python 3.12 from python.org with "tcl/tk" ticked.
  pause
  exit /b 1
)

echo.
echo [3/4] Building (this can take 5-15 minutes)...
"%PY%" -m PyInstaller --noconfirm --clean ShortsMaker.spec
if errorlevel 1 (
  echo.
  echo [ERROR] PyInstaller failed. The log above shows the reason.
  pause
  exit /b 1
)

echo.
echo [4/4] Checking the result...
if not exist "dist\ShortsMaker\ShortsMaker.exe" (
  echo [ERROR] dist\ShortsMaker\ShortsMaker.exe was not created.
  pause
  exit /b 1
)

echo.
echo Checking runtime files (fonts, config, sponsor QR, notices)...
"%PY%" build_check.py "dist\ShortsMaker"
if errorlevel 2 (
  echo.
  echo [ERROR] Key or token files are inside dist\ShortsMaker ^(see the list above^).
  echo         Those go with the zip, so the zip was NOT made.
  echo         Delete them from dist\ShortsMaker and run this build again.
  pause
  exit /b 2
)
if errorlevel 1 (
  echo [WARN] Some files are missing in the dist folder - see the list above.
)

rem Make it easy to hand out: one zip of the finished folder.
where tar >nul 2>nul
if not errorlevel 1 (
  if exist "shorts-maker-v2.zip" del /q "shorts-maker-v2.zip"
  tar -a -c -f "shorts-maker-v2.zip" -C "dist" "ShortsMaker"
  if exist "shorts-maker-v2.zip" echo Zip ready: %CD%\shorts-maker-v2.zip
)

echo.
echo ================================================================
echo  Done.
echo    Folder : %CD%\dist\ShortsMaker\
echo    EXE    : dist\ShortsMaker\ShortsMaker.exe
echo.
echo  Before you hand it out:
echo    - run dist\ShortsMaker\ShortsMaker.exe once and check it opens
echo    - keep closed the folder 'seller_only' - it is not for buyers
echo      (this build never copies it)
echo ================================================================
start "" "%CD%\dist\ShortsMaker"
pause
exit /b 0


rem ------------------------------------------------------------
rem  Finding Python
rem   1) PYTHON_EXE environment variable (set it to force one)
rem   2) usual install folders (3.12 first, then other 3.x)
rem   3) python.exe / python3.exe on PATH
rem   4) the py launcher
rem   5) any Python3* folder under LOCALAPPDATA / Program Files
rem  A candidate is accepted only when it runs AND has tkinter,
rem  so the Microsoft Store stub and embeddable builds are skipped.
rem ------------------------------------------------------------
:findpy
set "PY="
if defined PYTHON_EXE call :try "%PYTHON_EXE%"
if defined PY goto :eof
for %%v in (312 313 311 314 310) do (
  call :try "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
  if defined PY goto :eof
  call :try "%ProgramFiles%\Python%%v\python.exe"
  if defined PY goto :eof
)
for /f "delims=" %%i in ('where python.exe 2^>nul') do (
  call :try "%%~i"
  if defined PY goto :eof
)
for /f "delims=" %%i in ('where python3.exe 2^>nul') do (
  call :try "%%~i"
  if defined PY goto :eof
)
for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do (
  call :try "%%~i"
  if defined PY goto :eof
)
for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  call :try "%%~fd\python.exe"
  if defined PY goto :eof
)
for /d %%d in ("%ProgramFiles%\Python3*") do (
  call :try "%%~fd\python.exe"
  if defined PY goto :eof
)
exit /b

:try
if defined PY exit /b
if not exist "%~1" exit /b
"%~1" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if errorlevel 1 exit /b
"%~1" -c "import tkinter" >nul 2>nul
if errorlevel 1 (
  echo [WARN] Python without tkinter skipped: %~1
  exit /b
)
set "PY=%~1"
set "PYW=%~dp1pythonw.exe"
exit /b


rem ------------------------------------------------------------
rem  Installing Python when nothing usable was found
rem ------------------------------------------------------------
:installpy
where winget >nul 2>nul
if not errorlevel 1 (
  echo  - winget: Python.Python.3.12 (user scope)
  winget install -e --id Python.Python.3.12 --scope user ^
    --accept-source-agreements --accept-package-agreements --silent
  call :findpy
  if defined PY exit /b
  echo  - winget did not provide Python, trying python.org
)

set "PYSETUP=%TEMP%\python-3.12.10-amd64.exe"
call :download "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" "%PYSETUP%"
if exist "%PYSETUP%" goto setup_install
set "PYSETUP=%TEMP%\python-3.12.8-amd64.exe"
call :download "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe" "%PYSETUP%"
if exist "%PYSETUP%" goto setup_install
echo  - the installer could not be downloaded (check the internet connection)
goto after_setup

:setup_install
echo  - installing quietly (a few minutes): %PYSETUP%
start /wait "" "%PYSETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_tcltk=1 Include_pip=1 Include_test=0

:after_setup
call :findpy
if defined PY exit /b
rem Just installed: PATH is not refreshed in this window, so look again.
for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do call :try "%%~fd\python.exe"
for /d %%d in ("%ProgramFiles%\Python3*") do call :try "%%~fd\python.exe"
call :try "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
exit /b

:download
rem %1 = url, %2 = target file
if exist "%~2" del /q "%~2"
where curl >nul 2>nul
if not errorlevel 1 (
  curl -L --fail --silent --show-error -o "%~2" "%~1"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "try{Invoke-WebRequest -UseBasicParsing -Uri '%~1' -OutFile '%~2'}catch{exit 1}"
exit /b


:nopython
echo.
echo [ERROR] Python could not be installed automatically.
echo.
echo  1) Open https://www.python.org/downloads/windows/
echo  2) Download "Windows installer (64-bit)" for Python 3.12
echo  3) Run it and tick "Add python.exe to PATH" and "tcl/tk"
echo  4) Run this build_exe.bat again
echo.
echo  Or install from a terminal:  winget install -e --id Python.Python.3.12
echo.
pause
exit /b 1
