"""Chooses the lines of one résumé: the set that shows most of what the job asks for and fills exactly one page in the
house format. Claude gives every stored line a relevance (0-100) and names the requirements it proves; the choice itself
is made here, by search over all combinations the stored résumés allow:

  * every school, and every line that ALL stored résumés carry (the GPA line), always stays;
  * a section keeps between the fewest and the most entries it has on the stored résumés, an entry its number of lines,
    and the line it begins with begins it on one of them;
  * one achievement is never told twice (two wordings of it never stand together);
  * jobs run newest first, projects most relevant first; the page is full and vertically centred."""
from __future__ import annotations

import datetime as dt
import heapq
import itertools
import re
from dataclasses import dataclass, field

from .errors import NotApproved
from .render import CAP, DROP, flow
from .storage import Bank, BankEntry, HeaderChoice, LineChoice
from .style import Style, gap_name

COVER = 12.0          # worth of proving one requirement at all, per point of its importance (1-5)
THIN = 14.0           # an entry shown with one line although it has more: worth less (a job told in one line looks thin)
CROWDED = 60.0        # per unit of stretch away from the middle: the stored résumés' own comfortable spacing is preferred
JOBS = ("work", "project")
KEEP = 16             # partial choices kept per page height while searching (checked against 200: the same choices)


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
    ids: int = 0                     # its lines / the lines they must not stand with / the requirements they prove: bits
    never_with: int = 0
    proves: int = 0


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", text.lower()))


def pick_header(e: BankEntry, scores: Scores) -> HeaderChoice | None:
    """Of the heading versions that state the agreed facts (they differ in the tools they name): the one naming most of the
    posting's words, then the closest résumé's, then the one most résumés use."""
    if not e.headers:
        return None
    posting = _words(scores.posting)
    return max(e.agreed, key=lambda h: (len(_words(h.header.text) & posting), scores.closest in h.sources, len(h.sources)))


class Planner:
    def __init__(self, bank: Bank, style: Style, scores: Scores):
        self.bank, self.style, self.scores = bank, style, scores
        room = style.right - style.text_x
        self.rows = {ln.id: len(flow(style.dress("bullet", ln.runs), room, ln.printed)[0])
                     for e in bank.entries for ln in e.lines}
        self.slots: dict[str, list[BankEntry]] = {}
        for e in bank.entries:
            self.slots.setdefault(e.slot, []).append(e)
        self.bit = {lid: 1 << i for i, lid in enumerate(bank.line_ids)}
        self.reqs = list(scores.importance)
        self.req_bit = {r: 1 << i for i, r in enumerate(self.reqs)}
        self.cover = {self.req_bit[r]: COVER * scores.importance[r] for r in self.reqs}
        base = next((r for r in bank.resumes if r.key == scores.closest), bank.resumes[0])
        order = [bank.slot_of(base, s) for s in base.sections]
        self.order = list(dict.fromkeys(order + [k for k in self.slots if self._everywhere(k)]))
        self.order = [k for k in self.order if k in self.slots]

    # ---- what the stored résumés allow ------------------------------------------------------------------------------
    def _everywhere(self, slot: str) -> bool:
        return all(any(self.bank.slot_of(r, s) == slot for s in r.sections) for r in self.bank.resumes)

    def _entries_range(self, slot: str) -> tuple[int, int]:
        seen = [sum(len(s.entries) for s in r.sections if self.bank.slot_of(r, s) == slot) for r in self.bank.resumes]
        seen = [n for n in seen if n]
        return min(seen), max(seen)

    def _lines_range(self, e: BankEntry) -> tuple[int, int]:
        """At least as many lines as this very entry has in your files, at most as many as any job has there: different lines
        of one job from different files may stand together. (With fewer, a line could lean on one that is gone: "each
        strategy", and no strategy named.) A school keeps a line wherever it has one: two headings that follow each other
        are mixed up by some readers."""
        counts = [n for n in e.counts if n] or [0]
        most = max(n for x in self.bank.entries if (x.kind in JOBS) == (e.kind in JOBS) and (x is e or e.kind in JOBS)
                   for n in x.counts)
        return min(counts), most

    def _height(self, kinds: list[str]) -> tuple[float, float]:
        names = [gap_name(a, b) for a, b in zip(kinds, kinds[1:])]
        return sum(self.style.gap(n, 0) for n in names), sum(self.style.gap(n, 1) for n in names)

    def options(self, e: BankEntry, forced: set[str], banned: set[str]) -> list[_Option]:
        total = len(self.bank.resumes)
        header = pick_header(e, self.scores)
        must = {ln.id for ln in e.lines if len(ln.sources) == total and e.kind not in ("work", "project")}
        must |= {ln.id for ln in e.lines if ln.id in forced}
        lines = [ln for ln in e.lines if ln.id not in banned or ln.id in must]
        lo, hi = self._lines_range(e)
        out = []
        for n in range(lo, hi + 1):
            for combo in itertools.combinations(sorted(lines, key=lambda x: (x.order, x.id)), n):
                ids = {ln.id for ln in combo}
                if e.headers and combo and any(x.leads for x in lines) and not combo[0].leads:
                    continue                                 # what stands first here stands first in one of your files
                if not must <= ids or any(frozenset(p) in self.bank.overlaps for p in itertools.combinations(ids, 2)):
                    continue
                kinds = (["heading"] + ["detail"] * len(header.header.details)) if header else []
                for ln in combo:
                    kinds += ["bullet"] + ["cont"] * (self.rows[ln.id] - 1)
                worth = sum(self._worth(x) for x in combo)
                if n == 1 and len(lines) > 1 and e.kind in ("work", "project"):
                    worth -= THIN
                never = sum(self.bit[o] for o in self.bit if o not in ids
                            and any(frozenset((o, i)) in self.bank.overlaps for i in ids))
                proves = 0
                for i in ids:
                    for r in self.scores.proves.get(i, []):
                        proves |= self.req_bit.get(r, 0)
                out.append(_Option(e.slot, e, combo, self._height(kinds), worth, sum(self.bit[i] for i in ids), never,
                                   proves))
        return out

    def _worth(self, ln: LineChoice) -> float:
        return float(self.scores.relevance.get(ln.id, 0))

    # ---- the search --------------------------------------------------------------------------------------------------
    def plan(self, forced: set[str] = frozenset(), banned: set[str] = frozenset(), entries: set[str] = frozenset(),
             first: list[str] = ()) -> Plan:
        """forced / banned: lines that must / must not stand on the page · entries: jobs and projects that must be there ·
        first: projects in the order they lead their section"""
        self.first = list(first)
        total, st = len(self.bank.resumes), self.style
        head = ["name"] + ["contact"] * len(self.bank.person.contact)
        h0, h1 = self._height(head + ["section"])
        # a partial choice: (worth, proven requirements, options, height at the least / most distances, its lines)
        states: dict = {round(h0): [(0.0, 0, (), h0, h1, 0)]}
        for i, slot in enumerate(self.order):
            lo, hi = self._entries_range(slot)
            start = (st.gap("line>section", 0), st.gap("line>section", 1)) if i else (0.0, 0.0)
            between = (st.gap("line>heading", 0), st.gap("line>heading", 1))
            layer = {(0, k): v for k, v in states.items()}
            for e in self.slots[slot]:
                stays = (len(e.seen_in) == total and e.kind not in ("work", "project")) or \
                    e.id in entries or any(ln.id in forced for ln in e.lines)
                opts = self.options(e, set(forced), set(banned))
                if stays and not opts:
                    raise NotApproved(f"No allowed choice of lines for {e.name or slot}")
                first = "section>heading" if e.headers else "section>bullet"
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
            states = {k: self._best(v) for k, v in states.items()}
            if not states:
                raise NotApproved(f"The storage has no allowed combination for the section “{slot}”")
        room = [st.page[1] - 2 * w - CAP - DROP for w in reversed(st.white)]
        best = None
        for cells in states.values():
            for value, proven, chosen, a, b, _ in cells:
                if a > room[1] - 0.2 or b < room[0] + 0.2:
                    continue
                stretch = ((room[0] + room[1]) / 2 - a) / max(b - a, 1e-6)
                score = value - CROWDED * abs(min(1.0, max(0.0, stretch)) - 0.5)
                if best is None or score > best[0]:
                    best = (score, value, proven, chosen)
        if best is None:
            least = min((c[3] for cells in states.values() for c in cells), default=0)
            raise NotApproved("The stored résumés do not hold enough lines to fill one page in their own format"
                              if least < room[0] else "Even the shortest choice is longer than one page")
        return self._finish(*best[1:])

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
            if here[0].entry.kind == "work":
                never = (dt.date.min, dt.date.min)
                here.sort(key=lambda o: tuple(reversed(o.entry.dates or never)), reverse=True)
            elif here[0].entry.kind == "project":
                lead = {eid: i for i, eid in enumerate(self.first)}
                here.sort(key=lambda o: (lead.get(o.entry.id, len(lead)), -o.value / max(1, len(o.lines))))
            else:
                place = {o.entry.id: o.entry.seen_in.get(self.scores.closest) or next(iter(o.entry.seen_in.values()))
                         for o in here}
                here.sort(key=lambda o: place[o.entry.id][1])
            sections.append((self._title(here), [Picked(o.entry, pick_header(o.entry, self.scores), list(o.lines))
                                                 for o in here]))
        return Plan(sections, value, {r for r in self.reqs if self.req_bit[r] & proven})

    def _title(self, here: list[_Option]) -> str:
        """The stored title under which most of the chosen entries stand (then: the more relevant ones; the closest
        résumé's)."""
        votes: dict[str, list] = {}
        for o in here:
            for key, (title, _) in o.entry.seen_in.items():
                v = votes.setdefault(title, [set(), 0.0, False])
                if o.entry.id not in v[0]:
                    v[0].add(o.entry.id)
                    v[1] += o.value
                v[2] = v[2] or key == self.scores.closest
        return max(votes, key=lambda t: (len(votes[t][0]), votes[t][1], votes[t][2]))
