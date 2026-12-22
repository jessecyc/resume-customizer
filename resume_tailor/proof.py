"""The proof: shows from the FILES ALONE — the finished page and your stored résumés — that the page is right. It knows
neither the plan nor what the program meant to draw, reads everything with the second witness (witness.py: another PDF
engine, another method than the reader the résumé was made with), and can be repeated at any time: when a kept résumé is
used again, before it is handed to a website, or by anyone who has the files.

    prove(page, stored) -> (one result for every check of register.PROOF, where each printed row comes from)"""
from __future__ import annotations

import collections
import datetime as dt
import functools
import io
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
STRETCH = 0.02                     # share by which all distances of the followed résumé may be wider or closer, together
ALIKE = 0.15                       # points one distance may differ from the followed résumé's, that share taken off
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+((?:19|20)\d\d)|\b((?:19|20)\d\d)\b", re.I)


class NoPaper(ValueError):
    """A page that does not have the build of a résumé here."""


@dataclass
class Part:
    """One printed row and what it is."""
    kind: str                      # name | contact | title | heading | detail | bullet | more (a bullet's next row)
    row: Row
    left: Cell
    right: Cell | None = None


@dataclass
class Item:
    """One bullet with all its rows."""
    parts: list[Part]
    text: str = ""
    marks: tuple = ()


@dataclass
class Block:
    """An entry: its heading rows and its bullets."""
    title: str
    head: list[Part]
    items: list[Item] = field(default_factory=list)


@dataclass
class Paper:
    name: str
    sheet: Sheet
    parts: list[Part]
    blocks: list[Block]
    titles: list[str]
    links: list


# ---- reading a page ------------------------------------------------------------------------------------------------
def _wide(s: Shape, width: float) -> bool:
    return s.x1 - s.x0 > 0.6 * width and s.bottom - s.top < 3


def _dot(s: Shape) -> bool:
    return s.x1 - s.x0 < 7 and 1 < s.bottom - s.top < 7


def _join(cells: list[Cell]) -> Cell:
    return cells[0] if len(cells) == 1 else Cell([g for c in cells for g in c.glyphs], " ".join(c.text for c in cells))


def read(name: str, data: bytes, picture: bool = True) -> Paper:
    return paper(name, witness.look(data, picture))


def paper(name: str, sheet: Sheet) -> Paper:
    rows = sheet.rows
    if len(rows) < 5:
        raise NoPaper(f"{name}: hardly any text on it")
    rules = [s for s in sheet.shapes if _wide(s, sheet.width)]
    dots = [s for s in sheet.shapes if _dot(s)]

    def dotted(r: Row) -> bool:
        x = r.cells[0].x0
        return bool(r.symbol) or any(s.x1 <= x + 0.5 and x - s.x1 < 40 and r.y - 9 < s.top and s.bottom < r.y + 1 for s in dots)

    def is_title(r: Row) -> bool:
        gs = [g for g in r.cells[0].glyphs if g.ch.isalpha()]
        return (len(r.cells) == 1 and len(gs) >= 4 and all(g.bold and g.ch == g.ch.upper() for g in gs) and not dotted(r)
                and (not rules or any(0 < s.top - r.y < 12 for s in rules)))
    first = next((i for i, r in enumerate(rows) if is_title(r)), None)
    if not first:
        raise NoPaper(f"{name}: no section title under a name")
    edge = min(r.cells[0].x0 for r in rows[first:])
    texts = [round(r.cells[0].x0) for r in rows[first:] if dotted(r)]
    if not texts:
        raise NoPaper(f"{name}: no bullets")
    text_x = collections.Counter(texts).most_common(1)[0][0]
    parts: list[Part] = []
    for i, r in enumerate(rows):
        lead, x = r.cells[0].glyphs[0], r.cells[0].x0
        if i < first:
            parts.append(Part("name" if i == 0 else "contact", r, _join(r.cells)))
            continue
        cells = r.cells if len(r.cells) < 3 else [_join(r.cells[:-1]), r.cells[-1]]
        kind = ("title" if is_title(r) else "bullet" if dotted(r) else
                "more" if abs(x - text_x) < 3 and parts[-1].kind in ("bullet", "more") else
                "heading" if lead.bold and x - edge < 4 else "detail" if lead.italic and x - edge < 16 else "")
        if not kind:
            raise NoPaper(f"{name}: the row “{r.text[:60]}” is no part of a résumé here")
        parts.append(Part(kind, r, cells[0], cells[1] if len(cells) > 1 else None))
    blocks: list[Block] = []
    title, titles = "", []
    for p in parts[first:]:
        if p.kind == "title":
            title = p.left.text
            titles.append(title)
            blocks.append(Block(title, []))
        elif p.kind == "heading":
            blocks.append(Block(title, [p]))
        elif p.kind == "detail":
            if not blocks[-1].head or blocks[-1].items:
                raise NoPaper(f"{name}: “{p.left.text[:60]}” has no heading above it")
            blocks[-1].head.append(p)
        elif p.kind == "bullet":
            blocks[-1].items.append(Item([p]))
        else:
            blocks[-1].items[-1].parts.append(p)
    out = Paper(name, sheet, parts, [b for b in blocks if b.head or b.items], titles, sheet.links)
    for b in out.blocks:
        for it in b.items:
            it.text, it.marks = _whole(it.parts), tuple(m for p in it.parts for m in marks(p.left, out.links))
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

    def __init__(self, page: Paper, stored: list[Paper], data: bytes):
        self.page, self.stored, self.data = page, stored, data
        self.found: list[dict] = []          # one per printed row: {"kind", "text", "y", "x0", "x1", "size", "from": […]}
        self.lost: list[str] = []            # what stands in no file, or not in the same way
        self.stray: list[str] = []           # lines that stand under another heading in the files
        for p in page.parts:
            if p.kind in ("name", "contact", "title"):
                self._row(p, [(f, q) for f in stored for q in f.parts if q.kind == p.kind])
        for b in page.blocks:
            self._block(b)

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
        for it in b.items:
            hits = [(f, s, q) for f in self.stored for s in f.blocks for q in s.items
                    if q.text == it.text and self._same(it.marks, q.marks)]
            if not hits:
                self.lost.append(f"“{it.text[:70]}”" + self._near(it.text, [q.text for f in self.stored
                                                                           for s in f.blocks for q in s.items]))
            home = [(f, s, q) for f, s, q in hits if _same_entry(b, s)]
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


def _spot(p: Part) -> dict:
    return {"y": round(p.row.y, 1), "x0": round(p.left.x0, 1), "x1": round((p.right or p.left).x1, 1),
            "size": p.left.glyphs[0].size}


def _title_of(b: Block) -> str:
    return b.head[0].left.text[:50] if b.head else b.title


def _name_words(b: Block) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)", " ", b.head[0].left.text.lower()))) - {"the", "of", "and", "at", "for", "a"}


def _dates(b: Block) -> list[str]:
    return [m for p in b.head for m in re.findall(r"[a-z]{3}[a-z]*\.? \d{4}|\b(?:19|20)\d\d\b|present", _side(p.right).lower())]


def _same_entry(a: Block, b: Block) -> bool:
    """The same job / school / project: the same heading, or one names it more fully than the other ("Project Lead, X" / "X")
    with the same dates; lines without a heading: the same kind of section."""
    if not a.head or not b.head:
        return not a.head and not b.head and bool(set(re.findall(r"[A-Z]{4,}", a.title)) & set(re.findall(r"[A-Z]{4,}", b.title)))
    if a.head[0].left.text == b.head[0].left.text and _dates(a) == _dates(b):
        return True
    wa, wb = sorted((_name_words(a), _name_words(b)), key=len)
    return len(wa) >= 3 and wa <= wb and _dates(a) == _dates(b)


def as_text(page: Paper, stored: list[Paper]) -> tuple[str, str, list[str], list[str]]:
    """What a content auditor reads: the stored files, and the page with a number for every entry (P1) and line (P1.1), both
    as they were read back from the files. -> (stored, page, entry numbers, line numbers in the order of the page)"""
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
    return "\n\n".join(files), "\n".join(text), entries, lines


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


def _within(some: list, all_: list) -> bool:
    """Is `some` in the order of `all_` (which may hold more)?"""
    rest = iter(all_)
    return all(x in rest for x in some)


def _when(b: Block) -> tuple | None:
    for p in b.head:
        got = [dt.date(int(y or y2), MONTHS[m.lower()] if m else 1, 1) for m, y, y2 in DATE.findall(_side(p.right))]
        if got:
            return (dt.date.max if re.search(r"present|current|now", _side(p.right), re.I) else got[-1], got[0])
    return None


def complete(c: Case):
    bad, looked = [], 0
    kinds = [set(re.findall(r"EDUCATION|SKILL|EXPERIENCE", " ".join(f.titles))) for f in c.stored]
    for k in sorted(set.intersection(*kinds)):
        looked += 1
        if not any(k in t for t in c.page.titles):
            bad.append(f"no {k} section, which all your files have")
    for t, n in collections.Counter(c.page.titles).items():
        if n > 1:
            bad.append(f"the section {t} stands there twice")
    heads = [b.head[0].left.text for b in c.page.blocks if b.head]
    lines = [it.text for b in c.page.blocks for it in b.items]
    looked += len(heads) + len(lines)
    bad += [f"“{x[:50]}” stands there twice" for x, n in collections.Counter(heads + lines).items() if n > 1]
    for f in c.stored[:1]:                                  # what EVERY file has: each school, and the lines under them
        for b in f.blocks:
            if b.head and "EDUCATION" in b.title:
                looked += 1
                if all(any(_same_entry(b, x) for x in g.blocks if x.head) for g in c.stored) and not any(
                        _same_entry(b, x) for x in c.page.blocks if x.head):
                    bad.append(f"the school “{_title_of(b)}” is missing")
                for it in b.items:
                    if all(any(it.text == q.text for x in g.blocks for q in x.items) for g in c.stored) and it.text not in lines:
                        bad.append(f"“{it.text[:50]}”, which all your files have, is missing")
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
        if counts and not b.items:
            bad.append(f"“{_title_of(b)}” has no line, in your files it has")
        if b.items and like and b.items[0].text not in {x.items[0].text for x in like if x.items}:
            bad.append(f"“{b.items[0].text[:50]}” begins “{_title_of(b)}”, in your files it follows another line")
        if like and b.title not in {x.title for x in like} and not any(
                b.title == x.title for o in c.page.blocks if o.title == b.title and o.head
                for f in c.stored for x in f.blocks if x.head and _same_entry(o, x)):
            bad.append(f"“{_title_of(b)}” stands under {b.title}, which is over none of its entries in your files")
    order = [_kind(t) for t in c.page.titles]
    if not any(_within(order, [_kind(t) for t in f.titles]) for f in c.stored):
        bad.append(f"the sections stand in an order none of your files has ({', '.join(c.page.titles)})")
    for title in c.page.titles:
        if "EDUCATION" in title or re.search(r"EXPERIENCE", title) and not re.search(r"PROJECT|RESEARCH|LEADERSHIP", title):
            when = [w for b in c.page.blocks if b.title == title and b.head and (w := _when(b))]
            looked += len(when)
            if when != sorted(when, reverse=True):
                bad.append(f"{title}: not newest first")
    return bad, f"{len(c.page.titles)} sections, {len(heads)} entries, {len(lines)} lines; every school is there; newest first", looked


PHONE = re.compile(r"(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}|\+\d[\d ()-]{7,}\d")
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _contact(p: Paper) -> dict[str, str]:
    text = " ".join(q.left.text for q in p.parts if q.kind == "contact")
    phone, mail = PHONE.search(text), MAIL.search(text)
    links = sorted({address(g, p.links) for q in p.parts if q.kind == "contact" for g in q.left.glyphs} - {""})
    return {"name": next(q.left.text for q in p.parts if q.kind == "name"), "phone number": phone.group(0) if phone else "",
            "e-mail": mail.group(0) if mail else "", "links": " ".join(x for x in links if not x.lower().startswith("mailto:"))}


def contact(c: Case):
    mine, files = _contact(c.page), [_contact(f) for f in c.stored]
    bad = []

    def plain(v: str) -> str:
        return re.sub(r"[\s()\-.]", "", v).lower()
    for what in ("name", "phone number", "e-mail"):
        votes = collections.Counter(plain(f[what]) for f in files if f[what])
        if not mine[what]:
            bad.append(f"no {what}")
        elif votes and votes[plain(mine[what])] < max(votes.values()):
            bad.append(f"the {what} is {mine[what]}, but most of your files have another")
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
    # a word that is a link in one of your files must be one here too
    linked: dict[tuple, bool] = {}
    for f in c.stored:
        for q in [q for b in f.blocks for q in b.head] + [q for q in f.parts if q.kind == "contact"]:
            for cell in (q.left, q.right):
                m = marks(cell, f.links)
                linked[(_side(cell), _face(m))] = linked.get((_side(cell), _face(m)), False) or any(x[3] for x in m)
    for p in c.page.parts:
        for cell in (p.left, p.right):
            m = marks(cell, c.page.links)
            if p.kind in ("contact", "heading", "detail") and linked.get((_side(cell), _face(m))) and not any(x[3] for x in m):
                bad.append(f"“{_side(cell)[:50]}” has lost its link")
    return bad, (f"{mine['name']}, {mine['phone number']}, {mine['e-mail']} as on most of your files; {len(c.page.links)} links "
                 f"lead where your files' links lead"), n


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
    have: dict = collections.defaultdict(dict)
    for f in c.stored:
        for k, v in _faces(f).items():
            have[k].update(v)
    bad, n = [], 0
    for k, faces in _faces(c.page).items():
        for (fam, size, color), where in faces.items():
            n += 1
            if not any(fam == a and abs(size - s) <= 0.06 and all(abs(x - y) <= 3 for x, y in zip(color, col))
                       for a, s, col in have.get(k, {})):
                bad.append(f"“{where}” ({_say(k)}): {fam.capitalize()} {size:g} pt, colour {_hex(color)}; your files: "
                           + (", ".join(sorted({f"{a.capitalize()} {s:g} {_hex(col)}" for a, s, col in have.get(k, {})})) or "never so"))
    return bad, f"{n} combinations of part, font, size, bold, italics and colour, each used the same way in your files", n


def _say(k: tuple) -> str:
    return " ".join([k[0], *(["bold"] if k[1] else []), *(["italic"] if k[2] else [])])


def _hex(color: tuple) -> str:
    return "#" + "".join(f"{v:02x}" for v in color)


def _columns(p: Paper) -> dict[str, list[tuple[float, str]]]:
    out: dict = collections.defaultdict(list)
    for q in p.parts:
        if q.kind in ("name", "contact"):
            out["middle of the " + q.kind].append(((q.left.x0 + q.left.x1) / 2, q.left.text))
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
        if want and not min(want) - LIKE <= mid <= max(want) + LIKE:
            bad.append(f"{k} at {mid:.2f} pt; your files: {min(want):.2f} to {max(want):.2f}")
        said.append(f"{k} {mid:.1f}")
    ends = [v for v, _ in _columns(c.page).get("right edge", [])]
    edge = statistics.median(ends) if ends else max((q.right or q.left).x1 for q in c.page.parts)
    loose, wraps = _set(c.page, edge)
    bad += loose + wraps
    for q in c.page.parts:
        if (q.right or q.left).x1 > edge + 0.4:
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


def _signs(p: Paper) -> dict[str, list[tuple[tuple, str]]]:
    """Measured in the picture / on the drawn shapes: every bullet's ink (x, width, its bottom and top above the baseline),
    every rule and every underline."""
    k, im, out = witness.SCALE, p.sheet.picture, collections.defaultdict(list)
    for q in p.parts:
        if q.kind in ("bullet", "more"):
            x, y, size = q.left.x0, q.row.y, q.left.glyphs[0].size
            x0, y0 = max(0.0, x - 30), y - 0.7 * size          # (not up to the line under a title)
            box = im.crop((int(x0 * k), int(y0 * k), int((x - 1.2) * k), int((y + 0.3 * size) * k))).point(
                lambda v: 255 if v < 128 else 0).getbbox()
            if box:
                a, b, c_, d = (v / k for v in box)
                out["bullet" if q.kind == "bullet" else "stray sign"].append(
                    ((x0 + a, c_ - a, y - y0 - d, y - y0 - b), q.left.text))
            elif q.kind == "bullet":
                out["no bullet"].append(((), q.left.text))
        if q.kind == "title":
            for s in p.sheet.shapes:
                if _wide(s, p.sheet.width) and 0 < s.top - q.row.y < 12:
                    out["line under a title"].append(((s.x0, s.x1, s.top - q.row.y, s.bottom - s.top), q.left.text))
    for x0, top, x1, bottom, _ in p.links:
        gs = [g for g in p.sheet.glyphs if address(g, [(x0, top, x1, bottom, "x")])]
        if gs:
            a, z, y = min(g.x0 for g in gs), max(g.x1 for g in gs), gs[0].y
            line = next((s for s in p.sheet.shapes if 0 < s.top - y < 3 and s.bottom - s.top < 1.6
                         and abs(s.x0 - a) < 1.5 and abs(s.x1 - z) < 1.5), None)
            what = "".join(g.ch for g in gs)[:40]
            out["underline" if line else "no underline"].append(
                ((line.top - y, line.bottom - line.top) if line else (), what))
    return out


def _inks(p: Paper) -> dict[str, set]:
    """The colours of the drawn bullets, of the lines under titles, and of the underlines."""
    out: dict = collections.defaultdict(set)
    for s in p.sheet.shapes:
        if s.kind == "rect":
            out["line under a title" if _wide(s, p.sheet.width) else "bullet" if _dot(s) else "underline"].add(s.color[:3])
    return out


def signs(c: Case):
    mine, files = _signs(c.page), [_signs(f) for f in c.stored]
    bad = [f"“{t[:40]}” has no bullet" for _, t in mine["no bullet"]]
    bad += [f"a sign stands before “{t[:40]}”" for _, t in mine["stray sign"]]
    if any(f["underline"] for f in files):
        bad += [f"the link “{t}” is not underlined" for _, t in mine["no underline"]]
    titles = sum(q.kind == "title" for q in c.page.parts)
    if any(f["line under a title"] for f in files) and len(mine["line under a title"]) != titles:
        bad.append(f"{len(mine['line under a title'])} lines under {titles} titles")
    n = 0
    for k in ("bullet", "line under a title", "underline"):
        n += len(mine[k])
        want = [m for f in files for m, _ in f[k]]
        for i in range(len(mine[k][0][0]) if mine[k] else 0):
            vals = [m[i] for m, _ in mine[k]]
            mid = statistics.median(vals)
            if max(vals) - min(vals) > 0.26:                # (a picture point and a half)
                t = max(mine[k], key=lambda x: abs(x[0][i] - mid))[1]
                bad.append(f"the {k} at “{t[:40]}” is not like the others")
            if want and not min(w[i] for w in want) - LIKE <= mid <= max(w[i] for w in want) + LIKE:
                bad.append(f"the {k}s differ from your files' ({mid:.2f} pt instead of {min(w[i] for w in want):.2f} to "
                           f"{max(w[i] for w in want):.2f})")
    have = [_inks(f) for f in c.stored]
    for k, colors in _inks(c.page).items():
        known = set().union(*(h.get(k, set()) for h in have)) or {(0, 0, 0)}
        bad += [f"a {k} is {_hex(x)}, in your files {', '.join(_hex(y) for y in sorted(known))}" for x in colors
                if not any(all(abs(a - b) <= 3 for a, b in zip(x, y)) for y in known)]
    return bad, (f"{len(mine['bullet'])} bullets, {len(mine['line under a title'])} lines under titles and "
                 f"{len(mine['underline'])} underlined links: all alike, with the size and place they have in your files"), n


def _gap(a: str, b: str) -> str:
    text = {"bullet": "line", "more": "line"}
    if b == "more":
        return "within a bullet"
    if a in text and b == "bullet":
        return "bullet to bullet"
    return f"{text.get(a, a)} to {text.get(b, b) if b != 'bullet' else 'bullet'}"


def _gaps(p: Paper) -> dict[str, list[tuple[float, str]]]:
    out: dict = collections.defaultdict(list)
    for a, b in zip(p.parts, p.parts[1:]):
        out[_gap(a.kind, b.kind)].append((b.row.y - a.row.y, b.row.text))
    return out


# a distance no stored file shows -> its nearest like
LIKE_GAP = {"title to bullet": "title to heading", "title to heading": "title to bullet", "heading to bullet": "heading to detail",
            "heading to detail": "heading to bullet", "detail to bullet": "heading to bullet", "detail to detail": "heading to detail",
            "line to heading": "line to title", "line to title": "line to heading"}


def distances(c: Case):
    """One value for each kind of distance, and all of them together those of ONE stored résumé, stretched by one share."""
    bad, said, n, mine = [], [], 0, {}
    for k, got in _gaps(c.page).items():
        vals = [v for v, _ in got]
        n += len(vals)
        mine[k] = mid = statistics.median(vals)
        bad += [f"{v:.2f} pt above “{t[:40]}”, elsewhere {mid:.2f} ({k})" for v, t in got if abs(v - mid) > SAME]
        said.append(f"{k} {mid:.1f}")
    best = None
    for f in c.stored:
        have = {k: statistics.median(v for v, _ in g) for k, g in _gaps(f).items()}
        pairs = [(k, v, have.get(k) or have.get(LIKE_GAP.get(k, ""))) for k, v in mine.items()]
        if any(w is None for *_, w in pairs):
            continue
        share = sum(v * w for _, v, w in pairs) / sum(w * w for *_, w in pairs)
        k, v, w = max(pairs, key=lambda x: abs(x[1] - share * x[2]))
        if best is None or abs(v - share * w) < best[0]:
            best = (abs(v - share * w), share, f.name, k, v, w)
    if not best:
        bad.append("none of your files shows these kinds of distances")
    else:
        off, share, name, k, v, w = best
        if off > ALIKE:
            bad.append(f"the distances follow none of your files (nearest: {name}, but {k} is {v:.2f} pt instead of {share * w:.2f})")
        if abs(share - 1) > STRETCH:
            bad.append(f"the distances are {100 * (share - 1):+.1f} % of those of {name}")
        said.insert(0, f"those of {name}, all stretched by {100 * (share - 1):+.1f} %")
    return bad, f"{n} distances, one value for each kind: " + "; ".join(said[:1]) + " (" + ", ".join(said[1:]) + " pt)", n


def _white(s: Sheet) -> tuple[float, float, float, float]:
    box = s.picture.point(lambda v: 255 if v < 128 else 0).getbbox()
    k = witness.SCALE
    return box[0] / k, box[1] / k, s.width - box[2] / k, s.height - box[3] / k


def middle(c: Case):
    left, top, right, bottom = _white(c.page.sheet)
    files = [_white(f.sheet) for f in c.stored]
    bad = []
    if abs(top - bottom) > CENTRED:
        bad.append(f"{top:.2f} pt above, {bottom:.2f} pt below")
    if abs(left - right) > CENTRED:
        bad.append(f"{left:.2f} pt left, {right:.2f} pt right")
    for what, mine, want in (("above and below", (top + bottom) / 2, [(f[1] + f[3]) / 2 for f in files]),
                             ("left and right", (left + right) / 2, [(f[0] + f[2]) / 2 for f in files])):
        if not min(want) - 1 <= mine <= max(want) + 1:
            bad.append(f"{mine:.1f} pt of white {what}; your files {min(want):.1f} to {max(want):.1f}")
    return bad, (f"white space: {top:.2f} pt above, {bottom:.2f} pt below; {left:.2f} pt left, {right:.2f} pt right"), 4


def fields(c: Case):
    """What an ATS stores, made from the bare text by a program that knows nothing of the page, against the page."""
    bad, n = [], 0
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
    want = _expected(c.page)
    return bad, (f"from the bare text alone, two readers each find the name, {want['phone']}, {want['e-mail']}, "
                 f"{len(want['sections'])} sections, {len(want['schools'])} schools and {len(want['jobs'])} dated jobs with place, "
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


def _expected(p: Paper) -> dict:
    """The fields as the page shows them: an entry with dates is one the ATS must find, with its heading, place and role."""
    who, jobs, schools, text = _contact(p), [], [], {t: [] for t in p.titles}
    for b in p.blocks:
        whole = [" ".join(x for x in (_side(q.left), _side(q.right)) if x) for q in b.head] + [it.text for it in b.items]
        text[b.title] += whole
        for i, q in enumerate(b.head[1:], 1):
            span = ats.dates(_side(q.right))
            if span:
                (schools if ats.kind(b.title) == "education" else jobs).append(
                    {"heading": whole[i - 1], "name": b.head[i - 1].left.text if b.head[i - 1].right else "",
                     "city": _side(b.head[i - 1].right), "role": q.left.text, "from": span[0], "to": span[1]})
    return {"name": who["name"], "phone": who["phone number"], "e-mail": who["e-mail"], "sections": p.titles,
            "schools": schools, "jobs": jobs, "text": {k: " ".join(v) for k, v in text.items()}}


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


def hidden(c: Case):
    s, bad = c.page.sheet, []
    if s.pages != 1:
        bad.append(f"it has {s.pages} pages")
    if any(abs(s.width - f.sheet.width) > 0.5 or abs(s.height - f.sheet.height) > 0.5 for f in c.stored):
        bad.append(f"the paper is {s.width:.0f} × {s.height:.0f} pt, not the size of your files")
    for what, test in {"invisible": lambda g: not g.painted or g.alpha < 255, "turned": lambda g: g.turned,
                       "without a certain character": lambda g: g.guessed, "tiny": lambda g: g.size < 8,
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
        row = min((q.row.y for q in c.page.parts), key=lambda y: abs(y - sh.top))
        fine = sh.kind == "rect" and (_wide(sh, s.width) or _dot(sh) or (sh.bottom - sh.top < 1.6 and 0 < sh.top - row < 3))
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


def prove(data: bytes, stored: list[tuple[str, bytes]] | list[Paper]) -> tuple[list[Check], list[dict]]:
    """Every check of register.PROOF on these bytes. A page that cannot be read at all fails them all."""
    try:
        files = [f if isinstance(f, Paper) else read(*f) for f in stored]
        if not files:
            raise NoPaper("no stored résumé to compare with")
        case = Case(read("the page", data), files, data)
    except Exception as e:
        return [Check(k, False, f"the page could not be read ({str(e)[:160] or type(e).__name__})", 0, [str(e)[:200]]) for k in PROOF], []
    return [run(k, JOBS[k], case) for k in PROOF], case.found
