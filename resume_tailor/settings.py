"""What is set on the page (Settings): the Claude key, the model, the résumé folder. Kept on this computer in
config/resume_tailor.json beside the program — never in Git, readable by you only, and the key never leaves it except to
Claude: no page, log or report shows more of it than its last four characters.

Where the key comes from, first found: RESUME_TAILOR_API_KEY ("" = none: the tests) · the one saved on the page ·
[anthropic] api_key of config/secrets.toml · what this computer is signed in with (ANTHROPIC_API_KEY, `ant auth login`)."""
from __future__ import annotations

import json
import os
import threading
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_lock = threading.Lock()

MODEL = "claude-opus-5-6"
EFFORT = "medium"
# the choice on the page: id, name, what one résumé with its audit costs (an estimate from the length of the texts), a word on it
MODELS = [
    {"id": "claude-opus-5-6", "name": "Claude Opus 5.6", "about": "about $0.40", "note": "Best judgement"},
    {"id": "claude-sonnet-5-6", "name": "Claude Sonnet 5.6", "about": "about $0.20", "note": "Faster, half the price"},
    {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5", "about": "about $0.01", "note": "Cheapest, simpler judgement"},
]


def _env(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or default)


def settings_file() -> Path:
    return _env("RESUME_TAILOR_SETTINGS", ROOT / "config" / "resume_tailor.json")


def secrets_file() -> Path:
    return _env("RESUME_TAILOR_SECRETS", ROOT / "config" / "secrets.toml")


def out_folder() -> Path:
    return _env("RESUME_TAILOR_OUT", ROOT / "tailored_resumes")


def load() -> dict:
    try:
        got = json.loads(settings_file().read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**changes) -> None:
    """Changes some of the settings ("" = back to the default); written whole or not at all."""
    path = settings_file()
    with _lock:
        now = {**load(), **changes}
        now = {k: v for k, v in now.items() if v not in ("", None)}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)          # (you only, from its first byte)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(now, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def key_of_secrets(path: Path | None = None) -> str:
    """[anthropic] api_key of a secrets.toml ("" when there is none) — nothing else of that file is kept."""
    try:
        with open(path or secrets_file(), "rb") as fh:
            key = str((tomllib.load(fh).get("anthropic") or {}).get("api_key") or "").strip()
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return "" if key.startswith("PASTE_") else key


def api_key() -> str:
    env = os.environ.get("RESUME_TAILOR_API_KEY")
    if env is not None:
        return env
    return str(load().get("api_key") or "") or key_of_secrets()


def signed_in() -> bool:
    """Is there any Claude credential on this computer? (nothing is sent)"""
    if api_key():
        return True
    if os.environ.get("RESUME_TAILOR_API_KEY") is not None:
        return False
    try:
        import anthropic
        c = anthropic.Anthropic()
        return bool(c.api_key or c.auth_token or getattr(c, "credentials", None))
    except Exception:
        return False


def model() -> str:
    return str(load().get("model") or MODEL)


def storage() -> Path:
    """The résumé folder of the page: the one saved in Settings, else resumes/ beside the program."""
    return Path(load().get("storage") or _env("RESUME_TAILOR_STORAGE", ROOT / "resumes"))


def tail(key: str) -> str:
    """What may be shown of a key: its last four characters."""
    return key[-4:] if len(key) >= 12 else ""
