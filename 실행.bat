@echo off
rem ASCII only on purpose: cmd.exe misreads multi-byte (Korean) text in batch files.
cd /d "%~dp0"

call :findpy
if defined PYW goto run

echo ================================================
echo  First run: installing Python 3.12 (a few minutes)
echo ================================================
where winget >nul 2>nul && winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements --silent
call :findpy
if defined PYW goto run

echo winget failed - downloading the installer from python.org ...
set "PYSETUP=%TEMP%\python-3.12.10-amd64.exe"
curl -L --fail -o "%PYSETUP%" https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe
if exist "%PYSETUP%" "%PYSETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_tcltk=1 Include_pip=1
call :findpy
if defined PYW goto run

echo.
echo Python install failed. Please install Python 3.12 from
echo https://www.python.org/downloads/  and run this file again.
pause
exit /b 1

:run
rem ffmpeg, speech recognition and the model are checked and installed by the app window.
start "" "%PYW%" "%~dp0ShortsMaker.pyw"
exit /b 0

:findpy
set "PYW="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" (
  set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
  exit /b
)
if exist "%ProgramFiles%\Python312\pythonw.exe" (
  set "PYW=%ProgramFiles%\Python312\pythonw.exe"
  exit /b
)
for /f "delims=" %%i in ('py -3 -c "import sys,os,tkinter;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))" 2^>nul') do set "PYW=%%i"
exit /b
