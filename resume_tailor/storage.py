"""The résumé storage as one bank of facts: every job, project, bullet and skills line of all stored résumés, each with the
file(s) it comes from. The same job told in several résumés is ONE entry here, with every wording kept; Claude picks
among these by id and the program copies the text — nothing else can ever get onto a tailored résumé."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import BadStorage
from . import intake
from .reader import Bullet, Header, Resume, Run, plain, read_resume

# files of the folder that are no résumé by their name (never read as one)
NOT_A_RESUME = re.compile(r"transcript|grade.?report|academic.?record|cover.?letter|writing.?sample|portfolio|certificat|"
                          r"diploma|recommendation|reference.?letter", re.I)
MADE = re.compile(r"^(NOT-APPROVED_)?Resume_(?:\w+_)?([0-9a-f]{6})\.pdf$")              # (audit.pdf_name)
STOP = set("a an and or of the to in on for by with from as at into its their his her each per that which using used via "
           "across through while enabling including new both two one".split())
# Every wording of every file is a line of its own and may be chosen. Two of them that tell the SAME achievement never stand
# together: from SURE on the shared content decides, between UNSURE and SURE the model that reads the job says it (engine.py)
SURE, UNSURE = 0.60, 0.25


@dataclass
class HeaderChoice:
    id: str
    header: Header
    sources: list[str]                    # résumé keys
    saved: float = 0.0                    # when the newest of those files was saved


@dataclass
class LineChoice:
    """One bullet / skills line of the storage."""
    id: str
    entry: str
    runs: list[Run]
    text: str
    sources: list[str]
    order: float                          # its place among its entry's lines (0 = first)
    printed: int = 1                      # how many lines it takes on the stored résumé
    leads: bool = False                   # it stands first under its heading in a stored résumé (others may lean on it)


@dataclass
class BankEntry:
    id: str
    kind: str                             # education | skills | work | project | other
    headers: list[HeaderChoice]
    lines: list[LineChoice]
    seen_in: dict[str, tuple[str, int]]   # résumé key -> (its section's title there, its place in that section)
    counts: list[int] = field(default_factory=list)      # how many lines it has in each résumé that shows it
    slot: str = ""                        # the section it belongs to on a tailored résumé (see Bank.slot_of)

    @property
    def name(self) -> str:
        return plain(self.agreed[0].header.left) if self.headers else ""

    @property
    def agreed(self) -> list["HeaderChoice"]:
        """The heading versions that say what most files say. Versions differ in the tools they name (any may be chosen), or
        in a fact — another degree name, another date —, and a fact is never chosen by the job: the one in most files is
        used, of two in equally many the one with its dates, then the one of the file saved last."""
        said: dict[tuple, list[HeaderChoice]] = {}
        for h in self.headers:
            said.setdefault(facts_of(h.header), []).append(h)
        return max(said.values(), key=lambda hs: (
            len(facts_of(hs[0].header)), sum(len(h.sources) for h in hs), max(h.saved for h in hs))) if said else []

    @property
    def dates(self) -> tuple[dt.date, dt.date] | None:
        for h in self.agreed:
            for _, right in [(h.header.left, h.header.right), *h.header.details]:
                d = parse_dates(plain(right))
                if d:
                    return d
        return None


@dataclass
class Bank:
    resumes: list[Resume]
    skipped: list[tuple[str, str]]        # (file, why it is not used)
    entries: list[BankEntry]
    overlaps: set[frozenset]              # pairs of line ids that tell the same thing: never both on one résumé
    sha: str
    unsure: list[tuple[str, str]] = field(default_factory=list)     # those of `overlaps` that nobody has judged yet
    unproven: list[str] = field(default_factory=list)    # files whose picture the program cannot draw again (intake.py)

    def entry(self, eid: str) -> BankEntry:
        return next(e for e in self.entries if e.id == eid)

    def line(self, lid: str) -> LineChoice:
        return self._lines()[lid]

    def slot_of(self, resume: Resume, section) -> str:
        return slot_name(self.resumes, section)

    @property
    def person(self) -> Resume:
        """The résumé whose name and contact line go on every tailored one: the contact details most stored résumés agree
        on (spaces and brackets aside), then the one with the most live links."""
        def details(r: Resume) -> tuple:
            return tuple(re.sub(r"[^a-z0-9@.+]", "", plain(c).lower()) for c in r.contact)
        votes = [details(r) for r in self.resumes]
        return max(self.resumes, key=lambda r: (votes.count(details(r)),
                                                sum(bool(x.uri) for c in r.contact for x in c)))

    @property
    def conflicts(self) -> list[str]:
        """Facts that differ between the stored résumés — a phone number, an e-mail, a degree's name, a date — in plain
        words, with the one that is used."""
        def parts(r: Resume) -> dict[str, str]:
            text = " ".join(plain(c) for c in r.contact)
            phone = re.search(r"\+?\(?\+?\d[\d ()-]{7,}\d", text)
            mail = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
            return {"phone number": phone.group(0) if phone else "", "e-mail": mail.group(0) if mail else ""}
        used, out = parts(self.person), []
        for r in self.resumes:
            for what, value in parts(r).items():
                if re.sub(r"[\W_]", "", value).lower() != re.sub(r"[\W_]", "", used[what]).lower():
                    out.append(f"{r.path.name} has another {what} ({value or 'none'}); tailored résumés use {used[what] or 'none'}")
        for e in self.entries:
            used_ = facts_of(e.agreed[0].header) if e.headers else ()
            for h in e.headers:
                mine = facts_of(h.header)
                if len(mine) == len(used_) and mine != used_:
                    a, b = next((x, y) for x, y in zip([v for row in mine for v in row], [v for row in used_ for v in row]) if x != y)
                    out.append(f"{', '.join(h.sources)} says “{a or 'nothing'}” under {e.name}; tailored résumés say “{b or 'nothing'}”")
        return out

    def _lines(self) -> dict[str, LineChoice]:
        return {ln.id: ln for e in self.entries for ln in e.lines}

    @property
    def line_ids(self) -> list[str]:
        return [ln.id for e in self.entries for ln in e.lines]


MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def facts_of(h: Header) -> tuple:
    """What a heading states — name and place, role and dates — without the tools it names."""
    return tuple((re.split(r"\s*\|\s*Tools?\b", plain(a))[0], plain(b)) for a, b in [(h.left, h.right), *h.details])


def parse_dates(text: str) -> tuple[dt.date, dt.date] | None:
    """"Jul. 2024 – Jan. 2025" -> (start, end); "Present" is the far future."""
    got = [dt.date(int(y), MONTHS[m[:3].lower()], 1) for m, y in re.findall(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{4})", text, re.I)]
    if not got:
        got = [dt.date(int(y), 1, 1) for y in re.findall(r"\b((?:19|20)\d{2})\b", text)]
    if not got:
        return None
    if re.search(r"present|current|now", text, re.I):
        got.append(dt.date(9999, 1, 1))
    return got[0], got[-1]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _name_words(h: Header) -> set[str]:
    return set(_tokens(re.sub(r"\(.*?\)", " ", plain(h.left)))) - STOP


def same_entry(a: Header, b: Header) -> bool:
    """The same job / school / project in two résumés: the same name (one may add the role: "Project Lead, X" / "X"), and
    neither the place nor the dates say otherwise."""
    wa, wb = _name_words(a), _name_words(b)
    small, big = sorted((wa, wb), key=len)
    if not small or not (wa == wb or (len(small) >= 3 and small <= big)):
        return False
    pa, pb = _tokens(plain(a.right)), _tokens(plain(b.right))
    if pa and pb and pa != pb and not (parse_dates(plain(a.right)) or parse_dates(plain(b.right))):
        return False
    da, db = (next((d for _, r in [(h.left, h.right), *h.details] if (d := parse_dates(plain(r)))), None)
              for h in (a, b))
    return not (da and db and da != db)


def _stem(w: str) -> str:
    for end in ("ations", "ation", "ings", "ing", "ies", "ied", "ed", "es", "s", "ion", "e"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[:-len(end)]
    return w


def _content(text: str) -> set[str]:
    return {_stem(w) for w in _tokens(text) if w not in STOP and len(w) > 1}


def likeness(a: str, b: str) -> float:
    """How much of the shorter wording's content the other one tells too (0..1); a shared figure weighs double."""
    ca, cb = _content(a), _content(b)

    def weight(ws):
        return sum(2 if any(c.isdigit() for c in w) else 1 for w in ws)
    low = min(weight(ca), weight(cb))
    return weight(ca & cb) / low if low else 0.0


def find_files(storage: str | Path | list) -> list[Path]:
    if isinstance(storage, (list, tuple)):
        return [Path(p) for p in storage]
    folder = Path(storage).expanduser()
    if not folder.is_dir():
        raise BadStorage(f"The résumé folder does not exist: {folder}")
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
                   and not p.name.startswith((".", "~"))), key=lambda p: p.name.lower())


def made_here(path: Path) -> bool:
    """A page this program made for one job, saved among the stored résumés: its name holds the beginning of its own sha256.
    It is a copy of some of your lines, not a résumé of its own."""
    m = MADE.match(path.name)
    return bool(m) and (bool(m[1]) or hashlib.sha256(path.read_bytes()).hexdigest().startswith(m[2]))


def load(storage: str | Path | list) -> Bank:
    """Every résumé PDF of the folder (or the listed files) -> the bank. A file that is no résumé, or that cannot be read
    with certainty, is left out and named in `skipped` — its text is never used half-read."""
    resumes, skipped, unproven = [], [], []
    for p in find_files(storage):
        if NOT_A_RESUME.search(p.stem):
            skipped.append((p.name, "by its name, no résumé"))
            continue
        try:
            if made_here(p):
                skipped.append((p.name, "it was made here for one job: only your own résumés are copied from"))
                continue
            r = read_resume(p)
            wrong, drawn = intake.examine(r)
            if wrong:
                raise BadStorage("; ".join(wrong))
            resumes.append(r)
            if not drawn:
                unproven.append(r.key)
        except (BadStorage, OSError) as e:
            skipped.append((p.name, str(e).removeprefix(f"{p.name}: ")))
    if not resumes:
        why = "; ".join(f"{n}: {w}" for n, w in skipped) or "there is no PDF in it"
        raise BadStorage(f"No usable résumé in the storage — {why}")
    keys = [r.key for r in resumes]
    if len(set(keys)) != len(keys):
        raise BadStorage("Two résumés in the storage have the same file name")
    people = {plain(r.name).lower() for r in resumes}
    if len(people) > 1:
        raise BadStorage(f"The storage holds résumés of different people: {', '.join(sorted(people))}")
    bank = build(resumes, skipped)
    bank.unproven = unproven
    return bank


def slot_name(resumes: list[Resume], section) -> str:
    """The section an entry belongs to: "PROJECTS" of one résumé and "RESEARCH & PROJECTS" of another are the same
    place — unless a stored résumé has two sections of that kind; then each title is its own place."""
    k = section.kind
    twice = any(sum(s.kind == k for s in r.sections) > 1 for r in resumes)
    return f"{k}:{section.title}" if twice or k == "other" else k


def build(resumes: list[Resume], skipped: list[tuple[str, str]]) -> Bank:
    groups: list[dict] = []
    for r in resumes:
        for s in r.sections:
            slot = slot_name(resumes, s)
            for place, e in enumerate(s.entries):
                hit = None
                for g in groups:
                    if g["slot"] != slot or r.key in g["seen"]:
                        continue
                    if e.header is None:
                        hit = None if g["heads"] else g
                    elif g["heads"] and any(same_entry(h, e.header) for h, _ in g["heads"]):
                        hit = g
                    if hit:
                        break
                if hit is None:
                    hit = {"kind": s.kind, "slot": slot, "heads": [], "lines": [], "seen": {}, "counts": []}
                    groups.append(hit)
                hit["seen"][r.key] = (s.title, place)
                hit["counts"].append(len(e.bullets))
                if e.header:
                    hit["heads"].append((e.header, r.key))
                for i, b in enumerate(e.bullets):
                    hit["lines"].append((b, r.key, i))
    entries, overlaps, unsure = [], set(), []
    saved = {r.key: r.path.stat().st_mtime if r.path.is_file() else 0.0 for r in resumes}
    for n, g in enumerate(groups, 1):
        eid = f"E{n}"
        heads: list[HeaderChoice] = []
        for h, key in g["heads"]:
            same = next((c for c in heads if _header_id(c.header) == _header_id(h)), None)
            if same:
                same.sources.append(key)
                same.saved = max(same.saved, saved[key])
                if _links(h) > _links(same.header):
                    same.header = h
            else:
                heads.append(HeaderChoice(f"{eid}.h{len(heads) + 1}", h, [key], saved[key]))
        lines: list[LineChoice] = []
        for b, key, i in g["lines"]:
            same = next((c for c in lines if c.text == b.text), None)
            if same:
                same.sources.append(key)
                same.order = max(same.order, i)
                same.printed = min(same.printed, b.lines)
                same.leads = same.leads or i == 0
                if sum(bool(r.uri) for r in b.runs) > sum(bool(r.uri) for r in same.runs):
                    same.runs = b.runs
            else:
                lines.append(LineChoice(f"{eid}.{len(lines) + 1}", eid, b.runs, b.text, [key], i, b.lines, i == 0))
        entries.append(BankEntry(eid, g["kind"], heads, lines, g["seen"], g["counts"], g["slot"]))
    # the same achievement in two wordings — only between lines that never stand together on a stored résumé
    every = [ln for e in entries for ln in e.lines]
    kinds = {e.id: e.kind for e in entries}
    for i, a in enumerate(every):
        for b in every[i + 1:]:
            fixed = kinds[a.entry] in ("education", "skills") and kinds[b.entry] in ("education", "skills")
            if (a.entry == b.entry or fixed) and not set(a.sources) & set(b.sources):
                same = likeness(a.text, b.text)
                if same >= UNSURE:
                    overlaps.add(frozenset((a.id, b.id)))
                if UNSURE <= same < SURE:
                    unsure.append((a.id, b.id))
    sha = hashlib.sha256("|".join(sorted(f"{r.path.name}:{r.sha}" for r in resumes)).encode()).hexdigest()
    return Bank(resumes, skipped, entries, overlaps, sha, unsure)


def _header_id(h: Header) -> str:
    return h.text


def _links(h: Header) -> int:
    return sum(bool(r.uri) for row in [(h.left, h.right), *h.details] for side in row for r in side)
