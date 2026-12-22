"""Tests use no key of yours, ask no AI, and write only into temporary folders."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY"):
    os.environ.pop(name, None)
os.environ["RESUME_TAILOR_API_KEY"] = "test"
