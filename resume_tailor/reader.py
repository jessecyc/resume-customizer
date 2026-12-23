"""Reads a résumé PDF the way a person sees it: by where the words are on the page, never by the order the PDF stores them
(a résumé edited after it was made keeps its added lines at the end of the file — read in that order, dates and line
endings are torn off their jobs).

    read_resume(path) -> Resume: its lines (with position, font, size), and its structure
        name · contact lines · sections -> entries (heading, detail lines, bullets — or a paragraph without a heading)

Section titles are bold lines of their own, in capitals or, where none is, made only of the usual names of sections
("Work Experience"), at the left edge or in the middle of the page. An entry begins with a bold line; a second bold line right
under it (the role with its dates, or the end of a long heading) belongs to it.

Nothing is guessed: a page whose characters do not all end up in the structure exactly once is refused (BadStorage), and
a second reader must find the same rows (intake.py).
"""
from __future__ import annotations

import collections
import functools
import hashlib
import logging
import re
import statistics
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path

from .errors import BadStorage
from .pdfium import opened

log = logging.getLogger("resume_tailor.reader")
NO_TITLES = ("no section titles were found in it: write them in bold on lines of their own, under your name, with the usual names, "
             "like Education, Experience and Skills")
GAP_SPLIT = 15.0             # points of empty space that separate the left text of a line from its right text
LOW = 0.4                    # per point of a letter's size: a line that begins less than this under the baseline underlines it
BULLET_CHARS = set("•●▪■◦‣∙·§") | {"\uf0b7", "\uf0a7", "\uf076", "\uf0d8", "\x7f"}
NO_TEXT = re.compile(r"\(cid:\d+\)")          # a sign whose font gives no text for it (often a bullet's)
APART = 0.05                 # share of the size by which the letters of a row may stand apart
ROOM = 8.0                   # points: a word that would have fitted on the row above by so much was not wrapped there
YEAR = re.compile(r"\b(?:19|20)\d\d\b")     # (every date on a résumé here has one)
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
    under: bool = False            # is there a line under it?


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
    dot: tuple | None = None       # … and its colour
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
    rows: list[list[Run]] = field(default_factory=list)  # a paragraph without a bullet: its lines, copied one by one as they stand

    @property
    def text(self) -> str:
        return plain(self.runs)


@dataclass
class Header:
    """An entry's heading line and the line(s) below it (role, tools, dates)."""
    left: list[Run]
    right: list[Run]
    details: list[tuple[list[Run], list[Run]]]
    kinds: list[str] = field(default_factory=list)       # what each of them is: detail | second (a bold one); not named: detail

    @property
    def rows(self) -> list[tuple[str, list[Run], list[Run]]]:
        """All its lines: (kind, left, right)"""
        kinds = ["heading", *self.kinds, *["detail"] * (len(self.details) - len(self.kinds))]
        return [(k, a, b) for k, (a, b) in zip(kinds, [(self.left, self.right), *self.details])]

    @property
    def text(self) -> str:
        return " / ".join(" | ".join(t for t in (plain(a), plain(b)) if t) for _, a, b in self.rows)


@dataclass
class Entry:
    header: Header | None          # None: lines that stand directly under the section's title (skills, a summary)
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
    pictures: list[tuple[float, float, float, float]] = field(default_factory=list)      # x0, top, x1, bottom of each
    colors: dict[str, list[tuple]] = field(default_factory=dict)       # rule -> the colour of each
    flowed: str = ""               # its text as pdfminer alone puts it together (_flowed)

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


# The names of sections, for a résumé whose titles are not in capitals: a title is a bold line of its own made of these words only
NAMES = set("""EDUCATION EXPERIENCE EXPERIENCES EMPLOYMENT HISTORY INTERNSHIP INTERNSHIPS PROJECT PROJECTS RESEARCH SKILLS SKILL
    COMPETENCIES QUALIFICATIONS TOOLS TECHNOLOGIES LANGUAGE LANGUAGES CERTIFICATION CERTIFICATIONS CERTIFICATES TRAINING LEADERSHIP
    ACTIVITIES INVOLVEMENT VOLUNTEERING SERVICE AWARDS HONORS HONOURS ACHIEVEMENTS ACCOMPLISHMENTS PUBLICATIONS COURSEWORK COURSES
    INTERESTS HOBBIES SUMMARY PROFILE OBJECTIVE INFORMATION ABOUT""".split())
BESIDE = set("""AND OF IN MY ME THE ACADEMIC PROFESSIONAL WORK CAREER TECHNICAL RELEVANT RELATED SELECTED KEY CORE ADDITIONAL OTHER
    EXTRACURRICULAR CAMPUS COMMUNITY UNIVERSITY VOLUNTEER PERSONAL PRACTICAL STUDENT""".split())


def names_a_section(title: str) -> bool:
    """"Work Experience", "Skills & Interests" — not "Community Service Desk Clerk"."""
    said = re.findall(r"[^\W\d_]+", title.upper())
    return bool(NAMES.intersection(said)) and NAMES.union(BESIDE).issuperset(said)


# ---- characters -> lines -------------------------------------------------------------------------------------------
def _color(c) -> tuple[float, float, float]:
    c = (0.0,) if c is None else tuple(float(v) for v in (c if isinstance(c, (tuple, list)) else (c,)))
    if len(c) == 1:
        c = c * 3
    elif len(c) == 4:                                       # CMYK
        c = tuple((1 - v) * (1 - c[3]) for v in c[:3])
    return tuple(round(v, 4) for v in c[:3])


@functools.lru_cache(maxsize=1024)
def _style(font: str, size: float, color: tuple | None) -> Run:
    """How a letter looks, as a run without its text."""
    f = font.split("+")[-1].lower()
    return Run("", bold=bool(re.search(r"bold|black|heavy|semibold", f)), italic=bool(re.search(r"ital|obliq", f)),
               serif=bool(re.search(r"times|serif|tinos|georgia|garamond|cambria|roman", f)) and "sans" not in f,
               size=round(float(size), 2), color=_color(color))


def family(fontname: str) -> str:
    return re.sub(r"[^a-z]", "", fontname.split("+")[-1].lower().split("-")[0].replace("regular", "").replace(
        "bold", "").replace("italic", ""))


def _runs(chars: list[dict], links: list[dict], under: list[tuple] = ()) -> list[Run]:
    """Characters of one stretch, left to right -> styled runs, with one space wherever the page SHOWS a gap. The PDF's own
    space characters are not used: an edited résumé can hold a row of invisible spaces under its text, which would tear
    the words apart letter by letter ("O n e o f t h e")."""
    out: list[tuple[Run, list[str]]] = []                    # (how it looks, its letters)
    prev = None
    for ch in chars:
        t = "".join(LIGATURES.get(c, c) for c in ch["text"])
        if not t.strip():
            continue
        if prev is not None and ch["x0"] - prev["x1"] > 0.13 * ch["size"] and not out[-1][1][-1].endswith(" "):
            out[-1][1].append(" ")
        mid_x, mid_y = (ch["x0"] + ch["x1"]) / 2, (ch["top"] + ch["bottom"]) / 2
        uri = next((a["uri"] for a in links if a["x0"] - 0.5 <= mid_x <= a["x1"] + 0.5
                    and a["top"] - 1 <= mid_y <= a["bottom"] + 1), "")
        style = _style(ch["fontname"], ch["size"], ch.get("non_stroking_color"))
        lined = any(r[0] - 0.5 <= mid_x <= r[1] + 0.5 for r in under)
        style = replace(style, uri=uri, under=lined) if uri or lined else style
        if out and out[-1][0] == style:
            out[-1][1].append(t)
        else:
            out.append((style, [t]))
        prev = ch
    texts = ["".join(t) for _, t in out]
    if out:
        texts[-1] = texts[-1].rstrip()
        texts[0] = texts[0].lstrip()
    return [replace(style, text=t) for (style, _), t in zip(out, texts) if t]


def _flowed(page) -> str:
    """The page as pdfminer by itself puts its letters together to words, rows and columns (from the same pass: it takes long)."""
    from pdfminer.layout import LAParams, LTContainer, LTText, LTTextBox

    def text(item) -> str:
        own = "".join(map(text, item)) if isinstance(item, LTContainer) else item.get_text() if isinstance(item, LTText) else ""
        return own + "\n" * isinstance(item, LTTextBox)
    page.layout.analyze(LAParams())
    return text(page.layout) + "\f"


def _drawn(page) -> dict[str, list[dict]]:
    """All that is drawn on a page, by its kind (char, rect, line, image …), as pdfplumber says it — but of a letter, and there are
    thousands, only what is asked here."""
    from pdfminer.layout import LTChar, LTContainer
    left, down, out = page.mediabox[0], page.height + page.mediabox[1], collections.defaultdict(list)

    def letter(o) -> dict:
        color = o.graphicstate.ncolor
        return {"object_type": "char", "text": o.get_text(), "x0": o.x0 + left, "x1": o.x1 + left, "top": down - o.y1,
                "bottom": down - o.y0, "matrix": o.matrix, "upright": o.upright, "size": o.size, "fontname": o.fontname,
                "non_stroking_color": color if isinstance(color, tuple) else (color,)}

    def walk(objects) -> None:
        for o in objects:
            if isinstance(o, LTContainer):
                walk(o)
                continue
            d = letter(o) if isinstance(o, LTChar) and isinstance(o.fontname, str) else page.process_object(o)
            out[d["object_type"]].append(d)
    walk(page.layout)
    return out


def _lines(page, number: int, drawn: dict[str, list[dict]]) -> tuple[list[Line], list, list, collections.Counter, dict[str, list[tuple]]]:
    height = float(page.height)
    links = [{"uri": a["uri"], "x0": a["x0"], "x1": a["x1"], "top": a["top"], "bottom": a["bottom"]}
             for a in page.annots if a.get("uri")]
    rects = [(r["x0"], r["x1"], r["top"], r["bottom"] - r["top"]) for r in drawn["rect"]]
    paint = {rects[i]: _color(r.get("non_stroking_color")) for i, r in enumerate(drawn["rect"])}
    for r in drawn["line"]:                                     # a level line drawn with a pen: the bar one sees is as high as it
        if abs(r["bottom"] - r["top"]) < 0.05 and not (r.get("dash") or ([],))[0]:
            thick = float(r.get("linewidth") or 0)
            rects.append((r["x0"], r["x1"], (r["top"] + r["bottom"] - thick) / 2, thick))
            paint[rects[-1]] = _color(r.get("stroking_color"))
    wide = [r for r in rects if r[1] - r[0] > 0.6 * page.width and r[3] < 3]
    small = [r for r in rects if r[1] - r[0] < 7 and 1 < r[3] < 7]
    thin = [r for r in rects if r[3] < 1.5 and r not in wide and r[1] - r[0] >= max(2.5, 3 * r[3])]
    colors = {"rule": [paint[r] for r in wide]}
    rows: list[tuple[float, list[dict]]] = []
    for ch in sorted(drawn["char"], key=lambda c: height - c["matrix"][5]):
        if not ch.get("upright", True):
            raise BadStorage("it has rotated text: set every line level and save it as a PDF again")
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
        _not_apart(ink)
        marker = None
        first = ink[0]
        dotted, dot = first["text"] in BULLET_CHARS or bool(NO_TEXT.fullmatch(first["text"])), None
        if len(ink) == 1 and dotted:
            continue                                         # a bullet with no text (left over from an edit)
        if dotted and len(ink) > 1 and ink[1]["x0"] - first["x1"] > 2:
            square = first["text"] in "▪■§\uf0a7" or "wingding" in first["fontname"].lower()
            marker, dot = ("square" if square else "char", first["text"], first["x0"], first["size"]), _color(first.get("non_stroking_color"))
            chars = [c for c in chars if c is not first]
            ink = ink[1:]
            y = height - ink[0]["matrix"][5]                 # (a bullet may stand a little higher or lower than its line)
        else:
            r = next((r for r in small if r[1] <= ink[0]["x0"] and ink[0]["x0"] - r[1] < 40
                      and y - 9 < r[2] and r[2] + r[3] < y + 1), None)
            if r:
                marker, dot = ("rect", r[0], r[1] - r[0], r[3], y - r[2]), paint[r]
        if any(NO_TEXT.search(c["text"]) for c in ink):
            raise BadStorage("one of its fonts gives no readable text: set it in another font and save it as a PDF again")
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
        ends, under = [[c for c in cell if c["text"].strip()] for cell in cells], [r for r in thin if 0 < r[2] - y < LOW * ink[0]["size"]]
        ln = Line(page=number, y=y, left=_runs(cells[0], links, under), right=_runs(cells[1], links, under) if len(cells) > 1 else [],
                  x0=ends[0][0]["x0"], x1=ends[0][-1]["x1"], marker=marker, dot=dot)
        if len(cells) > 1:
            ln.right_x0, ln.right_x1 = ends[1][0]["x0"], ends[1][-1]["x1"]
        out.append(ln)
        for c in ink:
            seen.update(squeeze("".join(LIGATURES.get(k, k) for k in c["text"])))
    return out, wide, thin, seen, colors


def _not_apart(ink: list[dict]) -> None:
    """Letters with extra space between them: every reader makes other words of them, and they would be set closer here."""
    gaps = [b["x0"] - a["x1"] for a, b in zip(ink, ink[1:])]
    letters = [g for g, a, b in zip(gaps, ink, ink[1:]) if a["text"].isalpha() and b["text"].isalpha()]
    if len(letters) >= 4 and (mid := statistics.median(letters)) > APART * ink[0]["size"]:
        said = "".join(c["text"] + " " * (g > 2.5 * mid) for g, c in zip([*gaps, 0], ink))
        raise BadStorage(f"the letters of “{said[:40]}” are set apart: take the extra space between them out")


# (what is written so could be either, and what stands under it would lose its employer)
ALONE = ("“{}” stands alone in its row in capitals and reads like a section title, with “{}” under it: if it is the employer or the "
         "school, write its place beside it; if it is a title, use a usual one, like Experience or Projects")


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


def _under(ln: Line, rules: list[tuple]) -> bool:
    """Does it have a line under it, from edge to edge?"""
    return any(0 < top - ln.y < 12 for _, _, top, _ in rules)


def _titles(lines: list[Line], left: float, width: float, rules: list[tuple]) -> list[Line]:
    """The lines that are section titles: bold, alone in their row, at the left edge or in the middle of the page — in capitals, or
    else (where no title is) made of the names of sections only, all in one size. Where titles have a line under them, "NASA" without
    one is an employer; so is "BRIDGE MODEL" in other letters than all that have a title's name."""
    alone = [ln for ln in lines[1:] if not ln.right and not ln.marker and all(r.bold for r in ln.left if r.text.strip())]
    edge = [ln for ln in alone if abs(ln.x0 - left) < 4]
    middle = [ln for ln in alone if abs((ln.x0 + ln.x1) / 2 - width / 2) <= 1 and names_a_section(ln.text) and ln not in edge]

    def capitals(ln: Line) -> bool:
        letters = re.sub(r"[^A-Za-z]", "", ln.text)
        return len(letters) >= 4 and letters.isupper()
    big = [ln for ln in edge if capitals(ln)] or [ln for ln in middle if capitals(ln)]
    if any(_under(ln, rules) and names_a_section(ln.text) for ln in big):
        big = [ln for ln in big if _under(ln, rules)]
    if ways := {(r.serif, r.size, r.color) for ln in big if names_a_section(ln.text) for r in ln.left[:1]}:
        big = [ln for ln in big if names_a_section(ln.text) or (ln.left[0].serif, ln.left[0].size, ln.left[0].color) in ways]
    words_ = [ln for ln in edge if names_a_section(ln.text)] or middle
    if big and (not words_ or any(names_a_section(ln.text) or section_kind(ln.text) != "other" for ln in big)):
        return big                                           # (an employer in capitals makes no title of itself)
    return [ln for ln in words_ if ln.left[0].size == words_[0].left[0].size]


def _all_bold(ln: Line) -> bool:
    return all(r.bold for r in ln.left if r.text.strip())


def _no_title(lines: list[Line], titles: list[Line], rules: list[tuple], left: float, width: float) -> None:
    """A line that looks like the section titles but is not read as one: what stands under it would be taken for a part of the
    section above it."""
    def main(text: str) -> bool:
        return names_a_section(text) and (section_kind(text) in ("education", "work", "project") or "SKILLS" in text.upper())
    size, capitals = titles[0].left[0].size, titles[0].text.isupper()
    ruled, kinds = any(_under(t, rules) for t in titles), {section_kind(t.text) for t in titles}
    named = [ln for ln in lines if ln.right and ln.left[0].bold and abs(ln.x0 - left) < 4]
    heads = [ln.left[0].size for ln in named]
    after = lines[lines.index(titles[0]) + 1:]
    for ln, below in zip(after, [*after[1:], None]):
        if ln.right or ln.marker or not _all_bold(ln) or ln.kind == "section" or (
                abs(ln.x0 - left) >= 4 and abs((ln.x0 + ln.x1) / 2 - width / 2) > 1):
            continue
        if (capitals and not ruled and ln.text.isupper() and any(not plain(x.left).isupper() for x in named) and below is not None
                and below.kind != "section" and not below.marker and below.left[0].bold and not names_a_section(ln.text)):
            raise BadStorage(ALONE.format(ln.text, below.text[:60]))
        if (ruled and _under(ln, rules) or heads and ln.left[0].size == size > max(heads)
                or capitals and main(ln.text) and section_kind(ln.text) not in kinds or ruled and capitals and ln.text.isupper()
                and names_a_section(ln.text)):
            how = ("draw the line under it too" if capitals and ln.text.isupper() and names_a_section(ln.text) else
                   "write it in capitals like the others" if capitals and names_a_section(ln.text) else
                   "name the section Experience, Education, Projects or Skills")
            raise BadStorage(f"“{ln.text[:50]}” looks like a section title, but not one that programs which read applications know"
                             f": {how}" if not capitals or not names_a_section(ln.text) else
                             f"“{ln.text[:50]}” looks like a section title, but is not written like the others: {how}")


def _named(ln: Line) -> bool:
    """"Tools: Excel, Canva" with its name alone in bold: a line of a list."""
    return not ln.right and not _all_bold(ln) and bool(re.match(r"[^:]{1,40}:", ln.text))


def _goes_on(ln: Line, head: list[Line], below: Line | None, edge: float, skills: bool) -> bool:
    """Does a bold line right under a heading belong to it? The role under the employer, or the end of a heading that was too long
    for its line. (Two lines with dates of their own are two entries, and so are two lines of a list.)"""
    dated, own = any(YEAR.search(h.right_text) for h in head), bool(YEAR.search(ln.right_text))
    if dated and own or _named(head[-1]) or _named(ln) or skills and not dated and not own:
        return False
    word = (ln.x1 - ln.x0) * len(ln.text.split(" ")[0]) / len(ln.text)
    if own or head[-1].x1 + word > (head[-1].right_x0 or edge) - ROOM or below is not None and below.kind != "section" and (
            below.marker or not below.left[0].bold or YEAR.search(below.right_text)):
        return True
    raise BadStorage(f"“{head[-1].text[:40]}” and “{ln.text[:40]}” stand in bold right under each other, and nobody can tell whether "
                     "they are one heading or two: write the second line in italics if it belongs to the first, or give each of "
                     "them its dates at the right edge")


def _classify(lines: list[Line], width: float, rules: list[tuple] = ()) -> None:
    # (a long contact line in the middle of the page may begin left of all other text)
    left = min((ln.x0 for ln in lines if abs((ln.x0 + ln.x1) / 2 - width / 2) > 1), default=min(ln.x0 for ln in lines))
    body = collections.Counter(r.size for ln in lines for r in ln.left for _ in r.text).most_common(1)[0][0]
    texts = [ln.x0 for ln in lines if ln.marker]
    if not texts:
        signs = collections.Counter(m.group(1) for ln in lines if (m := re.match(r"([^\w\s(“\"'#$€£+*]|[-–—*o])\s", ln.text)))
        sign = signs.most_common(1)[0][0] if signs.total() > 2 else ""
        raise BadStorage(f"its lines begin with {f'“{sign}”' if sign.isprintable() else 'a sign of their own'}: use the round "
                         "bullet “•”" if sign else
                         "no bullet points were found in it: write what you did at each job in lines that begin with “•”")
    text_x = collections.Counter(round(x) for x in texts).most_common(1)[0][0]
    titles, started = _titles(lines, left, width, rules), False
    if not titles:
        raise BadStorage(NO_TITLES)
    for ln in titles:
        ln.kind = "section"
    _no_title(lines, titles, rules, left, width)
    edge, head, title = max(max(ln.x1, ln.right_x1) for ln in lines), [], ""        # (head: the lines of the heading above)
    for i, ln in enumerate(lines):
        above = lines[i - 1].kind if i else ""
        head = head if above in ("heading", "second", "detail") else []
        if ln.kind == "section":
            started, title = True, section_kind(ln.text)
        elif not started:
            ln.kind = "name" if i == 0 and _is_name(ln, body) else "contact"
            if ln.right:
                raise BadStorage(f"“{ln.text[:40]}” and “{ln.right_text[:40]}” stand side by side at the top: write your name on "
                                 "a line of its own, and under it your contact details as one text, like “Boise, ID | (555) "
                                 "010-0142 | name@example.org”")
        elif ln.marker:
            ln.kind = "bullet"
        elif abs(ln.x0 - text_x) < 3 and above in ("bullet", "cont"):
            ln.kind = "cont"
        elif ln.left[0].bold and abs(ln.x0 - left) < 4:
            more = bool(head) and _goes_on(ln, head, lines[i + 1] if i + 1 < len(lines) else None, edge, title == "skills")
            ln.kind = "second" if more else "heading"
            head = [*head, ln] if more else [ln]
        elif abs(ln.x0 - left) < 1 and not ln.right and above in ("section", "text"):
            ln.kind = "text"                                 # (a paragraph right under a title: a summary, a list of skills)
        elif ln.x0 - left < 16 and (ln.left[0].italic or above in ("heading", "second", "detail")):
            ln.kind = "detail"                               # (all that stands between a heading and its first bullet)
            head = [*head, ln]
        else:
            raise BadStorage(f"the line “{ln.text[:60]}” fits none of the parts a résumé here has: under a section title, write a "
                             "bold heading, a line with role and dates, and bullet points, all in one column")


def _is_name(ln: Line, body: float) -> bool:
    size = ln.left[0].size
    return size > body + 2 or (size > body or all(r.bold for r in ln.left)) and not re.search(r"[\d@|]", ln.text)


def _structure(lines: list[Line]) -> tuple[list[Run], list[list[Run]], list[Section]]:
    name: list[Run] = []
    contact: list[list[Run]] = []
    sections: list[Section] = []
    entry: Entry | None = None
    bullet: list[Line] = []

    def close_bullet() -> None:
        nonlocal bullet
        if bullet:
            rows = [ln.left for ln in bullet] if bullet[0].kind == "text" else []
            entry.bullets.append(Bullet(_join(bullet), len(bullet), [ln.text for ln in bullet], rows))
        bullet = []

    for ln in lines:
        if ln.kind != "cont" and not (ln.kind == "text" and bullet):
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
        elif ln.kind in ("detail", "second"):
            if entry is None and sections and not names_a_section(sections[-1].title):
                raise BadStorage(ALONE.format(sections[-1].title, ln.text[:60]))
            if entry is None or entry.header is None or entry.bullets:
                raise BadStorage(f"the line “{ln.text[:60]}” has no heading above it: write the name of the school or employer "
                                 "in bold on the line above")
            entry.header.details.append((ln.left, ln.right))
            entry.header.kinds.append(ln.kind)
        elif ln.kind == "bullet" or ln.kind == "text" and not bullet:
            if entry is None:
                entry = Entry(None, [])
                sections[-1].entries.append(entry)
            bullet = [ln]
        else:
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
            for _, a, b in e.header.rows if e.header else ():
                add(a), add(b)
            for b in e.bullets:
                add(b.runs)
    return seen


def words(text: str) -> collections.Counter:
    return collections.Counter(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).lower()))


@functools.lru_cache(maxsize=64)
def pdfium_text(data: bytes) -> str:
    """The same PDF read by a second, independent engine (the one in Chrome). (A hyphen at the end of a line has a sign of its own
    there.)"""
    with opened(data) as pdf:
        return "\n".join(re.sub("[\x02\ufffe]", "-", p.get_textpage().get_text_range()) for p in pdf)


def read_resume(path: str | Path, data: bytes | None = None) -> Resume:
    """data: the content of the file, where it was read already"""
    import io

    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    path = Path(path)
    data = path.read_bytes() if data is None else data
    if not data:
        raise BadStorage(f"{path.name}: the file is empty: save your résumé as a PDF again and use that file")
    if b"%PDF-" not in data[:1024]:
        raise BadStorage(f"{path.name}: it is not a PDF, only its name says so: open it in the program it was written in and "
                         "save it as a PDF")
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            size = (float(pdf.pages[0].width), float(pdf.pages[0].height))
            lines, rules, under, seen, colors = [], [], [], collections.Counter(), {}
            pictures, flowed = [], ""
            for i, page in enumerate(pdf.pages):
                drawn = _drawn(page)
                pictures += [(float(p["x0"]), float(p["top"]), float(p["x1"]), float(p["bottom"])) for p in drawn["image"] if not i]
                got, wide, thin, s, colors = _lines(page, i, drawn)
                flowed += _flowed(page)
                lines += got
                rules += wide
                under += thin
                seen += s
    except BadStorage as e:
        raise BadStorage(f"{path.name}: {e}") from e
    except MemoryError:                                      # (says nothing about the file)
        raise
    except Exception as e:
        log.info("%s: %r", path.name, e)
        if any(isinstance(x, PDFPasswordIncorrect) for x in (e, *e.args)):
            raise BadStorage(f"{path.name}: it has a password: save it as a PDF without one") from e
        raise BadStorage(f"{path.name}: it cannot be opened, the file is damaged: save your résumé as a PDF again") from e
    if not lines:
        raise BadStorage(f"{path.name}: it has no text, only a picture of it (a scan?): save it as a PDF from the program it was "
                         "written in")
    try:
        _classify(lines, size[0], rules)
        name, contact, sections = _structure(lines)
    except BadStorage as e:
        raise BadStorage(f"{path.name}: {e}") from e
    if not name:
        raise BadStorage(f"{path.name}: its first line is not your name: write your name alone on the first line, larger than the "
                         "rest")
    got = _counted(name, contact, sections)
    if got != seen:
        log.info("%s: read more or less than once: %r", path.name, "".join((seen - got) + (got - seen))[:40])
        raise BadStorage(f"{path.name}: not every character was read exactly once: save it as a PDF again from the program it was "
                         "written in")
    return Resume(path, hashlib.sha256(data).hexdigest(), size, lines, rules, under, name, contact, sections, data, pictures,
                  colors, flowed)
