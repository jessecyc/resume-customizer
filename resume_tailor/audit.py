"""What is kept of every résumé, for you to check later — one folder for each:

    2026-12-21 Stripe — Data Analyst Intern (4f2a9c)/
        Resume_Stripe_4f2a9c.pdf    the résumé (named NOT-APPROVED_… when anything was wrong: never handed over)
        report.html                 the audit sheet: every check with what it measured, every row beside the place it was
                                    copied from, what the auditors said, why these lines, and what nobody checked
        posting.txt                 the job text it was made for
        tailor.json                 the same as data

Beside the folders: sources/ (the stored résumés each one was copied from, under the fingerprint of their content — a
proof can be repeated when your own files have changed since), index.jsonl (one line for each folder, a later line counts;
it also says how the page is known again by its content, and what an auditor objected to), costs.jsonl (what every try cost, and
for which job), readings.json (stored files the proofreader has typed off their picture), pairs.json (pairs of lines judged to
tell the same achievement, or not), formats.json (in the format of which stored résumé a page can be made, and why not in the
others) and wishes.json (what you said for every résumé)."""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from . import disk
from .errors import TailorError, Unreadable
from .planner import Plan, Scores
from .reader import plain
from .report import picture, report
from .storage import Bank

NAME = re.compile(r"(?:NOT-APPROVED_)?Resume(?:_[A-Za-z0-9]{1,10})?_[0-9a-f]{4,8}\.pdf")      # the files made here
PART = re.compile(r"\.part-[0-9a-f]{32}")                    # a folder that is not finished yet
NEEDED = 1 << 20                    # bytes: about what one folder takes
log = logging.getLogger("resume_tailor.audit")
_lock = threading.RLock()


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def ascii_name(text: str, most: int) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9]+", "_", t)).strip("_")[:most].strip("_")


def folder_name(text: str, most: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", text)).strip(" .")[:most].strip(" .")


def pdf_name(company: str, tag: str) -> str:
    """The name the employer sees: "Resume_Stripe_4f2a9c.pdf". Short on purpose — many sites cut a long name on the page —
    but never with a word cut off: an employer whose first word is longer than 10 letters is left out. The end is the
    beginning of the file's own fingerprint: the name fits this content and no other."""
    found = [w for w in re.findall(r"[A-Za-z0-9]+", ascii_name(company, 60)) if w.lower() not in ("the", "a", "an")] or [""]
    return "_".join(x for x in ("Resume", found[0] if 3 <= len(found[0]) <= 10 else "", tag) if x) + ".pdf"


def _put(path: Path, data: bytes | str) -> None:
    """Written to the disk for certain before it counts."""
    with open(path, "wb") as fh:
        fh.write(data.encode("utf-8") if isinstance(data, str) else data)
        fh.flush()
        os.fsync(fh.fileno())


def _swap(path: Path, data: bytes | str) -> None:
    """A file replaced as a whole: a reader sees the old or the new one, never half of it."""
    part = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}")
    try:
        _put(part, data)
        disk.move(part, path)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink()
        raise


def can_write(root: Path) -> None:
    """Tried before anything is paid for: a page that cannot be kept is lost. Raises a TailorError that says it."""
    part = root / f".part-{uuid.uuid4().hex}"
    try:
        root.mkdir(parents=True, exist_ok=True)
        part.mkdir()
        _put(part / "try", bytes(NEEDED))
        for n in ("index.jsonl", "costs.jsonl"):             # (a page these do not name is never found again)
            if (root / n).is_file():
                disk.patiently(lambda n=n: open(root / n, "ab").close())
    except OSError as e:
        raise TailorError(f"Nothing can be saved in the folder {root} ({e.strerror or type(e).__name__}): no résumé is made "
                          "before it can be kept. Is the disk full, or the folder or a file in it protected?") from e
    finally:
        shutil.rmtree(part, ignore_errors=True)
    for old in root.glob(".part-*"):                         # (left over: a program held its files for too long)
        with contextlib.suppress(OSError):
            if PART.fullmatch(old.name) and time.time() - old.stat().st_mtime > 600:
                shutil.rmtree(old, ignore_errors=True)


def write(root: Path, record: dict, pdf: bytes, posting: str, sources: dict[str, bytes] | None = None) -> Path:
    """Written whole under a temporary name, then renamed: a folder that exists is complete."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    for sha, data in (sources or {}).items():
        if not (root / "sources" / f"{sha}.pdf").is_file():
            _swap(root / "sources" / f"{sha}.png", picture(data)[0])
            _swap(root / "sources" / f"{sha}.pdf", data)
    name = folder_name(f"{record['made_at'][:10]} {record['company'] or 'Employer'} — {record['title'] or 'Role'}", 90)
    part = root / f".part-{uuid.uuid4().hex}"
    try:
        part.mkdir()
        _put(part / record["file"], pdf)
        _put(part / "posting.txt", posting)
        _put(part / "tailor.json", json.dumps(record, ensure_ascii=False, indent=1))
        _put(part / "report.html", report(record, pdf, sources or {}))
        with _lock:
            final, n = root / f"{name} ({record['tag']})", 2
            while final.exists():                            # made again on the same day: the earlier one is kept
                final = root / f"{name} ({record['tag']}-{n})"
                n += 1
            disk.move(part, final)
    except Exception:
        shutil.rmtree(part, ignore_errors=True)
        raise
    _note(root, record, final.name)
    return final


def _note(root: Path, record: dict, folder: str) -> None:
    _append(root / "index.jsonl", {
        **{k: record.get(k) for k in ("job_key", "bank", "version", "posting", "approved", "file", "after", "family", "made_at",
                                      "content")},
        "sha256": (record.get("seal") or {}).get("sha256"), "refused": objection(record),
        "second": (record.get("second_opinion") or {}).get("ok"), "folder": folder})


def objection(record: dict) -> str:
    """What the auditors said against this page — Claude's own, or those of a program that uses this package ("" = nothing).
    One that broke down said nothing about it."""
    second = record.get("second_opinion") or {}
    said = "; ".join(f"{x['where']}: {x['what']}" for o in [*(record.get("auditors") or []), *(second.get("opinions") or [])]
                     if o["ok"] is not True and o["looked_at"] > 0 for x in o["objections"])
    return said[:300] or ("no reason given" if second.get("ok") is False else "")


def content_mark(text: str) -> str:
    """The same page, made again: its text (plain_text), whatever the time in the file."""
    return hashlib.sha256(text.encode()).hexdigest()


def refused_before(root: Path, bank: str, version: str, content: str) -> dict | None:
    """The index row of a page with this very content that an auditor refused."""
    return next((r for r in reversed(index(root)) if r.get("refused") and
                 (r.get("bank"), r.get("version"), r.get("content")) == (bank, version, content)), None)


def _append(path: Path, row: dict) -> None:
    with _lock, disk.patiently(lambda: open(path, "a+b")) as fh:
        fh.seek(0, os.SEEK_END)
        torn = False
        if fh.tell():                                        # (a line cut off by a power failure: the next one starts anew)
            fh.seek(-1, os.SEEK_END)
            torn = fh.read(1) != b"\n"
        fh.write((b"\n" if torn else b"") + json.dumps(row, ensure_ascii=False).encode("utf-8") + b"\n")
        fh.flush()
        os.fsync(fh.fileno())


def _lines(path: Path) -> list[str]:
    """(a line cut off in the middle of a letter must not hide the others)"""
    return disk.read(path).decode("utf-8", errors="replace").split("\n")


def source(root: Path, sha: str) -> bytes:
    """A stored résumé as it was when a page was copied from it — if its content still has that fingerprint."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise ValueError("no fingerprint")
    data = disk.read(root / "sources" / f"{sha}.pdf")
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("a kept copy was changed")
    return data


def find(root: Path, file: str) -> dict | None:
    """The kept résumé with this file name (its latest state)."""
    if not NAME.fullmatch(file or ""):
        return None
    for row in reversed(index(root)):
        if (row.get("file") or "").removeprefix("NOT-APPROVED_") == file.removeprefix("NOT-APPROVED_"):
            return record(root, row.get("folder") or "")
    return None


def _change(folder: Path, change) -> dict:
    """A kept record changed, with its report."""
    folder = Path(folder)
    with _lock:
        r = json.loads(disk.read(folder / "tailor.json"))
        change(r)
        _swap(folder / "tailor.json", json.dumps(r, ensure_ascii=False, indent=1))
        try:
            pdf = (folder / r["file"]).read_bytes()
            if hashlib.sha256(pdf).hexdigest() != r["seal"]["sha256"]:   # not the file this report is about: not shown as it
                raise ValueError("another file")
            sources = {v: source(folder.parent, v) for v in r["seal"]["sources"].values()}
        except (OSError, ValueError, KeyError):
            pdf, sources = b"", {}
        _swap(folder / "report.html", report(r, pdf, sources))
        _note(folder.parent, r, folder.name)
    return r


def second_opinion(folder: Path, opinions: list, ok: bool, model: str = "") -> dict:
    """What auditors of another program said about a kept résumé (auditors.Opinion, or the same as data)."""
    rows = [o if isinstance(o, dict) else o.as_dict() for o in opinions]
    return _change(folder, lambda r: r.update(second_opinion={
        "ok": bool(ok), "model": model, "at": now(), "opinions": rows}))


def withdraw(folder: Path, why: str) -> None:
    """An approved résumé that must not be used any more — also one whose folder is gone: the index says it then."""
    folder = Path(folder)

    def change(r: dict) -> None:
        r.update(approved=False, problem=f"withdrawn: {why}")
        if not r["file"].startswith("NOT-APPROVED_"):
            new = f"NOT-APPROVED_{r['file']}"
            try:
                disk.move(folder / r["file"], folder / new)
                r["file"] = new
            except OSError:                                  # (it is open somewhere, or gone: the record says it all the same)
                pass
    try:
        _change(folder, change)
    except (FileNotFoundError, ValueError):                  # (or its record is no longer readable)
        last = next((r for r in reversed(index(folder.parent)) if r.get("folder") == folder.name), None)
        if last:
            _append(folder.parent / "index.jsonl", {**last, "approved": False})


def _json(path: Path) -> dict:
    """(one that is held by another program is not taken for empty: it would be written anew without what it holds)"""
    try:
        got = json.loads(disk.read(path))
        return got if isinstance(got, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def reading(root: Path, sha: str) -> dict | None:
    return _json(root / "readings.json").get(sha)


def note_reading(root: Path, sha: str, row: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        _swap(root / "readings.json", json.dumps({**_json(root / "readings.json"), sha: row}, ensure_ascii=False, indent=1))


def rehearsal(root: Path, bank: str, version: str) -> tuple[dict[str, str], dict[str, list[str]]] | None:
    """What engine.rehearsed found for this state of the storage, by this version of the program: file -> why not, and file -> the
    ids of what stays off its pages."""
    got = _json(root / "formats.json").get(bank)
    fine = isinstance(got, dict) and got.get("version") == version and all(isinstance(got.get(k), dict) for k in ("formats", "kept_off")) \
        and all(isinstance(v, str) for v in got["formats"].values()) and all(
            isinstance(v, list) and all(isinstance(i, str) for i in v) for v in got["kept_off"].values())
    return (got["formats"], got["kept_off"]) if fine else None


def note_rehearsal(root: Path, bank: str, version: str, formats: dict[str, str], kept_off: dict[str, list[str]]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        kept = _json(root / "formats.json")
        kept.pop(bank, None)
        _swap(root / "formats.json", json.dumps({**dict(list(kept.items())[-19:]), bank: {
            "version": version, "at": now(), "formats": formats, "kept_off": kept_off}}, ensure_ascii=False, indent=1))


def _text_mark(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def judged(root: Path, bank: Bank) -> dict[frozenset, bool]:
    """The pairs of lines somebody has judged -> do they tell the same achievement? As line ids of this bank. Two lines that
    stand together on one of your résumés do not, whoever noted it."""
    ids = {_text_mark(ln.text): ln.id for e in bank.entries for ln in e.lines}
    rows = ((k.split("+"), bool(v["same"])) for k, v in _json(root / "pairs.json").items())
    return {frozenset((ids[a], ids[b])): same for (a, b), same in rows
            if a in ids and b in ids and not (same and bank.together(ids[a], ids[b]))}


def note_pairs(root: Path, bank: Bank, pairs: dict[tuple[str, str], bool], by: str) -> None:
    """(what the content auditor saw on a page stays: nobody's later word undoes it)"""
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        known = _json(root / "pairs.json")
        for (a, b), same in pairs.items():
            if same and bank.together(a, b):
                continue
            x, y = bank.line(a).text, bank.line(b).text
            key = "+".join(sorted((_text_mark(x), _text_mark(y))))
            if same or not known.get(key, {}).get("same"):
                known[key] = {"same": same, "by": by, "lines": [x, y]}
        _swap(root / "pairs.json", json.dumps(known, ensure_ascii=False, indent=1))


# ---- what you said ---------------------------------------------------------------------------------------------------
def wishes(root: Path) -> list[dict]:
    """What you said for every résumé, oldest first: {"text", "at"}"""
    return [w for w in _json(root / "wishes.json").get("wishes", []) if w.get("text")]


def set_wishes(root: Path, texts: list[str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    known = {w["text"]: w["at"] for w in wishes(root)}
    with _lock:
        _swap(root / "wishes.json", json.dumps({"wishes": [{"text": t, "at": known.get(t) or now()} for t in dict.fromkeys(texts)]},
                                               ensure_ascii=False, indent=1))


def said_for(root: Path, job_key: str, posting: str) -> list[str]:
    """What you said about the résumé of this very job — it holds when the résumé is made anew."""
    for row in reversed(index(root)) if job_key else ():
        if (row.get("job_key"), row.get("posting")) == (job_key, posting):
            return list((record(root, row.get("folder") or "") or {}).get("said") or [])
    return []


def answered(folder: Path, said: str, answers: list[dict]) -> dict:
    """You asked for something that changes nothing on the page: what was said, and why."""
    return _change(folder, lambda r: r.update(answers=answers, unanswered=[*r.get("unanswered", []), said]))


def current(root: Path) -> set[str]:
    """The folders that count: of each résumé's versions the approved one noted last (none approved: the last one)."""
    best: dict[str, tuple[bool, str]] = {}
    for row in index(root):
        mine = row.get("family") or row.get("folder") or ""
        ok = bool(row.get("approved"))
        if best.get(mine, (False,))[0] and not ok and best[mine][1] != row.get("folder"):
            continue
        best[mine] = (ok, row.get("folder") or "")
    return {folder for _, folder in best.values()}


def prefer(root: Path, folder: str) -> dict | None:
    """This version of a job's résumé is the one to use (the latest row counts)."""
    r = record(root, folder)
    if r and r.get("approved"):
        _note(root, r, folder)
    return r


_read: dict[str, tuple] = {}


def _rows(path: Path) -> list[dict]:
    """The lines of a .jsonl file, read once for each state of it."""
    try:
        st = path.stat()
    except OSError:
        return []
    stamp = (st.st_mtime_ns, st.st_size)
    if _read.get(str(path), (None,))[0] != stamp:
        rows = []
        for ln in _lines(path):
            with contextlib.suppress(ValueError):            # (a line cut off by a power failure hides no other)
                rows.append(json.loads(ln))
        _read[str(path)] = (stamp, [r for r in rows if isinstance(r, dict)])
    return _read[str(path)][1]


def index(root: Path) -> list[dict]:
    """One row per kept tailoring and per change of it, oldest first (_note)."""
    return _rows(root / "index.jsonl")


_marks: dict[str, tuple] = {}


def marks(root: Path) -> frozenset[str]:
    """What the pages kept here are known by, wherever a copy of one lies: the SHA-256 and the name of each."""
    rows = index(root)
    if _marks.get(str(root), (None,))[0] is not rows:
        _marks[str(root)] = (rows, frozenset(x for r in rows for x in (r.get("sha256"), r.get("file")) if x))
    return _marks[str(root)][1]


def record(root: Path, folder: str) -> dict | None:
    """One kept tailoring by its folder's name (None: there is none — also for a name that leads anywhere else)."""
    if not folder or folder != Path(folder).name or folder.startswith("."):
        return None
    try:
        return {**json.loads(disk.read(root / folder / "tailor.json")), "folder": str(root / folder)}
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return None
    except OSError as e:
        raise Unreadable(f"The record of {folder} cannot be opened just now ({type(e).__name__})", root / folder) from e


def records(root: Path, most: int = 200) -> list[dict]:
    """The kept tailorings, newest first (their folders' names begin with the day)."""
    names = sorted((d.name for d in root.iterdir() if d.is_dir() and d.name != "sources"), reverse=True) if root.is_dir() else []
    got = []
    for name in names:
        with contextlib.suppress(Unreadable):
            r = record(root, name)
            if r:
                got.append(r)
        if len(got) >= most:
            break
    return sorted(got, key=lambda r: r.get("made_at", ""), reverse=True)


def costs(root: Path) -> list[dict]:
    """One row per try that was paid for, oldest first (note_cost)."""
    return _rows(root / "costs.jsonl")


_spent: dict[tuple, float] = {}     # (folder, day) -> dollars, as this program counted them itself: the file can be gone, or full


def spent_on(root: Path, day: dt.date) -> float:
    """Dollars Claude cost on that day, also for tries that ended without a résumé. Of two counts the larger one."""
    noted = sum(float(r.get("dollars") or 0) for r in costs(root) if r.get("day") == day.isoformat())
    return round(max(noted, _spent.get((str(root), day.isoformat()), 0.0)), 4)


def note_cost(root: Path, dollars: float | None, what: str, page: str = "", **job) -> None:
    """page: the folder of the page that came of it ("" = none) · job: whose try it was (engine._this)"""
    today = dt.date.today()
    with _lock:
        _spent[str(root), today.isoformat()] = spent_on(root, today) + (dollars or 0)
        try:
            root.mkdir(parents=True, exist_ok=True)
            _append(root / "costs.jsonl", {"day": today.isoformat(), "at": now(), "dollars": dollars or 0, "for": what,
                                           "page": page, **job})
        except OSError as e:
            log.warning("a cost of $%.2f could not be written down: %s", dollars or 0, e)


def describe(bank: Bank, plan: Plan, scores: Scores, facts: dict) -> dict:
    """The part of the record that explains the choice."""
    reqs = {r["id"]: r for r in facts["requirements"]}
    used = set(plan.line_ids)
    shown = [{"section": title, "entries": [{
        "name": plain(p.header.header.left) if p.header else "", "heading_from": p.header.sources if p.header else [],
        "lines": [{"id": ln.id, "text": ln.text, "from": ln.sources, "relevance": scores.relevance[ln.id],
                   "proves": scores.proves[ln.id]} for ln in p.lines]} for p in picks]} for title, picks in plan.sections]
    left = [{"id": ln.id, "entry": e.name, "text": ln.text, "from": ln.sources, "relevance": scores.relevance[ln.id],
             "why": ("the same achievement is on the page in other words" if any(
                 frozenset((ln.id, u)) in bank.overlaps for u in used) else "less relevant for the room it takes")}
            for e in bank.entries for ln in e.lines if ln.id not in used]
    left.sort(key=lambda x: -x["relevance"])
    where: dict[str, list[str]] = {}
    for i in plan.line_ids:
        for r in scores.proves[i]:
            where.setdefault(r, []).append(i)
    anywhere = {r for v in scores.proves.values() for r in v}
    return {"requirements": [{"id": r, "text": q["text"], "importance": q["importance"], "shown_by": where.get(r, []),
                              "in_storage": r in anywhere} for r, q in reqs.items()],
            "shown": shown, "left_out": left}


def plain_text(sections: list, bank: Bank) -> str:
    """The résumé as text, bullets marked — for a program that fills in forms with it."""
    r = bank.person
    out = [plain(r.name), *(plain(c) for c in r.contact)]
    for title, picks in sections:
        out.append(title)
        for p in picks:
            if p.header:
                h = p.header.header
                out += [" ".join(x for x in (plain(a), plain(b)) if x) for a, b in [(h.left, h.right), *h.details]]
            out += [ln.text if ln.rows else f"• {ln.text}" for ln in p.lines]
    return "\n".join(out)
