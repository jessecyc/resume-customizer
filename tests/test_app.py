"""The web app on its own: the key, the settings, a résumé made and changed on the page, and nobody else can use it."""
import ast
import json
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from made_up import GOOD_KEY, POSTING, adapted, fake, write_resumes
from ordinary import JOBS, write

from resume_tailor import analyst, audit, disk, engine, settings
from resume_tailor.errors import NoKey
from resume_tailor.feedback import wish

GO = {"X-Resume-Tailor": "1"}


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    return write_resumes(tmp_path_factory.mktemp("stored"))


@pytest.fixture
def web(stored, tmp_path, monkeypatch):
    """No key, settings of its own, the stand-in for the AI. -> (client, the stand-in, asked keys, the app)"""
    import anthropic
    from fastapi.testclient import TestClient

    from resume_tailor.app import make_app
    bank = engine.open_storage(stored)[0]
    dam = next(e for e in bank.entries if e.name.startswith("Removal"))
    ai, used = fake(bank, feedback=[adapted(wish("no dam", leave_out_entry=[dam.id], answer="It is gone.")),
                                    adapted(wish("other words", possible=False, answer="Only stored words are used."))]), []
    monkeypatch.delenv("RESUME_TAILOR_API_KEY", raising=False)
    monkeypatch.setenv("RESUME_TAILOR_SETTINGS", str(tmp_path / "config" / "resume_tailor.json"))
    monkeypatch.setenv("RESUME_TAILOR_SECRETS", str(tmp_path / "none.toml"))
    monkeypatch.setenv("RESUME_TAILOR_STORAGE", str(stored))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", ai.url)
    monkeypatch.setattr(settings, "signed_in", lambda: bool(settings.api_key()))      # (not this computer's own sign-in)
    real = analyst.Claude

    def claude(key="", model="", effort=""):
        used.append((key, model))
        if not key:
            raise NoKey(analyst.NO_KEY)
        return real(client=anthropic.Anthropic(api_key=key, base_url=ai.url, max_retries=0), model=model)
    monkeypatch.setattr(analyst, "Claude", claude)
    app = make_app(tmp_path / "out")
    return TestClient(app, base_url="http://127.0.0.1:8770"), ai, used, app


def _done(c, r):
    tid = r.json()["task"]
    for _ in range(600):
        t = c.get(f"/api/task/{tid}").json()
        if t["done"]:
            return t
        time.sleep(0.1)
    raise AssertionError(t)


def _made(c, **body):
    return _done(c, c.post("/api/tailor", json={"description": POSTING, "company": "Northwind", **body}, headers=GO))


def test_from_the_first_start_to_a_changed_resume(web, tmp_path):
    """The page says the key is missing, the key is typed into Settings, a résumé is made, changed, and taken back."""
    c, ai, used, _ = web
    page = c.get("/").text
    assert 'href="#settings"' in page and "tailor.js" in page
    first = c.get("/api/state").json()
    assert not first["key"] and first["model"] == "claude-opus-5-6" and first["home"] is None
    assert "Settings" in _made(c)["error"]                                     # said, with where to add it
    saved = c.post("/api/key", json={"key": f" {GOOD_KEY}\n"}, headers=GO).json()
    assert saved == {"key": True, "message": "Saved. The key works."}
    t = _made(c)
    assert not t["error"] and used[-1] == (GOOD_KEY, "claude-opus-5-6")
    m = c.get("/api/state").json()["made"][0]
    assert m["folder"] == t["folder"] and m["passed"] == m["checks"] == 29 and m["current"] and m["can_change"]
    assert c.get(f"/made/{m['folder']}/{m['file']}").content.startswith(b"%PDF")
    html = c.get(f"/made/{m['folder']}/report.html")
    assert html.headers["x-frame-options"] == "SAMEORIGIN"
    picture = re.search(r"\.\./sources/([0-9a-f]{64}\.png)", html.text)[1]
    assert c.get(f"/made/sources/{picture}").content.startswith(b"\x89PNG")
    for bad in ("tailor.json", "..%2Fcosts.jsonl", "..%5Ccosts.jsonl"):
        assert c.get(f"/made/{m['folder']}/{bad}").status_code == 404
    # what should change
    assert c.post("/api/feedback", json={"folder": m["folder"], "said": ""}, headers=GO).status_code == 400
    t = _done(c, c.post("/api/feedback", json={"folder": m["folder"], "said": "leave out the dam"}, headers=GO))
    assert t["changed"] and t["answers"] == [{"asked": "no dam", "done": True, "answer": "It is gone."}]
    now = {x["folder"]: x for x in c.get("/api/state").json()["made"]}
    assert now[t["folder"]]["current"] and not now[m["folder"]]["current"] and now[t["folder"]]["after"] == m["file"]
    assert c.post("/api/use", json={"folder": m["folder"]}, headers=GO).json() == {"ok": True}
    assert {x["folder"]: x["current"] for x in c.get("/api/state").json()["made"]}[m["folder"]]
    t = _done(c, c.post("/api/feedback", json={"folder": m["folder"], "said": "write it better", "always": True}, headers=GO))
    assert not t["changed"] and not t["error"] and t["answers"][0]["answer"] == "Only stored words are used."
    assert c.post("/api/wishes", json={"wishes": ["short lines", " "]}, headers=GO).json() == {"wishes": ["short lines"]}
    # the key is nowhere but in the settings
    kept = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "out").rglob("*") if p.suffix in (".json", ".html", ".jsonl"))
    assert GOOD_KEY not in kept


def test_a_record_that_is_held_just_now_is_not_missing(web, tmp_path, monkeypatch):
    c, folder = web[0], tmp_path / "out" / "2026-01-01 A job (4f2a1b)"
    folder.mkdir(parents=True)
    (folder / "tailor.json").write_text('{"file": "Resume_4f2a1b.pdf"}', encoding="utf-8")
    (folder / "report.html").write_text("the audit sheet", encoding="utf-8")
    real, busy = Path.read_bytes, [True]

    def read(path):
        if busy[0] and path.name == "tailor.json":
            raise PermissionError(13, "used by another process")
        return real(path)
    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(disk.time, "sleep", lambda s: None)
    r = c.get(f"/made/{folder.name}/report.html")
    assert r.status_code == 503 and "cannot be opened just now" in r.json()["error"] and "again" in r.json()["error"]
    busy[0] = False
    assert c.get(f"/made/{folder.name}/report.html").text == "the audit sheet"


def test_the_key_is_checked_kept_here_and_never_shown(web, tmp_path, caplog):
    c, *_ = web
    for bad, words in (("made-up-key-refused-0123-aaaa", "does not accept"), ("hello", "not a Claude API key"),
                       ("two words that are long enough", "not a Claude API key")):
        r = c.post("/api/key", json={"key": bad}, headers=GO)
        assert r.status_code == 400 and words in r.json()["error"]
    assert settings.api_key() == ""                                            # a refused key is not saved
    c.post("/api/key", json={"key": GOOD_KEY}, headers=GO)
    state = c.get("/api/state")
    assert state.json()["key_saved"] and state.json()["key_end"] == "WXYZ" and GOOD_KEY[:20] not in state.text + caplog.text
    assert settings.settings_file().parent == tmp_path / "config" and settings.api_key() == GOOD_KEY
    c.post("/api/key", json={"key": ""}, headers=GO)
    assert settings.api_key() == "" and not c.get("/api/state").json()["key"]


def test_a_key_that_cannot_be_checked_now_is_saved_and_said(web):
    c, ai, *_ = web
    ai.server.shutdown()
    ai.server.server_close()
    r = c.post("/api/key", json={"key": GOOD_KEY}, headers=GO).json()
    assert "not checked" in r["message"] and settings.api_key() == GOOD_KEY


def test_model_and_folder_are_kept(web, stored):
    c, *_ = web
    c.post("/api/key", json={"key": GOOD_KEY}, headers=GO)
    assert c.post("/api/settings", json={"model": "gpt-6"}, headers=GO).status_code == 400
    assert "does not exist" in c.post("/api/settings", json={"storage": "Z:/no"}, headers=GO).json()["error"]
    assert c.post("/api/settings", json={"model": "claude-sonnet-5-6"}, headers=GO).json() == {"ok": True}
    assert c.post("/api/settings", json={"storage": str(stored)}, headers=GO).json() == {"ok": True}
    got = c.get("/api/state").json()
    assert got["model"] == "claude-sonnet-5-6" and got["storage"] == str(stored) and got["key"]        # (the key stays)
    found = c.post("/api/storage", json={"path": str(stored)}, headers=GO).json()
    assert found["entries"] == 12 and found["ready"] and found["resumes"] == [f["file"] for f in found["formats"]]
    assert found["formats"][0] == {"file": "Resume_Design.pdf", "ok": True, "said": "", "notes": []}


def test_the_folder_says_what_can_be_made_of_each_file(web, tmp_path):
    """Before anything is asked of an AI: which files cannot be used, in whose format no page can be made, and what is left out."""
    c, ai, *_ = web
    write(tmp_path / "in", photo=True, beside=True)
    write(tmp_path / "in", "Resume_Twice.pdf", jobs=[JOBS[0], JOBS[0]])
    (tmp_path / "in" / "Resume_Empty.pdf").write_bytes(b"")
    found = c.post("/api/storage", json={"path": str(tmp_path / "in")}, headers=GO).json()
    one, twice = found["formats"]
    assert found["ready"] and found["resumes"] == ["Resume_One.pdf", "Resume_Twice.pdf"] and not ai.asked
    assert one["ok"] and one["notes"][0].startswith("The photo or picture on it is left out")
    assert not twice["ok"] and twice["said"].endswith("“Juniper Bakery Group” stands on it twice; leave it there once.")
    assert found["skipped"] == [["Resume_Empty.pdf", "the file is empty: save your résumé as a PDF again and use that file"]]
    (tmp_path / "in" / "Resume_One.pdf").unlink()
    alone = c.post("/api/storage", json={"path": str(tmp_path / "in")}, headers=GO).json()
    assert not alone["ready"] and [f["ok"] for f in alone["formats"]] == [False]


def test_which_format_is_being_tried_is_said_meanwhile(web, monkeypatch):
    c, seen, answers = web[0], threading.Event(), []

    def slow(path, out, say):
        say("Trying the format of Resume_DS.pdf (no AI)")
        assert seen.wait(30)
        return {"formats": []}
    monkeypatch.setattr("resume_tailor.app.storage_state", slow)
    assert c.get("/api/storage").json() == {"now": {}}
    th = threading.Thread(target=lambda: answers.append(c.post("/api/storage", json={"path": "my files"}, headers=GO).json()))
    th.start()
    end = time.time() + 30
    while not (now := c.get("/api/storage").json()["now"]) and time.time() < end:
        time.sleep(0.02)
    seen.set()
    th.join(timeout=30)
    assert now == {"my files": "Trying the format of Resume_DS.pdf (no AI)"} and answers == [{"formats": []}]
    assert c.get("/api/storage").json() == {"now": {}}


def test_another_website_cannot_use_the_page(web):
    c, *_ = web
    for path, body in (("/api/tailor", {"description": POSTING}), ("/api/key", {"key": GOOD_KEY}), ("/api/settings", {"model": ""}),
                       ("/api/feedback", {"folder": "x", "said": "hello"}), ("/api/wishes", {"wishes": ["x"]})):
        assert c.post(path, json=body).status_code == 403
    assert c.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert settings.api_key() == ""


def test_a_key_in_a_secrets_file_counts_too(tmp_path, monkeypatch):
    monkeypatch.delenv("RESUME_TAILOR_API_KEY", raising=False)
    monkeypatch.setenv("RESUME_TAILOR_SETTINGS", str(tmp_path / "s.json"))
    monkeypatch.setenv("RESUME_TAILOR_SECRETS", str(tmp_path / "secrets.toml"))
    (tmp_path / "secrets.toml").write_text('[anthropic]\napi_key = "PASTE_YOUR_KEY"\n', encoding="utf-8")
    assert settings.api_key() == ""
    (tmp_path / "secrets.toml").write_text('[anthropic]\napi_key = "from-the-file"\n', encoding="utf-8")
    assert settings.api_key() == "from-the-file"
    settings.save(api_key="from-the-page")
    assert settings.api_key() == "from-the-page"


def test_the_command_line(stored, capsys, tmp_path, monkeypatch):
    from resume_tailor.__main__ import main
    monkeypatch.setenv("RESUME_TAILOR_OUT", str(tmp_path / "kept"))
    assert main(["storage", "--storage", str(stored)]) == 0
    said = capsys.readouterr().out
    assert "Harbor & Mills" in said and "✔ Resume_Water.pdf\n" in said
    write(tmp_path / "short", photo=True, beside=True, size=10.4)
    write(tmp_path / "short", "Resume_Twice.pdf", jobs=[JOBS[0], JOBS[0]])
    assert main(["storage", "--storage", str(tmp_path / "short")]) == 0
    said = capsys.readouterr().out
    assert "  · Trying the format of Resume_One.pdf (no AI)\n" in said
    assert "✔ Resume_One.pdf\n    The photo or picture on it is left out" in said and "begins 3" in said
    assert "! Resume_Twice.pdf\n    No page can be made in its format: “Juniper Bakery Group” stands on it twice" in said
    posting = tmp_path / "job.txt"
    posting.write_text(POSTING, encoding="utf-8")
    assert main(["make", "--job", str(posting), "--storage", str(tmp_path / "none"), "--out", str(tmp_path / "o")]) == 1
    assert "does not exist" in capsys.readouterr().err
    assert main(["check", "Resume_X_123456.pdf", "--out", str(tmp_path / "o")]) == 1
    assert "not among" in capsys.readouterr().err


def test_the_package_needs_only_its_own_requirements():
    """Every import of every module, read from the code itself."""
    ours = {"PIL", "anthropic", "fastapi", "pdfminer", "pdfplumber", "pypdf", "pypdfium2", "reportlab", "uvicorn"}
    for p in Path(engine.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) and not node.level else []
            assert all(n.split(".")[0] in ours | sys.stdlib_module_names for n in names), (p.name, names)


@pytest.fixture
def running(web):
    """The app in a server of its own. -> (its address, the client)"""
    import uvicorn
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(web[3], host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", web[0]
    server.should_exit = True
    th.join(timeout=10)


@pytest.mark.browser
def test_the_folder_on_the_page(running, tmp_path):
    play = pytest.importorskip("playwright.sync_api")
    url, c = running
    write(tmp_path / "in", photo=True, beside=True, size=10.3)
    write(tmp_path / "in", "Resume_Twice.pdf", jobs=[JOBS[0], JOBS[0]])
    c.post("/api/settings", json={"storage": str(tmp_path / "in")}, headers=GO)
    with play.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page, faults = browser.new_page(viewport={"width": 390, "height": 844}), []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(url + "/#settings")
        page.locator("[data-rt=held]").get_by_text("Trying the format of Resume_One.pdf (no AI)").wait_for(timeout=60000)
        for view, box in (("settings", "held"), ("make", "found")):
            page.locator(f"nav a[href='#{view}']").click()
            said = page.locator(f"[data-rt={box}]")
            said.get_by_text("stands on it twice; leave it there once. Its lines are used all the same.").wait_for(timeout=60000)
            assert said.inner_text().startswith("✓ Resume_One.pdf\nThe photo or picture on it is left out")
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        # a folder picked in the computer's own window is saved and looked at, without another press
        write(tmp_path / "other", "Resume_Elsewhere.pdf")
        page.route("**/api/choose", lambda r: r.fulfill(json={"path": str(tmp_path / "other")}))
        page.locator("nav a[href='#settings']").click()
        page.locator("[data-rt-choose=folder]").click()
        page.locator("[data-rt=held]").get_by_text("✓ Resume_Elsewhere.pdf").wait_for(timeout=60000)
        assert "Resume_One" not in page.locator("[data-rt=held]").inner_text()
        assert c.get("/api/state").json()["storage"] == str(tmp_path / "other")
        browser.close()
    assert not faults


def test_a_mac_may_start_it_with_a_double_click():
    """The mark that makes a file a program stands in the repository (a copy without one: nothing to look at)."""
    root = Path(__file__).resolve().parent.parent
    got = subprocess.run(["git", "ls-files", "-s", "tailor.command"], cwd=root, capture_output=True, text=True)
    if got.returncode or not got.stdout:
        pytest.skip("no git repository")
    assert got.stdout.startswith("100755 ")


@pytest.mark.browser
def test_feedback_on_the_page(running, tmp_path):
    play = pytest.importorskip("playwright.sync_api")
    url, c = running
    c.post("/api/key", json={"key": GOOD_KEY}, headers=GO)
    first = _made(c)["folder"]
    with play.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page, faults = browser.new_page(viewport={"width": 390, "height": 844}), []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("console", lambda m: m.type == "error" and faults.append(m.text))
        page.goto(url + "/#made")
        page.locator(".rt-rows li").click()
        page.get_by_label("What should change?").fill("leave out the dam")
        page.get_by_role("button", name="Improve it").click()
        page.locator(".rt-answers .rt-done", has_text="It is gone.").wait_for(timeout=240000)
        assert page.locator(".rt-versions").inner_text().split("\n") == ["Version 1", "Version 2", "This version is used."]
        page.get_by_role("button", name="Version 1").click()
        page.get_by_role("button", name="Use this version").click()
        page.get_by_text("This version is used.").wait_for(timeout=20000)
        page.get_by_label("What should change?").fill("write it better")
        page.get_by_role("button", name="Improve it").click()
        page.locator(".rt-said", has_text="Only stored words are used.").wait_for(timeout=240000)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        page.locator(".rt-back").click()
        assert page.locator(".rt-rows li").count() == 1                         # one row per job, whichever version counts
        page.goto(url + "/#settings")
        page.get_by_label("Keep in mind for every résumé").fill("no brackets\nshort lines")
        page.locator("[data-rt=wishsave]").click()
        page.locator("[data-rt=wishsaid]", has_text="Saved").wait_for(timeout=20000)
        browser.close()
    assert not faults and [w["text"] for w in audit.wishes(tmp_path / "out")] == ["no brackets", "short lines"]
    assert first in audit.current(tmp_path / "out") and json.dumps(faults) == "[]"
