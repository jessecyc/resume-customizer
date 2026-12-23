"""The résumé storage as one bank of facts: every job, project, bullet and skills line of all stored résumés, each with the
file(s) it comes from. The same job told in several résumés is ONE entry here, with every wording kept; Claude picks
among these by id and the program copies the text — nothing else can ever get onto a tailored résumé."""
from __future__ import annotations

import collections
import datetime as dt
import functools
import hashlib
import itertools
import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import disk, intake, pdfium
from .errors import BadStorage, Unreadable
from .reader import ALONE, Header, Resume, Run, names_a_section, plain, read_resume

# files of the folder that are no résumé by their name (never read as one)
NOT_A_RESUME = re.compile(r"transcript|grade.?report|academic.?record|cover.?letter|writing.?sample|portfolio|certificat|"
                          r"diploma|recommendation|reference.?letter", re.I)
MADE = re.compile(r"Resume_(?:[a-z0-9]{1,10}_)?([0-9a-f]{6})(?![a-z0-9])", re.I)           # (audit.pdf_name)
JOBS = ("work", "project")
STOP = set("a an and or of the to in on for by with from as at into its their his her each per that which using used via "
           "across through while enabling including new both two one".split())
# Every wording of every file is a line of its own and may be chosen. Two of them that tell the SAME achievement never stand
# together: from SURE on the shared content decides, between UNSURE and SURE the model that reads the job says it (engine.py)
SURE, UNSURE = 0.60, 0.25
SAME_RUN = 8                          # words in a row that two lines of one page never share, unless one of your files shows both
# words of a name or a role that tell nobody which one it is
SAYS_NOTHING = set("inc llc ltd corp corporation company co university college school class course project projects personal".split())
# "Relevant Coursework: Statistics, Game Theory": a course is not the project that has its name, nor the minor
COURSES = re.compile(r"\W*(?:(?:relevant|selected|related|key|main) )*course(?:s|work)\b[^:]{0,20}:", re.I)
HONOURS = {"honor", "honour", "distinct", "laude"}            # one word of a heading that says enough by itself (told_again)
DEGREE = re.compile(r"\b(?:(?:bachelor|master|associate|doctor)(?:'?s)?(?: degree)?(?: (?:of|in) (?:science|arts|fine arts|engineering|"
                    r"business administration|philosophy)(?= (?:in|of)\b))?|[bm]\.? ?(?:sc|s|a|eng|ed|ba)\b\.?|ph\.? ?d\b\.?)", re.I)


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
    places: dict[str, int]                # résumé key -> its place among the lines of its entry there (0 = first)
    printed: int = 1                      # how many lines it takes on the stored résumé
    leads: bool = False                   # it stands first under its heading in a stored résumé (others may lean on it)
    rows: list[list[Run]] = field(default_factory=list)      # a paragraph without a bullet (reader.Bullet.rows)
    own: dict[str, list[Run]] = field(default_factory=dict)  # résumé key -> these words where that one has them in other letters
    own_rows: dict[str, list[list[Run]]] = field(default_factory=dict)       # … and the rows of a paragraph

    def as_in(self, key: str) -> list[Run]:
        """The words as the résumé writes them that a page follows."""
        return self.own.get(key, self.runs)

    def rows_in(self, key: str) -> list[list[Run]]:
        return self.own_rows.get(key, self.rows)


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
        return next((d for h in self.agreed if (d := dates_of(h.header))), None)


@dataclass
class Bank:
    resumes: list[Resume]
    skipped: list[tuple[str, str]]        # (file, why it is not used)
    entries: list[BankEntry]
    overlaps: set[frozenset]              # pairs of line ids that tell the same thing: never both on one résumé
    sha: str
    unsure: list[tuple[str, str]] = field(default_factory=list)     # those of `overlaps` that nobody has judged yet
    unproven: list[str] = field(default_factory=list)    # files whose picture the program cannot draw again (intake.py)
    notes: dict[str, list[str]] = field(default_factory=dict)       # file -> what a page made like it will not have (intake.py)
    unfit: dict[str, str] = field(default_factory=dict)  # file -> why no page can be made in its format (engine.rehearsed)
    rivals: set[frozenset] = field(default_factory=set)  # pairs of ids (entries, or an entry and a line) that may be one thing
                                                         # written in two ways: never both on one résumé (_rivals)
    kept_off: dict[str, set[str]] = field(default_factory=dict)     # file -> the ids of the entries and lines of other files that
                                                         # the proof found unlike it in a rehearsal (engine._rehearse)
    led: list[str] = field(default_factory=list)         # the words that lead to one address in one file and to another in the next
    state: str = ""                       # the files, and which of them was saved last (of two facts in equally many files the last
                                          # one counts): what a rehearsal is kept for

    def entry(self, eid: str) -> BankEntry:
        return next(e for e in self.entries if e.id == eid)

    def line(self, lid: str) -> LineChoice:
        return self._lines()[lid]

    def together(self, a: str, b: str) -> bool:
        """Do two lines stand together on one of your résumés? Then they are two achievements to you, whatever a model says."""
        return bool(set(self.line(a).sources) & set(self.line(b).sources))

    def slot_of(self, resume: Resume, section) -> str:
        return slot_name(self.resumes, section)

    @property
    def person(self) -> Resume:
        """The résumé whose name and contact line go on every tailored one. Its phone number, its e-mail and its web addresses are those of
        most files, of two in equally many those of the file saved last. Then: the details most files have, in whatever order; one with
        a phone number; the file saved last; the one with the most live links."""
        said, when = {r.key: _reached(r) for r in self.resumes}, {r.key: _saved(r) for r in self.resumes}
        usual = {what: max((k for k in said if what in said[k]), key=lambda k: (
            sum(said[k][what] == x.get(what) for x in said.values()), when[k])) for what in {w for x in said.values() for w in x}}
        details = {r.key: frozenset(_parts(_details(r))) for r in self.resumes}
        return max(self.resumes, key=lambda r: (
            -sum(v != said[usual[what]][what] for what, v in said[r.key].items()), list(details.values()).count(details[r.key]),
            bool(phone_of(r.contact)), max(when[k] for k, v in details.items() if v == details[r.key]),
            sum(bool(x.uri) for c in r.contact for x in c), when[r.key]))

    def person_in(self, key: str) -> tuple[list[Run], list[list[Run]]]:
        """Name and contact lines as the résumé writes them that a page follows — each where it says nothing else (the name in capitals
        or not; the details in however many rows, with whatever between them; one detail less or more, but the same phone number and
        address). Where another one has more links under the same words in the same colours, its rows. A row of words alone (“Student
        of Business”) is no contact detail. A link leads where it leads on most files."""
        def said(r: Resume) -> list[tuple]:                  # every sign with its colour
            return [(ch, x.color) for c in _details(r) for x in c for ch in x.text.lower() if re.match(r"[a-z0-9@.+]", ch)]

        def links(r: Resume) -> int:
            return sum(bool(x.uri) for c in r.contact for x in c)
        who = self.person
        like = next((r for r in self.resumes if r.key == key), who)
        if [_signs(plain(c)) for c in _details(like)] == [_signs(plain(c)) for c in _details(who)]:
            own = links(like) >= links(who) or said(like) != said(who)
        else:
            mine, theirs = (_parts(_details(r)) for r in (like, who))
            mail = [{x for x in some if "@" in x} for some in (mine, theirs)]
            own = mail[0] == mail[1] != set() and _digits(phone_of(like.contact)) == _digits(phone_of(who.contact)) and (
                mine.keys() <= theirs.keys() or theirs.keys() <= mine.keys())
        sites = {r.key: _sites(r.contact) for r in self.resumes}
        for site, address in sites[like.key].items():        # (not with another address than most files have, in a tie the newest)
            votes = [(sum(x.get(site) == there for x in sites.values()), _saved(r), there) for r in self.resumes
                     if (there := sites[r.key].get(site))]
            own = own and max(votes)[2] == address
        leads = _agreed([(("", *k), u, r) for r in self.resumes for k, u in _leads(x for c in r.contact for x in c)])
        name = (like if plain(like.name).lower() == plain(who.name).lower() else who).name
        return name, _as_they_lead((like if own else who).contact, "", leads)

    def other_contact(self, key: str) -> str:
        """Why no page can be made like this résumé: its contact details differ from those of most files, which stand there in other
        colours or without a link that it has ("" = nothing is against it)."""
        def dress(r: Resume) -> tuple[set, set]:
            return tuple({(x.bold, x.italic, x.color) for c in _details(r) for x in c if re.search(r"\w", x.text) and bool(x.uri) == linked}
                         for linked in (False, True))
        like, who = next(r for r in self.resumes if r.key == key), self.person
        mine, theirs = (_parts(_details(r)) for r in (like, who))
        words = [[plain(c) for c in r.contact] for r in (like, who)]
        linked = [{_signs(x.text) for c in _details(r) for x in c if x.uri} for r in (like, who)]
        if [plain(c) for c in self.person_in(key)[1]] == words[0] or words[0] == words[1] or not mine.keys() ^ theirs.keys():
            return ""
        a, b = dress(like), dress(who)
        if b[0] <= a[0] and b[1] <= a[1] and bool(b[1]) == bool(a[1]) and not linked[0] & theirs.keys() - linked[1]:
            return ""
        here, there = (next((v for k, v in x.items() if k not in y), "nothing") for x, y in ((mine, theirs), (theirs, mine)))
        return (f"its contact details differ from those of {who.path.name}, and are written in another way: “{here}” here, “{there}” there; "
                "write them the same way in all files")

    @property
    def conflicts(self) -> list[str]:
        """Facts that differ between the stored résumés — a phone number, an e-mail, a degree's name, a date — in plain
        words, with the one that is used; and what may be one thing told in two places, of which a page shows one."""
        def bare(what: str, value: str) -> str:
            return _digits(value) if what == "phone number" else value.lower()

        def parts(r: Resume) -> dict[str, str]:
            mail = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", " ".join(plain(c) for c in r.contact))
            return {"phone number": phone_of(r.contact), "e-mail": mail.group(0) if mail else ""}
        used, out = parts(self.person), []
        for r in self.resumes:
            for what, value in parts(r).items():
                if bare(what, value) != bare(what, used[what]):
                    out.append(f"{r.path.name} has another {what} ({value or 'none'}); tailored résumés use {used[what] or 'none'}")
        out += self._contact_told()
        out += self.led
        schools = [e for e in self.entries if e.kind == "education"]
        for e in self.entries:
            used_ = facts_of(e.agreed[0].header) if e.headers else ()
            twice = next(((h, ln) for h in e.headers for o in self.entries for ln in o.lines if e in schools and (
                o is e or o not in schools and not ln.rows and frozenset((e.id, ln.id)) not in self.rivals) and told_again(h, ln, schools)),
                None)
            if twice:                                        # (planner._stated)
                h, ln = twice
                out.append(f"{', '.join(h.sources)} says “{h.header.text}”, {', '.join(ln.sources)} “{ln.text[:60]}” in a line "
                           f"{'under it' if ln in e.lines else 'elsewhere'}: a page never states both")
            for h in e.headers:
                mine, best = facts_of(h.header), e.agreed[0]
                if twice and twice[1] in e.lines and less_or_more(h.header, best.header):
                    continue
                if mine == used_ or len(mine) != len(used_) and dates_of(h.header) == e.dates and _says(h.header) == _says(best.header):
                    continue
                if dates_of(h.header) == e.dates and [[x.lower() for x in row if not parse_dates(x)] for row in mine] == [
                        [x.lower() for x in row if not parse_dates(x)] for row in used_]:
                    continue                                 # (only in capitals, or its dates in another form: no fact)
                fits, own = in_rows_of(self.shown(h.sources[0], e.slot), best.header), same_heading(h.header, best.header)
                if fits and not own:
                    a, b = next((x, y) for x, y in zip([v for row in mine for v in row], [v for row in used_ for v in row]) if x != y)
                    out.append(f"{', '.join(h.sources)} says “{a or 'nothing'}” under {e.name}; tailored résumés say “{b or 'nothing'}”")
                else:                                        # (planner.pick_header)
                    out.append(f"{', '.join(h.sources)} says “{h.header.text}”, {', '.join(best.sources)} “{best.header.text}”: " + (
                        "a tailored résumé says it as the one it is made like" if own or less_or_more(h.header, best.header) else
                        f"write it the same way in both; a page made like {h.sources[0]} cannot show it until then"))
        asked = set()
        for a, b in itertools.combinations(self.entries, 2):
            if not a.headers or not b.headers or set(a.seen_in) & set(b.seen_in):
                continue
            x, y = (f"“{e.agreed[0].header.text}” ({', '.join(e.seen_in)})" for e in (a, b))
            if frozenset((a.id, b.id)) in self.rivals and _so_alike(a, b):
                asked.add(frozenset((a.id, b.id)))
                out.append(f"{x} and {y} may be one thing told in two ways: a page shows one of them. If it is one, write it the "
                           "same way in all files; if not, show both on one of them")
            elif a.kind == b.kind == "project" and a.dates and a.dates == b.dates and frozenset((a.id, b.id)) not in self.rivals:
                out.append(f"{x} and {y} have the same dates, and a page may show both: if they are one thing, write it the same way in "
                           "all files")
        lines, of = self._lines(), {e.id: e for e in self.entries}
        named = [p for p in self.rivals if len(p & of.keys()) == 1 and any(e.lines or e.dates for e in map(of.get, p & of.keys()))]
        for a, b in sorted(map(sorted, [*self.overlaps, *named])):
            x, y = (lines.get(a) or of[a]), (lines.get(b) or of[b])
            over, under = (of[i.partition(".")[0]] for i in (a, b))
            by, by2 = (ln.sources if ln.id in lines else list(ln.seen_in) for ln in (x, y))
            if over is under or frozenset((over.id, under.id)) in asked or set(by) & set(by2):
                continue
            if x.id in lines and y.id in lines and same_run(x.text, y.text):
                out.append(f"“{x.text[:60]}” stands under {over.name or 'another section'} ({', '.join(by)}) and under "
                           f"{under.name or 'another section'} ({', '.join(by2)}): a page shows it once")
                continue
            said = [f"“{(ln.text if ln.id in lines else ln.agreed[0].header.text)[:90]}” ({', '.join(k)})" for ln, k in ((x, by), (y, by2))]
            out.append(f"{said[0]} and {said[1]} may be one thing told in two ways: a page shows one of them")
        return out

    def _contact_told(self) -> list[str]:
        """What else differs in the contact lines — a web address, a town, "Open to work" —, and which pages show it."""
        def only(some: dict, others: dict) -> dict[str, str]:  # (what is neither a number nor an address)
            return {k: v for k, v in some.items() if k not in others and not re.search(r"@|\w/", k) and len(_digits(v)) < 7}
        out, who, last = [], self.person, "write the contact lines the same way in all files"
        shows = {r.key: self.person_in(r.key)[1] for r in self.resumes}
        used, theirs = _sites(who.contact), _parts(_details(who))
        for r in self.resumes:
            sites, mine = _sites(r.contact), _parts(_details(r))
            out += [f"{r.path.name} has another address ({v}); tailored résumés use {used[k]}" for k, v in sites.items()
                    if used.get(k, v) != v]
            for a, b, k, v in [(r, who, k, v) for k, v in sites.items() if k not in used] + [
                    (who, r, k, v) for k, v in used.items() if k not in sites]:
                on = [k in _sites(shows[x.key]) for x in (a, b)]
                out.append(f"{a.path.name} has the address {v}, {b.path.name} has it not: " + (
                    "tailored résumés show it" if all(on) else f"a page made like {b.path.name} does not show it" if on[0] else
                    f"tailored résumés leave it out; {last}"))
            here, there = only(mine, theirs), only(theirs, mine)
            if here and there:
                a, b = next(iter(here.values())), next(iter(there.values()))
                out.append(f"{r.path.name} says “{a[:60]}” in its contact lines, {who.path.name} “{b[:60]}”: tailored résumés use “{b[:60]}”")
            elif here or there:
                (a, b), (k, v) = ((r, who) if here else (who, r)), next(iter((here or there).items()))
                on = [k in _parts(shows[x.key]) for x in (a, b)]
                out.append(f"{a.path.name} says “{v[:60]}” in its contact lines, {b.path.name} does not: " + (
                    "tailored résumés say so too" if all(on) else f"only a page made like {a.path.name} says so" if on[0] else
                    f"tailored résumés leave it out; {last}"))
        return list(dict.fromkeys(out))

    def shown(self, key: str, slot: str) -> tuple[list[Header], list[Header], list[tuple]]:
        """The headings of a résumé in one section — where it has none there, all of them —, all of them, and the colours of its links."""
        r = next(r for r in self.resumes if r.key == key)
        every = [(self.slot_of(r, s), x.header) for s in r.sections for x in s.entries if x.header]
        return [h for at, h in every if at == slot] or [h for _, h in every], [h for _, h in every], link_colours(r, True)

    def _lines(self) -> dict[str, LineChoice]:
        return {ln.id: ln for e in self.entries for ln in e.lines}

    @property
    def line_ids(self) -> list[str]:
        return [ln.id for e in self.entries for ln in e.lines]


LABEL = re.compile(r"(?<!\w)(?:phone|tel|telephone|mobile|cell|e-?mail|linkedin|github|website|web|address|location) ?: *", re.I)


def _digits(number: str) -> str:
    """("+1 (555) 014-2276" is "555.014.2276")"""
    return re.sub(r"^1(?=\d{10}$)", "", re.sub(r"\D", "", number))


def _signs(text: str) -> str:
    """The signs of a contact line that count: of an address each one ("ann-lee@…" is not "annlee@…"), else letters and figures."""
    text = LABEL.sub(" ", re.sub(r"(?<!\w)(?:https?://)?www\.|https?://", "", text.lower()))
    return "".join(w.strip(".()–—-/") if re.search(r"@|\w/|\w\.[a-z]{2}", w) else re.sub(r"[^a-z0-9]", "", w)
                   for w in re.split(r"[\s|•·◦;,]+", re.sub(r"(?<![\w+])\+?1[ .-]?(?=\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}\b)", "", text)))


def _details(r: Resume) -> list[list[Run]]:
    """Its contact lines, without a row of words alone."""
    return [c for c in r.contact if re.search(r"[\d@.,/|]", plain(c))]


def _spelled(rows: list[list[Run]]) -> list[tuple[str, str]]:
    """The details of contact lines one by one, as they are written and as they count: a word that leads to a web address
    ("LinkedIn") is that address."""
    out = []
    for c in rows:
        leads, at = [x.uri for x in c for _ in x.text], 0
        for n, part in enumerate(re.split(r"(\s*[|•·◦;]\s*|\s{2,})", "".join(x.text for x in c))):
            to = {u for u in leads[at:at + len(part)] if u}
            at += len(part)
            word = len(to) == 1 and re.match(r"https?:", min(to), re.I) and not re.search(r"@|\w/|\w\.[a-z]{2}", part.lower())
            if n % 2 == 0:                                   # (the others are what stands between them)
                out.append((part.strip(), _to(min(to)) if word else part.strip()))
    return out


def _parts(rows: list[list[Run]]) -> dict[str, str]:
    """The details of contact lines: the signs that count -> as it is written"""
    return {_signs(said): part for part, said in _spelled(rows) if _signs(said)}


def _sites(rows: list[list[Run]]) -> dict[str, str]:
    """The web addresses of contact lines: site -> address"""
    text = " | ".join(said for _, said in _spelled(rows)).lower()
    out: dict[str, set] = {}
    for m in re.finditer(r"(?<![\w@./-])(?:https?://)?(?:www\.)?((?:[\w-]+\.)+[a-z]{2,})(/[^\s|•·◦;,]+)", text):
        out.setdefault(m[1], set()).add((m[1] + m[2]).rstrip("/."))
    return {k: " and ".join(sorted(v)) for k, v in out.items()}


def _reached(r: Resume) -> dict[str, str]:
    """How the person is reached according to a résumé: "phone", "mail" and each site -> number or address"""
    mail = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", " ".join(plain(c) for c in r.contact).lower())
    out = {"phone": _digits(phone_of(r.contact)), "mail": mail.group(0) if mail else "", **_sites(r.contact)}
    return {k: v for k, v in out.items() if v}


def _saved(r: Resume) -> float:
    return r.path.stat().st_mtime if r.path.is_file() else 0.0


def _leads(runs) -> list[tuple[tuple, str]]:
    """((the linked words, the how-manieth link with these words), where it leads)"""
    out, seen = [], collections.Counter()
    for x in (x for x in runs if x.uri):
        word = x.text.strip().lower()
        out.append(((word, seen[word]), x.uri))
        seen[word] += 1
    return out


def _to(uri: str) -> str:
    """Where a link leads, however its address is written."""
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", uri.strip(), flags=re.I).rstrip("/")


def _agreed(said: list[tuple[tuple, str, Resume]]) -> dict[tuple, str]:
    """(place, linked words, …) -> where it leads on most files; of two that stand on equally many, on the file saved last."""
    by: dict[tuple, list] = {}
    for place, uri, r in said:
        by.setdefault(place, []).append((_to(uri), _saved(r), uri))
    return {place: max(some, key=lambda x: (sum(x[0] == y[0] for y in some), x[1]))[2] for place, some in by.items()}


def _as_they_lead(rows: list[list[Run]], place: str, leads: dict[tuple, str]) -> list[list[Run]]:
    """These rows with every link leading where _agreed says."""
    where = iter([leads.get((place, *k), u) for k, u in _leads(x for row in rows for x in row)])
    return [[replace(x, uri=next(where)) if x.uri else x for x in row] for row in rows]


def phone_of(contact: list[list[Run]]) -> str:
    """The phone number in the contact lines, in the form of any country ("" = there is none): 8 to 15 digits in groups, but no
    American postcode ("83702-1234") and no two years."""
    for m in re.finditer(r"(?<![\w/.@-])\+?\(?\+?\d[\d ().-]{6,}\d(?![\w/@-])", " ".join(map(plain, contact))):
        if 8 <= len(re.sub(r"\D", "", m.group(0))) <= 15 and not re.fullmatch(
                r"\d{5}-\d{4}|(?:19|20)\d\d ?- ?(?:19|20)\d\d", m.group(0)):
            return m.group(0)
    return ""


MONTHS = {m: (i + 1, i + 1) for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
SEASONS = {"win": (1, 2), "spr": (3, 5), "sum": (6, 8), "fal": (9, 11), "aut": (9, 11)}      # their first and last month
NAMES = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
         r"nov(?:ember)?|dec(?:ember)?|spring|summer|fall|autumn|winter)")
WHEN = re.compile(rf"\b(?:(?:{NAMES}\b\.?\s+|(0?[1-9]|1[0-2])/)?((?:19|20)\d\d)\b|{NAMES}\b\.?(?=\s*[–—-]|\s+to\b))", re.I)


def facts_of(h: Header) -> tuple:
    """What a heading states — name and place, role and dates — without the tools it names."""
    return tuple((re.split(r"\s*\|\s*Tools?\b", plain(a))[0], plain(b)) for a, b in [(h.left, h.right), *h.details])


def parse_dates(text: str) -> tuple[dt.date, dt.date] | None:
    """"Jun. 2024 – Nov. 2024", "Jun – Aug 2025", "Summer 2025" -> (start, end); "Present" is the far future."""
    got, year = [], ""
    for name, number, y, alone in reversed(WHEN.findall(text)):
        year = y or year                                     # (a month alone is of the year that follows)
        if year:
            months = {**MONTHS, **SEASONS}.get((name or alone)[:3].lower()) or (int(number or 1),) * 2
            got.insert(0, tuple(dt.date(int(year), m, 1) for m in months))
    if not got:
        return None
    return got[0][0], dt.date(9999, 1, 1) if re.search(r"present|current|now", text, re.I) else got[-1][1]


def _when(h: Header) -> tuple[dt.date, dt.date] | None:
    """Its dates, also those that stand behind its name ("Food Survey | 01/2025 – 04/2025", "Summer Camp (Summer 2024)")."""
    return dates_of(h) or parse_dates(_dates_at_left(h))


def _aside(h: Header) -> set[str]:
    """What stands in brackets in a heading: "Class Project (Statistics)" is not "Class Project (Public Speaking)"."""
    return {_stem(w) for _, left, _ in h.rows for x in re.findall(r"\((.*?)\)", plain(left)) for w in _words_of(x) if w not in STOP}


def _two_by_brackets(a: Header, b: Header) -> bool:
    """Do two names differ in what stands in brackets? Where nothing else says which one it is, "Class Project" alone is another one, too."""
    x, y = _aside(a), _aside(b)
    return bool(x - y and y - x) or x != y and not (_when(a) or _tells(a) or _tells(b))


def _but_figures(h: Header) -> set[str]:
    """The words of a heading, without what stands in brackets and without any figure."""
    return {w for w in _words_of(_all_said(h)) if not re.search(r"\d", w)}


OF_ONE = re.compile(r"gpa|cgpa|minor|honou?rs?|dean|laude|cum|magna|summa|distinction|expected|with|in|of", re.I)


def _degrees_apart(a: Header, b: Header) -> bool:
    """Does each heading of a school name another degree or subject in brackets ("(M.Sc.)" / "(B.Sc.)")? A grade, a minor and an
    honour are none."""
    def named(h: Header) -> set[str]:
        return {_stem(w) for _, left, _ in h.rows for x in re.findall(r"\((.*?)\)", plain(left)) for part in re.split(r"[,;]", x)
                if not re.search(r"(?i)\bminor\b", part) for w in re.findall(r"[a-z][a-z.]*", part.lower()) if not OF_ONE.fullmatch(w)}
    x, y = named(a), named(b)
    return bool(x - y and y - x)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def plainly(text: str) -> str:
    """Its words alone: two lines with the same ones are one line, though a full stop is missing in one of them."""
    return " ".join(re.findall(r"\w+", text.lower()))


def dates_of(h: Header) -> tuple[dt.date, dt.date] | None:
    return next((d for _, _, right in h.rows if (d := parse_dates(plain(right)))), None)


def _named(text: str) -> list[str]:
    """The words of a name that tell something, in their order."""
    return [w for w in _words_of(text) if w not in STOP]


def _words_of(text: str) -> list[str]:
    """"St. Luke's" is st lukes, "U.S." us, "Café" cafe; and a C++ is no C#."""
    text = "".join(c for c in unicodedata.normalize("NFKD", re.sub(r"\(.*?\)", " ", text)) if not unicodedata.combining(c))
    text = re.sub(r"(?<=\b[^\W\d_])\.(?=[^\W\d_]\b|\W|$)|['’]", "", text.lower())
    return re.findall(r"[^\W_]+[+#]*", text)


def _name_words(h: Header) -> set[str]:
    return set(_named(facts_of(h)[0][0]))


def _all_said(h: Header) -> str:
    return " ".join(a for a, _ in facts_of(h))


def _told(h: Header) -> set[str]:
    """The words of employer and role, in whatever order and rows they stand."""
    return set(_named(_all_said(h)))


def same_words(a: Header, b: Header) -> bool:
    """The same dates, and employer and role of one are all in the other: one thing, written in other rows or another order."""
    return _when(a) == _when(b) and (_told(a) <= _told(b) or _told(b) <= _told(a))


def less_or_more(a: Header, b: Header) -> bool:
    """The same dates, and one says all that the other says, words aside that tell nothing ("class project"): neither contradicts
    the other, as a GPA of 3.6 does one of 3.7, or another degree."""
    x, y = _says(a, True), _says(b, True)
    return _when(a) == _when(b) and (x <= y or y <= x)


def _says(h: Header, brackets: bool = False) -> set[str]:
    """What it states: "B.B.A." is Bachelor of Business Administration, and 3.70/4.00 is 3.7. brackets: with what stands in some."""
    said = DEGREE.sub(lambda m: "".join(w if "." in w else w[0] for w in m.group(0).split() if w.lower() not in ("of", "in", "degree")),
                      _open(_all_said(h)) if brackets else _all_said(h))
    said = re.sub(r"(\d+\.\d*?)0*(?: ?/ ?\d+(?:\.\d+)?)?(?![\d.])", r"\1", said)
    return {_stem(w) for w in _named(said) if w not in SAYS_NOTHING}


def same_rows(a: Header, b: Header) -> bool:
    """Does the first stand in rows as the second one does: as many of them, each beginning in the same letters, with dates (or a
    place) at the right only where that one has some?"""
    def sort(runs: list[Run]) -> tuple:
        return (runs[0].bold, runs[0].italic, parse_dates(plain(runs)) is not None) if runs else ()
    return len(a.rows) == len(b.rows) and all((k, sort(x)[:2]) == (k2, sort(x2)[:2]) and (not y or sort(y) == sort(y2))
                                              for (k, x, y), (k2, x2, y2) in zip(a.rows, b.rows))


def _dates_at_left(h: Header) -> str:
    """The text of the row that has its dates at the left ("Food Survey | 01/2025 – 04/2025", "Survey (Spring 2025)") — a year in a
    name is no date ("HackMIT 2024")."""
    for _, left, _ in h.rows:
        text = plain(left)
        if any(m[1] or m[2] for m in WHEN.finditer(text)) or re.search(r"[|,;(–—-]\s*(?:19|20)\d\d\)?\s*$", text):
            return text
    return ""


def _behind_name(h: Header) -> bool:
    """Has it its dates behind a name, and none at the right? ("Tutor (Fall 2025)" beside "Aug 2025 – Dec 2025" is a name.)"""
    return bool(_dates_at_left(h)) and not dates_of(h)


def _begin(h: Header, n: int) -> Header:
    return Header(h.left, h.right, h.details[:n - 1], h.kinds[:n - 1])


def link_colours(r: Resume, heading: bool = False) -> list[tuple]:
    """The colours of a résumé's links in such a place, a heading or a line; where it has none there, of all its links."""
    heads = [side for s in r.sections for e in s.entries if e.header for _, *sides in e.header.rows for side in sides]
    lines = [b.runs for s in r.sections for e in s.entries for b in e.bullets]
    for rows in (heads if heading else lines, [*r.contact, *heads, *lines]):
        n: collections.Counter = collections.Counter()
        for x in (x for row in rows for x in row if x.uri):
            n[x.color] += len(x.text)
        if n:
            break
    return [color for color, _ in n.most_common()]


def linked_as(runs: list[Run], links: list[tuple]) -> list[Run]:
    """A link in another colour than a résumé's own ones (links: link_colours) has the colour there that most of them have."""
    return [replace(x, color=links[0]) if x.uri and links and x.color not in links else x for x in runs]


def heading_as(h: Header, links: list[tuple]) -> Header:
    return Header(linked_as(h.left, links), linked_as(h.right, links), [(linked_as(a, links), linked_as(b, links)) for a, b in h.details], h.kinds)


def _in_each_way(lines: list[LineChoice], kinds: dict[str, str], resumes: list[Resume]) -> None:
    """The same words can stand in several files, in grey here and in black there, also under two entries. On a page made like a file
    they are written as that one writes them, or else in the way of another file whose colours it has; and a link looks there as its
    links do (LineChoice.own)."""
    ways: dict[tuple, dict[str, tuple]] = {}                 # the words and their rows -> file -> how they are written there
    for ln in lines:
        for key in ln.sources:
            ways.setdefault((ln.text, *map(plain, ln.rows)), {})[key] = ln.as_in(key), ln.rows_in(key)
    for ln in lines:
        known = ways[(ln.text, *map(plain, ln.rows))]
        for r in (r for r in resumes if r.key not in ln.sources):
            links = link_colours(r)
            ways_ = [(linked_as(runs, links), [linked_as(x, links) for x in rows]) for runs, rows in known.values()]
            way = known.get(r.key) or next((w for w in [(linked_as(ln.runs, links), [linked_as(x, links) for x in ln.rows]), *ways_]
                                            if in_colours_of(r, w[0], bool(ln.rows), kinds[ln.entry])), None)
            if way and _dress(way[0]) != _dress(ln.runs):
                ln.own[r.key], ln.own_rows[r.key] = way


def _inks(runs: list[Run]) -> dict[tuple, tuple[tuple, set]]:
    """How a text is coloured, links aside: (bold, italic) -> (the colour of most of its letters, all its colours)"""
    out: dict[tuple, collections.Counter] = {}
    for x in runs:
        if not x.uri and x.text.strip():
            out.setdefault((x.bold, x.italic), collections.Counter())[x.color] += len(x.text.strip())
    return {how: (max(n, key=n.get), set(n)) for how, n in out.items()}


def _coloured_like(runs: list[Run], places: list[list[list[Run]]], links: list[tuple]) -> bool:
    """Is a text coloured like the texts of a file in the same place? places: these texts, the nearest place first; what none there
    shows (bold letters), the next says. Where one word is blue, a whole line in blue is not like it. links: the colours of its links."""
    inks = [[_inks(x) for x in some] for some in places]
    for how, (most, mine) in _inks(runs).items():
        near = next((known for some in inks if (known := [x[how] for x in some if how in x])), None) or next(
            (known for some in inks if (known := [v for x in some for v in x.values()])), [])
        if not mine <= set().union(*(colours for main, colours in near if main == most)):
            return False
    known = links or {c for some in inks for x in some for _, colours in x.values() for c in colours}      # (it has no link: as its text)
    return all(x.color in known for x in runs if x.uri and x.text.strip())


def in_colours_of(r: Resume, runs: list[Run], paragraph: bool = False, kind: str = "work") -> bool:
    """Is a line coloured like this résumé's own lines under that kind of title (a paragraph is no bullet, and a line of skills none
    under a job), and a link like its links?"""
    own = [(bool(b.rows) == paragraph, s.kind, b.runs) for s in r.sections for e in s.entries for b in e.bullets]
    places = [[x for p, k, x in own if p and k == kind], [x for p, k, x in own if p and k in JOBS and kind in JOBS],
              [x for p, k, x in own if p and (k == "skills") == (kind == "skills")], [x for p, _, x in own if p], [x for *_, x in own]]
    return _coloured_like(runs, [some for some in places if some][:1], link_colours(r))


def _capitals(text: str, least: int, sure: bool) -> bool | None:
    """Is a name written in capitals ("HARBOR COFFEE")? None: nobody can tell, as of one that is always so ("IBM", "NASA", "MN")."""
    small, long = sum(c.islower() for c in text), [len(w) for w in re.findall(r"[^\W\d_]+", text)]
    if small and (not sure or 2 * small >= sum(c.isalpha() for c in text)):
        return False
    return True if max(long, default=0) >= least + sure or sum(n >= 4 + sure for n in long) > 1 else None


def _dated(text: str) -> list:
    """How the dates of a row are written: the months in figures ("06/2025")? In full ("August"), and in full those that are so beside
    "Aug.", too ("June")? With a dot? The year once ("Jun – Aug 2025")? And the sign between them. None: that cannot be said."""
    def one(said: set):
        return said.pop() if len(said) == 1 else None
    got = list(WHEN.finditer(text)) if parse_dates(text) else []
    names = [((m[1] or m[4]).lower(), "." in m[0]) for m in got if (m[1] or m[4] or "may")[:3].lower() in MONTHS.keys() - {"may"}]
    near = ("mar", "apr", "jun", "jul")
    a, b = (one({len(n) > 4 or n in ("june", "july") for n, _ in names if (n[:3] in near) == short}) for short in (False, True))
    sign = re.search(rf"([–—-]|\bto)\s*(?={NAMES}|\d|present|current|now)", text, re.I) if got else None
    return [True if any(m[2] for m in got) else False if any(m[1] or m[4] for m in got) else None,
            False if a is None and b is False else a, True if b is None and a else b,
            one({dot for n, dot in names if len(n) < 5 and n not in ("june", "july")}),
            None if len(got) < 2 else True if not got[0][3] else False if got[0][3] == got[1][3] else None, sign and sign[1].lower()]


def _written(h: Header, sure: bool = False) -> list[list]:
    """Of each of its rows: is the name in capitals, the place in capitals, and how are its dates written (_dated)? None: that cannot
    be said. sure: only where nobody could doubt it (a name of one short word is no measure for the others)"""
    out = []
    for _, left, right in h.rows:
        parts, at = [_capitals(x, 7, sure) for x in re.split(r"[,|(–—]|\s-\s", left[0].text if left else "")], plain(right)
        when = at if parse_dates(at) else plain(left) if _behind_name(h) else ""
        out.append([next((x for x in (True, False) if x in parts), None), None if parse_dates(at) else _capitals(at, 4, sure), *_dated(when)])
    return out


def in_rows_of(shown: tuple[list[Header], list[Header], list[tuple]], h: Header) -> bool:
    """Does one of the headings that a file has in that section (Bank.shown) stand in rows as this one does, and do they write names and
    dates in the way it does? What they do not show, the other headings of the file say: how dates stand, where none there has any.
    A heading without dates only says less (a project's name, a place perhaps): it stands as the first rows of one of them."""
    h = heading_as(h, shown[2])
    like, when = [x for x in shown[0] if same_rows(h, x)], dates_of(h) or _dates_at_left(h)
    if not like and not when:
        like = next((some for hs in shown[:2] if (some := [x for x in hs if same_rows(h, _begin(x, len(h.rows)))])), [])
        if like and any(_other_side(h, x) for x in shown[0]):              # (a place, where its own section has dates)
            return False
    elif not like and not any(dates_of(x) or _dates_at_left(x) for x in shown[0]):
        like = [x for x in shown[1] if same_rows(h, x)]
    if any(x.text == h.text for x in like):
        return True
    if _behind_name(h):
        like = [x for x in like if _behind_name(x)]
    if not like:
        return False
    sides = [[(k, i, side) for a in hs for k, *two in a.rows for i, side in enumerate(two) if side] for hs in shown[:2]]
    if not all(_coloured_like(side, [[x for k2, i2, x in some if (k2, i2) == (k, i)] for some in sides] + [
            [x for k2, _, x in some if k2 == k] for some in sides], shown[2]) for k, *two in h.rows for i, side in enumerate(two) if side):
        return False
    there, every = ([_written(x, True) for x in some] for some in (like, shown[1]))

    def known(i: int, k: int) -> set:                        # (k: 0 the name, 1 the place, then the dates, in whatever row they stand)
        return {x[i][k] for x in there} - {None} or {row[k] for x in every for j, row in enumerate(x) if j == i or k > 1} - {None}
    return all(mine is None or not (theirs := known(i, k)) or mine in theirs for sure in (True, False)
               for i, row in enumerate(_written(h, sure)) for k, mine in enumerate(row))


def _other_side(h: Header, x: Header) -> bool:
    """Has it a place at the right of a row where the other has dates, or dates where that one has a place?"""
    return any(a and b and bool(parse_dates(plain(a))) != bool(parse_dates(plain(b))) for (_, _, a), (_, _, b) in zip(h.rows, x.rows))


def same_heading(a: Header, b: Header) -> bool:
    """Does it say the very same as the other, a place aside that it leaves out — only in other rows, or in another order?"""
    def places(h: Header) -> set[str]:
        return {plain(right) for _, _, right in h.rows if right and not parse_dates(plain(right))}
    return _when(a) == _when(b) and _told(a) == _told(b) and _aside(a) == _aside(b) and places(a) <= places(b)


def _at_once(a: Header, b: Header) -> bool:
    return bool((d := _when(a)) and d == _when(b))


def same_entry(a: Header, b: Header, kind: str = "work") -> bool:
    """The same job / school / project in two résumés: the same dates, and employer and role of one are all in the other
    ("Tamarack Coffee / Barista", "Barista, Tamarack Coffee"); or the same name (one may add the role: "Project Lead, X" / "X"),
    and neither the place nor the dates say otherwise. Two roles (degrees) under one name are two entries: each says a word that the
    other does not; so are two with other words in brackets. But a school is one with the same words, whatever its figures: a GPA that
    rose, a graduation that moved and what stands in brackets there are facts of it (BankEntry.agreed)."""
    if kind == "education" and _but_figures(a) == _but_figures(b) != set():
        return not _degrees_apart(a, b)
    if kind != "education" and _two_by_brackets(a, b):
        return False
    if _at_once(a, b) and same_words(a, b):
        return True
    if _tells(a) - _tells(b) and _tells(b) - _tells(a):
        return False
    wa, wb = _name_words(a), _name_words(b)
    small, big = sorted((wa, wb), key=len)
    if not small or not (wa == wb or (len(small) >= 3 and small <= big)):
        return False
    pa, pb = _tokens(plain(a.right)), _tokens(plain(b.right))
    if pa and pb and pa != pb and not (parse_dates(plain(a.right)) or parse_dates(plain(b.right))):
        return False
    return _when(a) == _when(b)


def _likest(e: Header, g: dict) -> int:
    """How surely an entry is the one of this group: 3 the very heading, 2 the same dates and words, 1 the same name, 0 not at all.
    It must be the same as each of them: a name without a role would else tie two roles together."""
    if not all(h.text == e.text or same_entry(h, e, g["kind"]) for h, _ in g["heads"]):
        return 0
    return max(3 if h.text == e.text else 2 if same_words(h, e) else 1 for h, _ in g["heads"])


def _tells(h: Header | str) -> set[str]:
    """The words of a heading (or a line) that say which one it is: no degree's own name, no figure, no "project"."""
    text = h if isinstance(h, str) else _all_said(h)
    return {_stem(w) for w in _named(DEGREE.sub(" ", text)) if w not in SAYS_NOTHING and not w.isdigit()}


def _open(text: str) -> str:
    """With what stands in brackets."""
    return re.sub(r"[()]", " ", text)


def _span(h: Header) -> tuple[int, int, int, int] | None:
    """The months it may have begun in and those it may have ended in, counted from the year 0 ("2024" is any of its twelve)."""
    for _, _, right in h.rows:
        text = plain(right)
        if parse_dates(text):
            points, year = [], ""
            for name, number, y, alone in reversed(WHEN.findall(text)):
                year = y or year
                if year:
                    a, z = {**MONTHS, **SEASONS}.get((name or alone)[:3].lower()) or ((int(number),) * 2 if number else (1, 12))
                    points.insert(0, (12 * int(year) + a, 12 * int(year) + z))
            return *points[0], *((99999, 99999) if parse_dates(text)[1].year == 9999 else points[-1])
    return None


def _share(a: Header, b: Header, schools: frozenset[str] = frozenset()) -> bool:
    """Do two headings share a word that tells something — also one that is two words there ("Wal-Mart", "Walmart"), or its first
    letters ("NDSU", "UCF" without the "of", "TAMU" with the "A")? One that says nothing at all may be any. schools: names that tell
    nothing here (_school_names)."""
    said = [_beside_school(_all_said(h), schools) for h in (a, b)]
    every = [[w for w in _words_of(x) if not w.isdigit()] for x in said]
    one, two = ([w for w in ws if w not in STOP] for ws in every)

    def within(w: str, words: list[str]) -> bool:
        return len(w) > 3 and w in "".join(words) or 2 < len(w) < 7 and w in "".join(z if len(z) < 3 else z[0] for z in words)
    return not all(map(_tells, said)) or any(
        _stem(w) in map(_stem, y) or within(w, y) or within(w, all_)
        for x, y, all_ in ((one, two, every[1]), (two, one, every[0])) for w in x if w not in SAYS_NOTHING)


def _called(h: Header, text: str, school: frozenset = frozenset(), least: int = 2, name: int = 99) -> bool:
    """Does this text name what stands under the heading ("Treasurer of the Student Investment Club", a job elsewhere)? Then it holds
    most of the words that say which one it is, or its whole name where that has so many of them (name)."""
    said, less = _tells(_open(text)), {_stem(w) for w in school}
    tells, called = _tells(h) - less, _tells(facts_of(h)[0][0]) - less
    return len(tells & said) >= max(least, SURE * len(tells)) or len(called) >= name and called <= said


def _over_before(p: tuple | None, q: tuple | None) -> bool:
    """Do both have dates (_span), and did one end before the other began?"""
    return bool(p and q) and (p[0] > q[3] or q[0] > p[3])


def _schools(entries: list[BankEntry]) -> frozenset:
    """The words of the names of your own schools."""
    return frozenset(w for part in _school_parts(entries) for w in _named(part))


def _school_parts(entries: list[BankEntry]) -> list[str]:
    return [part for e in entries if e.kind == "education" for h in e.headers for part in schools_in(h.header)]


def schools_in(h: Header) -> list[str]:
    """The names of schools in the first row of a heading."""
    return [part for part in re.split(r"\s-\s|[,;|()–—]", plain(h.left)) if re.search(
        r"universit|college|school|institut|academ|polytech", part, re.I)]


def _school_names(entries: list[BankEntry]) -> frozenset[str]:
    """The names of your own schools, whole, and by their first letters, with and without "of", "at" ("NDSU", "UCF"), and the short name
    that stands in brackets behind one: the chess club and the writing center of one college are two things — but "Ohio" is a word."""
    out = {m.lower() for e in entries if e.kind == "education" for h in e.headers for m in re.findall(
        r"\(([A-Z][A-Za-z]*[A-Z][A-Za-z]*)\)", plain(h.header.left))}
    for words in (_words_of(part) for part in _school_parts(entries)):
        out |= {" ".join(words), " ".join(words[words[0] == "the":]), *(
            "".join(w[0] for w in words if w not in less) for less in ((), ("of", "the", "at", "and", "for", "in")))}
    return frozenset(x for x in out if len(x) > 1)


def _beside_school(text: str, schools: frozenset[str]) -> str:
    """What a heading says beside the names of your schools."""
    said = f" {' '.join(_words_of(text))} "
    less = said
    for name in sorted(schools, key=len, reverse=True):
        less = less.replace(f" {name} ", "  ")
    return text if less == said else less


@functools.lru_cache(maxsize=4096)
def _runs(text: str) -> frozenset:
    """Every SAME_RUN words in a row of a line, with their signs and without."""
    ways = _tokens(text), plainly(text).split(), unicodedata.normalize("NFKC", text).lower().split()
    return frozenset(tuple(ws[i:i + SAME_RUN]) for ws in ways for i in range(len(ws) - SAME_RUN + 1))


def same_run(a: str, b: str) -> bool:
    """Do two lines share SAME_RUN words in a row?"""
    return not _runs(a).isdisjoint(_runs(b))


def _plainly_two(a: BankEntry, b: BankEntry, schools: frozenset[str]) -> bool:
    """Are these surely two things? Their dates say so: one ended before the other began, or they begin in two months and have no line
    that tells the same, and not a word in common but the name of your school. Or nothing speaks for one thing: other dates than a
    job has, no word of the headings in common, and no line like one of the other. (Your school's name counts there for a job, which
    has dates and may be told once without them, and where both have dates.)"""
    if not a.headers or not b.headers:
        return False
    alike = max((1.0 if same_run(m.text, n.text) else likeness(m.text, n.text) for m in a.lines for n in b.lines), default=0.0)
    for x, y in itertools.product([h.header for h in a.headers], [h.header for h in b.headers]):
        p, q = _span(x), _span(y)
        if _over_before(p, q) or alike < SURE and p and q and (p[0] > q[1] or q[0] > p[1]) and not _share(x, y, schools):
            continue
        if _share(x, y, frozenset() if p and q or "work" in (a.kind, b.kind) else schools) or alike >= UNSURE or p and p == q and "work" in (a.kind, b.kind):
            return False
    return True


# a figure with its name beside it, "GPA: 3.8/4.0", "SAT 1450", "3.6 GPA"; a year or a month is none
FIGURES = (re.compile(r"([^\W\d_]{3,}) ?[:=]? ?(?:\d+[.,]\d+|\d+ ?/ ?\d+|\d+ ?%)|(?<![\w.,])\d+[.,]\d+(?: ?/ ?\d[\d.,]*)? ([^\W\d_]{3,})"),
           re.compile(r"\b([A-Z]{2,}) ?[:=]? ?\d+"))


def figures(text: str) -> set[str]:
    """The names of the figures a line states ("gpa"): one page states each of them once."""
    return {name for way in FIGURES for m in way.finditer(text) if (name := m.group(m.lastindex).lower()) not in STOP
            and name[:3] not in {**MONTHS, **SEASONS}}


def told_again(h: HeaderChoice, ln: LineChoice, schools: list[BankEntry]) -> bool:
    """Does a line say what this heading of a school says too — a figure ("GPA 3.6"), or what it says more than the heading that the
    line has beside it in its own file ("Minor in Statistics", "magna cum laude")? One page says it once, unless a file has it so."""
    if set(h.sources) & set(ln.sources):
        return False
    if figures(h.header.text) & figures(ln.text):
        return True
    if COURSES.match(ln.text):
        return False
    line, more = _tells(_open(ln.text)), _tells(_open(_all_said(h.header))) - {_stem(w) for w in _name_words(h.header)}
    for key in ln.sources:                                   # (a file that says both, there and in the line, has it so)
        new = more - set().union(*(_tells(_open(_all_said(x.header))) for e in schools for x in e.headers if key in x.sources))
        same = new & line
        if len(same) < 2 and not same & HONOURS or len(same) < SURE * min(len(new), len(line)):
            return False
    return True


OF_LISTS = re.compile(r"activit|club|organi[sz]ation|member|leader|volunt|involve", re.I)     # "Activities:" among the skills


def in_the_list(a: str, b: str) -> bool:
    """Is one point of a list ("Activities: Hiking Club (treasurer), Chess Club") what the other line tells ("Treasurer of the Hiking
    Club, kept a budget of $4,000")?"""
    said = _tells(_open(b))
    return ":" in a and not COURSES.match(a) and any(
        len(point) > 1 and point <= said for x in re.split(r"[,;]", a.partition(":")[2]) if (point := _tells(_open(x))))


def _one_name(a: Header, b: Header) -> bool:
    x, y = _name_words(a), _name_words(b)
    return bool(x and y) and (x <= y or y <= x)


def _so_alike(a: BankEntry, b: BankEntry) -> bool:
    """Do two rivals have one name, a line that tells the same, the same dates, or a word of their names and the same month they begin
    in? (Then you are asked which it is.)"""
    x, y = a.agreed[0].header, b.agreed[0].header
    p, q = _span(x), _span(y)
    return _one_name(x, y) or bool(p and p == q) or bool(p and q and p[0] <= q[1] and q[0] <= p[1]) and _share(x, y) or any(
        likeness(m.text, n.text) >= SURE for m in a.lines for n in b.lines)


def _rivals(entries: list[BankEntry]) -> set[frozenset]:
    """What may be one thing told in two ways, and so never stands on one page: two entries that no file shows together, unless they
    are plainly two (_plainly_two) — and never two of one name. The list of ways to write one job twice has no end; that of
    ways to be two jobs is short. Also a line that names an entry of another place ("Treasurer of the Student Investment Club" under
    ACTIVITIES, a job there; a certificate among the skills and among the schools), a line of a list that is a bullet in one file and
    a row with a bold name in another, and the very same heading twice, whoever shows it: by a slip."""
    out, school, names = set(), _schools(entries), _school_names(entries)

    def listed(e: BankEntry) -> list[tuple[str, str, set[str]]]:
        if e.kind in ("education", "work", "project"):
            return []
        return [(ln.id, ln.text, set(ln.sources)) for ln in e.lines] if not e.headers else [
            (e.id, plain(h.header.left), set(e.seen_in)) for h in e.headers if not e.lines and not dates_of(h.header)]

    def label(text: str) -> list[str]:
        return _tokens(text.partition(":")[0]) if ":" in text else []
    headed = [e for e in entries if e.headers]
    known = {e.id: frozenset() if e.kind == "education" else school for e in headed}
    few = {e.id: 3 if e.kind == "skills" else 2 for e in entries}              # (a list of tools shares two words with many a project)
    for a, b in itertools.combinations(headed, 2):
        pairs = [(x.header, y.header) for x in a.headers for y in b.headers]
        if "skills" in (a.kind, b.kind) or (a.kind == "education") != (b.kind == "education"):
            least = max(few[a.id], few[b.id])
            one = any(plainly(plain(x.left)) == plainly(plain(y.left)) or not _over_before(_span(x), _span(y)) and (
                _called(x, _all_said(y), known[a.id], least) or _called(y, _all_said(x), known[b.id], least)) for x, y in pairs)
        else:
            one = any(_one_name(x, y) for x, y in pairs) or not _plainly_two(a, b, frozenset() if a.kind == "education" else names)
        if any(x.text == y.text for x, y in pairs) or one and not set(a.seen_in) & set(b.seen_in):
            out.add(frozenset((a.id, b.id)))
    for e, o in itertools.permutations(headed + [e for e in entries if not e.headers], 2):
        out |= {frozenset((e.id, ln.id)) for ln in o.lines if not set(e.seen_in) & set(ln.sources) and not COURSES.match(ln.text)
                and any(_called(h.header, ln.text, known[e.id], few[o.id], 3 if o.headers or ln.rows or o.kind == "skills" else 2)
                        for h in e.headers)}                 # (two words are enough in a list of prizes; a job may be about "Power BI")
    for (i, x, of), (j, y, by) in itertools.combinations([v for e in entries for v in listed(e)], 2):
        if i != j and not ("." in i and "." in j) and not of & by and (label(x) and label(x) == label(y) or likeness(x, y) >= UNSURE):
            out.add(frozenset((i, j)))
    return out


def _stem(w: str) -> str:
    """("engineer" and "engineering", "library" and "libraries" are one word)"""
    end = next((x for x in ("ations", "ation", "ings", "ing", "ed", "es", "s", "ion", "e") if w.endswith(x) and len(w) - len(x) >= 4), "")
    w = w[:len(w) - len(end)]
    return w[:-1] + "i" if w.endswith("y") else w


@functools.lru_cache(maxsize=4096)
def _content(text: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in _tokens(text) if w not in STOP and len(w) > 1)


def likeness(a: str, b: str) -> float:
    """How much of the shorter wording's content the other one tells too (0..1); a shared figure weighs double."""
    ca, cb = _content(a), _content(b)

    def weight(ws):
        return sum(2 if any(c.isdigit() for c in w) else 1 for w in ws)
    low = min(weight(ca), weight(cb))
    return weight(ca & cb) / low if low else 0.0


def find_files(storage: str | Path | list) -> list[Path]:
    if isinstance(storage, (list, tuple)):                   # (in one order, whoever lists them: the ids of the bank follow it)
        return sorted(map(Path, storage), key=lambda p: (p.name.lower(), str(p)))
    folder = Path(storage).expanduser()
    if not folder.is_dir():
        raise BadStorage(f"The résumé folder does not exist: {folder}")
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
                   and not p.name.startswith((".", "~"))), key=lambda p: (p.name.lower(), str(p)))


def made_here(path: Path, made: frozenset[str] = frozenset()) -> bool:
    """A page this program made for one job, saved among the stored résumés under whatever name ("… (1).pdf", "… - Copy.pdf"):
    it is a copy of some of your lines, not a résumé of its own. It is known by its content: one of the pages kept (made:
    audit.marks), or its name still holds the beginning of its own sha256."""
    if "not-approved_resume" in path.name.lower() or path.name in made:
        return True
    sha = disk.sha(path)
    return sha in made or any(sha.startswith(m.lower()) for m in MADE.findall(path.name))


def _pages(data: bytes) -> int:
    try:
        with pdfium.opened(data) as pdf:
            return len(pdf)
    except Exception:                                # (no PDF: read_resume says it)
        return 0


def load(storage: str | Path | list, made: frozenset[str] = frozenset()) -> Bank:
    """Every résumé PDF of the folder (or the listed files) -> the bank. A file that is no résumé, or that cannot be read
    with certainty, is left out and named in `skipped` — its text is never used half-read. One that another program holds is
    not left out: there is no bank then (Unreadable), or pages would be made of fewer résumés than you have."""
    resumes, skipped, unproven, notes = [], [], [], {}
    for p in find_files(storage):
        if NOT_A_RESUME.search(p.stem):
            skipped.append((p.name, "by its name, no résumé: give it another name if it is one"))
            continue
        try:
            if made_here(p, made):
                skipped.append((p.name, "it was made here for one job: only your own résumés are copied from"))
                continue
            data = disk.read(p)
        except FileNotFoundError:
            skipped.append((p.name, "it is no longer there"))
            continue
        except OSError as e:
            raise Unreadable(f"{p.name} cannot be opened just now: close it in the program that holds it, and try again") from e
        try:
            if (n := _pages(data)) > 1:              # (said first: what a second page does to the reading is no reason)
                raise BadStorage(intake.MANY.format(n))
            r = read_resume(p, data)
            _without_employer(r)
            wrong, drawn, notes[r.key] = intake.examine(r)
            if wrong:                                # (one at a time: the first is what to do first)
                raise BadStorage(wrong[0])
            resumes.append(r)
            if not drawn:
                unproven.append(r.key)
        except BadStorage as e:
            skipped.append((p.name, str(e).removeprefix(f"{p.name}: ")))
    if not resumes:
        why = "; ".join(f"{n}: {w}" for n, w in skipped) or "there is no PDF in it: save your résumé there as a PDF"
        raise BadStorage(f"No usable résumé in the storage — {why}")
    keys = [r.key for r in resumes]
    if len(set(keys)) != len(keys):
        raise BadStorage("Two résumés in the storage have the same file name: give one of them another")
    people = {plain(r.name).lower(): plain(r.name) for r in resumes}
    if len(people) > 1:
        raise BadStorage(f"Keep the résumés of one person only: the storage holds those of different people: {' and '.join(people.values())}"
                         ". If they are one person, write the name the same way on all files")
    bank = build(resumes, skipped)
    bank.unproven, bank.notes = unproven, {r.key: notes[r.key] for r in resumes if notes[r.key]}
    return bank


def _without_employer(r: Resume) -> None:
    """A role that has lost its employer: two roles stand under one name there, and by itself the second would stand on a page as if
    it were a job of its own — under whatever employer comes before it."""
    every = [e.header for s in r.sections for e in s.entries if e.header]
    for s in r.sections:
        heads = [e.header for e in s.entries if e.header] if names_a_section(s.title) else every
        # (a role: the row with the dates under a name without any, and how it is written)
        roles = {(left[0].bold, left[0].italic, left[0].size) for h in heads if len(h.rows) > 1 and not parse_dates(plain(h.right))
                 for _, left, right in h.rows[1:] if parse_dates(plain(right))}
        for above, e in zip([None, *s.entries], s.entries):
            when = dates_of(e.header) if e.header and len(e.header.rows) == 1 else None
            if not when:
                continue
            first, over = e.header.left[0], above and above.header and not above.bullets and dates_of(above.header)
            if not above and (first.bold, first.italic, first.size) in roles and not names_a_section(s.title):
                raise BadStorage(ALONE.format(s.title, e.header.text[:60]))
            if (first.bold, first.italic, first.size) in roles and above and above.bullets:
                raise BadStorage(f"the line “{e.header.text[:60]}” has no heading above it: write the name of the school or employer "
                                 "in bold on the line above")
            if over and over != when and over[0] <= when[0] and when[1] <= over[1]:
                raise BadStorage(f"“{above.header.text[:50]}” and “{e.header.text[:50]}” each end with dates, the second ones inside the "
                                 "first: if it is a role there, take the dates off the line above it")


def slot_name(resumes: list[Resume], section) -> str:
    """The section an entry belongs to: "PROJECTS" of one résumé and "RESEARCH & PROJECTS" of another are the same
    place — unless a stored résumé has two sections of that kind; then each title is its own place, in capitals or not."""
    k = section.kind
    twice = any(sum(s.kind == k for s in r.sections) > 1 for r in resumes)
    return f"{k}:{section.title.upper()}" if twice or k == "other" else k


def build(resumes: list[Resume], skipped: list[tuple[str, str]]) -> Bank:
    groups: list[dict] = []
    for r in resumes:
        for s in r.sections:
            slot = slot_name(resumes, s)
            free = [g for g in groups if g["slot"] == slot and r.key not in g["seen"]]
            # (the surest first: of two roles at one employer each finds its own)
            sure = sorted(((_likest(e.header, g) if e.header and g["heads"] else int(not e.header and not g["heads"]), -n, -place)
                           for n, g in enumerate(free) for place, e in enumerate(s.entries)), reverse=True)
            homes: dict[int, dict] = {}
            for how, n, place in sure:
                if how and -place not in homes and not any(free[-n] is g for g in homes.values()):
                    homes[-place] = free[-n]
            for place, e in enumerate(s.entries):
                hit = homes.get(place)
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
    saved = {r.key: _saved(r) for r in resumes}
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
            same = next((c for c in lines if c.text == b.text and [plain(x) for x in c.rows] == [plain(x) for x in b.rows]), None)
            if same:
                same.sources.append(key)
                same.places[key] = i
                same.printed = min(same.printed, b.lines)
                same.leads = same.leads or i == 0
                if _dress(b.runs) != _dress(same.runs):
                    same.own[key], same.own_rows[key] = b.runs, b.rows
                elif sum(bool(r.uri) for r in b.runs) > sum(bool(r.uri) for r in same.runs):
                    same.runs, same.rows = b.runs, b.rows
            else:
                lines.append(LineChoice(f"{eid}.{len(lines) + 1}", eid, b.runs, b.text, [key], {key: i}, b.lines, i == 0, b.rows))
        entries.append(BankEntry(eid, g["kind"], heads, lines, g["seen"], g["counts"], g["slot"]))
    # the same achievement in two wordings, or one figure of a school with two values — only between lines that never stand together
    # on a stored résumé (what a list of tools names stands in the lines of many jobs, too)
    every = [ln for e in entries for ln in e.lines]
    kinds, bare = {e.id: e.kind for e in entries}, {e.id for e in entries if not e.headers and e.kind != "skills"}
    _in_each_way(every, kinds, resumes)
    led = _lead_as_most([(f"E{n}", h, key) for n, g in enumerate(groups, 1) for h, key in g["heads"]], entries, resumes)
    for a, b in itertools.combinations(every, 2):
        pair, mine, yours = frozenset((a.id, b.id)), kinds[a.entry], kinds[b.entry]
        if plainly(a.text) == plainly(b.text):               # (also where one file has both: by a slip)
            overlaps.add(pair)
        elif set(a.sources) & set(b.sources):
            continue
        elif same_run(a.text, b.text) or "education" in (mine, yours) and (a.entry == b.entry or mine != yours) and figures(
                a.text) & figures(b.text):
            overlaps.add(pair)
        elif any((OF_LISTS.search(x.text.partition(":")[0]) if kinds[x.entry] == "skills" else kinds[x.entry] == "education" or x.entry in bare)
                 and y.entry in bare and in_the_list(x.text, y.text) for x, y in ((a, b), (b, a))):
            overlaps.add(pair)
        elif a.entry == b.entry or {mine, yours} <= {"education", "skills"}:
            same = 1.0 if a.rows and b.rows else likeness(a.text, b.text)          # (of two paragraphs one is shown)
            if same >= UNSURE:
                overlaps.add(pair)
            if UNSURE <= same < SURE:
                unsure.append((a.id, b.id))
        elif not ("skills" in (mine, yours) and {mine, yours} & {"work", "project"}) and likeness(a.text, b.text) >= SURE:
            overlaps.add(pair)
    sha = hashlib.sha256("|".join(sorted(f"{r.path.name}:{r.sha}" for r in resumes)).encode()).hexdigest()
    times = sorted(set(saved.values()))
    state = hashlib.sha256("|".join([sha, *(f"{r.key}:{times.index(saved[r.key])}" for r in resumes)]).encode()).hexdigest()
    return Bank(resumes, skipped, entries, overlaps, sha, unsure, rivals=_rivals(entries), led=led, state=state)


def _lead_as_most(heads: list[tuple[str, Header, str]], entries: list[BankEntry], resumes: list[Resume]) -> list[str]:
    """One linked word may lead to one address in one file and to another in the next, a page that has moved: a fact, like a date. In all
    headings and lines it leads where it leads on most files (of two on equally many: on the one saved last) — and you are told.
    heads: (entry, a heading as a file has it, that file)"""
    of = {r.key: r for r in resumes}
    said = [(("", *k), u, r) for r in resumes for k, u in _leads(x for c in r.contact for x in c)]
    said += [((eid, *k), u, of[key]) for eid, h, key in heads for k, u in _leads(x for _, a, b in h.rows for x in a + b)]
    said += [((b.text, *k), u, r) for r in resumes for s in r.sections for e in s.entries for b in e.bullets for k, u in _leads(b.runs)]
    best = _agreed(said)
    for e in entries:
        for h in e.headers:
            rows = iter(_as_they_lead([side for _, a, b in h.header.rows for side in (a, b)], e.id, best))
            left, right, *more = rows
            h.header = Header(left, right, list(zip(more[::2], more[1::2])), h.header.kinds)
        for ln in e.lines:
            ln.runs, ln.rows = _as_they_lead([ln.runs], ln.text, best)[0], _as_they_lead(ln.rows, ln.text, best)
            ln.own = {k: _as_they_lead([v], ln.text, best)[0] for k, v in ln.own.items()}
            ln.own_rows = {k: _as_they_lead(v, ln.text, best) for k, v in ln.own_rows.items()}
    ways: dict[tuple, dict[str, list[str]]] = {}
    for place, uri, r in said:
        ways.setdefault(place, {}).setdefault(_to(uri), []).append(r.path.name)
    every = [*(x for r in resumes for c in r.contact for x in c), *(x for _, h, _ in heads for _, a, b in h.rows for x in a + b),
             *(x for r in resumes for s in r.sections for e in s.entries for b in e.bullets for x in b.runs)]
    shown = {x.text.strip().lower(): x.text.strip() for x in every if x.uri}
    return [f"The link “{shown[place[1]][:40]}” leads to " + ", ".join(f"{to[:70]} in {' and '.join(names)}" for to, names in some.items())
            + f": tailored résumés use {_to(best[place])[:70]}" for place, some in ways.items() if len(some) > 1]


def _dress(runs: list[Run]) -> list[tuple]:
    """The words with their bold, italics and colour — without size and links."""
    out: list[tuple] = []
    for r in runs:
        how = (r.bold, r.italic, r.color)
        if out and out[-1][1] == how:
            out[-1] = (out[-1][0] + r.text, how)
        else:
            out.append((r.text, how))
    return out


def _header_id(h: Header) -> list[tuple]:
    """(The same words in other letters, a role in bold here and in italics there, are another version of it.)"""
    return [(k, _dress(a), _dress(b)) for k, a, b in h.rows]


def _links(h: Header) -> int:
    return sum(bool(r.uri) for _, a, b in h.rows for r in a + b)
