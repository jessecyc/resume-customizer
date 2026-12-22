"""One job + the résumé storage -> one approved résumé, sealed and kept with everything that shows it is right.

    read the storage (every file by two readers) -> Claude scores every stored line for the job -> the planner fills one page
    with the best lines -> the page is drawn in the house format -> Claude looks at it (its swaps are applied, the page drawn
    again, and looked at again: the last look is always at the final page) -> the gate -> the seal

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

import datetime as dt
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from . import analyst, audit, auditors, feedback, proof, register, witness
from .checks import run_checks
from .errors import BadStorage, NotApproved, TailorError, Unreadable
from .planner import Plan, Planner, Scores
from .reader import plain
from .render import compose, specs_for
from .storage import Bank, find_files, load
from .style import Style, measure

log = logging.getLogger("resume_tailor")

VERSION = "2"                       # raised when the same input should give another résumé (a kept one is then not reused)
LOOKS = 3                           # looks of Claude at the page while it is made; what the last one sees is final
ROUNDS = 3                          # pages an audit may ask for when it finds one achievement told twice
_cache: dict[tuple, tuple[Bank, Style]] = {}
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


def open_storage(storage: str | Path | list) -> tuple[Bank, Style]:
    """The bank and the house format of a storage (read once per state of its files)."""
    files = find_files(storage)
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files)
    with _lock:
        if key not in _cache:
            bank = load(files)
            _cache.clear()
            _cache[key] = (bank, measure(bank.resumes))
        return _cache[key]


# ---- what was made before --------------------------------------------------------------------------------------------
def _pages_for(out: Path, job: Job, bank_sha: str) -> list[dict]:
    """What was made for this very job — the same posting, the same stored résumés, the same program —, newest first."""
    want = (job.key, bank_sha, VERSION, posting_mark(job))
    return [r for r in reversed(audit.index(Path(out))) if job.key and
            (r.get("job_key"), r.get("bank"), r.get("version"), r.get("posting")) == want]


def find_kept(out: Path, job: Job, bank_sha: str) -> dict | None:
    """The résumé approved earlier for this very job."""
    for row in _pages_for(out, job, bank_sha):
        if row.get("approved"):
            return audit.record(Path(out), row.get("folder") or "")
        if not row.get("after"):                             # (a change that did not pass leaves the version before it)
            return None
    return None


def failed(out: Path, job: Job, bank_sha: str) -> int:
    """How many pages made for this very job did not pass, or were withdrawn."""
    last: dict[str, dict] = {}
    for row in _pages_for(out, job, bank_sha):
        last.setdefault(row.get("folder") or "", row)
    return sum(not r.get("approved") for r in last.values())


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
        data = _bytes(path)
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


def _bytes(path: Path) -> bytes:
    """(a virus scanner or a synchronising program holds a file for a moment)"""
    for wait in (0.2, 0.6, None):
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    raise AssertionError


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
    checks, _ = proof.prove(data, stored)
    return register.problem(checks, register.PROOF)


def audit_texts(kept: dict | str | Path) -> tuple[str, str, list[str], list[str]]:
    """For an auditor of the caller's own: (the stored résumés, the page with numbers, its entries, its lines), read from the
    kept files. kept: a record or its folder."""
    folder = Path(kept["folder"] if isinstance(kept, dict) else kept)
    record = kept if isinstance(kept, dict) else audit.record(folder.parent, folder.name)
    page = proof.read(record["file"], (folder / record["file"]).read_bytes(), picture=False)
    stored = [proof.read(k, audit.source(folder.parent, v), picture=False) for k, v in record["seal"]["sources"].items()]
    return proof.as_text(page, stored)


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
                    "tries": (kept or {}).get("tries", 0) + 1, "at": _now()}
            audit.note_reading(out, r.sha, kept)
        if kept["ok"]:
            good[r.key] = f"{kept['said']} ({kept['at'][:10]})"
        else:
            bad[r.key] = "; ".join(f"{o['where']}: {o['what']}" for o in kept["objections"][:2]) or kept["said"]
    return good, bad


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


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
    bank, style = open_storage(storage)
    whole = bank.sha
    readings, unread = certified(bank, out, claude, say)
    if unread:                                               # its picture does not show its text: its lines are not used
        rest = [r.path for r in bank.resumes if r.key not in unread]
        if not rest:
            raise BadStorage("The proofreader could not confirm any stored résumé: " + "; ".join(unread.values()))
        bank, style = open_storage(rest)
        bank = replace(bank, skipped=bank.skipped + [(f"{k}.pdf", w) for k, w in unread.items()])
    known = audit.judged(out, bank)
    bank = replace(bank, overlaps=(bank.overlaps | {p for p, same in known.items() if same}) - {p for p, same in known.items() if not same},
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


def _noted(job: str, d_out: Path, claude, desk: _Desk | None, why: str) -> None:
    if not (desk and desk.cost_noted) and claude.usage.calls:
        audit.note_cost(d_out, claude.usage.dollars, f"{job} (no résumé{f': {why}' if why else ''})"[:300])


def tailor(job: Job, storage: str | Path | list, out: str | Path, claude: analyst.Analyst | None = None,
           api_key: str = "", model: str = "", effort: str = "", say: Callable[[str], None] = lambda m: None) -> Result:
    """-> the approved résumé. Raises a TailorError that says why there is none (NotApproved: the page is kept in the
    audit folder, marked, and must not be used)."""
    started, out = time.time(), Path(out)
    posting = (job.description or "").strip()
    say("Reading your stored résumés")
    kept = find_kept(out, job, open_storage(storage)[0].sha)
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
    claude = claude or analyst.Claude(api_key, model, effort)
    d, why = None, ""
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
        why = str(e)
        raise
    finally:
        _noted(f"{job.company} — {job.title}", out, claude, d, why)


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
    claude = claude or analyst.Claude(api_key, model, effort)
    d, why = None, ""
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
        why = str(e)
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


def _make(d: _Desk, job: Job, posting: str, scores: Scores, facts: dict, rows: list[dict], more: dict,
          before: dict | None = None) -> Result:
    """The page, its audit, its seal, its folder."""
    out, claude, say, bank = d.out, d.claude, d.say, d.bank
    stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
    steps: list[str] = []
    for round_ in range(1, ROUNDS + 1):
        plan, look, pdf, specs, review, rows = _build(bank, d.style, scores, facts, posting, claude, say, steps, rows, before)
        say("Checking the finished page")
        checks = run_checks(pdf, specs, plan, bank, look, d.readings)
        say("Proving it from your files alone")
        proven, found = proof.prove(pdf, stored)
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
        twice = _pairs(opinions, pdf, stored, plan)
        if not twice or round_ == ROUNDS or any(not o.ok for o in opinions if not o.twice):
            break
        audit.note_pairs(out, bank, {p: True for p in twice}, "content auditor")     # (no later page can hold both)
        bank = d.bank = replace(bank, overlaps=bank.overlaps | {frozenset(p) for p in twice})
        steps += [f"{a} and {b} are not shown together: the content auditor found the same achievement in both" for a, b in twice]
    checks += [register.result(_aid(o), [f"{x['where']}: {x['what']}" for x in o.objections], o.said, o.looked_at)
               for o in opinions]
    problem = problem or register.problem(checks, register.ALL)
    print_ = sha(pdf)
    name = audit.pdf_name(facts["company"], print_[:6])
    record = {
        "version": VERSION, "job_key": job.key, "tag": print_[:6], "bank": d.whole, "posting": posting_mark(job),
        "approved": not problem, "problem": problem, "company": facts["company"], "title": facts["title"],
        "made_at": _now(), "file": name if not problem else f"NOT-APPROVED_{name}",
        "seal": {"sha256": print_, "size": len(pdf), "sources": {r.key: r.sha for r in bank.resumes}, "sealed_at": _now()},
        "closest_resume": scores.closest, "spacing_of": look.model, "model": claude.model, "who": claude.who,
        "role_summary": facts["role_summary"], "verdict": review["verdict"],
        "said": [], "answers": feedback.outcome(rows, plan, look.model, bank), "after": "", "family": print_[:6], **more,
        "review_steps": steps, "checks": [c.as_dict() for c in checks],
        "auditors": [o.as_dict() for o in opinions], "found": found, "readings": d.readings,
        "resumes": [r.path.name for r in bank.resumes], "skipped": bank.skipped, "conflicts": bank.conflicts,
        "calls": claude.usage.calls, "dollars": claude.usage.dollars, "seconds": round(time.time() - d.started, 1),
        "analysis": facts, "wishes": rows, "shape": _shape(plan, look),
        "weights": [{"id": i, "relevance": n} for i, n in scores.relevance.items()],
        "text": audit.plain_text(plan.sections, bank), **audit.describe(bank, plan, scores, facts)}
    folder = audit.write(out, record, pdf, posting, {r.sha: r.data for r in bank.resumes})
    audit.note_cost(out, claude.usage.dollars, f"{facts['company']} — {facts['title']}")
    d.cost_noted = True
    if problem:
        raise NotApproved(f"Not handed over — {problem}", folder)
    if (folder / name).read_bytes() != pdf:                  # what lies on the disk is what was approved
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


def _pairs(opinions: list[auditors.Opinion], pdf: bytes, stored: list[proof.Paper], plan: Plan) -> list[tuple[str, str]]:
    """What the content auditor calls the same achievement, as line ids of the bank.
    School and skills lines stay: a pair of those is an objection, never a swap."""
    free = {ln.id for _, ps in plan.sections for p in ps if p.entry.kind in ("work", "project") for ln in p.lines}
    return _as_ids([p for o in opinions for p in o.twice], pdf, stored, plan.line_ids, free)


def _as_ids(told: list, pdf: bytes, stored: list[proof.Paper], line_ids: list[str], free: set[str]) -> list[tuple[str, str]]:
    """Pairs of printed lines as line ids (the page's lines stand in the order of line_ids)."""
    if not told:
        return []
    lines = proof.as_text(proof.read("the page", pdf, picture=False), stored)[3]
    ids = dict(zip(lines, line_ids))
    pairs = [(ids[a], ids[b]) for a, b in told if a in ids and b in ids]
    return pairs if all(set(p) & free for p in pairs) else []


def told_twice(out: str | Path, page: Approved, storage: str | Path | list, told: list, by: str) -> int:
    """An auditor of another program (auditors.audit_content with its own model) says that lines of this page tell the same
    achievement twice: no later page holds both. -> how many pairs were noted"""
    bank = open_storage(storage)[0]
    if page.record.get("bank") != bank.sha:
        return 0
    stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
    free = {ln.id for e in bank.entries if e.kind in ("work", "project") for ln in e.lines}
    ids = [x["id"] for s in page.record["shown"] for e in s["entries"] for x in e["lines"]]
    pairs = _as_ids(told, page.data, stored, ids, free)
    if pairs:
        audit.note_pairs(Path(out), bank, {p: True for p in pairs}, by)
    return len(pairs)


def _result(record: dict, folder: Path, reused: bool = False) -> Result:
    proven = [q["text"] for q in sorted(record["requirements"], key=lambda q: -q["importance"]) if q["shown_by"]]
    return Result(pdf=folder / record["file"], folder=folder, text=record["text"], closest_resume=record["closest_resume"],
                  reason=f"tailored to this job; it shows: {'; '.join(proven[:4])}"[:400], dollars=record["dollars"],
                  reused=reused, record=record)


def draw(bank: Bank, style: Style, plan: Plan) -> tuple[bytes, list]:
    best = bank.person
    sections = [(title, [(p.header.header if p.header else None, p.header.id if p.header else p.entry.id,
                          [(ln.id, ln.runs, ln.printed) for ln in p.lines]) for p in picks])
                for title, picks in plan.sections]
    person = plain(best.name)
    specs = specs_for(best.name, best.contact, sections, style)
    pdf, _ = compose(specs, style, {"title": f"{person} - Resume", "author": person})
    return pdf, specs


LIKE_CLOSEST = 15.0                 # worth of following the distances of the résumé closest to the job (planner.py's points)


def choose(bank: Bank, style: Style, scores: Scores, w: feedback.Want = feedback.Want()) -> tuple[Plan, Style]:
    """The best page, in the distances of ONE stored résumé: every one of them is tried (only yours, if you named one)."""
    best, why = None, None
    for r in sorted(bank.resumes, key=lambda r: r.key != scores.closest):
        if w.like and r.key != w.like:
            continue
        like = style.like(r.key)
        try:
            plan = Planner(bank, like, scores).plan(w.show, w.hide, w.entries, w.first)
        except NotApproved as e:
            why = why or e
            continue
        worth = plan.value + (LIKE_CLOSEST if r.key == scores.closest else 0)
        if best is None or worth > best[0]:
            best = (worth, plan, like)
    if best is None:
        raise why or NotApproved(f"There is no stored résumé named {w.like}")
    return best[1], best[2]


def _build(bank: Bank, style: Style, scores: Scores, facts: dict, posting: str, claude, say, steps: list[str],
           rows: list[dict], before: dict | None):
    """The page, and the model's look at exactly this page: a swap is applied only while another look remains. After your
    feedback there is one look and no swap: only what you asked for changes."""
    say("Choosing the lines that show most of what the job asks for")
    plan, like, w = feedback.fit(lambda w: choose(bank, style, scores, w), rows, bank)
    if before and _shape(plan, like) == before["shape"]:
        new = feedback.outcome(rows, plan, like.model, bank)
        raise _Same([{**a, "answer": "The page already is so."} if a["done"] else a for a in new])
    pdf, specs = draw(bank, like, plan)
    asked = [r["asked"] for r in rows if r["asked"] and r["possible"]]
    looks, banned, swapped = 1 if before else LOOKS, set(), set()
    for n in range(1, looks + 1):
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


__all__ = ["Approved", "BadStorage", "Job", "Result", "Revision", "approved", "audit_texts", "open_storage", "revise", "tailor", "witness"]
