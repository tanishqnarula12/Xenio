@echo off
rem XENIO from the terminal, on Windows. The same words as bin/xenio: `xenio` opens it, `xenio code ...` is XENIO Code, setup, health, chat, voice and
rem update are short words for the usual things; anything else goes to XENIO itself (python -m app.main).
setlocal
for %%I in ("%~dp0..") do set "HERE=%%~fI"
set "PY=%HERE%\.venv\Scripts\python.exe"
if /i "%~1"=="update" goto update
if not exist "%PY%" (
  echo xenio: XENIO's Python is not at "%PY%" ^(run "%HERE%\install.ps1" first^) 1>&2
  exit /b 1
)
if defined PYTHONPATH (set "PYTHONPATH=%HERE%;%PYTHONPATH%") else set "PYTHONPATH=%HERE%"
set "PYTHONUTF8=1"
if /i "%~1"=="help" goto help
"%PY%" -P "%HERE%\bin\words.py" %*
exit /b %ERRORLEVEL%

:update
rem on one line: the update replaces this very file, and cmd reads a file while it runs it
powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%\install.ps1" -Upgrade & exit /b

:help
echo xenio            open XENIO
echo xenio setup      set it up, or change its key
echo xenio health     check every part
echo xenio code       XENIO Code, in the folder you are in
echo xenio chat       chat in this terminal          xenio voice   talk in this terminal
echo xenio update     get the newest XENIO
exit /b 0
