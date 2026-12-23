"""The Résumé Tailor as a web app, on this computer only: Make (paste a job, get the résumé), Made before, Settings (the
Claude key, the model, the résumé folder). One résumé is made at a time; the rest wait.

It runs in two places with the same code and the same settings: on its own (serve(): http://127.0.0.1:8770), and inside
another local app that mounts make_app() under a path of its own — so every address of the page is relative. The page is
web/tailor.js + web/tailor.css: web/page.html shows them alone, a host app can show them as a tab of its own page."""
from __future__ import annotations

import logging
import queue
import re
import socket
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from . import analyst, audit, settings
from .engine import Job, revise, storage_state, tailor
from .errors import NotApproved, TailorError, Unreadable

log = logging.getLogger("resume_tailor.app")
WEB = Path(__file__).resolve().parent / "web"
PAGE = {"page.html": "text/html", "tailor.js": "text/javascript", "tailor.css": "text/css"}
HOSTS = {"127.0.0.1", "localhost", "[::1]"}


class Tasks:
    """The résumés being made: one worker, first come first served."""

    def __init__(self, out: Path, key):
        self.out, self.key, self.tasks, self.jobs, self._thread = out, key, {}, queue.Queue(), None

    def add(self, work, storage: str) -> str:
        """work: a Job to tailor to, or {"file", "said", "always"}: what you said about a kept résumé"""
        tid = uuid.uuid4().hex[:12]
        self.tasks[tid] = {"steps": ["Waiting for the résumé before it"] if not self.jobs.empty() else [], "done": False,
                           "error": "", "folder": "", "answers": [], "changed": True}
        self.jobs.put((tid, work, storage))
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, daemon=True, name="resume-tailor")
            self._thread.start()
        return tid

    def _work(self) -> None:
        while True:
            tid, work, storage = self.jobs.get()
            t = self.tasks[tid]
            try:
                with_ = dict(api_key=self.key(), model=settings.model(), say=t["steps"].append)
                if isinstance(work, Job):
                    r = tailor(work, storage, self.out, **with_)
                else:
                    v = revise(work["file"], work["said"], storage, self.out, always=work["always"], **with_)
                    r, t["answers"], t["changed"] = v.result, v.answers, v.changed
                t["folder"] = r.folder.name if r else ""
            except NotApproved as e:
                t["error"], t["folder"] = str(e), e.folder.name if e.folder else ""
            except (TailorError, OSError) as e:
                t["error"] = str(e)
            except Exception as e:                       # (a fault of the program: said, never a page that waits forever)
                log.exception("tailoring")
                t["error"] = f"The program stopped with an error ({type(e).__name__}: {e})"
            t["done"] = True


def make_app(out: Path | None = None, storage: Path | None = None, key=None, on_key=None, home: tuple[str, str] | None = None,
             note: str = ""):
    """out: where the résumés are kept · storage: the résumé folder shown first (else the one of Settings) · key(): the
    Claude key to use · on_key(key): told of a key saved here ("" = removed), may answer with a sentence for the page · home: the name and
    the address of the app this one lives in (a link back) · note: a sentence under the résumé folder in Settings"""
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, JSONResponse
    out, get_key = Path(out or settings.out_folder()), key or settings.api_key
    tasks = Tasks(out, get_key)
    app = FastAPI(title="Résumé Tailor", docs_url=None, redoc_url=None, openapi_url=None)

    def folder() -> Path:
        return Path(settings.load().get("storage") or storage or settings.storage())

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        # another website open in the browser can neither read this page (its host name) nor send it work (the header)
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in HOSTS or (request.method != "GET" and request.headers.get("x-resume-tailor") != "1"):
            return JSONResponse({"error": "Not allowed"}, status_code=403)
        answer = await call_next(request)
        answer.headers["X-Frame-Options"] = "SAMEORIGIN"          # (the page shows the résumé in a frame of its own)
        answer.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        return answer

    @app.exception_handler(Unreadable)
    def held(request: Request, e: Unreadable):
        return JSONResponse({"error": f"{e} — try again in a moment"}, status_code=503)

    @app.get("/")
    @app.get("/{name}")
    def page(name: str = "page.html"):
        if name not in PAGE:
            return JSONResponse({"error": "not found"}, status_code=404)
        # (asked for again at every load: never an old page after an update)
        return FileResponse(WEB / name, media_type=PAGE[name], headers={"Cache-Control": "no-cache"})

    @app.get("/api/state")
    def state():
        counts = audit.current(out)
        made = [{k: r.get(k) for k in ("company", "title", "made_at", "approved", "problem", "file", "dollars",
                                       "closest_resume", "after", "answers", "said", "full")}
                | {"folder": Path(r["folder"]).name, "family": r.get("family") or r.get("tag"), "can_change": bool(r.get("analysis")),
                   "current": Path(r["folder"]).name in counts or not r.get("family"),
                   "checks": len(r.get("checks") or []),
                   "passed": sum(bool(c.get("ok")) for c in r.get("checks") or [])}
                for r in audit.records(out)]
        saved = str(settings.load().get("api_key") or "")
        return {"key": bool(get_key()) or settings.signed_in(), "key_saved": bool(saved),
                "key_end": settings.tail(saved), "model": settings.model(), "models": settings.MODELS,
                "storage": str(folder()), "out": str(out), "home": {"name": home[0], "url": home[1]} if home else None, "note": note, "made": made,
                "wishes": [w["text"] for w in audit.wishes(out)]}

    @app.post("/api/key")
    def save_key(body: dict):
        """The Claude key typed into Settings: checked for free, saved on this computer, never sent back to the page."""
        new = str(body.get("key") or "").strip()
        if not new:
            settings.save(api_key="")
            shared = on_key("") if on_key else ""              # (first there: get_key() could bring it back)
            return {"key": bool(get_key()), "message": " ".join(x for x in ("Removed from this computer.", shared) if x)}
        if len(new) < 20 or any(c.isspace() for c in new):
            return JSONResponse({"error": "That is not a Claude API key — it starts with sk-ant-"}, status_code=400)
        ok, why = analyst.try_key(new, settings.model())
        if ok is False:
            return JSONResponse({"error": f"{why}. Nothing was saved."}, status_code=400)
        settings.save(api_key=new)
        shared = on_key(new) if on_key else ""
        said = "Saved. The key works." if ok else f"Saved, but not checked: {why}."
        return {"key": True, "message": " ".join(x for x in (said, shared) if x)}

    @app.post("/api/settings")
    def save_settings(body: dict):
        changes = {}
        if "model" in body:
            if body["model"] not in {m["id"] for m in settings.MODELS}:
                return JSONResponse({"error": "Unknown model"}, status_code=400)
            changes["model"] = "" if body["model"] == settings.MODEL else body["model"]
        if "storage" in body:
            path = str(body["storage"] or "").strip()
            if path and not Path(path).expanduser().is_dir():
                return JSONResponse({"error": f"This folder does not exist: {path}"}, status_code=400)
            changes["storage"] = str(Path(path).expanduser()) if path else ""
        settings.save(**changes)
        return {"ok": True}

    trying: dict[str, str] = {}                              # résumé folder -> what is being done with it now

    @app.post("/api/storage")
    def look(body: dict):
        path = str(body.get("path") or "")
        try:
            return storage_state(path, out, say=lambda said: trying.update({path: said}))
        except (TailorError, OSError) as e:
            return {"error": str(e)}
        finally:
            trying.pop(path, None)

    @app.get("/api/storage")
    def looking():
        """(asked while the answer above is awaited: each trial page takes a second or two)"""
        return {"now": dict(trying)}

    @app.post("/api/tailor")
    def make(body: dict):
        text = str(body.get("description") or "").strip()
        if len(text) < 40:
            return JSONResponse({"error": "Paste the job description first"}, status_code=400)
        return {"task": tasks.add(Job(text, str(body.get("company") or "").strip(), str(body.get("title") or "").strip()),
                                  str(body.get("storage") or folder()))}

    @app.post("/api/feedback")
    def feedback(body: dict):
        """What should change on a kept résumé: a new version of it, audited like the first."""
        r, said = audit.record(out, str(body.get("folder") or "")), str(body.get("said") or "").strip()
        if r is None or len(said) < 3:
            return JSONResponse({"error": "Say what should change" if r else "not found"}, status_code=400)
        return {"task": tasks.add({"file": r["file"], "said": said, "always": body.get("always") is True}, str(folder()))}

    @app.post("/api/use")
    def use(body: dict):
        """Of several versions of one job's résumé, this one counts."""
        r = audit.prefer(out, str(body.get("folder") or ""))
        return {"ok": True} if r and r.get("approved") else JSONResponse({"error": "This version is not approved"}, status_code=400)

    @app.post("/api/wishes")
    def wishes(body: dict):
        """What is kept in mind for every résumé (the whole list, as it should be from now on)."""
        audit.set_wishes(out, [" ".join(str(x).split())[:2000] for x in body.get("wishes") or [] if str(x).strip()])
        return {"wishes": [w["text"] for w in audit.wishes(out)]}

    @app.get("/api/task/{tid}")
    def task(tid: str):
        return tasks.tasks.get(tid) or JSONResponse({"error": "unknown"}, status_code=404)

    @app.get("/made/sources/{file}")
    def source(file: str):
        """The picture of a stored résumé, for the audit sheets that show its rows."""
        if not re.fullmatch(r"[0-9a-f]{64}\.png", file) or not (out / "sources" / file).is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(out / "sources" / file, headers={"Cache-Control": "max-age=31536000, immutable"})

    @app.get("/made/{name}/{file}")
    def made_file(name: str, file: str):
        r = audit.record(out, name)
        if r is None or file not in (r["file"], "report.html", "posting.txt"):
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(Path(r["folder"]) / file, filename=file, content_disposition_type="inline")

    @app.post("/api/open")
    def open_folder(body: dict):
        r = audit.record(out, str(body.get("folder") or ""))
        show_folder(Path(r["folder"]) if r else out)
        return {"ok": True}

    @app.post("/api/choose")
    def choose():
        return {"path": choose_folder()}
    return app


def show_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        import os
        os.startfile(str(path))                          # noqa: S606 — this computer's own Explorer
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def choose_folder() -> str:
    """The computer's own folder window, in a process of its own ('' = cancelled, or this computer has none)."""
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", 'POSIX path of (choose folder with prompt "Your résumé folder")']
    else:
        cmd = [sys.executable, "-X", "utf8", "-c", "import tkinter as t, tkinter.filedialog as f; r = t.Tk(); r.withdraw(); "
               "r.attributes('-topmost', True); print(f.askdirectory(title='Your résumé folder') or '')"]
    try:
        return subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=300).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def serve(port: int = 8770, browser: bool = True) -> int:
    import webbrowser

    import uvicorn
    url = f"http://127.0.0.1:{port}"
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            print(f"The Résumé Tailor is already open: {url}")
            if browser:
                webbrowser.open(url)
            return 0
    if browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Résumé Tailor: {url}  (close this window to stop it)")
    uvicorn.run(make_app(), host="127.0.0.1", port=port, log_level="warning")
    return 0
