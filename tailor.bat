@echo off
setlocal EnableExtensions
REM ======================================================================
REM  Resume Tailor - double-click to open it: http://127.0.0.1:8770
REM  This file and the folder resume_tailor are all it needs (copy both
REM  anywhere). The first start sets it up: Python packages in .venv.
REM  Close this window to stop it.
REM ======================================================================
cd /d "%~dp0"
title Resume Tailor
REM (the official package index only, whatever this PC's own pip settings say)
set "PIP_CONFIG_FILE=nul"
set "PIP_INDEX_URL="
set "PIP_EXTRA_INDEX_URL="
set "PIP_FIND_LINKS="
set "PIP_NO_INDEX="
set "PIPOPTS=--index-url https://pypi.org/simple --disable-pip-version-check"
if not exist ".venv\Scripts\python.exe" (
  echo  First start: setting up the Resume Tailor, a minute or two...
  set "PY="
  call :findpy
)
if not exist ".venv\Scripts\python.exe" (
  if not defined PY goto :nopython
  %PY% -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -c "import anthropic, fastapi, pdfplumber, pypdf, reportlab, uvicorn" >nul 2>&1 || (
  echo  Installing its packages...
  ".venv\Scripts\python.exe" -m pip install -r resume_tailor\requirements.txt %PIPOPTS% -q || goto :fail
)
".venv\Scripts\python.exe" -m resume_tailor
pause
exit /b 0

:findpy
for %%V in (3.13 3.12 3.11 3.14) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
exit /b 0

:nopython
echo  Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ (tick "Add python.exe to
echo  PATH"), then double-click tailor.bat again.
pause
exit /b 1

:fail
echo  The Resume Tailor could not be set up - see the message above. Check your internet connection and try again.
pause
exit /b 1
