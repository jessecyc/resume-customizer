"""Chooses the lines of one résumé: the set that shows most of what the job asks for and fills exactly one page in the
house format. Claude gives every stored line a relevance (0-100) and names the requirements it proves; the choice itself
is made here, by search over all combinations the stored résumés allow:

  * every school of the résumé that is followed, and every line that ALL stored résumés carry (the GPA line), always stays; another
    school (the newer degree, on a page made like an older file) stands there wherever it can;
  * a section keeps between the fewest and the most entries it has on the stored résumés, an entry its number of lines,
    and the line it begins with begins it on one of them;
  * the sections, their titles and their order are those of the résumé that is followed (one it lacks: of the résumé closest to
    the job, where the page has room for it); what its title does not describe stays away;
  * a paragraph without bullets (a summary, a plain list of skills) stands on every page made like the résumé it is from,
    line by line as it stands there, and on no other; titles in capitals and titles in words are never mixed;
  * one thing is never told twice: two wordings of one achievement never stand together, nor two entries that are not plainly
    two (storage._rivals), nor a figure, a minor or honours that the heading of the school states already;
  * an entry has a heading in as many rows as those of that section have in the résumé that is followed (the same letters, dates
    or a place at the right only where it has them there); one without such a heading stays away from its page;
  * jobs run newest first, projects most relevant first; the page is full and vertically centred, as the
    résumé it is made like; where that one begins at the top and ends where its text ends, the page may too."""
from __future__ import annotations

import datetime as dt
import heapq
import itertools
import re
from dataclasses import dataclass, field, replace

from .errors import NotApproved
from .reader import Header, Run, plain
from .render import flow, ink
from .storage import (JOBS, Bank, BankEntry, HeaderChoice, LineChoice, heading_as, in_colours_of, in_rows_of, less_or_more, link_colours,
                      plainly, same_heading, same_run, schools_in, told_again)
from .style import Style, gap_name

COVER = 12.0          # worth of proving one requirement at all, per point of its importance (1-5)
THIN = 14.0           # an entry shown with one line although it has more: worth less (a job told in one line looks thin)
SCHOOL = 40.0         # a school of another file on the page, whatever the job asks for: a degree is not left out for a line more
ELSEWHERE = 10.0      # a line that the résumé followed has under another heading: worth less here
CROWDED = 60.0        # per unit of stretch away from the middle: the stored résumés' own comfortable spacing is preferred
TOO_SHORT = "The stored résumés do not hold enough lines to fill one page in their own format"
# how it is said that two files tell one thing in two ways, so that no page like one of them can show it (engine._rehearse)
TWO_WAYS = OTHERWISE, AGAIN = "says something else than", "states once more what"
EMPTY = "nothing stands under"
KEEP = 16             # partial choices kept per page height while searching (checked against 200: the same choices)
# words of a section's title that say nothing about what stands there: "PROFESSIONAL EXPERIENCE" is any job, "RESEARCH" not
ANY_TITLE = set("experience experiences work professional employment relevant related career history background selected key recent "
                "other additional of the".split())


@dataclass
class Scores:
    relevance: dict[str, int]                       # line id -> 0..100
    proves: dict[str, list[str]]                    # line id -> requirement ids
    importance: dict[str, int]                      # requirement id -> 1..5
    closest: str = ""                               # the stored résumé closest to the job
    posting: str = ""


@dataclass
class Picked:
    entry: BankEntry
    header: HeaderChoice | None
    lines: list[LineChoice]


@dataclass
class Plan:
    sections: list[tuple[str, list[Picked]]]
    value: float
    proven: set[str]
    notes: list[str] = field(default_factory=list)

    @property
    def line_ids(self) -> list[str]:
        return [ln.id for _, ps in self.sections for p in ps for ln in p.lines]


@dataclass
class _Option:
    slot: str
    entry: BankEntry
    lines: tuple[LineChoice, ...]
    h: tuple[float, float]           # its height at the least / most distances, from its first line's baseline to the last
    value: float
    ids: int = 0                     # it and its lines / what they must not stand with / the requirements they prove: bits
    never_with: int = 0
    proves: int = 0


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", text.lower()))


def _in_rows_of(shown: tuple[list[Header], list[Header], list[tuple]], style: Style, h: Header) -> bool:
    """Is it written like the headings shown, those of the résumé that is followed? (Letters further on in a row may be known from another
    file of its format.)"""
    return all((k, r.bold, r.italic) in style.sizes for k, a, b in h.rows for r in a + b) and in_rows_of(shown, h)


def pick_header(e: BankEntry, scores: Scores, shown: tuple[list[Header], list[Header], list[tuple]], style: Style) -> HeaderChoice | None:
    """The heading of an entry in rows as the résumé has that the page follows (shown: Bank.shown). Of the versions that state the
    agreed facts (they differ in the tools they name): its own one, if it says the very same in other rows; else the one naming most
    of the posting's words, then the closest résumé's, then the one most résumés use. Where none of them stands in such rows: its
    own one, if it only says less or more than they do (Bank.conflicts tells you so)."""
    posting, agreed, key = _words(scores.posting), e.agreed, style.model
    there = [h for h in e.headers if _in_rows_of(shown, style, h.header)]
    same = [h for h in there if h not in agreed and same_heading(h.header, agreed[0].header)]
    own = [h for h in there if key in h.sources and less_or_more(h.header, agreed[0].header)]
    fit = [h for h in same if key in h.sources] or [h for h in there if h in agreed] or same or own
    best = max(fit, default=None, key=lambda h: (
        len(_words(h.header.text) & posting), scores.closest in h.sources, len(h.sources)))
    return next((h for h in fit if h.header.text == best.header.text and key in h.sources), best)      # (in its own letters)


def describes(title: str, others: set[str]) -> bool:
    """Is this title true over an entry that stands under these others in your files? "RESEARCH EXPERIENCE" says more than
    "EXPERIENCE": only what is research in a file stands there. Of "RESEARCH & PROJECTS" one half is enough."""
    def says(text: str) -> set[str]:                         # ("projects" is "project")
        return {w[:6] for w in re.findall(r"\w+", text.lower()) if w not in ANY_TITLE}
    known = says(" ".join(others))
    return title in others or any(says(part) <= known for part in re.split(r"&|/|,|\band\b", title.lower()) if part.strip())


def never_shown(bank: Bank, style: Style, key: str) -> list[str]:
    """The entries and lines of the other files that no page made like this résumé shows, and that it has not itself."""
    p = Planner(bank, style.like(key), Scores(dict.fromkeys(bank.line_ids, 50), {}, {}, key))
    there, away = {e.id for es in p.slots.values() for e in es if p.options(e, set(), set())}, []
    own = {plainly(b.text) for s in p.like.sections for x in s.entries for b in x.bullets}
    names = [e.name for e in bank.entries if e.headers]
    for e in bank.entries:
        lines = [ln for ln in e.lines if key not in ln.sources and plainly(ln.text) not in own]
        if key in e.seen_in or e.id in there or not e.headers:
            away += [ln.text for ln in lines if ln.id in p.not_so or e.id not in there and key not in e.seen_in]
        elif e.lines or e.kind != "skills":
            away.append(e.agreed[0].header.text if names.count(e.name) > 1 else e.name)
    return away


def notes_of(bank: Bank, style: Style, key: str) -> list[str]:
    """What a person should know about pages made like this résumé."""
    said = [f"“{x[:50].rstrip(' (')}”" for x in never_shown(bank, style, key)]
    return bank.notes.get(key, []) + [
        f"A page made like it never shows {', '.join(said[:3])}{' and more' * (len(said) > 3)}: in your other files they are written in "
        "another way (rows, bold, colour, capitals or the form of the dates), or stand under a title that is not true for them here."] * bool(said)


class Planner:
    def __init__(self, bank: Bank, style: Style, scores: Scores):
        self.bank, self.style, self.scores = bank, style, scores
        room = style.right - style.text_x
        self.rows = {ln.id: len(ln.rows or flow(style.dress("bullet", ln.as_in(style.model)), room, ln.printed)[0])
                     for e in bank.entries for ln in e.lines}
        self.like = like = next((r for r in bank.resumes if r.key == style.model), bank.resumes[0])
        off = bank.kept_off.get(like.key, set())
        self.links = link_colours(like, True)
        self.capitals, self.not_so = like.sections[0].title.isupper(), {
            ln.id for e in bank.entries for ln in e.lines if like.key not in ln.sources and (
                ln.rows or ln.id in off or not in_colours_of(like, ln.as_in(like.key), kind=e.kind))}
        self.titles = {bank.slot_of(like, s): s.title for s in like.sections}
        built: dict[str, set[bool]] = {}                     # section -> do its entries have headings there?
        for s in like.sections:
            for x in s.entries:
                built.setdefault(bank.slot_of(like, s), set()).add(x.header is not None)
        there = {e.id: bank.shown(like.key, e.slot) for e in bank.entries}
        self.heads = {e.id: None if e.id in off else pick_header(e, scores, there[e.id], style) for e in bank.entries}
        self.slots: dict[str, list[BankEntry]] = {}
        for e in bank.entries:
            if self._titled(e) and (self.heads[e.id] or not e.headers and any(ln.id not in self.not_so for ln in e.lines)) \
                    and bool(e.headers) in (built.get(e.slot) or (True, False)):
                self.slots.setdefault(e.slot, []).append(e)
        shows: dict[tuple, set[str]] = {}                    # (kind, a line) -> the résumés that have it, whatever they call its school
        for e in bank.entries:
            for ln in e.lines:
                shows.setdefault((e.kind, ln.text), set()).update(ln.sources)
        self.always = {k for k, v in shows.items() if len(v) == len(bank.resumes) and k[0] not in JOBS}
        self.unlike = [e for e in bank.entries if e.headers and like.key in e.seen_in and not self.heads[e.id]]
        self.away = self._elsewhere()
        self.bit = {i: 1 << n for n, i in enumerate([*bank.line_ids, *(e.id for e in bank.entries)])}
        self.apart: dict[str, set[str]] = {}                 # id -> what must not stand beside it
        for a, b in map(tuple, [*bank.overlaps, *bank.rivals]):
            self.apart.setdefault(a, set()).add(b)
            self.apart.setdefault(b, set()).add(a)
        name, self.contact = bank.person_in(style.model)
        self.above, self.below = ink(style.dress("name", name))[0], {}      # (points of ink; below: line id -> points)
        self.reqs = list(scores.importance)
        self.req_bit = {r: 1 << i for i, r in enumerate(self.reqs)}
        self.cover = {self.req_bit[r]: COVER * scores.importance[r] for r in self.reqs}
        self.order = list(self.titles)
        # the names of schools that every résumé has -> the entries with that name: one of each stays, whatever else is said of it
        names = [{x.strip().lower() for s in r.sections if s.kind == "education" for x_ in s.entries if x_.header for x in schools_in(x_.header)}
                 for r in bank.resumes]
        self.schools = [{e.id for e in bank.entries if e.kind == "education" and any(
            name == x.strip().lower() for h in e.headers for x in schools_in(h.header))} for name in sorted(set.intersection(*names))]
        for e in bank.entries:
            if e.kind == "education" and self.heads[e.id]:
                self._with_its_lines(e, [h for h in e.headers if _in_rows_of(there[e.id], style, h.header)])

    def _with_its_lines(self, e: BankEntry, heads: list[HeaderChoice]) -> None:
        """A school whose only line states once more what the heading does ("GPA 3.6"): the heading of a file that has that line,
        if it says no more than less."""
        agreed = self.heads[e.id]
        for h in [agreed, *(h for h in heads if less_or_more(h.header, agreed.header)), agreed]:
            self.heads[e.id] = h
            if self.options(e, set(), set()):
                return

    def _as_there(self) -> dict[str, HeaderChoice]:
        """The schools of the résumé followed that say in a line what the heading taken for them says too ("GPA 3.6"), with their own
        heading: then that line can stand, and a page that has no other line to spare is full."""
        key = self.like.key
        return {e.id: h for e in self.bank.entries if e.kind == "education" and self.heads[e.id] for h in e.headers
                if key in h.sources and less_or_more(h.header, self.heads[e.id].header) and any(
                    key in ln.sources and self._stated(e, ln) for ln in e.lines)}

    def _with_more(self) -> list[str]:
        """The sections with those that the résumé followed lacks and the closest one has, each behind the one it follows there. A second
        section of one kind only where the closest one has it beside all those of that kind here (LEADERSHIP beside PROJECTS)."""
        base = next((r for r in self.bank.resumes if r.key == self.scores.closest), self.like)
        slots = list(dict.fromkeys(self.bank.slot_of(base, s) for s in base.sections))
        order, before = list(self.order), ""
        has = {s.kind for s in self.like.sections if s.kind != "other" and self.bank.slot_of(self.like, s) not in (
            k for k in slots if ":" in k)}
        files = [{self.bank.slot_of(r, s) for s in r.sections} for r in self.bank.resumes]

        def named(k: str) -> set[str]:
            return set(re.findall(r"[A-Z]{4,}", k.partition(":")[2])) - {"OTHER", "ADDITIONAL", "EXPERIENCE", "SKILLS"}

        def twin(k: str) -> bool:                            # (AWARDS here, HONORS & AWARDS there: one section, unless a file has both)
            return any(x != k and named(k) & named(x) and not any({k, x} <= f for f in files) for x in order)
        for k in slots:
            if k not in self.titles and k in self.slots and k.partition(":")[0] not in has and not twin(k):
                order.insert(order.index(before) + 1 if before else 0, k)
            before = k if k in order else before
        return order

    # ---- what the stored résumés allow ------------------------------------------------------------------------------
    def _elsewhere(self) -> set[str]:
        """The lines that the résumé followed has too, but under another heading."""
        mine = [ln for e in self.bank.entries for ln in e.lines if self.like.key in ln.sources]
        return {ln.id for e in self.bank.entries for ln in e.lines if self.like.key not in ln.sources and any(
            x.entry != ln.entry and (plainly(x.text) == plainly(ln.text) or same_run(x.text, ln.text)) for x in mine)}

    def _titled(self, e: BankEntry) -> bool:
        """Is there a title for it: that of the résumé followed, if it is true for it — or the one it has elsewhere?"""
        if e.slot not in self.titles:
            return bool(self._titles_of(e))
        return e.kind not in JOBS or describes(self.titles[e.slot], {t for t, _ in e.seen_in.values()})

    def _titles_of(self, e: BankEntry) -> dict[str, str]:
        """résumé key -> the title over this entry there, where titles are written as on the résumé the page follows"""
        return {k: title for k, (title, _) in e.seen_in.items() if title.isupper() == self.capitals}

    def _entries_range(self, slot: str) -> tuple[int, int]:
        seen = [sum(len(s.entries) for s in r.sections if self.bank.slot_of(r, s) == slot) for r in self.bank.resumes]
        seen = [n for n in seen if n]
        return min(seen), max(seen)

    def _lines_range(self, e: BankEntry) -> tuple[int, int]:
        """At least as many lines as this very entry has in your files, at most as many as any job has there: different lines
        of one job from different files may stand together. (With fewer, a line could lean on one that is gone: "each
        strategy", and no strategy named.) A school keeps a line wherever it has one, unless it has none in the résumé followed: two
        headings that follow each other are mixed up by some readers."""
        key = self.like.key
        bare = key in e.seen_in and not any(key in ln.sources for ln in e.lines)
        counts = [n for n in e.counts if n and not bare] or [0]
        most = max(n for x in self.bank.entries if (x.kind in JOBS) == (e.kind in JOBS) and (x is e or e.kind in JOBS)
                   for n in x.counts)
        return min(counts), most

    def _height(self, kinds: list[str]) -> tuple[float, float]:
        names = [gap_name(a, b) for a, b in zip(kinds, kinds[1:])]
        return sum(self.style.gap(n, 0) for n in names), sum(self.style.gap(n, 1) for n in names)

    def _after(self, slot: str, this: str) -> tuple[float, float]:
        """What stands between the last row of an entry of this section and the next heading or title: closer, where its entries are
        rows without lines."""
        last = [self.heads[e.id].header.rows[-1][0] for e in self.slots[slot] if self.heads[e.id] and not e.lines]
        name = gap_name(last[0] if 2 * len(last) > len(self.slots[slot]) else "bullet", this)
        return self.style.gap(name, 0), self.style.gap(name, 1)

    def options(self, e: BankEntry, forced: set[str], banned: set[str]) -> list[_Option]:
        header = self.heads[e.id]
        must = {ln.id for ln in e.lines if (e.kind, ln.text) in self.always or ln.id in forced or ln.rows}
        must -= self.not_so
        lines = self._in_their_order(e, [ln for ln in e.lines if (ln.id not in banned or ln.id in must) and ln.id not in self.not_so
                                         and not self._stated(e, ln)])
        lo, hi = self._lines_range(e)
        out = []
        for n in range(lo, hi + 1):
            for combo in itertools.combinations(lines, n):
                ids = {ln.id for ln in combo}
                if e.headers and combo and any(x.leads for x in e.lines if x.id not in self.not_so) and not combo[0].leads:
                    continue                                 # what stands first here stands first in one of your files
                if not must <= ids or any(frozenset(p) in self.bank.overlaps for p in itertools.combinations(ids, 2)):
                    continue
                kinds = [k for k, *_ in header.header.rows] if header else []
                for ln in combo:
                    kinds += ["text"] * self.rows[ln.id] if ln.rows else ["bullet"] + ["cont"] * (self.rows[ln.id] - 1)
                worth = sum(self._worth(x) for x in combo) + SCHOOL * (e.kind == "education")
                if n == 1 and len(lines) > 1 and e.kind in ("work", "project"):
                    worth -= THIN
                never = sum(self.bit[o] for o in set().union(*(self.apart.get(i, ()) for i in (*ids, e.id))) - ids)
                proves = 0
                for i in ids:
                    for r in self.scores.proves.get(i, []):
                        proves |= self.req_bit.get(r, 0)
                out.append(_Option(e.slot, e, combo, self._height(kinds), worth, sum(self.bit[i] for i in (*ids, e.id)), never,
                                   proves))
        return out

    def _in_their_order(self, e: BankEntry, lines: list[LineChoice]) -> list[LineChoice]:
        """As they follow each other in your files. Where two files tell the lines of one job in another order, those of the résumé
        followed (or of the first one that has this job) stand as they do there: what begins a job there begins it here."""
        key = self.like.key if self.like.key in e.seen_in else next(iter(e.seen_in))
        out = sorted(lines, key=lambda ln: (max(ln.places.values()), ln.id))
        own = iter(sorted((ln for ln in out if key in ln.places), key=lambda ln: ln.places[key]))
        return [next(own) if key in ln.places else ln for ln in out]

    def _stated(self, e: BankEntry, ln: LineChoice) -> HeaderChoice | None:
        """The heading of a school that says already what this line says ("GPA 3.6", "cum laude"): the page says it once."""
        schools = [x for x in self.bank.entries if x.kind == "education"]
        heads = [self.heads[x.id] for x in schools if x is e or e.kind != "education" and not ln.rows]
        return next((h for h in heads if h and told_again(h, ln, schools)), None)

    def _worth(self, ln: LineChoice) -> float:
        return float(self.scores.relevance.get(ln.id, 0)) - (ELSEWHERE if ln.id in self.away else 0)

    # ---- the search --------------------------------------------------------------------------------------------------
    def plan(self, forced: set[str] = frozenset(), banned: set[str] = frozenset(), entries: set[str] = frozenset(),
             first: list[str] = ()) -> Plan:
        """forced / banned: lines that must / must not stand on the page · entries: jobs and projects that must be there ·
        first: projects in the order they lead their section"""
        self.first, more, own, there = list(first), self._with_more(), self.order, self._as_there()
        ways = [(own, {})]
        if more != own:                                      # (there may be no room for a section of another résumé)
            ways.insert(0, (more, {}))
        if there:
            ways.append((own, there))
        for n, (self.order, heads) in enumerate(ways, 1):
            self.heads |= heads
            try:
                return self._searched(forced, banned, entries)
            except NotApproved:
                if n == len(ways):
                    raise

    def _searched(self, forced: set[str], banned: set[str], entries: set[str]) -> Plan:
        total, st = len(self.bank.resumes), self.style
        if any(e.kind == "education" for e in self.unlike):
            raise NotApproved(f"No page is possible: {self._otherwise('education')}")
        head = ["name"] + ["contact"] * len(self.contact)
        h0, h1 = self._height(head + ["section"])
        # a partial choice: (worth, proven requirements, options, height at the least / most distances, its lines)
        states: dict = {round(h0): [(0.0, 0, (), h0, h1, 0)]}
        for i, slot in enumerate(self.order):
            if slot not in self.slots:
                raise NotApproved(f"No page is possible: {self._otherwise(slot)}")
            lo, hi = self._entries_range(slot)
            start = self._after(self.order[i - 1], "section") if i else (0.0, 0.0)
            between = self._after(slot, "heading")
            layer = {(0, k): v for k, v in states.items()}
            for e in self.slots[slot]:
                stays = (len(e.seen_in) == total and e.kind not in ("work", "project")) or e.id in entries or any(
                    ln.id in forced for ln in e.lines) or e.kind == "education" and self.like.key in e.seen_in
                opts = self.options(e, set(forced), set(banned))
                if stays and not opts:
                    raise NotApproved(f"No page is possible: {self._no_lines(e, set(banned))}")
                first = "section>heading" if e.headers else "section>text" if e.lines[0].rows else "section>bullet"
                top = (start[0] + st.gap(first, 0), start[1] + st.gap(first, 1))
                nxt: dict = {}
                for (n, k), cells in layer.items():
                    if not stays:
                        nxt.setdefault((n, k), []).extend(cells)
                    if n >= hi:
                        continue
                    g0, g1 = between if n else top
                    for o in opts:
                        add0, add1 = g0 + o.h[0], g1 + o.h[1]
                        for value, proven, chosen, a, b, ids in cells:
                            if ids & o.never_with:
                                continue
                            worth, new = value + o.value, o.proves & ~proven
                            while new:
                                bit = new & -new
                                worth += self.cover[bit]
                                new ^= bit
                            nxt.setdefault((n + 1, round(a + add0)), []).append(
                                (worth, proven | o.proves, chosen + (o,), a + add0, b + add1, ids | o.ids))
                layer = {k: self._best(v) for k, v in nxt.items()}
            states = {}
            for (n, k), cells in layer.items():
                if n >= lo:
                    states.setdefault(k, []).extend(cells)
            if any(e.kind == "education" for e in self.slots[slot]):
                states = {k: some for k, v in states.items() if (some := [c for c in v if all(
                    ids & {o.entry.id for o in c[2]} for ids in self.schools if ids & {e.id for e in self.slots[slot]})])}
            states = {k: self._best(v) for k, v in states.items()}
            if not states:
                raise NotApproved(self._too_few(slot, lo, set(forced), set(banned)))
        best, short = None, False
        for cells in states.values():
            for value, proven, chosen, a, b, _ in cells:
                room = self._room(chosen)
                short = short or a < room[0]
                if a > room[1] - 0.2 or b < room[0] + 0.2:
                    continue
                aim = (room[0] + room[1]) / 2 if st.top is None else min(room[1], (a + b) / 2)
                stretch = (aim - a) / max(b - a, 1e-6)
                score = value - CROWDED * abs(min(1.0, max(0.0, stretch)) - 0.5)
                if best is None or score > best[0]:
                    best = (score, value, proven, chosen)
        if best is None:
            raise NotApproved(TOO_SHORT if short else "Even the shortest choice is longer than one page")
        return self._finish(*best[1:])

    def _room(self, chosen: tuple) -> tuple[float, float]:
        """The least and the most points from the first baseline to the last one that fill the page. How far the letters of the name
        reach above, and those of the last line below, is measured: a "g" or a bracket there makes the page longer."""
        st, last = self.style, self._in_order([o for o in chosen if o.slot == chosen[-1].slot])[-1]
        row = last.lines[-1] if last.lines else self.heads[last.entry.id]
        if row.id not in self.below:
            self.below[row.id] = ink(self._last_row(row))[1]
        paper = st.page[1] - self.above - self.below[row.id]
        if st.top is not None:                               # (it begins at the top: it need not reach the end of the page)
            return 0.0, paper - st.top - st.low
        return paper - 2 * st.white[1], paper - 2 * st.white[0]

    def _last_row(self, row: LineChoice | HeaderChoice) -> list[Run]:
        st = self.style
        if isinstance(row, HeaderChoice):
            kind, left, right = row.header.rows[-1]
            return st.dress(kind, left) + st.dress(kind, right)
        return st.dress("text", row.rows_in(st.model)[-1]) if row.rows else \
            flow(st.dress("bullet", row.as_in(st.model)), st.right - st.text_x, row.printed)[0][-1]

    # ---- why there is no page ----------------------------------------------------------------------------------------
    def _otherwise(self, slot: str) -> str:
        """Which headings of the résumé followed say something else than the others do, so that a page like it shows neither; or that it
        has nothing in this section."""
        said = [(next(h for h in e.headers if self.like.key in h.sources), e.agreed[0]) for e in self.unlike if e.slot == slot]
        empty = any(self.bank.slot_of(self.like, s) == slot and not s.entries for s in self.like.sections)
        return "; ".join(f"“{own.header.text}” {OTHERWISE} “{h.header.text}” in {h.sources[0]}, and that is written in other rows or "
                         "letters" for own, h in said) or (
            f"{EMPTY if empty else 'no page can show what stands under'} “{self.titles.get(slot, slot)}”")

    def _no_lines(self, e: BankEntry, banned: set[str]) -> str:
        """Why nothing of this entry can be shown, in plain words."""
        again = next(((ln, h) for ln in e.lines if ln.id not in banned and (h := self._stated(e, ln))), None)
        if again:
            return f"“{again[0].text[:60]}” {AGAIN} the heading of {plain(again[1].header.left)} says on {again[1].sources[0]}"
        lo, out = self._lines_range(e)[0], sum(ln.id in banned for ln in e.lines)
        needs = f"{e.name or 'the skills list'} needs {lo} line{'s' * (lo != 1)}, and "
        if len(e.lines) - out < lo:
            return needs + f"{out} of its {len(e.lines)} are left out"
        return needs + (f"no {lo} of the {len(e.lines) - out} that are left may stand together (some tell the same achievement, or "
                        "none of them stands first in your files)")

    def _too_few(self, slot: str, lo: int, forced: set[str], banned: set[str]) -> str:
        """Why a section cannot be filled, in plain words."""
        title = next(t for e in self.slots[slot] for t, _ in e.seen_in.values())
        none = [e for e in self.slots[slot] if not self.options(e, forced, banned)]
        can, unlike = len(self.slots[slot]) - len(none), [self._otherwise(slot)] * any(e.slot == slot for e in self.unlike)
        said = f"No page is possible: the section “{title}” has at least {lo} entr{'y' if lo == 1 else 'ies'} on your résumés, and "
        if can < lo:
            return said + f"only {can} can be shown — {'; '.join([*unlike, *(self._no_lines(e, banned) for e in none)])}"
        return said + "not so many can stand on one page: their lines tell the same achievements as others that must stay"

    @staticmethod
    def _best(cells: list) -> list:
        if len(cells) <= KEEP:
            return cells
        return heapq.nlargest(KEEP, cells, key=lambda c: c[0])

    # ---- order and titles --------------------------------------------------------------------------------------------
    def _finish(self, value: float, proven: int, chosen: tuple) -> Plan:
        sections = []
        for slot in self.order:
            here = [o for o in chosen if o.slot == slot]
            if not here:
                continue
            here = self._in_order(here)
            heads = [(o, self.heads[o.entry.id]) for o in here]
            sections.append((self._title(here), [Picked(o.entry, h and replace(h, header=heading_as(h.header, self.links)), list(o.lines))
                                                 for o, h in heads]))
        return Plan(sections, value, {r for r in self.reqs if self.req_bit[r] & proven})

    def _in_order(self, here: list[_Option]) -> list[_Option]:
        """The entries of one section, as they stand on the page. (VOLUNTEER EXPERIENCE is read like jobs: newest first)"""
        if here[0].entry.kind == "work" or here[0].entry.kind == "project" and re.search("EXPERIENCE", title := self._title(here), re.I) \
                and not re.search("PROJECT|RESEARCH|LEADERSHIP", title, re.I):
            never = (dt.date.min, dt.date.min)
            return sorted(here, key=lambda o: tuple(reversed(o.entry.dates or never)), reverse=True)
        if here[0].entry.kind == "project":
            lead = {eid: i for i, eid in enumerate(self.first)}
            return sorted(here, key=lambda o: (lead.get(o.entry.id, len(lead)), -o.value / max(1, len(o.lines))))
        place = {o.entry.id: next(at for k in (self.like.key, self.scores.closest, *o.entry.seen_in)
                                  if (at := o.entry.seen_in.get(k))) for o in here}
        here = sorted(here, key=lambda o: place[o.entry.id][1])
        if here[0].entry.kind == "education" and all(o.entry.dates for o in here):
            here.sort(key=lambda o: tuple(reversed(o.entry.dates)), reverse=True)          # (two files, each with its own school first)
        return here

    def _title(self, here: list[_Option]) -> str:
        """The title that the résumé followed has there; where it has no such section, the one under which most of the chosen
        entries stand (then: the more relevant ones; the closest résumé's)."""
        if here[0].slot in self.titles:
            return self.titles[here[0].slot]
        votes: dict[str, list] = {}
        for o in here:
            for key, title in self._titles_of(o.entry).items():
                v = votes.setdefault(title, [set(), 0.0, False])
                if o.entry.id not in v[0]:
                    v[0].add(o.entry.id)
                    v[1] += o.value
                v[2] = v[2] or key == self.scores.closest
        return max(votes, key=lambda t: (len(votes[t][0]), votes[t][1], votes[t][2]))
