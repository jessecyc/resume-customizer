"""The proof: shows from the FILES ALONE — the finished page and your stored résumés — that the page is right. It knows
neither the plan nor what the program meant to draw, reads everything with the second witness (witness.py: another PDF
engine, another method than the reader the résumé was made with), and can be repeated at any time: when a kept résumé is
used again, before it is handed to a website, or by anyone who has the files.

The measure of the format is a stored page itself. The page follows ONE of your files (Case.like: the one it differs least from),
and every row of it must look as it does there: as many texts in the row, the same letters, edges, bullet and lines under a
title. A row that comes from another file must look like the rows of its kind in the file that is followed (_unlike).

    prove(page, stored, like) -> (one result for every check of register.PROOF, where each printed row comes from)"""
from __future__ import annotations

import collections
import datetime as dt
import functools
import io
import itertools
import re
import statistics
import unicodedata
from dataclasses import dataclass, field

from . import ats, witness
from .register import PROOF, Check, run
from .witness import Cell, Row, Sheet, Shape

SAME = 0.12                        # points two like things on ONE page may differ
LIKE = 0.35                        # points the page may leave the range its like has in the stored files
CENTRED = 0.5                      # points the white space of two opposite sides may differ
IN_THE_MIDDLE = 6.0                # … and on a stored file that is meant to stand in the middle of its paper
STRETCH = 0.02                     # share by which all distances of the followed résumé may be wider or closer, together
ALIKE = 0.15                       # points one distance may differ from the followed résumé's, that share taken off
UNEVEN = 1.0                       # points by which distances of one kind may differ inside a file that a page follows
NEAR = 1.5                         # points a row may begin or end elsewhere than in the followed file (its own rows differ too)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
SEASONS = {"win": (1, 2), "spr": (3, 5), "sum": (6, 8), "fal": (9, 11), "aut": (9, 11)}      # their first and last month


class NoPaper(ValueError):
    """A page that does not have the build of a résumé here."""


@dataclass
class Part:
    """One printed row and what it is."""
    kind: str                      # name | contact | title | heading | second (its next bold row) | detail | bullet |
                                   # more (a bullet's next row) | text
    row: Row
    left: Cell
    right: Cell | None = None

    @functools.cached_property
    def letters(self) -> dict[tuple, set[tuple]]:
        """(at the right?, bold, italic) -> {(font family, size, colour)}"""
        out: dict = collections.defaultdict(set)
        for right, cell in ((False, self.left), (True, self.right)):
            for g in cell.glyphs if cell else ():
                out[(right, g.bold, g.italic)].add((witness.family(g.font), g.size, g.color))
        return out


@dataclass
class Item:
    """One bullet — or one paragraph without a bullet — with all its rows."""
    parts: list[Part]
    text: str = ""
    marks: tuple = ()
    torn: list[str] = field(default_factory=list)      # words that a row's end broke, where nobody can tell whether the hyphen stays


@dataclass
class Block:
    """An entry: its heading rows and its bullets."""
    title: str
    head: list[Part]
    items: list[Item] = field(default_factory=list)

    @functools.cached_property
    def when(self) -> tuple | None:
        """(its last month, its first month), as dates"""
        return _dates(self)

    @functools.cached_property
    def telling(self) -> set[str]:
        """The words of its heading that say which entry it is."""
        return _telling(_heading(self))


@dataclass
class Paper:
    name: str
    sheet: Sheet
    parts: list[Part]
    blocks: list[Block]
    titles: list[str]
    links: list

    @functools.cached_property
    def signs(self) -> dict[str, list[tuple[tuple, "Part"]]]:
        return _signs(self)

    @functools.cached_property
    def white(self) -> tuple[float, float, float, float]:
        return _white(self.sheet, False)


# ---- reading a page ------------------------------------------------------------------------------------------------
def _wide(s: Shape, width: float) -> bool:
    return s.x1 - s.x0 > 0.6 * width and s.bottom - s.top < 3


def _dot(s: Shape) -> bool:
    return s.x1 - s.x0 < 7 and 1 < s.bottom - s.top < 7


def _join(cells: list[Cell]) -> Cell:
    return cells[0] if len(cells) == 1 else Cell([g for c in cells for g in c.glyphs], " ".join(c.text for c in cells))


def read(name: str, data: bytes, picture: bool = True) -> Paper:
    return paper(name, witness.look(data, picture))


def _letters(r: Row) -> tuple:
    g = r.cells[0].glyphs[0]
    return witness.family(g.font), g.size, g.color


def paper(name: str, sheet: Sheet) -> Paper:
    rows = sheet.rows
    if len(rows) < 5:
        raise NoPaper(f"{name}: hardly any text on it")
    rules = [s for s in sheet.shapes if _wide(s, sheet.width) and any(
        len(r.cells) == 1 and 0 < s.top - r.y < 12 and all(g.bold for g in r.cells[0].glyphs if g.ch.isalpha()) for r in rows[1:])]
    dots = [s for s in sheet.shapes if _dot(s)]

    def dotted(r: Row) -> bool:
        x = r.cells[0].x0
        return bool(r.symbol) or any(s.x1 <= x + 0.5 and x - s.x1 < 40 and r.y - 9 < s.top and s.bottom < r.y + 1 for s in dots)

    def bold_alone(r: Row) -> bool:
        gs = [g for g in r.cells[0].glyphs if g.ch.isalpha()]
        return (len(r.cells) == 1 and len(gs) >= 4 and all(g.bold for g in gs) and not dotted(r)
                and (not rules or any(0 < s.top - r.y < 12 for s in rules)))
    found = [r for r in rows[1:] if bold_alone(r)]
    capitals = [r for r in found if r.cells[0].text == r.cells[0].text.upper()]
    named = [r for r in found if _names(r.cells[0].text)]                      # (where no title is in capitals)
    if named and not any(_names(r.cells[0].text) or _kind(r.cells[0].text) != "other" for r in capitals):
        found = [r for r in named if r.cells[0].glyphs[0].size == named[0].cells[0].glyphs[0].size]
    else:
        # (a project in capitals that stands alone in its row is no title where all that have a title's name have other letters)
        ways = {_letters(r) for r in named if r in capitals}
        found = [r for r in capitals if not ways or r in named or _letters(r) in ways]

    def is_title(r: Row) -> bool:
        return any(r is f for f in found)
    if not found:
        raise NoPaper(f"{name}: no section title under a name")
    first = next(i for i, r in enumerate(rows) if is_title(r))
    edge = min(r.cells[0].x0 for r in rows[first:])
    texts = [round(r.cells[0].x0) for r in rows[first:] if dotted(r)]
    if not texts:
        raise NoPaper(f"{name}: no bullets")
    text_x = collections.Counter(texts).most_common(1)[0][0]
    parts: list[Part] = []
    head, title = [], ""                                     # the rows of the heading above, the section
    for i, r in enumerate(rows):
        lead, x = r.cells[0].glyphs[0], r.cells[0].x0
        if i < first:
            parts.append(Part("name" if i == 0 else "contact", r, _join(r.cells)))
            continue
        cells = r.cells if len(r.cells) < 3 else [_join(r.cells[:-1]), r.cells[-1]]
        above = parts[-1].kind
        head = head if above in HEAD else []
        kind = ("title" if is_title(r) else "bullet" if dotted(r) else
                "more" if abs(x - text_x) < 3 and above in ("bullet", "more") else
                ("second" if head and _one_heading(head, cells, title) else "heading") if lead.bold and x - edge < 4 else
                "text" if x - edge < 1 and len(r.cells) == 1 and above in ("title", "text") else
                "detail" if x - edge < 16 and (lead.italic or above in HEAD) else "")
        if not kind:
            raise NoPaper(f"{name}: the row “{r.text[:60]}” is no part of a résumé here")
        parts.append(Part(kind, r, cells[0], cells[1] if len(cells) > 1 else None))
        title = r.text if kind == "title" else title
        head = [*head, parts[-1]] if kind in HEAD else []
    blocks: list[Block] = []
    title, titles = "", []
    for p in parts[first:]:
        if p.kind == "title":
            title = p.left.text
            titles.append(title)
            blocks.append(Block(title, []))
        elif p.kind == "heading":
            blocks.append(Block(title, [p]))
        elif p.kind in HEAD:
            if not blocks[-1].head or blocks[-1].items:
                raise NoPaper(f"{name}: “{p.left.text[:60]}” has no heading above it")
            blocks[-1].head.append(p)
        elif p.kind == "bullet" or p.kind == "text" and not (blocks[-1].items and blocks[-1].items[-1].parts[-1].kind == "text"):
            blocks[-1].items.append(Item([p]))
        else:
            blocks[-1].items[-1].parts.append(p)
    out = Paper(name, sheet, parts, [b for b in blocks if b.head or b.items], titles, sheet.links)
    _each_has_its_name(out)
    said = " ".join(r.text for r in rows)
    for b in out.blocks:
        for it in b.items:
            it.text, it.marks = _whole(it.parts), tuple(m for p in it.parts for m in marks(p.left, out.links))
            it.torn = _torn(it.parts, said)
    return out


HEAD = ("heading", "second", "detail")


def _each_has_its_name(p: Paper) -> None:
    """A dated row in bold right under the lines of another entry, written as the roles of its section are that stand under an
    employer: it is a second role there, and whose nobody can tell."""
    for i, b in enumerate(p.blocks):
        above = p.blocks[i - 1] if i and p.blocks[i - 1].title == b.title else None
        if len(b.head) != 1 or not above or not ats.POINTS.search(_side(b.head[0].right)):
            continue
        mine = b.head[0].left.glyphs[0]
        for x in p.blocks:
            if x.title == b.title and len(x.head) > 1 and not ats.POINTS.search(_side(x.head[0].right)) and above.items and any(
                    (g := q.left.glyphs[0]) and (g.bold, g.italic) == (mine.bold, mine.italic) and abs(g.size - mine.size) <= 0.11
                    for q in x.head[1:] if ats.POINTS.search(_side(q.right))):
                raise NoPaper(f"{p.name}: “{b.head[0].left.text[:60]}” has no heading above it")
        out, mine = (above.head and not above.items and above.when), b.when
        if out and mine and out != mine and out[1] <= mine[1] and mine[0] <= out[0]:
            raise NoPaper(f"{p.name}: “{b.head[0].left.text[:60]}” lies inside the dates of the row above it")


def _one_heading(head: list[Part], cells: list[Cell], title: str) -> bool:
    """Is a bold row right under a heading a part of it? Two entries are only what has its dates twice, and the lines of a list:
    everything else is tied together, so that neither row can stand without the other."""
    def dated(c: Cell | None) -> bool:
        return bool(c and ats.POINTS.search(c.text))

    def listed(c: Cell, alone: bool) -> bool:                # ("Tools: Excel", its name in bold)
        name = "".join(g.ch for g in itertools.takewhile(lambda g: g.bold, c.glyphs))
        return alone and len(name) < len(c.glyphs) and ":" in (name[-1:], c.glyphs[len(name)].ch)
    had, own = any(dated(p.right) for p in head), len(cells) > 1 and dated(cells[1])
    if had and own or listed(head[-1].left, not head[-1].right) or listed(cells[0], len(cells) == 1):
        return False
    return had or own or _kind(title) != "skills"


# words that are written with a hyphen, whatever stands on the rest of the file; two parts of a longer one ("step-by-" "step")
TIED = re.compile(r"(?:part|full|real|half)-time|(?:long|short)-term|(?:on|off)-(?:site|campus)|in-(?:person|house)|hands-on|one-on-one|"
                  r"follow-ups?|cross-(?:functional|team|platform|departmental)|(?:high|low)-(?:volume|quality|level|traffic|cost|income)|"
                  r"well-(?:being|known)|.*\d.*|\w{3,}-(?:based|driven|oriented|focused|facing|level|specific)|"
                  r"(?:one|two|three|four|five|six|ten|multi)-(?:day|week|month|year|hour|page|person|part|step)|"
                  r"\w+-(?:by|to|of|the|and|on|in|up|a)-\w+", re.I)


def _torn(parts: list[Part], said: str) -> list[str]:
    """The words of a bullet that go on in its next row after a hyphen, and that may be one word a program broke there ("in-" +
    "formed") as well as two that belong together ("part-" + "time"): neither is known, nor written whole elsewhere on the file."""
    out = []
    for a, b in zip(parts, parts[1:]):
        up, down = a.left.text.split(" ")[-1], re.match(r"\w*", b.left.text).group(0)
        if a.kind != "text" and re.search(r"\w-$", up) and down[:1].islower() and down not in ("and", "or", "to"):
            word = re.sub(r"^\W+", "", up) + down
            if not TIED.fullmatch(word) and not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", said):
                out.append(word)
    return out


def _whole(parts: list[Part]) -> str:
    """The rows of one bullet as one text: after a hyphen, dash or slash that ties two words no space ("short- and" has one)."""
    text = ""
    for p in parts:
        rows = f"{p.left.text} {p.right.text}" if p.right else p.left.text
        tied = len(text) > 1 and text[-1] in "-–—/" and text[-2] not in " -–—/" and rows.split(" ")[0] not in ("and", "or", "to")
        text += rows if not text or tied else f" {rows}"
    return text


def address(g, links: list) -> str:
    """The link under the middle of a sign."""
    if not links:
        return ""
    x, y = (g.x0 + g.x1) / 2, g.y - 0.3 * g.size
    return next((u for x0, top, x1, bottom, u in links if x0 - 0.5 <= x <= x1 + 0.5 and top - 1 <= y <= bottom + 1), "")


def marks(cell: Cell | None, links: list) -> tuple:
    """Sign by sign: what it is, bold, italic, and where a click on it leads."""
    return tuple((g.ch, g.bold, g.italic, address(g, links)) for g in cell.glyphs) if cell else ()


def _face(m: tuple) -> tuple:
    return tuple(x[:3] for x in m)


def _side(c: Cell | None) -> str:
    return c.text if c else ""


# ---- the page and the files together -------------------------------------------------------------------------------
class Case:
    """The finished page, the stored files, and where every row of the page was found in them."""

    def __init__(self, page: Paper, stored: list[Paper], data: bytes, like: str = ""):
        self.page, self.stored, self.data = page, stored, data
        self.followed = [f for f in stored if f.name.rpartition(".")[0] == like] or stored
        self.found: list[dict] = []          # one per printed row: {"kind", "text", "y", "x0", "x1", "size", "from": […]}
        self.lost: list[str] = []            # what stands in no file, or not in the same way
        self.stray: list[str] = []           # lines that stand under another heading in the files
        for p in page.parts:
            if p.kind in ("name", "contact", "title"):
                self._row(p, [(f, q) for f in stored for q in f.parts if q.kind == p.kind])
        for b in page.blocks:
            self._block(b)

    @functools.cached_property
    def like(self) -> tuple[Paper, dict[str, list[str]], tuple]:
        """The file the page follows (where nobody said which: the one it differs least from), what is not as it is there, and the
        distances (_stretch)."""
        return min(((f, _unlike(self.page, f, self.stored), _stretch(self.page, f)) for f in self.followed),
                   key=lambda x: (sum(map(len, x[1].values())), x[2][0]))

    def _note(self, p: Part, sources: list[tuple[Paper, Part]]) -> None:
        self.found.append({"kind": p.kind, "text": p.row.text, **_spot(p), "from": [
            {"file": f.name, **_spot(q)} for f, q in sources]})

    def _row(self, p: Part, candidates) -> None:
        same = [(f, q) for f, q in candidates if (_side(q.left), _side(q.right)) == (_side(p.left), _side(p.right))
                and self._same(marks(p.left, self.page.links), marks(q.left, f.links))
                and self._same(marks(p.right, self.page.links), marks(q.right, f.links))]
        if not same:
            self.lost.append(f"“{p.row.text[:70]}”" + self._near(p.row.text, [q.row.text for _, q in candidates]))
        self._note(p, same)

    @staticmethod
    def _same(mine: tuple, theirs: tuple) -> bool:
        """The same signs in the same bold / italic, and every link of mine is the stored one. (A link the page has not
        while this file has it is looked at in contact / links.)"""
        return _face(mine) == _face(theirs) and all(a[3] == b[3] for a, b in zip(mine, theirs) if a[3])

    @staticmethod
    def _near(text: str, others: list[str]) -> str:
        import difflib
        like = difflib.get_close_matches(text, others, 1, 0.6)
        return f" (your file: “{like[0][:70]}”)" if like else " (in no file)"

    def _block(self, b: Block) -> None:
        homes = []
        if b.head:
            want = [(_side(p.left), _side(p.right)) for p in b.head]
            for f in self.stored:
                for s in f.blocks:
                    if [(_side(q.left), _side(q.right)) for q in s.head] == want and all(
                            self._same(marks(p.left, self.page.links), marks(q.left, f.links))
                            and self._same(marks(p.right, self.page.links), marks(q.right, f.links))
                            for p, q in zip(b.head, s.head)):
                        homes.append((f, s))
            if not homes:
                self.lost.append(f"the heading “{' / '.join(p.row.text for p in b.head)[:90]}”"
                                 + self._near(b.head[0].row.text, [s.head[0].row.text for f in self.stored
                                                                   for s in f.blocks if s.head]))
            for i, p in enumerate(b.head):
                self._note(p, [(f, s.head[i]) for f, s in homes])
        want = _rows(b)
        for it in b.items:
            hits = [(f, s, q) for f in self.stored for s in f.blocks for q in s.items
                    if q.text == it.text and self._same(it.marks, q.marks) and _as_it_stands(it) == _as_it_stands(q)]
            whole = next((w for *_, q in hits for w in q.torn if w not in it.torn), "") if all(q.torn for *_, q in hits) else ""
            if whole:
                self.lost.append(f"“{whole}” was broken at the end of a row in {hits[0][0].name}: nobody can tell whether its hyphen stays")
            if not hits:
                self.lost.append(f"“{it.text[:70]}”" + self._near(it.text, [q.text for f in self.stored
                                                                           for s in f.blocks for q in s.items]))
            # (where that file has this very heading too, over other lines, they are two entries to you)
            home = [(f, s, q) for f, s, q in hits if _same_entry(b, s) and (
                _rows(s) == want or not want or want not in map(_rows, f.blocks))]
            if hits and not home:
                self.stray.append(f"“{it.text[:50]}” stands under “{_title_of(hits[0][1])}” in {hits[0][0].name}, here "
                                  f"under “{_title_of(b)}”")
            for n, p in enumerate(it.parts):
                spots = []
                for f, _, q in home or hits:
                    a, z = q.parts[0], q.parts[-1]
                    spots.append((f, a, z))
                self.found.append({"kind": p.kind, "text": p.row.text, **_spot(p), "from": [
                    {"file": f.name, **_spot(a), "last": round(z.row.y, 1)} for f, a, z in spots]})


def _as_it_stands(it: Item) -> list[str]:
    """The rows of a paragraph without a bullet (it is copied row by row); of a bullet, that it is one."""
    return [p.left.text for p in it.parts] if it.parts[0].kind == "text" else ["•"]


def _spot(p: Part) -> dict:
    return {"y": round(p.row.y, 1), "x0": round(p.left.x0, 1), "x1": round((p.right or p.left).x1, 1),
            "size": p.left.glyphs[0].size}


def _title_of(b: Block) -> str:
    return b.head[0].left.text[:50] if b.head else b.title


# words that tell nothing in a line; and with them those that stand in the headings of many jobs, projects and schools
SURELY = 0.75                      # the part of what one thing tells that says: the other tells the same (the maker is stricter: 0.6)
LITTLE = frozenset("the of and at for a an in on to by or as its his her their each per that which with from into via using used "
                   "across through while enabling including new both two one".split())
COMMON = LITTLE | set("inc llc ltd corp corporation company co university college school class course project projects personal".split())
A_MONTH = "january february march april june july august september october november december"        # ("May" is short and in full)
A_COURSE = re.compile(r"\W*(?:\w+ ){0,3}(?:courses|coursework)\b[^:]*:", re.I)       # (a course is not the project that has its name)
HONOUR = re.compile("honou?r|distinct|laude")
A_DEGREE = re.compile(r"\b(?:(?:bachelor|master|associate|doctor)'?s?(?: degree)?(?: (?:of|in) (?:science|(?:fine )?arts|engineering|"
                      r"business administration|philosophy)(?= (?:in|of)\b))?|[bm]\.? ?(?:sc|s|a|eng|ed|ba)\b\.?|ph\.? ?d\b\.?)", re.I)


def _spoken(text: str) -> list[str]:
    """The words of a heading as they are said: "U.S." is us, "Luke's" lukes, "Café" cafe — and "C++" is not "C#"."""
    bare = unicodedata.normalize("NFD", re.sub(r"\([^)]*\)", " ", text)).lower()
    pieces = re.split(r"[^\w.'’+#\u0300-\u036f]+|(?<=\w\w)\.|\.(?=\w\w)|_", bare)
    return [w for x in pieces if re.search(r"\w", w := re.sub(r"^\W+|[^\w+#]|(?<=[^\w+#])[+#]+", "", x))]


def _heading(b: Block, rows: int | None = None) -> str:
    """What stands at the left of its first rows (None: of all: employer and role), without the tools it names."""
    return " ".join(re.split(r"\|\s*Tools?\b", p.left.text)[0] for p in b.head[:rows])


def _name_words(b: Block, rows: int | None = 1) -> set[str]:
    return set(_spoken(_heading(b, rows))) - LITTLE


def _telling(text: str) -> set[str]:
    return {_root(w) for w in _spoken(A_DEGREE.sub(" ", text)) if w not in COMMON and not w.isdigit()}


def _root(w: str) -> str:
    """("engineer" and "engineering", "library" and "libraries" are one word)"""
    return re.sub("y$", "i", re.sub(r"(?<=\w{4})(?:ations?|ings?|ed|es|s|ion|e)$", "", w))


@functools.lru_cache(maxsize=4096)
def _roots(text: str) -> frozenset[str]:
    """The words of a text that say what it is about, also those in brackets, by their roots."""
    words = _spoken(A_DEGREE.sub(" ", re.sub(r"[()]", " ", text)))
    return frozenset(_root(w) for w in words if w not in COMMON and not w.isdigit())


def _same_dates(a: Block, b: Block) -> bool:
    """The same months, however and wherever they are written ("Food Survey | 01/2025 – 04/2025"); without any: both have none."""
    said = [[m for t in _dated_texts(x) for m in re.findall(r"[a-z]{3}[a-z]*\.? \d{4}|\d\d?/\d{4}|\b(?:19|20)\d\d\b|present", t.lower())]
            for x in (a, b)]
    when = [next((d for t in _dated_texts(x) if (d := _days(t))), None) for x in (a, b)]
    return said[0] == said[1] or bool(when[0]) and when[0] == when[1]


def _when_said(b: Block) -> bool:
    return any(_days(x) for x in _dated_texts(b))


def _dated_texts(b: Block) -> list[str]:
    """What stands at the right of its heading — or, where no date does, its rows with dates behind the name."""
    right = [_side(p.right) for p in b.head]
    return right if any(ats.POINTS.search(x) for x in right) else right + [p.left.text for p in b.head if _dates_before(p)]


def _in_brackets(b: Block) -> set[str]:
    """("Class Project (Statistics)" and "Class Project (Public Speaking)" are two)"""
    said = " ".join(x for p in b.head for x in re.findall(r"\(([^)]*)\)", p.left.text))
    return {_root(w) for w in _spoken(said) if w not in LITTLE}


def _one_study(a: Block, b: Block) -> bool:
    """One school with one degree, word by word: a GPA, a month, an honour or a minor in brackets there may have changed since. But
    (M.Sc.) and (B.Sc.), (Bookkeeping) and (Data Analysis) are two."""
    def words_(z: Block) -> set[str]:
        return {w for w in _spoken(_heading(z)) if not any(ch.isdigit() for ch in w)}

    def aside(z: Block) -> set[str]:
        said = [x for m in re.findall(r"\(([^)]*)\)", " ".join(r.left.text for r in z.head)) for x in re.split("[,;]", m)]
        return {w for x in said if "minor" not in x.lower() for w in _spoken(x) if not any(ch.isdigit() for ch in w) and w not in LITTLE
                and not HONOUR.match(w) and w not in ("gpa", "cgpa", "dean", "dean's", "cum", "magna", "summa", "expected")}
    p, q = aside(a), aside(b)
    return _school(a.title) and _school(b.title) and words_(a) == words_(b) != set() and not (p - q and q - p)


def _same_entry(a: Block, b: Block) -> bool:
    """The same job / school / project, with the same dates: the same heading, or one names it more fully than the other ("Project
    Lead, X" / "X"), or employer and role of one are all in the other, in whatever rows and order. Where each says a word the other
    does not, two roles at one employer, they are two; and two names that say nothing but in brackets ("Class Project (Statistics)")
    are one only with the same brackets. Lines without a heading: the same kind of section."""
    if not a.head or not b.head:
        return not a.head and not b.head and bool(
            set(re.findall(r"[A-Z]{4,}", a.title.upper())) & set(re.findall(r"[A-Z]{4,}", b.title.upper())))
    if _one_study(a, b):
        return True
    if not _same_dates(a, b) or a.telling - b.telling and b.telling - a.telling:
        return False
    aside = _in_brackets(a), _in_brackets(b)
    if not _school(a.title) and (aside[0] - aside[1] and aside[1] - aside[0] or aside[0] != aside[1] and not (
            a.telling or b.telling or _when_said(a) or _when_said(b))):
        return False
    wa, wb = sorted((_name_words(a), _name_words(b)), key=len)
    if a.head[0].left.text == b.head[0].left.text or wa and wa == wb:        # ("Café Zoë", "Cafe Zoe")
        return True
    all_a, all_b = _name_words(a, None), _name_words(b, None)
    return len(wa) >= 3 and wa <= wb or bool(a.when) and bool(wa) and (all_a <= all_b or all_b <= all_a)


def _time(b: Block) -> tuple[range, range] | None:
    """The months it may have begun in, and those it may have ended in ("2024": any of twelve)."""
    for p in b.head:
        said = _side(p.right).lower()
        points = [m.group(0) for m in ats.POINTS.finditer(said)]
        years = [re.search(r"(?:19|20)\d\d", x) for x in points]
        if not points or not years[-1]:
            continue
        out = []
        for i, x in enumerate(points):
            year = 12 * int(next(y for y in years[i:] if y).group(0))
            number = re.match(r"(\d\d?)/", x)
            first, last = SEASONS.get(x[:3]) or ((MONTHS[x[:3]],) * 2 if x[:3] in MONTHS else (int(number.group(1)),) * 2
                                                 if number else (1, 12))
            out.append(range(year + first, year + last + 1))
        return out[0], range(10**6, 10**6 + 1) if re.search(r"present|current|now", said) else out[-1]
    return None


def _a_word_in_common(a: Block, b: Block, called: set[str] = frozenset()) -> str:
    """The word that two headings share and that says something, also one that is two words there or only its first letters.
    called: names that say nothing, being those of the person's own schools (_schools_called)."""
    said = [_heading(z) for z in (a, b)]
    if called:
        any_of = re.compile(rf"(?<!\S)(?:{'|'.join(map(re.escape, sorted(called, key=len, reverse=True)))})(?!\S)")
        said = [any_of.sub(" ", t) if any_of.search(t := " ".join(_spoken(x))) else x for x in said]
    x, y = ([w for w in _spoken(t) if not w.isdigit()] for t in said)
    for some, other in ((x, y), (y, x)):
        roots = {_root(w) for w in other}
        ways = [other, [w for w in other if w not in LITTLE]]                    # ("ucf" leaves the "of" out, "tamu" has the "A&")
        whole, first = ["".join(ws) for ws in ways], ["".join(w if len(w) < 3 else w[0] for w in ws) for ws in ways]
        for w in some:
            if w not in COMMON and (_root(w) in roots or len(w) >= 4 and any(w in s for s in whole)
                                    or 3 <= len(w) <= 6 and any(w in s for s in first)):
                return w
    return "" if all(map(_telling, said)) else "hardly a word that says which one it is"


def _content(text: str) -> set[str]:
    return {_root(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in LITTLE}


def _eight(a: str, b: str) -> str:
    """Eight words in a row that stand in both lines."""
    x, y = _plainly(a).split(), f" {_plainly(b)} "
    return next((run for i in range(len(x) - 7) if f" {(run := ' '.join(x[i:i + 8]))} " in y), "")


def _alike(a: str, b: str, much: float = 0.4) -> bool:
    """Do two lines share much of what they tell, that part of the shorter one? (A number tells as much as two words.)"""
    x, y = _content(a), _content(b)
    both, *of = (sum(1 + bool(re.search(r"\d", w)) for w in ws) for ws in (x & y, x, y))
    return bool(_eight(a, b)) or both >= much * min(of) > 0


def _speaks_of(text: str, b: Block, school: set[str], least: int = 2, name: int | None = None) -> bool:
    """Does a line, or another heading, name this very entry ("Treasurer of the Student Investment Club")? Of the words that say which
    one it is, three in four stand there, two at least; or all those of its name, if it has that many (name)."""
    own, said = {_root(w) for w in school}, _roots(text)
    which = b.telling - own
    if name and b.head:
        whole = _roots(re.sub(r"\([^)]*\)", " ", _heading(b, 1))) - own
        if len(whole) >= name and not whole - said:
            return True
    return len(which & said) >= max(least, SURELY * len(which))


def _own_schools(files: list[Paper]) -> set[str]:
    """The words of the names of the schools the person went to."""
    return {w for ws in _school_rows(files) for w in ws}


def _school_rows(files: list[Paper]) -> list[list[str]]:
    names = [part for f in files for b in f.blocks if b.head and _school(b.title)
             for part in re.split(r"[,;|()]|\s[-–—]\s", b.head[0].left.text)]
    return [_spoken(x) for x in names if re.search("UNIVERSIT|COLLEGE|SCHOOL|INSTITUT|ACADEM|POLYTECH", x.upper())]


def _schools_called(files: list[Paper]) -> set[str]:
    """What the person's own schools are called: the whole name, its first letters (the small words may count or not), and a short
    name in brackets ("(NDSU)"). No single word of a name: a map of Ohio is not two maps because the school is Ohio State."""
    called = {x.lower() for f in files for b in f.blocks if b.head and _school(b.title)
              for x in re.findall(r"\(((?=\w[a-z]*[A-Z])[A-Z][A-Za-z]+)\)", b.head[0].left.text)}
    for ws in _school_rows(files):
        big = [w for w in ws if w not in {"at", "and", "for", "in", "of", "the"}]
        called |= {" ".join(ws), re.sub("^the ", "", " ".join(ws)), "".join(w[:1] for w in ws), "".join(w[:1] for w in big)}
    return {x for x in called if x[1:]}


def _one_thing(a: list[Block], b: list[Block], called: set[str] = frozenset()) -> str:
    """Two entries that no file shows together, each with all that your files say of it: why they may be ONE, told in two ways ("" =
    they are plainly two). One ends before the other begins; or they begin in two months, no line tells the same and their headings have
    no word in common (called: the names of the person's own schools aside); or no word and no line speaks for one, nor the very same
    months of a job. (There such a name counts, if both have dates or one is a job, that may be told without its dates once.)"""
    same = any(_alike(m.text, n.text, SURELY) for x in a for y in b for m in x.items for n in y.items)
    for x, y in itertools.product(a, b):
        if (one := _name_words(x)) and (two := _name_words(y)) and (one <= two or two <= one):
            return "stand under the same name"
        p, q = _time(x), _time(y)
        if p and q and (p[0][0] > q[1][-1] or q[0][0] > p[1][-1]):
            continue
        if same:
            return "tell the same in a line"
        if p and q and not set(p[0]) & set(q[0]) and not _a_word_in_common(x, y, called):
            continue
        when = ("have the same dates" if p == q else "are of the same time") if p and q else "are not both dated"
        a_job = "work" in (_kind(x.title), _kind(y.title))
        if word := _a_word_in_common(x, y, frozenset() if p and q or a_job else called):
            return f"{when} and share “{word}”"
        if any(_alike(m.text, n.text) for m in x.items for n in y.items):
            return f"{when} and hold lines that are alike"
        if p and p == q and a_job:
            return f"{when}, the first and the last month"
    return ""


def _rows(b: Block) -> list[str]:
    return [p.row.text for p in b.head]


def _beside(a: Block, b: Block, f: Paper) -> bool:
    """Does this file show both, as two entries?"""
    there = [[id(y) for y in f.blocks if y.head and _rows(y) == _rows(x)] or [
        id(y) for y in f.blocks if y.head and _same_entry(x, y)] for x in (a, b)]
    return all(there) and not set(there[0]) & set(there[1])


def as_text(page: Paper, stored: list[Paper]) -> tuple[str, str, list[str], list[str], dict[str, set[str]]]:
    """What a content auditor reads: the stored files, and the page with a number for every entry (P1) and line (P1.1), both
    as they were read back from the files. -> (stored, page, entry numbers, line numbers in the order of the page, for each
    line and for the heading of each entry the stored files that show it)"""
    def rows(p: Paper, number: str) -> tuple[list[str], list[str], list[str]]:
        out = [q.left.text for q in p.parts if q.kind in ("name", "contact")]
        entries, lines, title = [], [], None
        for b in p.blocks:
            if b.title != title:
                title = b.title
                out.append(f"\n{title}")
            entries.append(f"{number}{len(entries) + 1}")
            head = " / ".join(q.row.text for q in b.head)
            out.append(f"{entries[-1] + ': ' if number else ''}{head or '(no heading)'}")
            for i, it in enumerate(b.items, 1):
                lines.append(f"{entries[-1]}.{i}")
                out.append(f"  {lines[-1] + ': ' if number else '• '}{it.text}")
        return out, entries, lines
    files = [f"<stored_resume name=\"{f.name}\">\n" + "\n".join(rows(f, "")[0]) + "\n</stored_resume>" for f in stored]
    text, entries, lines = rows(page, "P")
    said = [it.text for b in page.blocks for it in b.items]
    shown = {n: {f.name.removesuffix(".pdf") for f in stored if any(it.text == t for b in f.blocks for it in b.items)}
             if said.count(t) == 1 else set() for n, t in zip(lines, said)}      # (one line printed twice stands nowhere so)
    for n, b in zip(entries, page.blocks):                   # (a list without a heading: where all of it stands)
        shown[n] = {f.name.removesuffix(".pdf") for f in stored if any(x.head and _rows(x) == _rows(b) for x in f.blocks)} if b.head else (
            set.intersection(*(shown[f"{n}.{i}"] for i, _ in enumerate(b.items, 1))))
    return "\n\n".join(files), "\n".join(text), entries, lines, shown


# ---- the page beside the file it follows ------------------------------------------------------------------------------
def _written(p: Part) -> list[tuple]:
    """The sizes and colours of a row, in the order in which they follow each other."""
    out: list[tuple] = []
    for g in [g for c in (p.left, p.right) if c for g in c.glyphs if g.ch.isalnum()]:
        if not out or abs(out[-1][0] - g.size) > 0.11 or any(abs(x - y) > 3 for x, y in zip(out[-1][1], g.color)):
            out.append((g.size, g.color))
    return [(round(s, 1), *(round(v / 4) for v in color)) for s, color in out]


def _known(face: tuple, faces) -> bool:
    fam, size, color = face
    return any(fam == a and abs(size - s) <= 0.11 and all(abs(x - y) <= 3 for x, y in zip(color, col)) for a, s, col in faces)


def _inked(p: Part, links: list) -> tuple[dict[tuple, set[tuple]], dict[tuple, set[tuple]]]:
    """The letters of a row as Part.letters has them: those that are no link, and those of its links."""
    out: tuple = collections.defaultdict(set), collections.defaultdict(set)
    for right, cell in ((False, p.left), (True, p.right)):
        for g in cell.glyphs if cell else ():
            if g.ch.strip():
                out[bool(address(g, links))][(right, g.bold, g.italic)].add((witness.family(g.font), g.size, g.color))
    return out


def _most(parts: list[Part], face: tuple, links: list) -> tuple | None:
    """The colour that most letters of a text have, links aside. face: (at the right?, bold, italic)"""
    n = collections.Counter(g.color for p in parts for right, cell in ((False, p.left), (True, p.right)) if cell and right == face[0]
                            for g in cell.glyphs if (g.bold, g.italic) == face[1:] and g.ch.strip() and not address(g, links))
    return max(n, key=n.get) if n else None


def _sort(p: Part) -> str:
    return "bullet" if p.kind == "more" else p.kind


def _one_format(a: Paper, b: Paper) -> bool:
    """Do two files write everything that both have in the same letters?"""
    fa, fb = _faces(a), _faces(b)
    return all(any(_known(x, fb[k]) for x in fa[k]) for k in fa if k in fb)


def uneven(f: Paper) -> list[tuple[float, float, str]]:
    """The places of a file that stand more than UNEVEN points nearer or further than the others of their kind -> (the distance,
    that of the others, what stands there). A page made here has one distance for each kind."""
    out = []
    for got in _gaps(f).values():
        usual = _usual([v for v, _ in got])
        out += [(v, usual, text) for v, text in got if abs(v - usual) > UNEVEN]
    return out


def _usual(vals: list[float]) -> float:
    """The middle one; where they differ by more than a hair, the middle of those that most of them are near to."""
    if max(vals) - min(vals) > UNEVEN:
        most = max(sorted(vals), key=lambda v: sum(abs(v - w) <= UNEVEN / 2 for w in vals))
        vals = [v for v in vals if abs(v - most) <= UNEVEN / 2]
    return statistics.median(vals)


def no_copy(f: Paper) -> dict[str, list[str]]:
    """What a file has in a way that no page here is drawn, whatever stands on it -> the check that says it: [what]. (One place alone
    that stands nearer or further is evened out, and said: intake.examine.)"""
    out: dict = collections.defaultdict(list)
    for p in f.parts:
        for cell in (p.left, p.right):
            sizes = collections.defaultdict(list)            # bold, italic -> the sizes of its letters
            for g in cell.glyphs if cell else ():
                if g.ch.isalnum() and all(abs(g.size - s) > 0.11 for s in sizes[(g.bold, g.italic)]):
                    sizes[(g.bold, g.italic)].append(g.size)
            out["look"] += [f"“{cell.text[:45]}” has letters of two sizes ({' and '.join(f'{s:g}' for s in x[:2])} pt) in one row of "
                            f"{f.name}" for x in sizes.values() if len(x) > 1]
    if own := indented(f):
        out["columns"].append(f"“{next(p.left.text for p in f.parts if p.left.x1 == own)[:45]}…” ends {right_edge(f) - own:.0f} pt before "
                              f"the right edge of {f.name}, as all its bullets do")
    away = [s for s in f.sheet.shapes if _wide(s, f.sheet.width) and not any(
        p.kind == "title" and 0 < s.top - p.row.y < 12 for p in f.parts)]
    if len(away) > 1:
        out["signs"].append(f"{len(away)} lines stand above its section titles in {f.name}")
    dots = _dots(f)
    if len({color for _, color, _ in dots}) > 1 and (other := [q for q, color, first in dots if color != first]):
        out["signs"].append(f"the bullet of “{other[0].left.text[:45]}” has another colour than others in {f.name}")
    odd = uneven(f)
    if len(odd) > 1:
        out["distances"] += [f"“{text[:45]}” stands {v:.1f} pt below the row above it, others of its kind {usual:.1f}, in {f.name}"
                             for v, usual, text in odd]
    return out


def right_edge(p: Paper) -> float:
    """Where the text ends at the right: the dates and places there, else the lines under the titles, else the longest row."""
    return statistics.median([q.right.x1 for q in p.parts if q.right] or [m[1] for m, _ in p.signs["line under a title"]] or [
        max(q.left.x1 for q in p.parts if q.kind not in ("name", "contact"))])


def indented(p: Paper) -> float:
    """Where the bullets end, if they have an indent at the right: none of them reaches the edge, and rows were broken although the
    next word would have fitted up to there (0: they have none, or it cannot be told)."""
    end, edge = max(q.left.x1 for q in p.parts if q.kind in ("bullet", "more")), right_edge(p)
    broken = [_fitted(p, q, edge) > 4 for q in p.parts if q.kind == "more"]
    return end if end < edge - 4 and (sum(broken) > 1 or any(broken) and len(broken) > 3) else 0.0


def _fitted(p: Paper, q: Part, edge: float) -> float:
    """By how much the first word of a bullet's next row would have fitted on the row above it (below 0: it would not)."""
    above = p.parts[next(i for i, x in enumerate(p.parts) if x is q) - 1].left
    word = q.left.glyphs[:len(q.left.text.split(" ")[0])]
    return edge - (above.x1 + 0.25 * word[0].size + word[-1].x1 - word[0].x0)


def _build(b: Block) -> list[tuple]:
    """The rows of a heading: what each is, its first letters, and what stands at the right."""
    return [(p.kind, p.left.glyphs[0].bold, p.left.glyphs[0].italic, "" if not p.right else
             "dates" if ats.POINTS.search(p.right.text) else "a place") for p in b.head]


def _dates_before(p: Part) -> bool:
    """Has a row its dates at the left, behind the name ("Food Survey | 01/2025 – 04/2025")? The year in "HackMIT 2024" is part of it."""
    said = [m.group(0) for m in ats.POINTS.finditer(p.left.text)]
    return any(not x.isdigit() for x in said) or bool(re.search(r"[|(,;–—-]\s*(?:19|20)\d{2}\)?\s*$", p.left.text))


@functools.lru_cache(maxsize=2048)
def _notation(text: str) -> dict[str, bool | str | None]:
    """The way in which the dates of a row are written. None: it does not show ("May 2027")."""
    points = [m.group(0) for m in ats.POINTS.finditer(text)]
    names = [re.match("[a-z]*", x.lower()).group(0) for x in points]
    full = {n: n in A_MONTH.split() for n in names if any(m.startswith(n[:3]) for m in A_MONTH.split() if n)}
    # (who writes "Aug." may write "June"; who writes "Jun" does not write "August")
    long, short = ({v for n, v in full.items() if (n[:3] in ("mar", "apr", "jun", "jul")) == x} for x in (False, True))
    long, short = long or {False} & (short if len(short) == 1 else set()), short or {True} & (long if len(long) == 1 else set())
    dots = {"." in x for x, n in zip(points, names) if full.get(n) is False}
    years = [re.findall(r"\d{4}", x) for x in points[:2]]
    tie = re.search(rf"({ats.TIED})(?:{ats.POINT}|{ats.MONTH}|{ats.SEASON}|Present|Current|Now)", text, re.I) if points else None

    def one(said: set) -> bool | None:
        return next(iter(said)) if len(said) == 1 else None
    return {"its months in figures": True if any("/" in x for x in points) else False if any(names) else None,
            "its months in full": one(long), "June and July in full": one(short), "a dot behind its months": one(dots),
            "one year for two months": None if len(years) < 2 or years[0] and years[0] != years[1] else not years[0],
            "between its dates": tie and tie.group(1).strip().lower()}


def _manner(p: Part, dated: bool = False) -> dict[str, bool | str | None]:
    """The way in which a row of a heading is written: is the name at the left in capitals, is the place at the right, and its dates.
    None: it does not show ("IBM", "MN", "2025"). dated: the heading has dates at the right ("Tutor (Fall 2025)" is a name then)."""
    def big(text: str, enough: int) -> bool | None:
        letters = [ch for ch in text if ch.isalpha()]
        if 2 * sum(ch.islower() for ch in letters) >= max(1, len(letters)):
            return False
        long = [w for w in re.findall(r"[^\W\d_]+", text) if len(w) >= 5]
        return True if letters and text == text.upper() and (len(long) > 1 or any(len(w) >= enough for w in long)) else None
    first, right = p.left.glyphs[0], _side(p.right)
    n = sum(1 for _ in itertools.takewhile(lambda g: (g.bold, g.italic) == (first.bold, first.italic), p.left.glyphs))
    name = re.match(rf"(?:\s*\S){{0,{n}}}", p.left.text).group(0)            # (what stands there in the letters it begins with)
    said = {big(part, 8) for part in re.split(r"[,|(–—]|\s-\s", name)}      # ("Barista, TAMARACK COFFEE" is in capitals too)
    return {"its name in capitals": True if True in said else False if False in said else None,
            "its place in capitals": None if ats.POINTS.search(right) else big(right, 5),
            **_notation(p.left.text if not dated and _dates_before(p) and not ats.POINTS.search(right) else right)}


def _behind_names(head: list[Part]) -> bool:
    """Has a heading its dates behind a name, and none at the right?"""
    return any(map(_dates_before, head)) and not any(ats.POINTS.search(_side(p.right)) for p in head)


def _another_way(head: list[Part], like: list[list[Part]], every: list[list[Part]]) -> list[tuple[Part, str]]:
    """A name in capitals among those that are not, "06/2025" among "Jun 2025". like: the headings of that section in the file followed,
    in as many rows; what they do not show, all its headings (every) do: the name or the place in the same row, the dates in any."""
    def say(v: bool | str) -> str:
        return f"“{v}”" if isinstance(v, str) else "yes" if v else "no"
    def manner(x: list[Part], i: int) -> dict:
        return _manner(x[i], any(ats.POINTS.search(_side(q.right)) for q in x))
    out, all_ = [], [(j, manner(x, j)) for x in every for j in range(len(x))]
    for i, p in enumerate(head):
        there = [manner(x, i) for x in like]
        for what, mine in manner(head, i).items():
            known = {m[what] for m in there} - {None} or {m[what] for j, m in all_ if j == i or "capitals" not in what} - {None}
            if mine is not None and known and mine not in known:
                out.append((p, f"{what}: {say(mine)}, there {' or '.join(sorted(map(say, known)))}"))
    return out


def _unlike(page: Paper, f: Paper, stored: list[Paper]) -> dict[str, list[str]]:
    """What a person would see who lays the page beside the file it follows, row by row -> the check that says it: [what]. A row
    is measured by the same row there; one that is not there, by the rows of its kind."""
    out, every = no_copy(f), [x for x in f.blocks if x.head]

    def built(b: Block, some: list[Block], whole: bool = True) -> list[Block]:
        return [x for x in some if (len(x.head) == len(b.head) if whole else len(x.head) > len(b.head)) and all(
            m[:3] == q[:3] and m[3] in ("", q[3]) for m, q in zip(_build(b), _build(x))) and (
                not _behind_names(b.head) or _behind_names(x.head))]

    def other_side(b: Block, x: Block) -> bool:              # (a place at the right where that one has dates, or the other way round)
        return any(p.right and q.right and bool(ats.POINTS.search(p.right.text)) != bool(ats.POINTS.search(q.right.text))
                   for p, q in zip(b.head, x.head))
    for b in page.blocks:                                    # (a heading in one row among those in two)
        there = [x for x in every if _place(x.title) == _place(b.title)] or every
        like = built(b, there)
        if not like and not _time(b) and not any(map(_dates_before, b.head)):      # (it has no dates, so it says less: the first rows of a longer one)
            like = built(b, there, False) or not any(other_side(b, x) for x in there) and (built(b, every) or built(b, every, False))
        elif not like and not any(_time(x) or any(map(_dates_before, x.head)) for x in there):     # (how dates stand, its other sections show)
            like = built(b, every)
        if b.head and there and not like:
            out["columns"].append(f"the heading “{b.head[0].row.text[:45]}” is not built like those of its section in {f.name} "
                                  f"({len(b.head)} row{'s' * (len(b.head) != 1)}, there {len(there[0].head)})")
        if like:
            out["look"] += [f"“{p.row.text[:45]}” is not written like the headings of {f.name} ({why})" for p, why in _another_way(
                b.head, [x.head for x in like], [x.head for x in f.blocks])]
    rows, others = collections.defaultdict(list), collections.defaultdict(list)      # kind -> the rows of that file / of its likes
    ink: dict[int, tuple] = {}                               # a row -> its letters, links apart (_inked)
    for g in stored:
        if g is f or _one_format(f, g):
            for q in g.parts:
                (rows if g is f else others)[_sort(q)].append(q)
                ink[id(q)] = _inked(q, g.links)
    def where(q: Part) -> str:                               # (a link has the colour of the links in such rows there)
        return "contact" if q.kind == "contact" else "heading" if q.kind in HEAD else "line"
    all_links = [(where(q), color) for q in f.parts for faces in ink[id(q)][1].values() for *_, color in faces]
    section = {id(q): _kind(b.title) for g in (page, *stored) for b in g.blocks for q in [*b.head, *(x for it in b.items for x in it.parts)]}
    whole = {id(q): it.parts for g in (page, *stored) for b in g.blocks for it in b.items for q in it.parts}

    seen_in: dict[tuple, tuple | None] = {}

    def main_of(q: Part, face: tuple, links: list) -> tuple | None:
        text = whole.get(id(q), [q])
        if (id(text[0]), face) not in seen_in:
            seen_in[(id(text[0]), face)] = _most(text, face, links)
        return seen_in[(id(text[0]), face)]

    def around(p: Part, like: list[Part]) -> list[list[Part]]:
        """The rows of its kind there, the nearest first: under that kind of title, under jobs or projects alike, anywhere."""
        mine = section.get(id(p), "")
        said = [[q for q in like if section.get(id(q), "") == mine], [q for q in like if {mine, section.get(id(q), "")} <= {"work", "project"}],
                [q for q in like if (section.get(id(q), "") == "skills") == (mine == "skills")], like]
        return [x for x in said if x]
    signs = [{k: {id(q): sorted(m for m, r in got[k] if r is q) for _, q in got[k]} for k in ("bullet", "line under a title")}
             for got in (page.signs, f.signs)]
    for p in page.parts:
        kind, what = _sort(p), f"“{p.row.text[:45]}”"
        twins = [q for q in rows[kind] if (_side(q.left), _side(q.right)) == (_side(p.left), _side(p.right))]
        like = twins or rows[kind]
        if not like:
            out["columns"].append(f"{what} is a row of a kind that {f.name} does not have")
            continue
        if twins and not any(_written(p) == _written(q) for q in twins):
            out["look"].append(f"{what} is written in other sizes or colours than in {f.name}, letter by letter")
        # (a row that is not there: like those of its kind under such a title; a word that is a link as there or like the links of that
        # file, wherever they stand, and a word that is none never in a colour that only links have)
        nearest = around(p, like)
        near = twins or nearest[0]
        for linked, face, seen in [(False, *x) for x in p.letters.items()] if twins else [
                (bool(i), *x) for i, part in enumerate(_inked(p, page.links)) for x in part.items()]:
            if not twins and kind in HEAD:                   # (no bold word at the right there: as elsewhere in that file)
                near = next((some for some in nearest if any(ink[id(q)][0].get(face) for q in some)), nearest[0])
            known = [set().union(*((q.letters if twins else ink[id(q)][0]).get(k, ()) for q in those)) for those, k in (
                (near, face), (others[kind], face), (near, (face[0], False, False)), (near, (False, False, False)))]
            if not twins and not known[0]:                   # (bold letters that no such row has there: in the colours of that file)
                own = {color for q in near for faces in ink[id(q)][0].values() for *_, color in faces}
                known[1] = {(fam, size, color) for fam, size, _ in known[1] for color in own}
            want = known[0] if twins or kind in HEAD and not known[1] else next((k for k in known if k), set())
            of_links = {color for at, color in all_links if at == where(p)} or {color for _, color in all_links}
            if linked and of_links:                          # (a file without any link: as its text)
                want = {(fam, size, color) for fam, size, _ in want or set().union(*(ink[id(q)][1].get(face, ()) for q in near))
                        for color in of_links}
            out["look"] += [f"{what} is written in {fam.capitalize()} {size:g} pt, {_hex(color)}, in {f.name} it is "
                            + (", ".join(sorted(f"{a.capitalize()} {s:g} pt, {_hex(col)}" for a, s, col in want)) or "never so")
                            for fam, size, color in seen if not _known((fam, size, color), want)]
            if not twins and not linked:                     # (one blue word in a line there: no whole line is blue for that)
                main, mains = main_of(p, face, page.links), {main_of(q, face, f.links) for q in near} - {None}
                if main and mains and not any(all(abs(x - y) <= 3 for x, y in zip(main, m)) for m in mains):
                    out["look"].append(f"{what} is written in {_hex(main)}, in {f.name} the rows of its kind in "
                                       f"{', '.join(sorted(map(_hex, mains)))}")
        _placed(out["columns"], p, what, like, bool(twins), page, f)
        for k, name in (("bullet", "bullet of"), ("line under a title", "line under")):
            mine, theirs = signs[0][k].get(id(p), []), [signs[1][k].get(id(q), []) for q in like if q.kind == p.kind]
            if p.kind != ("bullet" if k == "bullet" else "title") or not theirs:
                continue
            if len(mine) not in map(len, theirs):
                out["signs"].append(f"{len(mine)} line{'s' * (len(mine) != 1)} under {what}, in {f.name} {len(theirs[0])}"
                                    if kind == "title" else f"{what} has {len(mine)} bullets, in {f.name} {len(theirs[0])}")
            elif not any(len(m) == len(mine) and all(abs(x - y) <= (NEAR if i in (0, k == "line under a title") else LIKE)
                                                     for a, b in zip(mine, m) for i, (x, y) in enumerate(zip(a, b))) for m in theirs):
                sign = next((q.row.symbol for q in like if kind == "bullet" and q.row.symbol not in ("", "•", "●")), "")
                out["signs"].append(f"the {name} {what} is not as it is in {f.name}" + (f" (“{sign}”)" if sign else ""))
    for title in page.titles:                                # (a section that file does not have is built as in the file it is from)
        built = [{bool(b.head) for b in g.blocks if b.title == title} for g in (page, f)]
        if built[1] and built[0] - built[1]:
            out["columns"].append(f"“{title}” holds lines {'without' if False in built[0] - built[1] else 'with'} headings, in {f.name} not")
    out["complete"] += _in_order(page.titles, f, stored)
    name, own = (next(p.left.text for p in g.parts if p.kind == "name") for g in (page, f))
    if name != own and name.casefold() == own.casefold():
        out["look"].append(f"the name is written “{name}”, in {f.name} “{own}”")
    loose, where = _slack(f)
    if loose - _slack(page)[0] > 0.3:
        out["columns"].append(f"the rows of {f.name} are stretched to the full width (“{where[:45]}”), here they are not")
    off, share, k, v, w = _stretch(page, f)
    if off > ALIKE:
        out["distances"].append(f"the distances are not those of {f.name} ({k}: {v:.2f} pt instead of {share * w:.2f})")
    if abs(share - 1) > STRETCH:
        out["distances"].append(f"the distances are {100 * (share - 1):+.1f} % of those of {f.name}")
    return out


def _placed(bad: list[str], p: Part, what: str, like: list[Part], same: bool, page: Paper, f: Paper) -> None:
    """The texts of a row, and where it begins and ends. same: `like` are the very row there."""
    def beside(q: Part, sheet: Sheet) -> float:              # of the middle of the paper
        return (q.left.glyphs[0].x + (q.right or q.left).x1 - sheet.width) / 2

    def dated(q: Part) -> bool:
        return bool(ats.POINTS.search(_side(q.right)))
    texts, there = len(p.row.cells), {len(q.row.cells) for q in like}
    if texts not in there and (same or p.right or p.kind not in HEAD):
        bad.append(f"{what} has {texts} text{'s' * (texts > 1)} in its row, in {f.name} {max(there)}")
    if p.right and not any(q.right and dated(q) == dated(p) for q in like):
        bad.append(f"{what} has {'dates' if dated(p) else 'a place'} at the right, which no such row of {f.name} has")
    in_middle = p.kind in ("name", "contact", "title") and abs(beside(p, page.sheet)) <= 1 and any(
        abs(beside(q, f.sheet)) <= 1 for q in like)
    if not in_middle and not any(abs(p.left.glyphs[0].x - q.left.glyphs[0].x) <= NEAR for q in like):
        bad.append(f"{what} begins at {p.left.glyphs[0].x:.1f} pt, in {f.name} at {like[0].left.glyphs[0].x:.1f}")
    ends = [q.right.x1 for q in like if q.right]
    if p.right and ends and not any(abs(p.right.x1 - x) <= NEAR for x in ends):
        bad.append(f"{what} ends at {p.right.x1:.1f} pt, in {f.name} at {ends[0]:.1f}")
    if same and all(q.left.x1 - q.left.x0 > p.left.x1 - p.left.x0 + 2 for q in like):
        bad.append(f"{what} is stretched in {f.name}, here it is not")


def _place(title: str) -> str:
    kind = _kind(title)
    return title if kind == "other" else kind


def _slack(p: Paper) -> tuple[float, str]:
    """How much wider than the font's own space the spaces are in rows that go on in the next one (their middle value, and one of
    them): in justified text they are stretched."""
    got = []
    for a, b in zip(p.parts, p.parts[1:]):
        if b.kind == "more" or a.kind == b.kind == "text":
            gaps = [y.x - x.x1 - _advance(witness.family(x.font), x.bold, x.italic, " ") * x.size
                    for x, y in zip(a.left.glyphs, a.left.glyphs[1:]) if y.x - x.x1 > 0.095 * x.size]
            got += [(statistics.fmean(gaps), a.left.text)] if gaps else []
    return max(got, key=lambda x: (x[0] <= statistics.median(v for v, _ in got), x[0])) if got else (0.0, "")


# ---- the checks: each -> (problems, what was measured, how many things it looked at) --------------------------------
def rows(c: Case):
    files = collections.Counter(s["file"] for r in c.found for s in r["from"][:1])
    n = len(c.found)
    miss = n - len(c.page.parts)
    bad = c.lost + ([f"{abs(miss)} rows were not accounted for"] if miss else [])
    return bad, (f"all {n} rows found with the same words, signs, bold, italics and links (first match: "
                 f"{', '.join(f'{k} in {f}' for f, k in files.most_common())})"), n


def picture(c: Case):
    s = c.page.sheet
    bad = [f"{what} at {x:.0f} / {y:.0f} pt ({_row_at(c.page, y)})" for x, y, what in witness.mismatch(s)]
    ours = [g for g in s.glyphs if witness.has_face(g)]
    if len(ours) != len(s.glyphs):
        bad.append(f"{len(s.glyphs) - len(ours)} signs are in a font this program cannot draw")
    return bad, (f"{len(ours)} signs drawn again by another program from the text alone: the two pictures are the same, "
                 f"nothing covered, missing or added"), len(ours)


def _row_at(p: Paper, y: float) -> str:
    near = min(p.parts, key=lambda q: abs(q.row.y - 3 - y))
    return f"“{near.row.text[:40]}”"


def belongs(c: Case):
    n = sum(len(b.items) for b in c.page.blocks)
    return c.stray, f"{n} lines under {sum(bool(b.head) for b in c.page.blocks)} headings, each where your files have it", n


def _kind(title: str) -> str:
    from .reader import section_kind                        # (names only: which titles mean the same kind of section)
    return section_kind(title)


def _names(title: str) -> bool:
    from .reader import names_a_section                     # (names only)
    return names_a_section(title)


def _within(some: list, all_: list) -> bool:
    """Is `some` in the order of `all_` (which may hold more)?"""
    rest = iter(all_)
    return all(x in rest for x in some)


def _dates(b: Block) -> tuple | None:
    return next((d for p in b.head if (d := _days(_side(p.right)))), None)


def _days(text: str) -> tuple | None:
    """(the last month, the first month) of a text with dates"""
    points = [m.group(0).split() for m in ats.POINTS.finditer(text)]
    if not points or not points[-1][-1][-4:].isdigit():
        return None
    days = []
    for x in points:
        year = next(int(y[-1][-4:]) for y in points[points.index(x):] if y[-1][-4:].isdigit())
        name = x[0][:3].lower()
        month = MONTHS.get(name) or int((re.match(r"(\d{1,2})/", x[0]) or [0, 1])[1])
        days.append([dt.date(year, m, 1) for m in SEASONS.get(name, (month, month))])
    return dt.date.max if re.search(r"present|current|now", text, re.I) else days[-1][1], days[0][0]


def _plainly(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def complete(c: Case):
    bad, looked = [], 0
    kinds = [set(re.findall(r"EDUCATION|SKILL|EXPERIENCE", " ".join(f.titles).upper())) for f in c.stored]
    for k in sorted(set.intersection(*kinds)):
        looked += 1
        if not any(k in t.upper() for t in c.page.titles):
            bad.append(f"no {k} section, which all your files have")
    for t, n in collections.Counter(c.page.titles).items():
        if n > 1:
            bad.append(f"the section {t} stands there twice")
    bad += c.like[1]["complete"]
    heads = [b for b in c.page.blocks if b.head]
    lines = [it.text for b in c.page.blocks for it in b.items]
    looked += len(heads) + len(lines)
    said = collections.Counter(map(_plainly, lines))         # (the same words are the same line, in a row or behind a bullet)
    bad += [f"“{x[:50]}” stands there twice" for x in dict.fromkeys(lines) if said.pop(_plainly(x), 0) > 1]
    said = set(map(_plainly, lines))
    bad += [f"“{_title_of(b)}” stands there twice" for b in heads if _plainly(b.head[0].left.text) in said]
    school = _own_schools(c.stored)
    told = [[b, *(x for g in c.stored for x in g.blocks if x.head and _same_entry(b, x))] for b in heads]
    for (a, of_a), (b, of_b) in itertools.combinations(zip(heads, told), 2):
        if any(_beside(a, b, g) for g in c.stored):          # (two that one file shows are two to you)
            continue
        why = (_one_thing(of_a, of_b, set() if _school(a.title) else _schools_called(c.stored)) if _school(a.title) == _school(b.title) else
               "tell of the same" if _one_place(a, b, school) else "")
        if why:
            bad.append(f"“{_title_of(a)}” and “{_title_of(b)}” {why}, and none of your files shows both: it may be one thing that "
                       "stands there twice")
    bad += _named_again(c, school) + _lines_twice(c) + _figures_twice(c) + _added_twice(c)
    if len(c.followed) == 1:                                # (each school of the file it is made like, whatever the job asks for)
        f = c.followed[0]
        bad += [f"the school “{_title_of(b)}” is missing, which {f.name} has" for b in f.blocks if b.head and _school(b.title)
                and not any(x.head and _same_entry(b, x) for x in c.page.blocks)]
    for f in c.stored[:1]:                                  # what EVERY file has: each school, and the lines under them
        for b in f.blocks:
            if b.head and _school(b.title):
                looked += 1
                if all(any(_same_entry(b, x) for x in g.blocks if x.head) for g in c.stored) and not any(
                        _same_entry(b, x) for x in c.page.blocks if x.head):
                    bad.append(f"the school “{_title_of(b)}”, which all your files have, is missing")
                for it in b.items:
                    if all(any(it.text == q.text for x in g.blocks for q in x.items) for g in c.stored) and it.text not in lines:
                        bad.append(f"“{it.text[:50]}”, which all your files have, is missing")
    names = [{" ".join(ws) for ws in _school_rows([f])} for f in (c.page, *c.stored)]
    bad += [f"the school “{x.title()}”, which all your files have, is missing" for x in sorted(set.intersection(*names[1:]) - names[0])]
    for b in c.page.blocks:
        if not b.head:
            continue
        looked += 1
        like = [x for f in c.stored for x in f.blocks if x.head and _same_entry(b, x)]
        counts = [len(x.items) for x in like if x.items]
        most = max([len(x.items) for f in c.stored for x in f.blocks if x.head and (_kind(x.title) == "education")
                    == (_kind(b.title) == "education")], default=0)
        if counts and b.items and not min(counts) <= len(b.items) <= most:
            bad.append(f"“{_title_of(b)}” has {len(b.items)} lines, in your files {min(counts)} to {most}")
        if counts and not b.items and not any(x.head and not x.items and _same_entry(b, x) for f in c.followed for x in f.blocks):
            bad.append(f"“{_title_of(b)}” has no line, in your files it has")
        if b.items and like and b.items[0].text not in {x.items[0].text for x in like if x.items}:
            bad.append(f"“{b.items[0].text[:50]}” begins “{_title_of(b)}”, in your files it follows another line")
        if like and not _school(b.title) and not _true_over(b.title, {x.title for x in like}):
            bad.append(f"“{_title_of(b)}” stands under {b.title}, in your files under {' / '.join(sorted({x.title for x in like}))}")
    for title in c.page.titles:
        if _school(title) or re.search(r"EXPERIENCE", title, re.I) and not re.search(r"PROJECT|RESEARCH|LEADERSHIP", title, re.I):
            when = [w for b in c.page.blocks if b.title == title and b.head and (w := b.when)]
            looked += len(when)
            if when != sorted(when, reverse=True):
                bad.append(f"{title}: not newest first")
    return bad, f"{len(c.page.titles)} sections, {len(heads)} entries, {len(lines)} lines; every school is there; newest first", looked


def _true_over(title: str, others: set[str]) -> bool:
    """May this title stand over an entry that stands under the others in your files? Yes, if it (or one half of "RESEARCH &
    PROJECTS") says nothing that they do not say too: any job is "WORK EXPERIENCE", not every one "RESEARCH EXPERIENCE"."""
    def said(x: str) -> list[str]:
        return [w[:6] for w in re.findall(r"[a-z]+", re.sub(
            r"\b(?:experiences?|work|professional|employment|relevant|related|career|history|background|selected|key|recent|other|"
            r"additional|of|the)\b", " ", x.lower()))]
    known = said(" ".join(others))
    return title in others or any(set(said(x)) <= set(known) for x in re.split(r" and |[&/,]", title.lower()) if x.strip())


def _in_order(titles: list[str], f: Paper, stored: list[Paper]) -> list[str]:
    """The sections of the page: those of the file it follows, with their titles and in their order; one that file has not stands
    behind the section that it follows in another file."""
    there, places = {_place(t): t for t in f.titles}, [_place(t) for t in titles]

    def spots(some: list[str]) -> list[str]:                 # (of two of one kind each is meant by its own title)
        return [t if places.count(_place(t)) > 1 else _place(t) for t in some]
    here = spots(titles)
    bad = [f"no section {t}, which {f.name} has" for t in f.titles if _place(t) not in places]
    if not _within([t for t in titles if t in f.titles], f.titles):
        bad.append(f"the sections do not stand in the order of {f.name} ({', '.join(titles)})")
    for i, t in enumerate(titles):
        if t in f.titles:
            continue
        for x in f.titles:                                   # (AWARDS and HONORS & AWARDS are one section, unless a file has both)
            same = set.intersection(*(set(re.findall("[A-Z]{4,}", y.upper())) for y in (x, t))) - {"OTHER", "ADDITIONAL", "EXPERIENCE", "SKILLS"}
            if same and _place(x) == x and places[i] == t and not any({x.upper(), t.upper()} <= {y.upper() for y in g.titles} for g in stored):
                bad.append(f"the title {t} is {x} in {f.name}")
        # LEADERSHIP beside PROJECTS: only where one of your files has it beside all those of its kind that stand here
        if places[i] in there and not any({t.upper(), *(x.upper() for x in f.titles if _place(x) == places[i])} <= {
                x.upper() for x in g.titles} for g in stored):
            bad.append(f"the title {t} is {there[places[i]]} in {f.name}")
            continue
        for g in stored:
            theirs = spots(g.titles)
            if here[i] in theirs and (here[i - 1] in theirs[:theirs.index(here[i])] if i else
                                      not set(here[1:]) & set(theirs[:theirs.index(here[0])])):
                break
        else:
            bad.append(f"the section {t} stands behind {titles[i - 1] if i else 'nothing'}, in none of your files")
    return bad


def _one_place(a: Block, b: Block, school: set[str]) -> bool:
    """A school and a job or project whose headings speak of one thing, at one time: a semester abroad under EDUCATION and among the
    activities."""
    p, q = _time(a), _time(b)
    return not (p and q and (p[0][0] > q[1][-1] or q[0][0] > p[1][-1])) and any(
        _speaks_of(_heading(y), x, set() if _school(x.title) else school, 3 if "skills" in (_kind(x.title), _kind(y.title)) else 2)
        for x, y in ((a, b), (b, a)))


def _has(f: Paper, line: str) -> bool:
    return any(_plainly(it.text) == _plainly(line) for b in f.blocks for it in b.items)


def _named_again(c: Case, school: set[str]) -> list[str]:
    """A line that names an entry of another place on the page: an office in a club, a certificate, a prize, told there as an entry and
    here in a line."""
    bad = []
    for b in [b for b in c.page.blocks if b.head]:
        there = [f for f in c.stored if any(x.head and (_rows(x) == _rows(b) or _same_entry(b, x)) for x in f.blocks)]
        for x in [x for x in c.page.blocks if x is not b]:
            for it in x.items:
                tools = _kind(x.title) == "skills"           # (a point of a list is a thing itself; a line under a job may mention one)
                if not A_COURSE.match(it.text) and _speaks_of(
                        it.text, b, set() if _school(b.title) else school, 3 if tools else 2,
                        3 if x.head or tools or it.parts[0].kind == "text" else 2) and not any(_has(f, it.text) for f in there):
                    bad.append(f"“{it.text[:60]}” tells of “{_title_of(b)}”, and none of your files shows both: it may be one thing that "
                               "stands there twice")
    return bad


def _in_the_list(a: str, b: str) -> bool:
    """Does the list ("Activities: Hiking Club (treasurer), Chess Club") have a point that the other line tells more of?"""
    points = [] if A_COURSE.match(a) else re.split("[;,]", a.partition(":")[2])
    return any(len(point) >= 2 and not point - _roots(b) for point in map(_roots, points))


def _lines_twice(c: Case) -> list[str]:
    """Two lines that none of your files shows together, with eight words in a row or most of what they tell in common; or one of them
    is a point of the other, a list. (What a list of skills names stands in the lines of many jobs: of them only "Activities: …".)"""
    bad, lines = [], {it.text: _kind(b.title) for b in c.page.blocks for it in b.items}
    bare = {it.text for b in c.page.blocks if not b.head and _kind(b.title) != "skills" for it in b.items}
    listed = bare | {it.text for b in c.page.blocks for it in b.items if _school(b.title) or _kind(b.title) == "skills" and re.search(
        "activit|club|organi[sz]ation|member|leader|volunt|involve", it.text.partition(":")[0], re.I)}
    bad += [f"“{b[:60]}” stands there twice: it is in “{a[:60]}” too" for a in listed for b in bare if a != b and _in_the_list(a, b)
            and not any(_has(f, a) and _has(f, b) for f in c.stored)]
    for (a, k), (b, m) in itertools.combinations(lines.items(), 2):
        run, listed = _eight(a, b), "skills" in (k, m) and bool({k, m} & {"work", "project"})
        if (run or not listed and _alike(a, b, SURELY)) and not any(_has(f, a) and _has(f, b) for f in c.stored):
            bad.append(f"“{run or a[:60]}” stands there twice, in “{a[:40]}” and in “{b[:40]}”")
    return bad


def _says_again(line: str, b: Block, others: list[list[Block]]) -> bool:
    """Does a line say what the heading of a school (b) says more than the schools' headings of the files it is from ("Minor in
    Statistics", "magna cum laude")? others: for each of those files its schools. One word is enough only where it names an honour."""
    more, said = _roots(_heading(b)) - {_root(w) for w in _name_words(b)}, _roots(line)
    if not others or A_COURSE.match(line):
        return False
    for schools in others:
        new = more - set().union(*(_roots(_heading(x)) for x in schools))
        both = new & said
        if len(both) < SURELY * min(len(new), len(said)) or len(both) < 2 and not any(map(HONOUR.match, both)):
            return False
    return True


def _added_twice(c: Case) -> list[str]:
    """One school is told once: no line says again what its heading does, unless one of your files has it so."""
    bad = []
    for b in [b for b in c.page.blocks if b.head and _school(b.title)]:
        for it in [it for x in c.page.blocks if x is b or not _school(x.title) for it in x.items if x is b or it.parts[0].kind != "text"]:
            schools = [[x for x in f.blocks if x.head and _school(x.title)] for f in c.stored if _has(f, it.text)]
            if not any(_rows(x) == _rows(b) for some in schools for x in some) and _says_again(it.text, b, schools):
                bad.append(f"“{it.text[:60]}” says again what the heading of “{_title_of(b)}” says, and none of your files has it twice")
    return bad


# a figure and its name, "GPA: 3.8/4.0", "TOEFL 110", "3.6 GPA"
A_FIGURE = re.compile(r"(?P<a>[^\W\d_]{3,}) ?[:=]? ?\d+(?:[.,]\d| ?/ ?\d| ?%)|(?<![\w.,])\d+[.,]\d+(?: ?/ ?\d[\d.,]*)? (?P<b>[^\W\d_]{3,})")
A_SCORE = re.compile(r"\b([A-Z]{2,}) ?[:=]? ?\d+")


def _figures(text: str) -> set[str]:
    names = {(m["a"] or m["b"]).upper() for m in A_FIGURE.finditer(text)} | set(A_SCORE.findall(text))
    return {n for n in names if n.lower() not in LITTLE and n[:3].lower() not in {**MONTHS, **SEASONS}}      # ("with 3.8", "May 3/4")


def _figures_twice(c: Case) -> list[str]:
    """One school has one GPA: the page states each figure of a school once, unless one of your files has it so. (A summary or a
    list elsewhere must not state it otherwise either.)"""
    bad = []
    for b in [b for b in c.page.blocks if b.head and _school(b.title)]:
        said = [" ".join(p.row.text for p in b.head), *(it.text for it in b.items)]
        away = [it.text for x in c.page.blocks if not _school(x.title) for it in x.items]
        for x, y in [*itertools.combinations(said, 2), *itertools.product(said, away)]:
            both = _figures(x) & _figures(y)
            if both and not any(x in g and y in g for f in c.stored for g in [
                    {" ".join(p.row.text for p in s.head) for s in f.blocks} | {it.text for s in f.blocks for it in s.items}]):
                bad.append(f"the {min(both)} of “{_title_of(b)}” stands there twice: in “{x[:50]}” and in “{y[:50]}”")
    return bad


MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
A_PAGE = re.compile(r"(?<![\w@./-])((?:[\w-]+\.)+[A-Za-z]{2,})/[^\s|•·◦;,]+")      # "linkedin.com/in/priya"


def _contact(p: Paper) -> dict:
    text = re.sub(r"(?i)https?://|\bwww\.", "", " | ".join(q.left.text for q in p.parts if q.kind == "contact"))
    mail = MAIL.search(text)
    links = sorted({address(g, p.links) for q in p.parts if q.kind == "contact" for g in q.left.glyphs} - {""})
    leads = [re.sub(r"(?i)^https?://(www\.)?", "", x) for x in links if re.match("https?:", x, re.I)]
    pages: dict[str, set] = collections.defaultdict(set)     # (site -> its addresses, written out or behind a word)
    for m in A_PAGE.finditer(" | ".join([text, *leads])):
        pages[m[1].lower()].add(m[0].lower().rstrip("/."))
    return {"name": next(q.left.text for q in p.parts if q.kind == "name"), "phone number": ats.phone(text), "pages": pages,
            "e-mail": mail.group(0) if mail else "", "links": " ".join(x for x in links if not x.lower().startswith("mailto:"))}


def contact(c: Case):
    mine, files = _contact(c.page), [_contact(f) for f in c.stored]
    bad = []

    def plain(v: str) -> str:                                # (of an e-mail address every sign counts)
        return v.strip().lower() if "@" in v else re.sub(r"^\+?1(?=\d{10}$)", "", re.sub(r"[\s()\-.]", "", v)).lower()
    for what in ("name", "phone number", "e-mail"):
        votes = collections.Counter(plain(f[what]) for f in files if f[what])
        if not mine[what]:
            none = sum(not f[what] for f in files)           # (a page may do without a phone number, if most of your files do)
            if what != "phone number" or none < max(votes.values(), default=0):
                bad.append(f"no {what}")
        elif not votes:
            bad.append(f"the {what} {mine[what]} is in none of your files")
        elif votes[plain(mine[what])] < max(votes.values()):
            bad.append(f"the {what} is {mine[what]}, but most of your files have another")
    for site, here in mine["pages"].items():
        votes = collections.Counter(x for f in files for x in f["pages"].get(site, ()))
        if max(votes[x] for x in here) < max(votes.values(), default=1):
            bad.append(f"the address is {min(here)}, but most of your files have {votes.most_common(1)[0][0]}")
    known = {u for f in c.stored for *_, u in f.links}
    n = 3
    for x0, top, x1, bottom, uri in c.page.links:
        n += 1
        under = "".join(g.ch for g in c.page.sheet.glyphs if address(g, [(x0, top, x1, bottom, uri)]))
        if uri not in known:
            bad.append(f"the link {uri[:60]} is in none of your files")
        if not under:
            bad.append(f"the link {uri[:60]} lies on no text")
        elif leads_elsewhere(under, uri):
            bad.append(f"the link under {under[:50]} leads to {uri[:60]}")
    for place, there in _linked_places(c):
        for i, (word, uri) in enumerate(place):
            votes = collections.Counter(to for some in there for to in {_leads_to(u) for j, (w, u) in enumerate(some) if w == word and (
                [x for x, _ in some[:j]].count(w) == [x for x, _ in place[:i]].count(word))})
            if votes and votes[_leads_to(uri)] < max(votes.values()):
                bad.append(f"the link “{word[:40]}” leads to {uri[:60]}, on most of your files to {max(votes, key=votes.get)[:60]}")
    # a word that is a link in one of your files must be one here too — unless the file that is followed has it without
    linked: dict[tuple, int] = {}                            # (how many words of it are links there, at most)
    f = c.like[0]
    there = {(_side(cell), _face(m), _links_of(m)) for q in f.parts if q.kind in ("contact", *HEAD) for cell in (q.left, q.right)
             for m in [marks(cell, f.links)]}
    for f in c.stored:
        for q in [q for b in f.blocks for q in b.head] + [q for q in f.parts if q.kind == "contact"]:
            for cell in (q.left, q.right):
                m = marks(cell, f.links)
                linked[(_side(cell), _face(m))] = max(linked.get((_side(cell), _face(m)), 0), _links_of(m))
    for p in c.page.parts:
        for cell in (p.left, p.right):
            m = marks(cell, c.page.links)
            it = _side(cell), _face(m)
            if p.kind in ("contact", *HEAD) and _links_of(m) < linked.get(it, 0) and (*it, _links_of(m)) not in there:
                bad.append(f"“{_side(cell)[:50]}” has lost its link")
    here, there = ([q.left for q in p.parts if q.kind == "contact"] for p in (c.page, c.like[0]))
    said = " | ".join(cell.text for cell in here).lower()     # (a word of its own there: "linkedin.com/in/…" is no "LinkedIn", nor its label)
    lost = {w for w, _ in _links_in(there, c.like[0].links)} - {w for w, _ in _links_in(here, c.page.links)}
    bad += [f"“{w[:50]}” has lost its link" for w in sorted(lost) if re.search(
        r"(?<![\w./@-])" + r"\s*".join(map(re.escape, w)) + r"(?![\w/@:-]|\.\w)", said)]
    for it in (it for b in c.page.blocks for it in b.items): # (in a line as many as one of your files has in it)
        there = [sum(bool(x[3]) for x in q.marks) for f in c.stored for b in f.blocks for q in b.items if (q.text, _face(q.marks)) == (
            it.text, _face(it.marks))]
        if there and sum(bool(x[3]) for x in it.marks) not in there:
            bad.append(f"“{it.text[:50]}” has lost a link")
    return bad, (f"{mine['name']}, {mine['phone number'] or 'no phone number'}, {mine['e-mail']} as on most of your files; "
                 f"{len(c.page.links)} links lead where your files' links lead"), n


def _links_of(m: tuple) -> int:
    """How many links a text has (marks)."""
    return sum(1 for uri, _ in itertools.groupby(x[3] for x in m) if uri)


def _links_in(cells: list[Cell | None], links: list) -> list[tuple[str, str]]:
    """The linked words of these texts in their order, each with where it leads."""
    out: list[tuple[str, str]] = []
    for cell in cells:
        for uri, some in itertools.groupby(cell.glyphs if cell else (), key=lambda g: address(g, links)):
            if uri:                                          # (its letters without spaces: a glyph is no space)
                out.append(("".join(g.ch for g in some if g.ch.strip()).lower(), uri))
    return out


def _linked_places(c: Case) -> list[tuple[list, list]]:
    """Everything on the page that has links — the contact lines, each heading, each line —, and the same in every file that has it."""
    def contact_of(p: Paper) -> list:
        return _links_in([q.left for q in p.parts if q.kind == "contact"], p.links)

    def head_of(b: Block, p: Paper) -> list:
        return _links_in([x for q in b.head for x in (q.left, q.right)], p.links)

    def line_of(it: Item, p: Paper) -> list:
        return _links_in([q.left for q in it.parts], p.links)
    out = [(contact_of(c.page), [contact_of(f) for f in c.stored])]
    for b in c.page.blocks:
        if mine := head_of(b, c.page):
            out.append((mine, [head_of(s, f) for f in c.stored for s in f.blocks if s.head and _same_entry(b, s)]))
        out += [(mine, [line_of(q, f) for f in c.stored for s in f.blocks for q in s.items if q.text == it.text])
                for it in b.items if (mine := line_of(it, c.page))]
    return out


def _leads_to(uri: str) -> str:
    """(an address with and without "https://www." is one)"""
    return re.sub(r"^(https?://)?(www\.)?", "", uri.strip(), flags=re.I).rstrip("/")


def leads_elsewhere(under: str, uri: str) -> bool:
    """Does a link lead to another address than the one its text shows?"""
    if MAIL.fullmatch(under):
        return uri.lower().removeprefix("mailto:") != under.lower()
    return bool(re.match(r"(https?://|www\.)", under, re.I)) and _host(under) != _host(uri)


def _host(u: str) -> str:
    return re.sub(r"^(https?://)?(www\.)?", "", u.strip().lower()).rstrip("/").split("?")[0]


def _faces(p: Paper) -> dict[tuple, dict[tuple, str]]:
    """(part, bold, italic) -> {(font family, size, colour): an example}"""
    out: dict = collections.defaultdict(dict)
    for q in p.parts:
        for side, cell in (("", q.left), (" right", q.right)):
            for g in cell.glyphs if cell else ():
                kind = "bullet" if q.kind == "more" else q.kind
                out[(kind + side, g.bold, g.italic)].setdefault((witness.family(g.font), g.size, g.color), cell.text[:40])
    return out


def look(c: Case):
    f, bad = c.like[:2]
    n = sum(len(v) for v in _faces(c.page).values())
    return bad["look"], (f"every row has the letters it has in {f.name}, or those of its kind there: {n} combinations of part, font, "
                            "size, bold, italics and colour"), n


def _say(k: tuple) -> str:
    return " ".join([k[0], *(["bold"] if k[1] else []), *(["italic"] if k[2] else [])])


def _hex(color: tuple) -> str:
    return "#" + "".join(f"{v:02x}" for v in color)


def _columns(p: Paper) -> dict[str, list[tuple[float, str]]]:
    """Where the text of each part begins — or its middle, for a name, contact lines and titles that stand in the middle."""
    out: dict = collections.defaultdict(list)
    mids = collections.defaultdict(list)
    for q in p.parts:
        mids[q.kind].append((q.left.glyphs[0].x + (q.right or q.left).x1) / 2)
    for q in p.parts:
        if q.kind in ("name", "contact", "title") and all(abs(m - p.sheet.width / 2) <= 1 for m in mids[q.kind]):
            out["middle of the " + q.kind].append(((q.left.glyphs[0].x + q.left.x1) / 2, q.left.text))
        else:
            out[{"more": "bullet"}.get(q.kind, q.kind)].append((q.left.glyphs[0].x, q.left.text))
            if q.right:
                out["right edge"].append((q.right.x1, q.right.text))
    return out


def columns(c: Case):
    bad, said, n = [], [], 0
    files = [_columns(f) for f in c.stored]
    for k, got in _columns(c.page).items():
        vals = [v for v, _ in got]
        n += len(vals)
        mid = statistics.median(vals)
        bad += [f"“{t[:40]}” ({k}) is at {v:.2f} pt, the others at {mid:.2f}" for v, t in got if abs(v - mid) > SAME]
        want = [v for f in files for v, _ in f.get(k, [])]
        if not want:
            bad.append(f"{k} at {mid:.2f} pt; it stands so in none of your files")
        elif not min(want) - LIKE <= mid <= max(want) + LIKE:
            bad.append(f"{k} at {mid:.2f} pt; your files: {min(want):.2f} to {max(want):.2f}")
        said.append(f"{k} {mid:.1f}")
    ends = [v for v, _ in _columns(c.page).get("right edge", [])]
    edge = statistics.median(ends) if ends else max((q.right or q.left).x1 for q in c.page.parts)
    loose, wraps = _set(c.page, edge)
    bad += loose + wraps + c.like[1]["columns"]
    head = {k: max(((q.right or q.left).x1 for f in c.stored for q in f.parts if q.kind == k), default=0.0)
            for k in ("name", "contact")}
    for q in c.page.parts:
        if (q.right or q.left).x1 > max(edge, head.get(q.kind, 0.0)) + 0.4:
            bad.append(f"“{q.row.text[-40:]}” runs over the right edge")
        if q.right and q.right.x0 - q.left.x1 < 6:
            bad.append(f"“{q.left.text[:40]}” runs into “{q.right.text[:20]}”")
    return bad, "points from the left: " + ", ".join(said), n


@functools.lru_cache(maxsize=2048)
def _advance(fam: str, bold: bool, italic: bool, ch: str) -> float:
    return witness._face(fam, bold, italic, 1000.0).getlength(ch) / 1000


CLOSEST, WIDEST = -0.085, 0.01     # points per letter the letters may be closer / wider than the font sets them (render.py)


def _set(p: Paper, edge: float) -> tuple[list[str], list[str]]:
    """How the text is set: every sign as far from the last one as its font says (a bullet may be set closer by a hair, all
    of it alike), and every row filled before the next one begins."""
    loose, wraps = [], []
    for i, q in enumerate(p.parts):
        for cell in (q.left, q.right):
            plays = []
            for a, b in zip(cell.glyphs, cell.glyphs[1:]) if cell else ():
                if not witness.has_face(a):
                    continue
                fam = witness.family(a.font)
                spare = b.x - a.x - _advance(fam, a.bold, a.italic, a.ch) * a.size
                space = _advance(fam, a.bold, a.italic, " ") * a.size
                plays.append(((spare - space) / 2 if spare > space / 2 else spare, a.ch + b.ch))
            if plays:
                mid = statistics.median(v for v, _ in plays)
                odd = next((s for v, s in plays if abs(v - mid) > 0.06), "")
                if odd or not CLOSEST <= mid <= WIDEST:
                    loose.append(f"the letters of “{cell.text[:40]}” are not set as the font sets them"
                                 + (f" (at “{odd}”)" if odd else f" ({mid:+.2f} pt each)"))
        if q.kind == "more":
            above, first = p.parts[i - 1].left, q.left.text.split(" ")[0]
            word = q.left.glyphs[:len(first)]
            if above.x1 + 0.226 * word[0].size + word[-1].x1 - word[0].x0 < edge - 0.3:
                wraps.append(f"“{first}” would have fitted on the row above (“…{above.text[-25:]}”)")
    return loose, wraps


def _signs(p: Paper) -> dict[str, list[tuple[tuple, Part]]]:
    """Measured in the picture / on the drawn shapes: every bullet's ink (x, width, its bottom and top above the baseline, and
    how wide its ink is on average: a ring or a square is no dot of the same size), every rule and every underline."""
    (k, m), im, out = p.sheet.scale, p.sheet.picture, collections.defaultdict(list)
    for q in p.parts:
        if q.kind in ("bullet", "more", "text"):
            x, y, size = q.left.x0, q.row.y, q.left.glyphs[0].size
            x0, y0 = max(0.0, x - 30), y - 0.7 * size          # (not up to the line under a title)
            seen = im.crop((int(x0 * k), int(y0 * m), int((x - 1.2) * k), int((y + 0.3 * size) * m))).point(
                lambda v: 255 if v < 128 else 0)
            box = seen.getbbox()
            if box:
                a, b, c_, d = (v / by for v, by in zip(box, (k, m, k, m)))
                out["bullet" if q.kind == "bullet" else "stray sign"].append(
                    ((x0 + a, c_ - a, y - y0 - d, y - y0 - b, seen.histogram()[255] / k / (box[3] - box[1])), q))
            elif q.kind == "bullet":
                out["no bullet"].append(((), q))
        if q.kind == "title":
            for s in p.sheet.shapes:
                if _wide(s, p.sheet.width) and 0 < s.top - q.row.y < 12:
                    out["line under a title"].append(((s.x0, s.x1, s.top - q.row.y, s.bottom - s.top), q))
    for words, line, q in _under_links(p):
        out["underline" if line else "no underline"].append(((line.top - words[0].y, line.bottom - line.top) if line else (), q))
    return out


UNDER = 0.4                        # of a letter's size: so far under the letters a line may begin that underlines them


def _under_links(p: Paper) -> list[tuple[list, Shape | None, Part]]:
    """Every link of a paper: its letters, the line right under them from the first to the last one, and the row they stand in."""
    out = []
    for x0, top, x1, bottom, _ in p.links:
        gs = [g for g in p.sheet.glyphs if address(g, [(x0, top, x1, bottom, "x")])]
        if gs:
            a, z, y = min(g.x0 for g in gs), max(g.x1 for g in gs), gs[0].y
            line = next((s for s in p.sheet.shapes if s.kind != "image" and 0 < s.top - y < UNDER * gs[0].size and s.bottom - s.top < 1.6
                         and abs(s.x0 - a) < 1.5 and abs(s.x1 - z) < 1.5), None)
            out.append((gs, line, next(q for q in p.parts if q.row.y == y or any(g is gs[0] for c in (q.left, q.right) if c for g in c.glyphs))))
    return out


def _of_no_use(p: Paper) -> list[str]:
    """What is drawn on the page and is no bullet, no line under a title and no line under a link."""
    def of_use(s: Shape) -> bool:
        if _dot(s):
            return any(q.kind == "bullet" and q.left.x0 - 40 < s.x0 < q.left.x0
                       and q.row.y - q.left.glyphs[0].size < (s.top + s.bottom) / 2 < q.row.y for q in p.parts)
        return any(s is x for x in used) or _wide(s, p.sheet.width) and any(
            q.kind == "title" and 0 < s.top - q.row.y < 12 for q in p.parts)
    used = [line for _, line, _ in _under_links(p)]
    return [f"a line or a bar is drawn {s.x0:.0f} pt from the left and {s.top:.0f} pt from the top, under no link and no title"
            for s in p.sheet.shapes if not of_use(s)]


def _inks(p: Paper) -> dict[tuple, str]:
    """The colours of the lines under titles, each with one of these titles."""
    return {s.color[:3]: q.left.text for s in p.sheet.shapes if s.kind == "rect" and _wide(s, p.sheet.width) for q in p.parts
            if q.kind == "title" and 0 < s.top - q.row.y < 12}


def _dots(p: Paper) -> list[tuple[Part, tuple, tuple]]:
    """Every bullet: (its row, its colour, the colour of the first letter behind it)"""
    typed, out = _bullet_signs(p), []
    drawn = [s for s in p.sheet.shapes if s.kind == "rect" and _dot(s)]
    signs_ = [g for g in p.sheet.glyphs if id(g) in typed]
    for q in p.parts:
        if q.kind == "bullet":
            size, first = q.left.glyphs[0].size, q.left.glyphs[0].color
            colors = [g.color for g in signs_ if g.x1 < q.left.x0 and abs(g.y - q.row.y) < 0.3 * size] + [
                tuple(s.color[:3]) for s in drawn if q.left.x0 - 40 < s.x0 < q.left.x0 and q.row.y - size < (s.top + s.bottom) / 2 < q.row.y]
            out += [(q, colors[0], first)] if colors else []
    return out


def _dots_unlike(page: Paper, f: Paper) -> list[str]:
    """Every bullet in the one colour that they have in the file followed, or in that of its line, where they have that there."""
    def near(a: tuple, b: tuple) -> bool:
        return all(abs(x - y) <= 3 for x, y in zip(a, b))
    there = _dots(f)
    if not there:
        return []
    one = all(near(color, there[0][1]) for _, color, _ in there)
    return [f"the bullet of “{q.left.text[:40]}” is {_hex(color)}, in {f.name} it would be {_hex(there[0][1] if one else first)}"
            for q, color, first in _dots(page) if not near(color, there[0][1] if one else first)]


def _lined(c: Case) -> list[str]:
    """Is every link underlined as those of the file followed are: as the same words in such a row there (the contact lines, a heading, a
    line), else as one of the links of such rows, else as one of its links? A file without links has no line under any word. And in the
    colour that the lines under its links have (where none has a line: under those of your other files)."""
    def said(p: Paper) -> list[tuple[str, str, tuple | None, Part]]:
        return [("contact" if q.kind == "contact" else "heading" if q.kind in HEAD else "line", "".join(g.ch for g in gs if g.ch.strip()).lower(),
                 line and tuple(line.color[:3]), q) for gs, line, q in _under_links(p)]
    f, bad = c.like[0], []
    there, others = said(f), [x for g in c.stored for x in said(g)]
    for row, words, color, q in said(c.page):
        want = next((some for some in ({bool(x[2]) for x in there if x[:2] == (row, words)}, {bool(x[2]) for x in there if x[0] == row},
                                       {bool(x[2]) for x in there}) if some), {False})
        colors = [x[2] for x in there if x[2]] or [x[2] for x in others if x[2]]
        if bool(color) not in want:
            bad.append(f"a link in “{q.row.text[:40]}” is {'' if color else 'not '}underlined, in {f.name} not so")
        elif color and not any(all(abs(a - b) <= 3 for a, b in zip(color, x)) for x in colors):
            bad.append(f"the line under a link in “{q.row.text[:40]}” is {_hex(color)}, in {f.name} "
                       f"{', '.join(sorted({_hex(x) for x in colors})) or 'there is none'}")
    return bad


def signs(c: Case):
    mine, files = c.page.signs, [f.signs for f in c.stored]
    bad = [f"“{q.left.text[:40]}” has no bullet" for _, q in mine["no bullet"]]
    bad += [f"a sign stands before “{q.left.text[:40]}”" for _, q in mine["stray sign"]]
    bad += _lined(c) + c.like[1]["signs"] + _dots_unlike(c.page, c.like[0]) + _of_no_use(c.page)
    n = 0
    for k in ("bullet", "line under a title", "underline"):
        n += len(mine[k])
        want = [m for m, _ in c.like[0].signs[k]] or [m for f in files for m, _ in f[k]]
        if mine[k] and not want:
            bad.append(f"a {k}, which none of your files has")
        for i in range(len(mine[k][0][0]) if mine[k] else 0):
            vals = [m[i] for m, _ in mine[k]]
            mid = statistics.median(vals)
            if max(vals) - min(vals) > 0.26:                # (a picture point and a half)
                t = max(mine[k], key=lambda x: abs(x[0][i] - mid))[1].left.text
                bad.append(f"the {k} at “{t[:40]}” is not like the others")
            if want and not min(w[i] for w in want) - LIKE <= mid <= max(w[i] for w in want) + LIKE:
                bad.append(f"the {k}s differ from your files' ({mid:.2f} pt instead of {min(w[i] for w in want):.2f} to "
                           f"{max(w[i] for w in want):.2f})")
    known = _inks(c.like[0]) or {x: t for f in c.stored for x, t in _inks(f).items()} or {(0, 0, 0): ""}
    bad += [f"the line under “{t}” is {_hex(x)}, in {c.like[0].name} {', '.join(_hex(y) for y in sorted(known))}" for x, t in _inks(
        c.page).items() if not any(all(abs(a - b) <= 3 for a, b in zip(x, y)) for y in known)]
    return bad, (f"{len(mine['bullet'])} bullets, {len(mine['line under a title'])} lines under titles and "
                 f"{len(mine['underline'])} underlined links: all alike, with the size and place they have in your files"), n


def _gap(a: str, b: str) -> str:
    text = {"bullet": "line", "more": "line", "text": "line"}
    if b == "more":
        return "within a bullet"
    if b == "text":
        return "within a paragraph" if a == "text" else "title to paragraph"
    if a in text and b == "bullet":
        return "bullet to bullet"
    return f"{text.get(a, a)} to {text.get(b, b) if b != 'bullet' else 'bullet'}"


def _gaps(p: Paper) -> dict[str, list[tuple[float, str]]]:
    out: dict = collections.defaultdict(list)
    for a, b in zip(p.parts, p.parts[1:]):
        out[_gap(a.kind, b.kind)].append((b.row.y - a.row.y, b.row.text))
    return out


# a distance the followed file does not show -> its nearest like (the rule the maker has too: style.FALLBACK)
LIKE_GAP = {"title to bullet": "title to heading", "title to heading": "title to bullet", "heading to bullet": "detail to bullet",
            "heading to detail": "heading to bullet", "detail to bullet": "heading to bullet", "detail to detail": "heading to detail",
            "line to heading": "line to title", "within a bullet": "bullet to bullet", "contact to contact": "name to contact",
            "title to paragraph": "title to bullet", "within a paragraph": "within a bullet", "heading to second": "heading to detail",
            "second to second": "heading to second", "second to detail": "heading to detail", "detail to second": "heading to detail",
            "second to bullet": "detail to bullet", "bullet to bullet": "within a bullet"}


def _like_gap(have: dict[str, list[tuple[float, str]]], kind: str) -> float:
    """The distance of this kind in a file; where it has none, that of the nearest kind (what stands above a heading or a title is
    one kind then), and in the end the least of all."""
    if kind in have:
        return _usual([v for v, _ in have[kind]])

    def broad(k: str) -> str:
        above, _, below = k.partition(" to ")
        return f"line to {below}" if below in ("heading", "title") and above in HEAD else k
    pool = collections.defaultdict(list)
    for k, got in have.items():
        pool[broad(k)] += [v for v, _ in got]
    middle, kind = {k: _usual(v) for k, v in pool.items()}, broad(kind)
    for _ in range(4):
        if kind in middle:
            return middle[kind]
        kind = LIKE_GAP.get(kind, "bullet to bullet")
    return middle.get("bullet to bullet") or min(middle.values())


def _stretch(page: Paper, f: Paper) -> tuple[float, float, str, float, float]:
    """The page's distances beside those of one file, all of them stretched by one share: how far the worst of them is off, the
    share, and that worst one: its kind, here, and there."""
    have = _gaps(f)
    pairs = [(k, statistics.median(v for v, _ in got), _like_gap(have, k)) for k, got in _gaps(page).items()]
    share = sum(v * w for _, v, w in pairs) / sum(w * w for *_, w in pairs)
    k, v, w = max(pairs, key=lambda x: abs(x[1] - share * x[2]))
    return abs(v - share * w), share, k, v, w


def distances(c: Case):
    """One value for each kind of distance, and all of them together those of the followed résumé, stretched by one share."""
    bad, said, n = [], [], 0
    for k, got in _gaps(c.page).items():
        vals = [v for v, _ in got]
        n += len(vals)
        mid = statistics.median(vals)
        bad += [f"{v:.2f} pt above “{t[:40]}”, elsewhere {mid:.2f} ({k})" for v, t in got if abs(v - mid) > SAME]
        said.append(f"{k} {mid:.1f}")
    f, seen, (_, share, *_) = c.like
    return bad + seen["distances"], (f"{n} distances, one value for each kind: those of {f.name}, all stretched by "
                                       f"{100 * (share - 1):+.1f} % ({', '.join(said)} pt)"), n


def _white(s: Sheet, pictures: bool = True) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) white around what is printed. pictures: a photo is a part of it (on the page there is none:
    `hidden`; on a stored file the text is meant)."""
    im, (k, m) = s.picture, s.scale
    for p in s.shapes if not pictures else ():
        if p.kind == "image":
            im = im.copy() if im is s.picture else im
            im.paste(255, (int(p.x0 * k) - 1, int(p.top * m) - 1, int(p.x1 * k) + 2, int(p.bottom * m) + 2))
    box = im.point(lambda v: 255 if v < 128 else 0).getbbox()
    return box[0] / k, box[1] / m, s.width - box[2] / k, s.height - box[3] / m


def _ends(p: Paper) -> tuple[float, float] | None:
    """The white left and right of the lines under the titles (None: it has no such lines)."""
    lines = [m for m, _ in p.signs["line under a title"]]
    return (min(x[0] for x in lines), p.sheet.width - max(x[1] for x in lines)) if lines else None


def middle(c: Case):
    """The page stands on its paper as one of your files does: in the middle, with the same white above and below — or, where a
    file begins at the top and ends where its text ends, exactly as far from the top."""
    left, top, right, bottom = _white(c.page.sheet)
    files, bad = [f.white for f in c.stored], []
    centred = [f for f in files if abs(f[1] - f[3]) <= IN_THE_MIDDLE]
    if abs(top - bottom) > CENTRED:
        bad.append(f"{top:.2f} pt above, {bottom:.2f} pt below")
    bad += _beyond("above and below", (top + bottom) / 2, [(f[1] + f[3]) / 2 for f in centred])
    high = [f for f in files if f not in centred]
    if not centred:
        bad = [f"{top:.2f} pt above; your files {', '.join(f'{f[1]:.2f}' for f in high)}"]
    as_there = [f for f in high if abs(top - f[1]) <= CENTRED and bottom >= min(f[1], f[3]) - CENTRED]
    if bad and as_there:
        bad = []
    mine, ends = _ends(c.page), [e for f in c.stored if (e := _ends(f))]
    if mine and any(abs(a - b) <= CENTRED for a, b in ends):  # (their ends, not the ink: a slanted A leans out of the edge)
        if abs(mine[0] - mine[1]) > CENTRED:
            bad.append(f"{mine[0]:.2f} pt left, {mine[1]:.2f} pt right")
        bad += _beyond("left and right", sum(mine) / 2, [sum(e) / 2 for e in ends])
    bad += _beyond("left", left, [f[0] for f in files])      # (the ends of the text: `columns` looks at them more closely)
    bad += _beyond("right", right, [f[2] for f in files]) if mine or any(q.right for q in c.page.parts) else []
    return bad, (f"white space: {top:.2f} pt above, {bottom:.2f} pt below"
                 + (" (it begins at the top, as your file does)" if as_there and abs(top - bottom) > CENTRED else "")
                 + f"; {left:.2f} pt left, {right:.2f} pt right"), 4


def _beyond(what: str, mine: float, want: list[float]) -> list[str]:
    return [f"{mine:.1f} pt of white {what}; your files {min(want):.1f} to {max(want):.1f}"
            ] if want and not min(want) - 1 <= mine <= max(want) + 1 else []


def fields(c: Case):
    """What an ATS stores, made from the bare text by a program that knows nothing of the page, against the page."""
    dated = _dated(c.page)
    n, bad = 0, [f"an ATS finds no dates in “{_line(q)[:60]}”: they do not end the line" for q in c.page.parts
                 if q.kind in HEAD and ats.POINTS.search(_side(q.right)) and not any(q is d[1] for d in dated)]
    for reader, text in ats.texts(c.data).items():
        got = ats.parse(text)
        want = _expected(c.page)
        for k, v in want.items():
            n += len(v) if isinstance(v, (list, dict)) else 1
            if k == "text":
                bad += [f"{reader}: the text of {t} is not whole ({_short(got[k].get(t, ''), x)})" for t, x in v.items()
                        if got[k].get(t, "").replace(" ", "") != x.replace(" ", "") or got[k][t].split() != x.split()]
            elif k in ("jobs", "schools") and reader != ats.KEEPS_GAPS:     # (a reader that joins a line: employer and city)
                drop = [[{a: b for a, b in j.items() if a not in ("name", "city")} for j in js] for js in (got[k], v)]
                if drop[0] != drop[1]:
                    bad.append(f"{reader}: {k} read as {_short(*drop)}")
            elif got.get(k) != v:
                bad.append(f"{reader}: {k} read as {_short(got.get(k), v)}")
    want, heads = _expected(c.page), [_school(title) for title, q, *_ in dated if q.kind in HEAD]
    return bad, (f"from the bare text alone, two readers each find the name, {want['phone'] or 'no phone number'}, "
                 f"{want['e-mail']}, "
                 f"{len(want['sections'])} sections, {sum(heads)} schools and {len(heads) - sum(heads)} dated jobs with place, "
                 f"role and dates, and the whole text in order"), n


def _short(got, want) -> str:
    if isinstance(got, list) and isinstance(want, list):
        for a, b in zip(got, want):
            if a != b:
                return f"“{str(a)[:80]}” instead of “{str(b)[:80]}”"
        return f"{len(got)} instead of {len(want)}"
    got, want = str(got), str(want)
    at = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    return f"“{got[max(0, at - 15):at + 40]}” instead of “{want[max(0, at - 15):at + 40]}”"


def _line(q: Part | None) -> str:
    """A printed row as a reader of the bare text gets it."""
    return " ".join(x for x in (_side(q.left), _side(q.right)) if x) if q else ""


def _school(title: str) -> bool:
    return ats.kind(title) == "education"


def _dated(p: Paper) -> list[tuple[str, Part, Part | None, tuple[str, str, str]]]:
    """Every printed row that ends with its dates — whichever row of an entry it is, and also a bullet that ends with a year:
    an ATS cannot tell them apart. -> (section, row, the row above it, (role, from, to)). The dates are taken from their own
    side of the row, so what an ATS takes for the role must be what stands before them on the page."""
    out, title, above = [], "", None
    for q in p.parts:
        if q.kind == "title":
            title, above = q.left.text, None
        elif q.kind not in ("name", "contact"):
            got = ats.dated(_side(q.right or q.left))
            role = " ".join(x for x in (q.left.text if q.right else "", got[0]) if x) if got else ""
            if role:
                out.append((title, q, above, (role, *got[1:])))
            above = q
    return out


def _expected(p: Paper) -> dict:
    """The fields as the page shows them: a row with dates is an entry the ATS must find, with the row above it, place and role."""
    who, text = _contact(p), {t: [] for t in p.titles}
    for b in p.blocks:
        text[b.title] += [_line(q) for q in b.head] + [it.text for it in b.items]
    found = [(_school(title), {"heading": _line(above), "name": above.left.text if above and above.right else "",
                               "city": _side(above.right) if above else "", "role": role, "from": since, "to": until})
             for title, _, above, (role, since, until) in _dated(p)]
    return {"name": who["name"], "phone": who["phone number"], "e-mail": who["e-mail"], "sections": p.titles,
            "schools": [e for school, e in found if school], "jobs": [e for school, e in found if not school],
            "text": {k: " ".join(v) for k, v in text.items()}}


def plain_sign(ch: str) -> bool:
    """A sign every system knows: ASCII, Latin letters with accents, the usual dashes and quotes."""
    return " " < ch <= "~" or ch in "–—’‘“”…•·°€£" or unicodedata.name(ch, "").startswith("LATIN")


# the drawing commands, page keys and file keys of a plain page of text; anything else could hide, clip or start something
COMMANDS = {b"BT", b"ET", b"Tf", b"Tm", b"Tc", b"Tj", b"TL", b"T*", b"rg", b"re", b"f*", b"f", b"n", b"cm", b"q", b"Q"}
PAGE_KEYS = {"/Type", "/Parent", "/Resources", "/MediaBox", "/Contents", "/Annots", "/Rotate", "/Trans"}
FILE_KEYS = {"/Type", "/Pages", "/PageMode", "/Outlines", "/Lang", "/Metadata", "/PageLabels"}
FACES = {f"{f}-{s}" for f in ("Carlito", "Tinos") for s in ("Regular", "Bold", "Italic", "BoldItalic")} | {
    "Carlito", "Tinos"}


def _inside(data: bytes, name: str) -> list[str]:
    from pypdf import PdfReader
    from pypdf.generic import ContentStream
    pdf = PdfReader(io.BytesIO(data))
    if pdf.is_encrypted:
        return ["it is locked"]
    page, root, bad = pdf.pages[0], pdf.trailer["/Root"], []
    used = {op for _, op in ContentStream(page.get_contents(), pdf).operations}
    bad += [f"the page uses the drawing command {k.decode('latin-1')}" for k in sorted(used - COMMANDS)]
    bad += [f"the page holds {k}" for k in page if k not in PAGE_KEYS] + [f"the file holds {k}" for k in root if k not in FILE_KEYS]
    bad += [f"the page holds {k}" for k in page["/Resources"] if k not in ("/Font", "/ProcSet")]
    if page.get("/Rotate"):
        bad.append("the page is turned")
    for f in page["/Resources"]["/Font"].values():
        face = str(f.get_object().get("/BaseFont", "?")).lstrip("/").split("+")[-1]
        if face not in FACES:
            bad.append(f"it uses the font {face}")
    for a in page.get("/Annots") or []:
        a = a.get_object()
        act = a.get("/A", {}).get_object() if a.get("/A") else {}
        if a.get("/Subtype") != "/Link" or act.get("/S") != "/URI" or set(act) - {"/S", "/URI", "/Type"} or {"/AA", "/PA"} & set(a):
            bad.append(f"it holds something active that is no plain link ({a.get('/Subtype')})")
    said = {k: str(v) for k, v in (pdf.metadata or {}).items() if str(v).strip()}
    for k, want in (("/Title", f"{name} - Resume"), ("/Author", name)):
        if said.get(k) != want:
            bad.append(f"the file's own {k[1:].lower()} is “{said.get(k, '')}”")
    bad += [f"the file's details name {k[1:]}" for k in said if k not in ("/Title", "/Author", "/Subject", "/CreationDate", "/ModDate", "/Trapped")]
    return bad


def _bullet_signs(p: Paper) -> set[int]:
    """The typed signs that stand before a bullet's text (their ink is measured by `signs`, whatever their font size)."""
    rows = [q for q in p.parts if q.kind == "bullet" and q.row.symbol]
    return {id(g) for g in p.sheet.glyphs for q in rows
            if g.ch == q.row.symbol and g.x1 < q.left.x0 and abs(g.y - q.row.y) < 0.3 * q.left.glyphs[0].size}


def hidden(c: Case):
    s, bad, typed = c.page.sheet, [], _bullet_signs(c.page)
    if s.pages != 1:
        bad.append(f"it has {s.pages} pages")
    if any(abs(s.width - f.sheet.width) > 0.5 or abs(s.height - f.sheet.height) > 0.5 for f in c.stored):
        bad.append(f"the paper is {s.width:.0f} × {s.height:.0f} pt, not the size of your files")
    for what, test in {"invisible": lambda g: not g.painted or g.alpha < 255, "turned": lambda g: g.turned,
                       "without a certain character": lambda g: g.guessed, "tiny": lambda g: g.size < 8 and id(g) not in typed,
                       "almost white": lambda g: 0.299 * g.color[0] + 0.587 * g.color[1] + 0.114 * g.color[2] > 160,
                       "outside the page": lambda g: not (10 < g.x0 and g.x1 < s.width - 10 and 10 < g.y < s.height - 10)}.items():
        hit = [g for g in s.glyphs if test(g)]
        if hit:
            bad.append(f"{len(hit)} {what} signs (“{''.join(g.ch for g in hit)[:30]}”)")
    odd = sorted({g.ch for g in s.glyphs if not plain_sign(g.ch)})
    if odd:
        bad.append("signs an ATS may not know: " + ", ".join(f"U+{ord(x):04X}" for x in odd[:6]))
    seen: dict = {}
    for g in s.glyphs:
        key = (g.ch, round(g.x), round(g.y))
        if key in seen and g.ch not in ".":
            bad.append(f"“{g.ch}” is printed twice at one place")
        seen[key] = g
    known = 0
    for sh in s.shapes:
        row = min(c.page.parts, key=lambda q: abs(q.row.y - sh.top))
        fine = sh.kind == "rect" and (_wide(sh, s.width) or _dot(sh) or (
            sh.bottom - sh.top < 1.6 and 0 < sh.top - row.row.y < UNDER * row.left.glyphs[0].size))
        if fine:
            known += 1
        else:
            bad.append(f"a drawn {sh.kind} at {sh.x0:.0f} / {sh.top:.0f} pt")
    if s.other_annotations:
        bad.append(f"{s.other_annotations} notes or form fields lie on it")
    bad += _inside(c.data, next(q.left.text for q in c.page.parts if q.kind == "name"))
    boxes = [(a, b) for i, a in enumerate(s.links) for b in s.links[i + 1:]
             if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1]
    bad += [f"two links lie on each other ({a[4][:40]})" for a, _ in boxes]
    size = len(c.data)
    if not 5_000 < size < 2_000_000:
        bad.append(f"its size is odd ({size // 1024} KB)")
    return bad, (f"one page, {s.width:.0f} × {s.height:.0f} pt, {size // 1024} KB; {len(s.glyphs)} visible signs, {known} drawn "
                 f"lines and bullets, {len(s.links)} links and nothing else"), len(s.glyphs)


JOBS = {"rows": rows, "picture": picture, "belongs": belongs, "complete": complete, "contact": contact, "look": look,
        "columns": columns, "signs": signs, "distances": distances, "middle": middle, "fields": fields, "hidden": hidden}


def prove(data: bytes, stored: list[tuple[str, bytes]] | list[Paper], like: str = "", without: tuple = ()
          ) -> tuple[list[Check], list[dict]]:
    """Every check of register.PROOF on these bytes. A page that cannot be read at all fails them all. like: the file it is said
    to follow, without its “.pdf” (else it must be like any one of them). without: checks a rehearsal does not make again (their
    results are missing, so such a proof is never an approval: register.problem)."""
    try:
        files = [f if isinstance(f, Paper) else read(*f) for f in stored]
        if not files:
            raise NoPaper("no stored résumé to compare with")
        case = Case(read("the page", data), files, data, like)
    except Exception as e:
        return [Check(k, False, f"the page could not be read ({str(e)[:160] or type(e).__name__})", 0, [str(e)[:200]],
                      not isinstance(e, NoPaper)) for k in PROOF], []
    return [run(k, JOBS[k], case) for k in PROOF if k not in without], case.found
