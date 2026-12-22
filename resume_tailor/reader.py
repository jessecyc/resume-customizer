"""Reads a résumé PDF the way a person sees it: by where the words are on the page, never by the order the PDF stores them
(a résumé edited after it was made keeps its added lines at the end of the file — read in that order, dates and line
endings are torn off their jobs).

    read_resume(path) -> Resume: its lines (with position, font, size), and its structure
        name · contact lines · sections -> entries (heading, detail line, bullets)

Nothing is guessed: a page whose characters do not all end up in the structure exactly once is refused (BadStorage), and
a second reader must find the same rows (intake.py).
"""
from __future__ import annotations

import collections
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path

from .errors import BadStorage
from .pdfium import opened

GAP_SPLIT = 15.0             # points of empty space that separate the left text of a line from its right text
BULLET_CHARS = set("•●▪■◦‣∙·§") | {"\uf0b7", "\uf0a7", "\uf076", "\uf0d8", "\x7f"}
NO_TEXT = re.compile(r"\(cid:\d+\)")          # a sign whose font gives no text for it (often a bullet's)
LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st",
             "\ufb06": "st"}


@dataclass(frozen=True)
class Run:
    """A stretch of text in one style."""
    text: str
    bold: bool = False
    italic: bool = False
    serif: bool = False
    size: float = 0.0
    color: tuple = (0.0, 0.0, 0.0)
    uri: str = ""


@dataclass
class Line:
    page: int
    y: float                       # baseline, points from the top of the page
    left: list[Run]
    right: list[Run]
    x0: float
    x1: float                      # where the left text ends
    right_x0: float = 0.0
    right_x1: float = 0.0
    marker: tuple | None = None    # a bullet: ("rect", x, width, height, rise above the baseline) / ("char", glyph, x)
    kind: str = ""

    @property
    def text(self) -> str:
        return plain(self.left)

    @property
    def right_text(self) -> str:
        return plain(self.right)


@dataclass
class Bullet:
    runs: list[Run]
    lines: int                     # how many lines it takes on the page
    breaks: list[str] = field(default_factory=list)      # its lines as printed

    @property
    def text(self) -> str:
        return plain(self.runs)


@dataclass
class Header:
    """An entry's heading line and the detail line(s) below it (role, tools, dates)."""
    left: list[Run]
    right: list[Run]
    details: list[tuple[list[Run], list[Run]]]

    @property
    def text(self) -> str:
        rows = [(self.left, self.right), *self.details]
        return " / ".join(" | ".join(t for t in (plain(a), plain(b)) if t) for a, b in rows)


@dataclass
class Entry:
    header: Header | None          # None: lines that stand directly under the section's title (skills)
    bullets: list[Bullet]


@dataclass
class Section:
    title: str
    kind: str                      # education | skills | work | project | other
    entries: list[Entry]


@dataclass
class Resume:
    path: Path
    sha: str
    page_size: tuple[float, float]
    lines: list[Line]
    rules: list[tuple[float, float, float, float]]       # (x0, x1, top, height), full-width lines under the titles
    underlines: list[tuple[float, float, float, float]]
    name: list[Run]
    contact: list[list[Run]]
    sections: list[Section]
    data: bytes = b""              # the file as it was read

    @property
    def key(self) -> str:
        return self.path.stem


def plain(runs: list[Run]) -> str:
    return "".join(r.text for r in runs).strip()


def squeeze(text: str) -> str:
    """The characters that count when two readings of one text are compared (no spaces)."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def section_kind(title: str) -> str:
    t = title.upper()
    if "EDUCATION" in t:
        return "education"
    if re.search(r"SKILL|LANGUAGE|TECHNOLOG|CERTIFICATION", t):
        return "skills"
    if re.search(r"PROJECT|RESEARCH|LEADERSHIP|ACTIVIT|VOLUNTEER|EXTRACURRICULAR", t):
        return "project"
    if re.search(r"EXPERIENCE|EMPLOYMENT|WORK|INTERNSHIP", t):
        return "work"
    return "other"


# ---- characters -> lines -------------------------------------------------------------------------------------------
def _style(ch: dict) -> dict:
    f = ch["fontname"].split("+")[-1].lower()
    c = ch.get("non_stroking_color")
    c = (0.0,) if c is None else tuple(float(v) for v in (c if isinstance(c, (tuple, list)) else (c,)))
    if len(c) == 1:
        c = c * 3
    elif len(c) == 4:                                       # CMYK
        c = tuple((1 - v) * (1 - c[3]) for v in c[:3])
    return {"bold": bool(re.search(r"bold|black|heavy|semibold", f)), "italic": bool(re.search(r"ital|obliq", f)),
            "serif": bool(re.search(r"times|serif|tinos|georgia|garamond|cambria|roman", f)) and "sans" not in f,
            "size": round(float(ch["size"]), 2), "color": tuple(round(v, 4) for v in c[:3])}


def family(fontname: str) -> str:
    return re.sub(r"[^a-z]", "", fontname.split("+")[-1].lower().split("-")[0].replace("regular", "").replace(
        "bold", "").replace("italic", ""))


def _runs(chars: list[dict], links: list[dict]) -> list[Run]:
    """Characters of one stretch, left to right -> styled runs, with one space wherever the page SHOWS a gap. The PDF's own
    space characters are not used: an edited résumé can hold a row of invisible spaces under its text, which would tear
    the words apart letter by letter ("O n e o f t h e")."""
    out: list[Run] = []
    prev = None
    for ch in chars:
        t = "".join(LIGATURES.get(c, c) for c in ch["text"])
        if not t.strip():
            continue
        if prev is not None and ch["x0"] - prev["x1"] > 0.13 * ch["size"] and not out[-1].text.endswith(" "):
            out[-1] = replace(out[-1], text=out[-1].text + " ")
        mid_x, mid_y = (ch["x0"] + ch["x1"]) / 2, (ch["top"] + ch["bottom"]) / 2
        uri = next((a["uri"] for a in links if a["x0"] - 0.5 <= mid_x <= a["x1"] + 0.5
                    and a["top"] - 1 <= mid_y <= a["bottom"] + 1), "")
        style = {**_style(ch), "uri": uri}
        if out and all(getattr(out[-1], k) == v for k, v in style.items()):
            out[-1] = replace(out[-1], text=out[-1].text + t)
        else:
            out.append(Run(text=t, **style))
        prev = ch
    if out:
        out[-1] = replace(out[-1], text=out[-1].text.rstrip())
        out[0] = replace(out[0], text=out[0].text.lstrip())
    return [r for r in out if r.text]


def _lines(page, number: int) -> tuple[list[Line], list, list, collections.Counter]:
    height = float(page.height)
    links = [{"uri": a["uri"], "x0": a["x0"], "x1": a["x1"], "top": a["top"], "bottom": a["bottom"]}
             for a in page.annots if a.get("uri")]
    rects = [(r["x0"], r["x1"], r["top"], r["bottom"] - r["top"]) for r in page.rects + page.lines]
    wide = [r for r in rects if r[1] - r[0] > 0.6 * page.width and r[3] < 3]
    small = [r for r in rects if r[1] - r[0] < 7 and 1 < r[3] < 7]
    thin = [r for r in rects if r[3] < 1.5 and r not in wide and r[1] - r[0] >= 7]
    rows: list[tuple[float, list[dict]]] = []
    for ch in sorted(page.chars, key=lambda c: height - c["matrix"][5]):
        if not ch.get("upright", True):
            raise BadStorage("it has rotated text")
        y = height - ch["matrix"][5]
        if rows and abs(rows[-1][0] - y) < 2.0:
            rows[-1][1].append(ch)
        else:
            rows.append((y, [ch]))
    out, seen = [], collections.Counter()
    for y, chars in rows:
        chars.sort(key=lambda c: c["x0"])
        ink = [c for c in chars if c["text"].strip()]
        if not ink:
            continue
        marker = None
        first = ink[0]
        dot = first["text"] in BULLET_CHARS or bool(NO_TEXT.fullmatch(first["text"]))
        if len(ink) == 1 and dot:
            continue                                         # a bullet with no text (left over from an edit)
        if dot and len(ink) > 1 and ink[1]["x0"] - first["x1"] > 2:
            square = first["text"] in "▪■§\uf0a7" or "wingding" in first["fontname"].lower()
            marker = ("square" if square else "char", first["text"], first["x0"], first["size"])
            chars = [c for c in chars if c is not first]
            ink = ink[1:]
        else:
            r = next((r for r in small if r[1] <= ink[0]["x0"] and ink[0]["x0"] - r[1] < 40
                      and y - 9 < r[2] and r[2] + r[3] < y + 1), None)
            if r:
                marker = ("rect", r[0], r[1] - r[0], r[3], y - r[2])
        if any(NO_TEXT.search(c["text"]) for c in ink):
            raise BadStorage("one of its fonts gives no readable text")
        cells: list[list[dict]] = [[]]
        last = None
        for ch in chars:
            if ch["text"].strip():
                if last is not None and ch["x0"] - last["x1"] > GAP_SPLIT:
                    cells.append([])
                last = ch
            cells[-1].append(ch)
        cells = [c for c in cells if any(x["text"].strip() for x in c)]
        if len(cells) > 2:                                   # (tabs inside the left text: one text)
            cells = [[c for cell in cells[:-1] for c in cell], cells[-1]]
        ends = [[c for c in cell if c["text"].strip()] for cell in cells]
        ln = Line(page=number, y=y, left=_runs(cells[0], links), right=_runs(cells[1], links) if len(cells) > 1 else [],
                  x0=ends[0][0]["x0"], x1=ends[0][-1]["x1"], marker=marker)
        if len(cells) > 1:
            ln.right_x0, ln.right_x1 = ends[1][0]["x0"], ends[1][-1]["x1"]
        out.append(ln)
        for c in ink:
            seen.update(squeeze("".join(LIGATURES.get(k, k) for k in c["text"])))
    return out, wide, thin, seen


# ---- lines -> structure --------------------------------------------------------------------------------------------
def _join(lines: list[Line]) -> list[Run]:
    """The lines of one bullet as one text. A line that ends in a sign that ties two words goes on without a space ("on-" +
    "site", "and/" + "or", "2023–" + "2024"), but "short-" + "and long-term" keeps it."""
    out: list[Run] = []
    for ln in lines:
        runs = list(ln.left)
        if out and runs:
            if not (re.search(r"[^\s\-–—/][\-–—/]$", out[-1].text) and not re.match(r"(and|or|to)\b", runs[0].text)):
                out[-1] = replace(out[-1], text=out[-1].text + " ")
            a, b = out[-1], runs[0]
            if replace(a, text="") == replace(b, text=""):
                out[-1] = replace(a, text=a.text + b.text)
                runs = runs[1:]
        out += runs
    return out


def _classify(lines: list[Line]) -> None:
    left = min(ln.x0 for ln in lines)
    body = collections.Counter(r.size for ln in lines for r in ln.left for _ in r.text).most_common(1)[0][0]
    texts = [ln.x0 for ln in lines if ln.marker]
    if not texts:
        raise BadStorage("no bullet points were found in it")
    text_x = collections.Counter(round(x) for x in texts).most_common(1)[0][0]
    started = False
    for i, ln in enumerate(lines):
        letters = re.sub(r"[^A-Za-z]", "", ln.text)
        if (len(letters) >= 4 and letters.isupper() and all(r.bold for r in ln.left if r.text.strip())
                and not ln.right and not ln.marker and abs(ln.x0 - left) < 4):
            ln.kind, started = "section", True
        elif not started:
            ln.kind = "name" if i == 0 and ln.left[0].size > body + 2 else "contact"
        elif ln.marker:
            ln.kind = "bullet"
        elif abs(ln.x0 - text_x) < 3:
            ln.kind = "cont"
        elif ln.left[0].bold and abs(ln.x0 - left) < 4:
            ln.kind = "heading"
        elif ln.left[0].italic and ln.x0 - left < 16:
            ln.kind = "detail"
        else:
            raise BadStorage(f"the line “{ln.text[:60]}” fits none of the patterns a résumé here has (section title, "
                             f"bold heading, italic detail line, bullet)")


def _structure(lines: list[Line]) -> tuple[list[Run], list[list[Run]], list[Section]]:
    name: list[Run] = []
    contact: list[list[Run]] = []
    sections: list[Section] = []
    entry: Entry | None = None
    bullet: list[Line] = []

    def close_bullet() -> None:
        nonlocal bullet
        if bullet:
            entry.bullets.append(Bullet(_join(bullet), len(bullet), [ln.text for ln in bullet]))
        bullet = []

    for ln in lines:
        if ln.kind != "cont":
            close_bullet()
        if ln.kind == "name":
            name = ln.left
        elif ln.kind == "contact":
            contact.append(ln.left)
        elif ln.kind == "section":
            sections.append(Section(ln.text, section_kind(ln.text), []))
            entry = None
        elif ln.kind == "heading":
            entry = Entry(Header(ln.left, ln.right, []), [])
            sections[-1].entries.append(entry)
        elif ln.kind == "detail":
            if entry is None or entry.header is None or entry.bullets:
                raise BadStorage(f"the line “{ln.text[:60]}” has no heading above it")
            entry.header.details.append((ln.left, ln.right))
        elif ln.kind == "bullet":
            if entry is None:
                entry = Entry(None, [])
                sections[-1].entries.append(entry)
            bullet = [ln]
        else:
            if not bullet:
                raise BadStorage(f"the line “{ln.text[:60]}” belongs to no bullet")
            bullet.append(ln)
    close_bullet()
    return name, contact, sections


def _counted(name, contact, sections) -> collections.Counter:
    seen = collections.Counter()

    def add(runs):
        seen.update(squeeze(plain(runs)))
    add(name)
    for c in contact:
        add(c)
    for s in sections:
        seen.update(squeeze(s.title))
        for e in s.entries:
            if e.header:
                add(e.header.left), add(e.header.right)
                for a, b in e.header.details:
                    add(a), add(b)
            for b in e.bullets:
                add(b.runs)
    return seen


def words(text: str) -> collections.Counter:
    return collections.Counter(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).lower()))


def pdfium_text(data: bytes) -> str:
    """The same PDF read by a second, independent engine (the one in Chrome)."""
    with opened(data) as pdf:
        return "\n".join(p.get_textpage().get_text_range() for p in pdf)


def read_resume(path: str | Path) -> Resume:
    import io

    import pdfplumber
    path = Path(path)
    data = path.read_bytes()
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            size = (float(pdf.pages[0].width), float(pdf.pages[0].height))
            lines, rules, under, seen = [], [], [], collections.Counter()
            for i, page in enumerate(pdf.pages):
                got, wide, thin, s = _lines(page, i)
                lines += got
                rules += wide
                under += thin
                seen += s
    except BadStorage as e:
        raise BadStorage(f"{path.name}: {e}") from e
    except Exception as e:
        raise BadStorage(f"{path.name}: it could not be opened as a PDF ({type(e).__name__})") from e
    if not lines:
        raise BadStorage(f"{path.name}: it has no text (a scanned picture?)")
    try:
        _classify(lines)
        name, contact, sections = _structure(lines)
    except BadStorage as e:
        raise BadStorage(f"{path.name}: {e}") from e
    if not sections or not name:
        raise BadStorage(f"{path.name}: it does not look like a résumé (no name or no section titles)")
    got = _counted(name, contact, sections)
    if got != seen:
        diff = "".join((seen - got) + (got - seen))[:40]
        raise BadStorage(f"{path.name}: not every character was read exactly once ({diff!r})")
    return Resume(path, hashlib.sha256(data).hexdigest(), size, lines, rules, under, name, contact, sections, data)
