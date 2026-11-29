@echo off
rem ASCII only on purpose (cmd.exe misreads Korean text in batch files)
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" shorts_maker.py
) else (
  py -3 shorts_maker.py
)
pause
