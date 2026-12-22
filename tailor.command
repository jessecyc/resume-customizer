#!/bin/bash
# ======================================================================
#  Resume Tailor - double-click to open it: http://127.0.0.1:8770
#  This file and the folder resume_tailor are all it needs (copy both
#  anywhere). The first start sets it up: Python packages in .venv.
#  Close this window to stop it.
# ======================================================================
cd "$(dirname "$0")" || exit 1
pause() { echo; read -r -p "Press Enter to close this window." _; }
# (the official package index only, whatever this Mac's own pip settings say)
export PIP_CONFIG_FILE=/dev/null
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL PIP_FIND_LINKS PIP_NO_INDEX
PIPOPTS=(--index-url https://pypi.org/simple --disable-pip-version-check)
if [ ! -x ".venv/bin/python" ]; then
  echo "First start: setting up the Resume Tailor, a minute or two..."
  PY=""
  for c in python3.13 python3.12 python3.11 \
           /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
           /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
           /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
    if command -v "$c" >/dev/null 2>&1 && \
       "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      PY="$c"
      break
    fi
  done
  if [ -z "$PY" ]; then
    echo "Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/macos/ and try again."
    pause
    exit 1
  fi
  "$PY" -m venv .venv || { echo "Creating .venv failed - see above."; pause; exit 1; }
fi
if ! .venv/bin/python -c "import anthropic, fastapi, pdfplumber, pypdf, reportlab, uvicorn" >/dev/null 2>&1; then
  echo "Installing its packages..."
  .venv/bin/python -m pip install -r resume_tailor/requirements.txt "${PIPOPTS[@]}" -q || {
    echo "Installing the packages failed - check your internet connection and try again."; pause; exit 1; }
fi
.venv/bin/python -m resume_tailor
pause
