"""One job + the résumé storage -> one approved résumé, sealed and kept with everything that shows it is right.

    read the storage (every file by two readers) -> a rehearsal without any AI: in the format of which file can a page be made?
    -> Claude scores every stored line for the job -> the planner fills one page with the best lines -> the page is drawn in
    the house format -> Claude looks at it (its swaps are applied, the page drawn again, and looked at again: the last look is
    always at the final page) -> the gate -> the seal

A page is not paid for in vain: a format in which the program's own checks refuse every page is found out before anybody is
paid (rehearsed()), and nothing is paid for twice: where nothing can be saved, nothing is made; a page an auditor refused is
known again by its text and refused at once; every try is noted with its job (failed()).

The gate, all of it on the bytes that are handed over:
    the maker's checks      checks.py    against the plan and the measured house format
    the proof               proof.py     against your stored files alone, by a reader that knows nothing of the above
    the auditors            auditors.py  three agents that had no part in making it: they can only object
One objection, one check that is missing or that looked at nothing, and there is no résumé.

revise() does it again after you said what should change (feedback.py): your wishes are kept, the rest of the page stays as
good as it was, and the whole gate is passed anew. Every version is kept; the latest approved one counts.

The seal is the fingerprint (SHA-256) of the approved file, which also stands in its name. approved() is the only way a kept
résumé is given out again: the same bytes, proven once more.

The same function serves a person with a text and a folder (__main__.py, app.py) and a program that uses this package."""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from . import analyst, audit, auditors, disk, feedback, proof, register, witness
from .checks import run_checks
from .errors import BadStorage, NotApproved, TailorError, Unreadable
from .planner import EMPTY, TOO_SHORT, TWO_WAYS, Plan, Planner, Scores, notes_of
from .reader import Resume, plain
from .render import compose, specs_for
from .storage import Bank, find_files, load, plainly
from .style import Style, measure, white_space

log = logging.getLogger("resume_tailor")

VERSION = "3"                       # raised when the same input should give another résumé (a kept one is then not reused)
LOOKS = 3                           # looks of Claude at the page while it is made; what the last one sees is final
ROUNDS = 3                          # pages an audit may ask for when it finds one achievement told twice
_cache: dict[tuple, tuple[Bank, Style]] = {}
_rehearsed: dict[str, tuple[dict[str, str], dict[str, list[str]]]] = {}      # state of a storage -> what rehearsed() found
_proven: dict[tuple, str] = {}      # state of a kept file -> what was wrong with it ("" = proven)
_lock = threading.Lock()


@dataclass
class Job:
    description: str
    company: str = ""
    title: str = ""
    key: str = ""                   # the caller's own id of the job: asked again, the kept résumé is given back


@dataclass
class Result:
    pdf: Path
    folder: Path
    text: str
    closest_resume: str
    reason: str
    dollars: float | None
    reused: bool = False
    record: dict = field(default_factory=dict)


@dataclass
class Revision:
    """What became of your feedback: each wish with its answer, and the résumé that counts now."""
    result: Result | None
    changed: bool
    answers: list[dict]              # {"asked", "done", "answer"}


@dataclass
class Approved:
    """A kept résumé that was proven a moment ago. Hand over `path`; `data` are the bytes that were proven."""
    path: Path
    data: bytes
    sha256: str
    record: dict
    text: str


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def posting_mark(job: Job) -> str:
    """The same posting, read again: its words, not its spaces or signs."""
    return sha(" ".join(re.findall(r"\w+", f"{job.company} {job.title} {job.description}".lower())).encode())


def open_storage(storage: str | Path | list, out: str | Path | None = None) -> tuple[Bank, Style]:
    """The bank and the house format of a storage (read once per state of its files). out: the folder of the kept pages — a
    copy of one of them is no stored résumé, whatever its name."""
    files, made = find_files(storage), audit.marks(Path(out)) if out else frozenset()
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files)
    with _lock:
        if key not in _cache or any(r.sha in made for r in _cache[key][0].resumes):
            bank = load(files, made)
            _cache.clear()
            _cache[key] = (bank, measure(bank.resumes))
        return _cache[key]


# ---- what was made before --------------------------------------------------------------------------------------------
def _this(job: Job, bank_sha: str) -> dict:
    """This very job: the same posting, the same stored résumés, the same program."""
    return {"job_key": job.key, "bank": bank_sha, "version": VERSION, "posting": posting_mark(job)}


def _of(job: Job, bank_sha: str, rows: list[dict]) -> list[dict]:
    """The rows (of the index, of the costs) of this very job, newest first."""
    want = _this(job, bank_sha).items()
    return [r for r in reversed(rows) if job.key and all(r.get(k) == v for k, v in want)]


def find_kept(out: Path, job: Job, bank_sha: str) -> dict | None:
    """The résumé approved earlier for this very job."""
    for row in _of(job, bank_sha, audit.index(Path(out))):
        if row.get("approved"):
            return audit.record(Path(out), row.get("folder") or "")
        if not row.get("after"):                             # (a change that did not pass leaves the version before it)
            return None
    return None


def failed(out: Path, job: Job, bank_sha: str) -> int:
    """How many tries for this very job were paid for in vain: pages that did not pass or were withdrawn, and tries that ended
    without a page (an auditor that gave no answer, no page possible)."""
    last: dict[str, dict] = {}
    for row in _of(job, bank_sha, audit.index(Path(out))):
        last.setdefault(row.get("folder") or "", row)
    return sum(not r.get("approved") for r in last.values()) + sum(
        not r.get("page") for r in _of(job, bank_sha, audit.costs(Path(out))))


def approved(out: str | Path, file: str) -> Approved:
    """The kept résumé of this name — if it is the approved one, unchanged, and still proven by your stored files (their
    copies are kept with it). Raises NotApproved, in plain words, otherwise (Unreadable: it cannot be opened just now). Ask
    this right before handing it to anybody."""
    out, name = Path(out), Path(file).name
    record = audit.find(out, name)
    if not record:
        raise NotApproved(f"{name} is not among the résumés made here")
    folder, seal = Path(record["folder"]), record.get("seal") or {}
    if not record.get("approved") or not seal:
        raise NotApproved(f"{name} is not approved: {record.get('problem') or 'it was made before the audit existed'}", folder)
    path = folder / record["file"]
    try:
        data = disk.read(path)
    except FileNotFoundError as e:
        raise NotApproved(f"{name} is no longer there", folder) from e
    except OSError as e:
        raise Unreadable(f"{name} cannot be opened now ({type(e).__name__}): is it open in another program?", folder) from e
    print_ = sha(data)
    if print_ != seal.get("sha256") or f"_{print_[:6]}.pdf" not in name:
        raise NotApproved(f"{name} is not the file that was approved: it was changed afterwards", folder)
    key = (str(path), print_, json.dumps(seal, sort_keys=True), len(record.get("checks", [])))
    if key not in _proven:
        _proven[key] = _prove_again(out, record, data)
    if _proven[key]:
        raise NotApproved(f"{name}: {_proven[key]}", folder)
    return Approved(path, data, print_, record, record["text"])


def _proved(data: bytes, stored: list, like: str, without: tuple = ()) -> tuple[list[register.Check], list[dict]]:
    """The proof (proof.prove) — once more where nothing is wrong but a check that broke down (the memory was short). like: the
    key of the résumé the page follows."""
    checks, found = proof.prove(data, stored, like, without)
    return proof.prove(data, stored, like, without) if _only_stopped(checks) else (checks, found)


def _only_stopped(checks: list[register.Check]) -> bool:
    return any(c.stopped for c in checks) and all(c.ok or c.stopped for c in checks)


def _prove_again(out: Path, record: dict, data: bytes) -> str:
    needed = {**register.CHECKS, **register.PROOF, **register.AUDITORS}
    kept = [register.Check(c["id"], c["ok"], c["detail"], c["looked_at"]) for c in record.get("checks", []) if "id" in c]
    why = register.problem(kept, needed)
    if why:
        return why
    try:
        stored = [(f"{k}.pdf", audit.source(out, v)) for k, v in record["seal"]["sources"].items()]
    except (FileNotFoundError, ValueError) as e:
        return f"the stored résumés it was copied from are no longer there ({e})"
    except OSError as e:
        raise Unreadable(f"{record['file']}: the kept copy of a stored résumé cannot be opened now ({type(e).__name__})",
                         Path(record["folder"])) from e
    checks, _ = _proved(data, stored, record.get("spacing_of") or "")
    if _only_stopped(checks):                                # (it says nothing about the page: asked again next time)
        raise Unreadable(f"{record['file']} could not be proven just now: {next(c.detail for c in checks if c.stopped)}",
                         Path(record["folder"]))
    return register.problem(checks, register.PROOF)


def audit_texts(kept: dict | str | Path) -> tuple:
    """For an auditor of the caller's own: what auditors.audit_content reads (proof.as_text), from the kept files.
    kept: a record or its folder."""
    folder = Path(kept["folder"] if isinstance(kept, dict) else kept)
    record = kept if isinstance(kept, dict) else audit.record(folder.parent, folder.name)
    try:
        page = proof.read(record["file"], disk.read(folder / record["file"]), picture=False)
        stored = [proof.read(k, audit.source(folder.parent, v), picture=False) for k, v in record["seal"]["sources"].items()]
    except FileNotFoundError:
        raise
    except OSError as e:
        raise Unreadable(f"{record['file']} cannot be read just now ({type(e).__name__})", folder) from e
    return proof.as_text(page, stored)


# ---- before anything is paid for -------------------------------------------------------------------------------------
# what the checks say of a page made without any AI -> why there can be no page in this format, and what can be done about it ({}:
# the place on the page that the check names: the group of the pattern, else what stands first in quotes). The first one that
# fits is said.
WHY = (
    (r"finds no dates|(?:jobs|schools) read", "programs that read applications do not find the dates of {}",
     "let the line under the employer's or school's name end with them, like “Jun. 2025 – Aug. 2025”"),
    (r"sections read", "programs that read applications do not know one of its section titles",
     "use the usual names, like Education, Experience, Projects and Skills"),
    (r"in the first lines|no (?:e-mail|phone number)|(?:phone|e-mail) read", "programs that read applications do not find your "
     "contact details at the top of it", "write your e-mail address and your phone number there as plain text"),
    (r"^the ([A-Z]\w+) of .* stands there twice", "its {} stands there in two places, with another value in one of them",
     "write it once, and the same way in all files"),
    (r"stands there twice", "{} stands on it twice", "leave it there once"),
    (r"^(“.*” has letters of two sizes \(.*?\))", "{}", "give each row one size, without small capitals"),
    (r"^(“.*” stands [\d.]+ pt below the row above it, others of its kind [\d.]+)", "the space between its rows is uneven ({})",
     "set one space between all entries, one between all bullets and one above all titles"),
    (r"^(“.*” ends \d+ pt before the right edge)", "its bullets have an indent at the right ({})", "take that indent away"),
    (r"lines? stands? above its section titles", "its section titles have a line above them", "draw the line under each title"),
    (r"is not built like", "the heading {} is not built like the others of its section", "write the headings of a section in the "
     "same rows"),
    (r"is not written like the headings of", "the heading {} is not written like the others of its section", "write names, places and "
     "dates in one way"),
    (r"texts? in its row, in .* [3-9]", "{} is a row of three texts side by side", "let a row have two at most, one at the left edge "
     "and one at the right edge"),
    (r"ends at .* pt, in", "the dates and places at the right do not end at one edge ({})", "set them at a right-aligned tab stop"),
    (r"is not as it is in .* \((“.”)\)", "its bullets are {}", "use the round bullet “•”"),
    (r"is written in", "{} is not written like the other rows of its kind", "give them one size and one colour"),
    (r"begins at .* pt, in", "{} does not begin where the other rows of its kind begin", "give them the same indent"),
    (r"the bullet of", "the bullet of {} is not like the others", "use one bullet everywhere, in one colour and with one indent"),
    (r"stretched", "its rows are stretched to the full width, like {}", "align the text at the left instead of justifying it"),
    (r"lines? under “", "the lines under its section titles are not drawn once and all alike ({})", "draw one line under each title"),
    (r"^(.*), which all your files have, is missing", "a page made like it can lack {}, which all your files have, but not under titles "
     "of one kind", "write it the same way on all of them, under the same title"),
    (r"which no such row|of a kind that", "{} is written in other rows than on your other files", "write it the same way "
     "on all of them"),
    (r"^the (?:name|phone number|e-mail|address) .* most of your files", "none of your files has your name, phone number, e-mail and "
     "addresses all as most of them have them", "write your contact lines the same way in all files"),
    (r"^the line under a link in|^a link in", "its links are not underlined as links are elsewhere on it ({})", "underline all of them "
     "with the program's own underline, or none"),
    (r"the text of .* is not whole", "a word is broken at the end of a line of its paragraph",
     "let that word stand whole on one line"))
AGAIN = "save it as a PDF from Word or Google Docs, with one column of text in Calibri or Times New Roman"


def rehearsed(bank: Bank, style: Style, out: str | Path | None = None, say: Callable[[str], None] | None = None) -> dict[str, str]:
    """In the format of which stored résumé can a page be made? -> file -> "", or why not, in one sentence with the next step. For
    each of them pages are made without any AI, one of its own lines and some of the lines of all files (_free), and every one
    must pass the maker's checks and the proof: what these refuse in a rehearsal they would refuse after the AI was paid too. An
    entry or a line of another file that they find unlike this one stays off its pages (Bank.kept_off, filled here); it is no reason
    against the format. Each of these pages takes a second or two: say(sentence) is called before it.
    Kept (in the folder `out`) for this state of the storage and this version of the program, so it is done once."""
    kept = _rehearsed.get(bank.state) or (audit.rehearsal(Path(out), bank.state, VERSION) if out else None)
    if kept and kept[0].keys() != {r.key for r in bank.resumes}:
        kept = None
    if kept is None:
        stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
        bank.kept_off.clear()
        found = {r.key: _rehearse(bank, style, r, stored, say or (lambda m: None)) for r in bank.resumes}
        kept = {k: v or "" for k, v in found.items()}, {k: sorted(v) for k, v in bank.kept_off.items() if v}
        if None in found.values():                           # (a check broke down: it says nothing, and is asked again next time)
            return kept[0]
    if out and audit.rehearsal(Path(out), bank.state, VERSION) != kept:
        with contextlib.suppress(OSError):
            audit.note_rehearsal(Path(out), bank.state, VERSION, *kept)
    _rehearsed[bank.state] = kept
    bank.kept_off.update({k: set(v) for k, v in kept[1].items()})
    return kept[0]


def _free(bank: Bank, key: str) -> list[dict[str, int]]:
    """What an AI could think of the lines, so that pages of every sort come out: the other files' lines, the long ones, the short
    ones, as few as possible, and a mixture (always the same one). _rehearse adds what has not stood on any of them."""
    lines = [bank.line(i) for i in bank.line_ids]
    most = max(ln.printed for ln in lines)

    def mixed(n: int, i: str) -> int:
        return int(sha(f"{n} {i}".encode())[:4], 16) % 96
    return [{ln.id: 20 if key in ln.sources else 90 for ln in lines}, {ln.id: 90 * ln.printed // most for ln in lines},
            {ln.id: 90 // ln.printed for ln in lines}, {ln.id: -30 for ln in lines}, {ln.id: mixed(1, ln.id) for ln in lines}]


def _rehearse(bank: Bank, style: Style, r: Resume, stored: list[proof.Paper], say: Callable[[str], None]) -> str | None:
    key, there = r.key, {}
    never = proof.no_copy(next(f for f in stored if f.name == r.path.name))      # (whatever stands on a page)
    if any(never.values()):
        return _why([p for said in never.values() for p in said])
    if said := bank.other_contact(key):
        return f"No page can be made in its format: {said}."
    for e in [e for s in r.sections for e in s.entries]:     # (no page shows anything twice, though the file does)
        for text, name in ([(e.header.text, plain(e.header.left))] if e.header else []) + [(b.text, b.text) for b in e.bullets]:
            if plainly(text) in there:
                return _why([f"“{name[:50]}” stands there twice"])
            there[plainly(text)] = True
    others = {ln.id for e in bank.entries for ln in e.lines if key not in ln.sources}
    unasked, made, stopped = dict.fromkeys(bank.unproven, "not asked in a rehearsal"), [], False
    todo: list[tuple[dict | None, str]] = [(x, key) for x in (dict.fromkeys(bank.line_ids, 50), *_free(bank, key), None)]
    slots = {r2.key: [bank.slot_of(r2, s) for s in r2.sections] for r2 in bank.resumes}
    # (a job may be closest to another file: what stands on a page then under a title that this one has not)
    todo += [({ln.id: 90 if k in ln.sources else 20 for e in bank.entries for ln in e.lines}, k) for k in slots
             if set(slots[k]) - set(slots[key])]
    seen, again = set(), 0
    while todo:
        relevance, closest = todo[0]
        relevance = relevance or {i: 5 if i in seen or i not in others else 90 for i in bank.line_ids}
        scores = Scores(relevance, {}, {}, closest)
        try:
            try:                                             # (first its own lines; where they give no page: with the others')
                plan, look = choose(bank, style, scores, feedback.Want(hide=set() if made else others, like=key))
            except NotApproved:
                plan, look = choose(bank, style, scores, feedback.Want(like=key))
            if _shape(plan, look) in made:
                todo.pop(0)
                continue
            say(f"Trying the format of {r.path.name} (no AI){f', page {len(made) + 1}' if made else ''}")
            pdf, specs = draw(bank, look, plan)
        except NotApproved as e:
            if closest != key:                               # (its own page can be made: that is what counts)
                todo.pop(0)
                continue
            step = ("add another résumé, or more lines to this one" if str(e) == TOO_SHORT or "too few for one page" in str(e) else
                    "write it the same way in both" if any(x in str(e) for x in TWO_WAYS) else
                    "take that title out, or write under it what belongs there" if EMPTY in str(e) else "leave a line out of it")
            return f"No page can be made in its format: {str(e)[:1].lower()}{str(e)[1:]}; {step}."
        # (that a picture shows its text is proven once: it takes longest, and does not depend on which lines are chosen)
        checks = _proved(pdf, stored, key, ("picture",) if made else ())[0] + run_checks(pdf, specs, plan, bank, look, unasked)
        said = [p for c in checks if not c.ok and not c.stopped for p in c.problems]
        stopped = stopped or any(c.stopped for c in checks)
        away = _of_others(plan, key, said) or {i for _, ps in plan.sections for p in ps if closest != key and p.entry.slot not in slots[key]
                                               for i in (p.entry.id, *(ln.id for ln in p.lines))} if said else set()
        if away - bank.kept_off.get(key, set()) and again < 40:
            log.info("%s: %s stay off its pages: %s", key, ", ".join(sorted(away)), "; ".join(said))
            bank.kept_off.setdefault(key, set()).update(away)
            again += 1
            continue                                         # (the same page once more, without them)
        if said:
            log.info("%s: no page in its format: %s", key, "; ".join(said))
            return _why(said)
        made.append(_shape(plan, look))
        seen.update(plan.line_ids)
        todo.pop(0)
    return None if stopped else ""


def _of_others(plan: Plan, key: str, said: list[str]) -> set[str]:
    """The entries and lines of other files that the checks name in what they say of a page made like this one (key)."""
    def bare(text: str) -> str:
        return re.sub(r"[\W_]", "", text).lower()
    named = [x for p in said for q in re.findall("“([^”]+)”", p) if len(x := bare(q)) > 5]
    away = set()
    for p in (p for _, ps in plan.sections for p in ps):
        away |= {ln.id for ln in p.lines if key not in ln.sources and any(x in bare(ln.text) for x in named)}
        if p.header and key not in p.entry.seen_in and any(x in bare(p.header.header.text) for x in named):
            away.add(p.entry.id)
    return away


def _why(said: list[str]) -> str:
    why, todo, place = next(((why, todo, m.group(1) if m.groups() else (re.search("“[^”]+”", p) or ["an entry"])[0])
                             for sign, why, todo in WHY for p in said if (m := re.search(sign, p))), (
        f"a page drawn like it does not come out exactly the same ({said[0]})", AGAIN, ""))
    return f"No page can be made in its format: {why.format(place)}; {todo}."


def _usable(bank: Bank, style: Style, out: Path, say: Callable[[str], None] | None = None) -> Bank:
    """The bank with what the rehearsal says: the lines of every file stay, the page follows one in whose format it can be
    made. Raises BadStorage where there is none."""
    said = rehearsed(bank, style, out, say)
    if all(said.values()):
        raise BadStorage("No usable résumé in the storage — " + " ".join(f"{r.path.name}: {said[r.key]}" for r in bank.resumes))
    return replace(bank, unfit={k: v for k, v in said.items() if v})


def storage_state(storage: str | Path | list, out: str | Path | None = None, say: Callable[[str], None] | None = None) -> dict:
    """What a person should know about a storage before a résumé is made from it (free, nothing is sent; the first time for each
    state of the files it takes some seconds). "formats" has one row for each résumé that is used: "ok": can a page be
    made in its format? "said": if not, why, in one sentence with the next step (its lines are used all the same) · "notes": what
    else there is to know about it. "ready": can a page be made at all? say(sentence) is called before each page it tries. Raises
    BadStorage where no file can be read."""
    bank, style = open_storage(storage, out)
    said = rehearsed(bank, style, out, say)
    return {"resumes": [r.path.name for r in bank.resumes], "skipped": bank.skipped, "conflicts": bank.conflicts,
            "entries": sum(bool(e.headers) for e in bank.entries), "lines": len(bank.line_ids), "ready": not all(said.values()),
            "formats": [{"file": r.path.name, "ok": not said[r.key], "said": said[r.key], "notes": notes_of(bank, style, r.key)
                         + ([] if said[r.key] else _room(r, style.like(r.key)))} for r in bank.resumes]}


def _room(r, style: Style) -> list[str]:
    share = full(r.data, style, r.pictures)
    return [f"Its page is {share} % full: a page made like it begins at the top too, and may have room left at the bottom."
            ] if share < FULL else []


FULL = 90                           # per cent: with less text a page is said to be not full


def full(data: bytes, style: Style, pictures: list = ()) -> int:
    """How much of the height that text may take is taken, in per cent. (A page that is centred is always full.)"""
    if style.top is None:
        return 100
    _, top, _, bottom = white_space(data, 4, pictures)
    return min(100, round(100 * (style.page[1] - top - bottom) / (style.page[1] - top - style.low)))


# ---- making one ------------------------------------------------------------------------------------------------------
def certified(bank: Bank, out: Path, claude, say) -> tuple[dict[str, str], dict[str, str]]:
    """A stored file in fonts the program does not have cannot be drawn again to prove its picture. The proofreader types it
    off its picture instead — once for each file, the result is kept. -> (file -> how it was proven, file -> objection)"""
    good, bad = {}, {}
    for r in bank.resumes:
        if r.key not in bank.unproven:
            continue
        kept = audit.reading(out, r.sha)
        if not kept or not kept["ok"] and kept["tries"] < 2:
            say(f"The proofreader is reading {r.path.name} (once for each stored file)")
            seen = auditors.proofread(claude.look, r.data, name="proofreader (stored file)")
            kept = {"file": r.path.name, "ok": seen.ok, "said": seen.said, "model": claude.model, "objections": seen.objections,
                    "tries": (kept or {}).get("tries", 0) + 1, "at": audit.now()}
            audit.note_reading(out, r.sha, kept)
        if kept["ok"]:
            good[r.key] = f"{kept['said']} ({kept['at'][:10]})"
        else:
            bad[r.key] = "; ".join(f"{o['where']}: {o['what']}" for o in kept["objections"][:2]) or kept["said"]
    return good, bad


@dataclass
class _Desk:
    """What one résumé is made with."""
    out: Path
    claude: analyst.Analyst
    say: Callable[[str], None]
    bank: Bank
    style: Style
    whole: str                      # the fingerprint of the storage as it is (files left out included)
    readings: dict[str, str]
    started: float
    cost_noted: bool = False


def _desk(storage, out: Path, claude, say, started: float) -> _Desk:
    bank, style = open_storage(storage, out)
    whole = bank.sha
    bank = _usable(bank, style, out, say)
    readings, unread = certified(bank, out, claude, say)
    if unread:                                               # its picture does not show its text: its lines are not used
        rest = [r.path for r in bank.resumes if r.key not in unread]
        if not rest:
            raise BadStorage("The proofreader could not confirm any stored résumé: " + "; ".join(unread.values()))
        bank, style = open_storage(rest, out)
        bank = _usable(bank, style, out, say)
        bank = replace(bank, skipped=bank.skipped + [(f"{k}.pdf", w) for k, w in unread.items()])
    known, open_ = audit.judged(out, bank), {frozenset(p) for p in bank.unsure}      # (only what may be judged is untied by a “no”)
    bank = replace(bank, overlaps=(bank.overlaps | {p for p, same in known.items() if same}) - {
        p for p, same in known.items() if not same and p in open_},
                   unsure=[p for p in bank.unsure if frozenset(p) not in known])
    return _Desk(out, claude, say, bank, style, whole, readings, started)


def _analysed(d: _Desk, job: Job, posting: str) -> tuple[Scores, dict]:
    d.say(f"{d.claude.who} is reading the job and scoring {len(d.bank.line_ids)} stored lines")
    scores, facts = d.claude.analyse(d.bank, job.company, job.title, posting)
    if not facts["enough_information"] and len(posting) < 400:
        raise TailorError("This text does not describe a job — paste the job description")
    facts["company"], facts["title"] = job.company or facts["company"], job.title or facts["title"]
    told = {d.bank.unsure[int(x["pair"][1:]) - 1]: x["same"] for x in facts.pop("pairs", [])}
    if told:                                                 # (a pair nobody judged stays apart: never both on one page)
        audit.note_pairs(d.out, d.bank, told, d.claude.model)
        d.bank = replace(d.bank, unsure=[], overlaps=d.bank.overlaps - {frozenset(p) for p, same in told.items() if not same})
    return scores, facts


def _noted(job: str, out: Path, claude, desk: _Desk | None, error: TailorError | None, **this) -> None:
    """What a try cost that ended without a page. known: it came to a page that had been refused before."""
    if not (desk and desk.cost_noted) and claude.usage.calls:
        known = getattr(error, "folder", None)
        audit.note_cost(out, claude.usage.dollars, f"{job} (no résumé{f': {error}' if error else ''})"[:300],
                        known=known.name if known else "", **this)


def tailor(job: Job, storage: str | Path | list, out: str | Path, claude: analyst.Analyst | None = None,
           api_key: str = "", model: str = "", effort: str = "", say: Callable[[str], None] = lambda m: None) -> Result:
    """-> the approved résumé. Raises a TailorError that says why there is none (NotApproved: the page is kept in the
    audit folder, marked, and must not be used)."""
    started, out = time.time(), Path(out)
    posting = (job.description or "").strip()
    say("Reading your stored résumés")
    whole = open_storage(storage, out)[0].sha
    kept = find_kept(out, job, whole)
    if kept:
        try:
            say("Proving the résumé made earlier for this job once more")
            return _result(kept, approved(out, kept["file"]).path.parent, reused=True)
        except Unreadable:
            raise
        except NotApproved as e:
            audit.withdraw(Path(kept["folder"]), str(e))
    if len(f"{job.title} {posting}".strip()) < 40:
        raise TailorError("The job text is too short to tailor a résumé to it")
    audit.can_write(out)
    claude = claude or analyst.Claude(api_key, model, effort)
    d, why = None, None
    try:
        d = _desk(storage, out, claude, say, started)
        scores, facts = _analysed(d, job, posting)
        said, rows = audit.said_for(out, job.key, posting_mark(job)), []
        always = [w["text"] for w in audit.wishes(out)]
        if always or said:                                   # what you said before, for every résumé or about this very job
            say("Taking in what you said before")
            got = claude.adapt(d.bank, "", facts, posting, always + said)
            rows, scores = feedback.add([], got), feedback.weigh(scores, got["relevance"])
        return _make(d, job, posting, scores, facts, rows, {"said": said})
    except TailorError as e:
        why = e
        raise
    finally:
        _noted(f"{job.company} — {job.title}", out, claude, d, why, **_this(job, whole))


def revise(file: str, said: str, storage: str | Path | list, out: str | Path, claude: analyst.Analyst | None = None,
           api_key: str = "", model: str = "", effort: str = "", say: Callable[[str], None] = lambda m: None,
           always: bool = False) -> Revision:
    """You read the résumé `file` and said what should change. -> what became of it; a changed résumé passed the whole gate.
    always: keep it in mind for every later résumé too. Raises like tailor(); the version before stays as it is."""
    started, out, said = time.time(), Path(out), " ".join((said or "").split())[:2000]
    if len(said) < 3:
        raise TailorError("Say what should change")
    before = audit.find(out, Path(file).name)
    if not before or not before.get("analysis"):
        raise TailorError("This résumé was made before feedback was possible — make it once more")
    folder = Path(before["folder"])
    posting = (folder / "posting.txt").read_text(encoding="utf-8")
    job = Job(posting, before["company"], before["title"], before.get("job_key") or "")
    audit.can_write(out)
    claude = claude or analyst.Claude(api_key, model, effort)
    d, why = None, None
    try:
        say("Reading your stored résumés")
        d = _desk(storage, out, claude, say, started)
        heard = [*before.get("said", []), said]
        if (before["bank"], before["version"]) == (d.whole, VERSION):
            facts, earlier, texts = before["analysis"], before["wishes"], [said]
            scores = feedback.weigh(analyst.scores_of(facts, d.bank, f"{job.title} {posting}"), before["weights"])
            page = analyst.as_shown([(x["id"], scores.relevance[x["id"]], x["text"]) for s in before["shown"]
                                     for e in s["entries"] for x in e["lines"]])
        else:                                                # your files changed since: the job is read anew
            scores, facts = _analysed(d, job, posting)
            earlier, page, texts = [], "", [*(w["text"] for w in audit.wishes(out)), *heard]
        say(f"{claude.who} is taking in what you said")
        named = [w for w in earlier if w["asked"]]
        got = claude.adapt(d.bank, page, facts, posting, texts, named)
        gone = [named[i - 1] for i in got["replaced"] if i <= len(named)]
        new = feedback.add([], got)
        rows = [w for w in earlier if w not in gone and not feedback.undone(w, new, d.bank)] + new
        scores = feedback.weigh(scores, got["relevance"])
        more = {"said": heard, "after": before["file"], "family": before.get("family") or before["tag"],
                "new_wishes": len(got["wishes"])}
        if always and (got["relevance"] or any(w["possible"] for w in got["wishes"])):
            audit.set_wishes(out, [*(w["text"] for w in audit.wishes(out)), said])
        if page and not got["relevance"] and not any(w["possible"] for w in got["wishes"]):
            return _unchanged(d, before, folder, said, [{"asked": w["asked"], "done": False, "answer": w["answer"]}
                                                        for w in got["wishes"]])
        try:
            r = _make(d, job, posting, scores, facts, rows, more, before if page else None)
        except _Same as same:
            return _unchanged(d, before, folder, said, same.answers[-len(got["wishes"]):])
        return Revision(r, True, r.record["answers"][-len(got["wishes"]):])
    except TailorError as e:
        why = e
        raise
    finally:
        _noted(f"{job.company} — {job.title}: feedback", out, claude, d, why)


class _Same(Exception):
    """The wishes lead to the page that is there already."""

    def __init__(self, answers: list[dict]):
        self.answers = answers


def _unchanged(d: _Desk, before: dict, folder: Path, said: str, answers: list[dict]) -> Revision:
    r = audit.answered(folder, said, answers)
    audit.note_cost(d.out, d.claude.usage.dollars, f"{before['company']} — {before['title']}: feedback, nothing changed")
    d.cost_noted = True
    return Revision(_result({**r, "folder": str(folder)}, folder) if r["approved"] else None, False, answers)


def _shape(plan: Plan, look: Style) -> list:
    return [look.model, *(x for t, ps in plan.sections for x in (t, *(p.header.id for p in ps if p.header))), *plan.line_ids]


def _not_refused_before(d: _Desk, plan: Plan) -> None:
    """The very page an auditor refused before is refused at once: asked again, an auditor could miss the fault this time."""
    mark = audit.content_mark(audit.plain_text(plan.sections, d.bank))
    row = audit.refused_before(d.out, d.whole, VERSION, mark)
    if row:
        raise NotApproved(f"Not made again — exactly this page was refused before: {row['refused']}", d.out / row["folder"])


def _make(d: _Desk, job: Job, posting: str, scores: Scores, facts: dict, rows: list[dict], more: dict,
          before: dict | None = None) -> Result:
    """The page, its audit, its seal, its folder."""
    out, claude, say, bank = d.out, d.claude, d.say, d.bank
    stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
    steps: list[str] = []
    for round_ in range(1, ROUNDS + 1):
        plan, look, pdf, specs, review, rows = _build(d, scores, facts, posting, steps, rows, before)
        say("Checking the finished page")
        checks = run_checks(pdf, specs, plan, bank, look, d.readings)
        say("Proving it from your files alone")
        proven, found = _proved(pdf, stored, look.model)
        checks += proven
        problem = register.problem(checks, {**register.CHECKS, **register.PROOF})
        opinions: list[auditors.Opinion] = []
        if problem:
            break
        if not review["page_looks_right"]:
            problem = f"{claude.who} sees a fault on the page: {review['visual_fault']}"
            break
        say("Three auditors are looking at the page: proofreader, format inspector, content auditor")
        opinions = _audited(claude, pdf, bank, stored)
        twice = _as_ids([p for o in opinions for p in o.twice], pdf, stored, plan.line_ids, bank)
        if not twice or round_ == ROUNDS or any(not o.ok for o in opinions if not o.twice):
            break
        audit.note_pairs(out, bank, {p: True for p in twice}, "content auditor")     # (no later page can hold both)
        bank = d.bank = replace(bank, overlaps=bank.overlaps | {frozenset(p) for p in twice})
        steps += [f"{a} and {b} are not shown together: the content auditor found the same achievement in both" for a, b in twice]
    checks += [register.result(_aid(o), [f"{x['where']}: {x['what']}" for x in o.objections], o.said, o.looked_at)
               for o in opinions]
    problem = problem or register.problem(checks, register.ALL)
    print_, text = sha(pdf), audit.plain_text(plan.sections, bank)
    name = audit.pdf_name(facts["company"], print_[:6])
    record = {
        **_this(job, d.whole), "tag": print_[:6], "content": audit.content_mark(text),
        "approved": not problem, "problem": problem, "company": facts["company"], "title": facts["title"],
        "made_at": audit.now(), "file": name if not problem else f"NOT-APPROVED_{name}",
        "seal": {"sha256": print_, "size": len(pdf), "sources": {r.key: r.sha for r in bank.resumes}, "sealed_at": audit.now()},
        "closest_resume": scores.closest, "spacing_of": look.model, "model": claude.model, "who": claude.who,
        "role_summary": facts["role_summary"], "verdict": review["verdict"],
        "said": [], "answers": feedback.outcome(rows, plan, look.model, bank), "after": "", "family": print_[:6], **more,
        "review_steps": steps, "checks": [c.as_dict() for c in checks],
        "auditors": [o.as_dict() for o in opinions], "found": found, "readings": d.readings,
        "resumes": [r.path.name for r in bank.resumes], "skipped": bank.skipped, "conflicts": bank.conflicts, "unfit": bank.unfit,
        "notes": notes_of(bank, look, look.model),
        "full": full(pdf, look), "calls": claude.usage.calls, "dollars": claude.usage.dollars,
        "seconds": round(time.time() - d.started, 1),
        "analysis": facts, "wishes": rows, "shape": _shape(plan, look),
        "weights": [{"id": i, "relevance": n} for i, n in scores.relevance.items()],
        "text": text, **audit.describe(bank, plan, scores, facts)}
    folder = audit.write(out, record, pdf, posting, {r.sha: r.data for r in bank.resumes})
    audit.note_cost(out, claude.usage.dollars, f"{facts['company']} — {facts['title']}", folder.name,
                    **({} if more.get("after") else _this(job, d.whole)))
    d.cost_noted = True
    if problem:
        raise NotApproved(f"Not handed over — {problem}", folder)
    try:
        written = disk.read(folder / name) == pdf            # what lies on the disk is what was approved
    except FileNotFoundError:
        written = False
    except OSError as e:
        raise Unreadable(f"{name} is made, but it cannot be opened just now ({type(e).__name__})", folder) from e
    if not written:
        audit.withdraw(folder, "the file on the disk is not the approved one")
        raise NotApproved("Not handed over — the file could not be written correctly", folder)
    say("Every check passed and no auditor objects: sealed")
    return _result(record, folder)


def _aid(o: auditors.Opinion) -> str:
    return o.auditor.lower()


def _audited(claude, pdf: bytes, bank: Bank, stored: list[proof.Paper]) -> list[auditors.Opinion]:
    page = proof.read("the page", pdf)
    texts = proof.as_text(page, stored)
    return auditors.together({
        "Proofreader": lambda: auditors.proofread(claude.look, pdf, page.sheet),
        "Format inspector": lambda: auditors.inspect(claude.look, pdf, [(r.path.name, r.data) for r in bank.resumes]),
        "Content auditor": lambda: auditors.audit_content(claude.look, *texts)}, claude.model)


def _as_ids(told: list, pdf: bytes, stored: list[proof.Paper], line_ids: list[str], bank: Bank) -> list[tuple[str, str]]:
    """What a content auditor calls the same achievement, as line ids of the bank (the page's lines stand in the order of
    line_ids). School and skills lines stay: a pair of those is an objection, never a swap (none is returned then)."""
    if not told:
        return []
    lines = proof.as_text(proof.read("the page", pdf, picture=False), stored)[3]
    ids, free = dict(zip(lines, line_ids)), {ln.id for e in bank.entries if e.kind in ("work", "project") for ln in e.lines}
    pairs = [(ids[a], ids[b]) for a, b in told if a in ids and b in ids]
    return pairs if all(set(p) & free and not bank.together(*p) for p in pairs) else []


def told_twice(out: str | Path, page: Approved, storage: str | Path | list, told: list, by: str) -> int:
    """An auditor of another program (auditors.audit_content with its own model) says that lines of this page tell the same
    achievement twice: no later page holds both. -> how many pairs were noted"""
    bank = open_storage(storage, out)[0]
    if page.record.get("bank") != bank.sha:
        return 0
    stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
    ids = [x["id"] for s in page.record["shown"] for e in s["entries"] for x in e["lines"]]
    pairs = _as_ids(told, page.data, stored, ids, bank)
    if pairs:
        audit.note_pairs(Path(out), bank, {p: True for p in pairs}, by)
    return len(pairs)


def _result(record: dict, folder: Path, reused: bool = False) -> Result:
    proven = [q["text"] for q in sorted(record["requirements"], key=lambda q: -q["importance"]) if q["shown_by"]]
    return Result(pdf=folder / record["file"], folder=folder, text=record["text"], closest_resume=record["closest_resume"],
                  reason=f"tailored to this job; it shows: {'; '.join(proven[:4])}"[:400], dollars=record["dollars"],
                  reused=reused, record=record)


def draw(bank: Bank, style: Style, plan: Plan) -> tuple[bytes, list]:
    name, contact = bank.person_in(style.model)
    sections = [(title, [(p.header.header if p.header else None, p.header.id if p.header else p.entry.id,
                          [(ln.id, ln.as_in(style.model), ln.rows_in(style.model) or ln.printed) for ln in p.lines]) for p in picks])
                for title, picks in plan.sections]
    person = plain(name)
    specs = specs_for(name, contact, sections, style)
    pdf, _ = compose(specs, style, {"title": f"{person} - Resume", "author": person})
    return pdf, specs


LIKE_CLOSEST = 15.0                 # worth of following the distances of the résumé closest to the job (planner.py's points)


def choose(bank: Bank, style: Style, scores: Scores, w: feedback.Want = feedback.Want()) -> tuple[Plan, Style]:
    """The best page, in the distances of ONE stored résumé: every one of them is tried (only yours, if you named one)."""
    best, why = None, None

    def tried(r, hide: set[str]) -> None:
        nonlocal best, why
        like = style.like(r.key)
        try:
            plan = Planner(bank, like, scores).plan(w.show, hide, w.entries, w.first)
        except NotApproved as e:
            why = why or e
            return
        worth = plan.value + (LIKE_CLOSEST if r.key == scores.closest else 0)
        if best is None or worth > best[0]:
            best = (worth, plan, like)
    those = [r for r in sorted(bank.resumes, key=lambda r: r.key != scores.closest)
             if (not w.like or r.key == w.like) and r.key not in bank.unfit]
    others = {r.key: {ln.id for e in bank.entries for ln in e.lines if r.key not in ln.sources} for r in those}
    for r in those:
        tried(r, w.hide)
    if best is None:                                         # (so many pairs exclude each other that the search, which keeps
        for r in those:                                      # only the best parts, finds none: the lines of one file alone fit)
            tried(r, w.hide | others[r.key])
    if best is None:
        raise why or NotApproved(bank.unfit.get(w.like) or f"There is no stored résumé named {w.like}")
    return best[1], best[2]


def _build(d: _Desk, scores: Scores, facts: dict, posting: str, steps: list[str], rows: list[dict], before: dict | None):
    """The page, and the model's look at exactly this page: a swap is applied only while another look remains. After your
    feedback there is one look and no swap: only what you asked for changes."""
    bank, style, claude, say = d.bank, d.style, d.claude, d.say
    say("Choosing the lines that show most of what the job asks for")
    plan, like, w = feedback.fit(lambda w: choose(bank, style, scores, w), rows, bank)
    if before and _shape(plan, like) == before["shape"]:
        new = feedback.outcome(rows, plan, like.model, bank)
        raise _Same([{**a, "answer": "The page already is so."} if a["done"] else a for a in new])
    pdf, specs = draw(bank, like, plan)
    asked = [r["asked"] for r in rows if r["asked"] and r["possible"]]
    looks, banned, swapped = 1 if before else LOOKS, set(), set()
    for n in range(1, looks + 1):
        _not_refused_before(d, plan)
        say(f"{claude.who} is looking at the page")
        review = claude.review(bank, plan, scores, facts, posting, auditors.picture(pdf, 144), last=n == looks, wishes=asked)
        changed = False
        for s in review["swaps"][:3] if n < looks else ():
            a, b, used = s["take_out"], s["put_in"], set(plan.line_ids)
            if a not in used or b in used or b in w.hide | banned or a in w.show | swapped:
                continue                                 # not a swap of this page, or it undoes an earlier one or a wish
            try:
                new, near = choose(bank, style, scores, w.swapped(a, b))
            except NotApproved:
                steps.append(f"{b} instead of {a}: not possible on one page in the house format")
                continue
            w, plan, like, changed = w.swapped(a, b), new, near, True
            banned.add(a)
            swapped.add(b)
            rows = [feedback.wish(show=[b], leave_out=[a]), *rows]
            steps.append(f"{b} instead of {a}: {s['why']}")
        if changed:
            pdf, specs = draw(bank, like, plan)
        elif review["page_looks_right"]:
            break
    return plan, like, pdf, specs, review, rows


__all__ = ["Approved", "BadStorage", "Job", "Result", "Revision", "approved", "audit_texts", "open_storage", "rehearsed", "revise",
           "storage_state", "tailor", "witness"]
