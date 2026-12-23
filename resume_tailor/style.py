"""The house format, measured from the stored résumés themselves: fonts and sizes of every part, the left / right edges,
the bullets, the rules under the section titles and their colours, what stands in the middle or at the left, every vertical
distance, and the white space above and below. Files with different formats are measured apart (see measure).

Every page follows ONE stored résumé in all its distances (Style.like): mixing the tightest distances of several would give
a page that is denser than any of them. Its place on the paper is that résumé's too: a page that is centred there (the
same white above and below) is centred here, with all distances stretched or drawn together by the same share, at most PLAY,
so that the text fills it; one that begins at the top and ends where its text ends begins at the same height here."""
from __future__ import annotations

import collections
import statistics
from dataclasses import dataclass, field, replace
from functools import lru_cache
from math import ceil
from pathlib import Path

from .errors import BadStorage
from .pdfium import opened
from .reader import LOW, Line, Resume, Run

FONTS = Path(__file__).resolve().parent / "fonts"
# play in every measured distance: 1 % — 0.13 points on a line, not visible (stored résumés vary more than that within
# one page)
PLAY = 0.01
# a kind of distance no stored résumé shows -> the nearest kind
FALLBACK = {"section>bullet": "section>heading", "section>heading": "section>bullet", "heading>bullet": "detail>bullet",
            "heading>detail": "heading>bullet", "detail>detail": "heading>detail", "detail>bullet": "heading>bullet",
            "line>heading": "line>section", "bullet>cont": "line>bullet", "contact>contact": "name>contact",
            "section>text": "section>bullet", "text>text": "bullet>cont", "text>bullet": "line>bullet",
            "heading>second": "heading>detail", "second>second": "heading>second", "second>detail": "heading>detail",
            "detail>second": "heading>detail", "second>bullet": "detail>bullet", "line>bullet": "bullet>cont"}


HEADS = ("heading", "second", "detail")      # the rows of a heading
UNEVEN = 1.0          # points by which distances of one kind may differ inside a file (proof.uneven)


def usual(vals: list[float]) -> float:
    """The middle one; where they differ by more than a hair, the middle of those that most of them are near to: a page has a
    distance that the file has too, never one between two. (proof._usual)"""
    if max(vals) - min(vals) > UNEVEN:
        most = max(sorted(vals), key=lambda v: sum(abs(v - w) <= UNEVEN / 2 for w in vals))
        vals = [v for v in vals if abs(v - most) <= UNEVEN / 2]
    return statistics.median(vals)


def gap_name(prev: str, this: str) -> str:
    """The name of the distance between two lines that follow each other. (Headings without lines, skills in rows, stand closer
    than a heading behind the lines of the last one.)"""
    if this in ("heading", "section") and prev not in ("section", "contact", "name"):
        return f"{prev if prev in HEADS else 'line'}>{this}"
    if this == "bullet" and prev in ("bullet", "cont"):
        return "line>bullet"
    if this == "cont":
        return "bullet>cont"
    return f"{prev}>{this}"


def gaps_of(lines: list[Line]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = collections.defaultdict(list)
    for a, b in zip(lines, lines[1:]):
        if a.page == b.page:
            out[gap_name(a.kind, b.kind)].append(b.y - a.y)
    return out


def white_space(data: bytes, scale: int = 8, pictures: list[tuple[float, float, float, float]] = ()
                ) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) white margins of page 1 in points, measured on the printed page. pictures: what lies there is
    not looked at (a photo beside the name is no part of the text)."""
    return _white(data, scale, tuple(pictures))


@lru_cache(maxsize=64)                                       # (the same page is measured by its maker and by its check)
def _white(data: bytes, scale: int, pictures: tuple) -> tuple[float, float, float, float]:
    """Only the four edges of the text are printed large, strip by strip from outside; where they are about, a small print of the
    whole page says, on which even the smallest ink leaves a trace."""
    with opened(data) as pdf:
        page = pdf[0]
        wide, high = (ceil(v * scale) for v in page.get_size())

        def ink(l: int, t: int, r: int, b: int) -> tuple[int, int, int, int] | None:
            im = page.render(scale=scale, grayscale=True, crop=tuple(v / scale for v in (l, high - b, wide - r, t))).to_pil().convert("L")
            for x0, top, x1, bottom in pictures:
                im.paste(255, tuple(int(v * scale) + more for v, more in ((x0, -1 - l), (top, -1 - t), (x1, 2 - l), (bottom, 2 - t))))
            box = im.point([255] * 128 + [0] * 128).getbbox()
            return box and (box[0] + l, box[1] + t, box[2] + l, box[3] + t)
        about = page.render(scale=2, grayscale=True).to_pil().convert("L").point([255] * 255 + [0]).getbbox() or (0, 0, 0, 0)
        left, top, right, bottom = (min(end, max(0, v * scale // 2 + more)) for v, more, end in zip(
            about, (-scale, -scale, scale, scale), (wide, high) * 2))
        step, box = 8 * scale, []
        for n, strips in enumerate((((x, 0, min(x + step, wide), high) for x in range(left, right, step)),
                                    ((0, y, wide, min(y + step, high)) for y in range(top, bottom, step)),
                                    ((max(x - step, 0), 0, x, high) for x in range(right, left, -step)),
                                    ((0, max(y - step, 0), wide, y) for y in range(bottom, top, -step)))):
            box.append(next((found[n] for s in strips if (found := ink(*s))), None))
    if None in box:
        raise BadStorage("the page is empty")
    return box[0] / scale, box[1] / scale, (wide - box[2]) / scale, (high - box[3]) / scale


# ---- typed bullets ----------------------------------------------------------------------------------------------------
def _dots(resume: Resume, scale: int = 8) -> list[tuple[float, float, float]]:
    """The ink of every typed bullet, measured on the printed page: (left edge, width, bottom above the line's baseline)."""
    typed = [ln for ln in resume.lines if ln.marker and ln.marker[0] == "char"]
    if not typed:
        return []
    with opened(resume.data) as pdf:
        im = pdf[0].render(scale=scale, grayscale=True).to_pil().convert("L").point(lambda v: 255 if v < 128 else 0)
    wide, high = im.width / resume.page_size[0], im.height / resume.page_size[1]     # (a picture has whole points)
    out = []
    for ln in typed:
        size = ln.left[0].size                               # (looked at: not up to the line under a title)
        left, right = int(wide * (ln.marker[2] - 1)), int(wide * (ln.x0 - 1.2))
        top, low = int(high * (ln.y - 0.7 * size)), int(high * (ln.y + 0.3 * size))
        box = im.crop((left, top, right, low)).getbbox()
        if box:
            out.append(((left + box[0]) / wide, (box[2] - box[0]) / wide, ln.y - (top + box[3]) / high))
    return out


@lru_cache
def _dot_of(serif: bool) -> tuple[float, float, float]:
    """The same three measures of the "•" of a house font, per point of its size."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("L", (1000, 1000), 0)
    ImageDraw.Draw(im).text((0, 1000), "•", fill=255, anchor="ls", font=ImageFont.truetype(
        str(FONTS / f"{'Tinos' if serif else 'Carlito'}-Regular.ttf"), 1000))
    left, _, right, bottom = im.getbbox()
    return left / 1000, (right - left) / 1000, 1 - bottom / 1000


PLACED = ("name", "contact", "section")      # the parts that stand in the middle of the page, or at the left edge
SORT = {"name": "contact", "contact": "contact", "section": "heading"} | dict.fromkeys(HEADS, "heading")     # (else: "line")
IN_THE_MIDDLE = 6.0                 # points the white space above and below may differ on a page that is meant to be centred
MEASURED = 0.15                     # points: what is measured in a picture is that exact


def _typed(chars: list[tuple[float, float]], inks: list[tuple[float, float, float]]) -> tuple:
    """How the "•" is drawn so that its ink is that of the stored ones. Every font has a dot of another size at another height
    (Calibri's is a third wider than the one of Carlito, its twin): the house font whose dot is nearest is used, as
    the stored one was typed if that gives the same ink (a raised one: at that height), else at the size and height that do."""
    x, size = (statistics.median(v) for v in zip(*chars))
    if not inks:
        return "char", x, size, 0.0, False
    left, wide, low = (statistics.median(v) for v in zip(*inks))
    serif = min((False, True), key=lambda s: abs(wide / (_dot_of(s)[1] * size) - 1))
    a, w, b = _dot_of(serif)
    if max(abs(x + a * size - left), abs(w * size - wide)) <= MEASURED:
        return "char", x, size, 0.0 if abs(b * size - low) <= MEASURED else low - b * size, serif
    fits = wide / w
    return "char", left - a * fits, fits, low - b * fits, serif


@dataclass
class Style:
    page: tuple[float, float]
    sizes: dict[tuple[str, bool, bool], float]      # (part, bold, italic) -> font size
    serif: dict[str, bool]                          # part -> Times-like?
    left: float
    detail_x: float
    text_x: float
    right: float
    marker: tuple                                   # ("rect", x, width, height, rise) or ("char", x, size, rise, serif)
    rule: tuple[float, float, float, float] | None  # (x0, x1, distance below the title's baseline, height)
    underline: tuple[float, float]                  # (distance below the baseline, height) where a link is underlined
    gaps: dict[str, tuple[float, float]]            # kind of distance -> (least, most), of the résumé it follows
    white: tuple[float, float]                      # white space above = below: (least, most)
    top: float | None = None                        # white space above, if the résumé it follows begins at the top of its paper
    low: float = 0.0                                # … and the least there may be below (None above: it stands in the middle)
    at: dict[str, float | None] = field(default_factory=dict)   # name, contact, section -> its left edge (None: in the middle)
    ink: dict[str, tuple] = field(default_factory=dict)         # section, rule, bullet -> its colour (black where none is named)
    models: dict[str, "Style"] = field(default_factory=dict)    # résumé -> the format it has
    lined: list[tuple[str, str, bool]] = field(default_factory=list)       # its links: (in what row: SORT, the words, a line under them?)
    dyed: bool = False                              # a bullet has the colour of the first letter of its line, not one for all
    model: str = ""                                 # the résumé whose distances these are

    def like(self, key: str) -> "Style":
        return replace(self.models[key], models=self.models)

    def under(self, part: str, words: str) -> bool:
        """Is a link in such a row underlined? As the same words are there, else as most links of such rows, else as most of its links."""
        sort = SORT.get(part, "line")
        some = [u for s, w, u in self.lined if (s, w) == (sort, words.strip().lower())] or [
            u for s, _, u in self.lined if s == sort] or [u for *_, u in self.lined]
        return 2 * sum(some) > len(some)

    def gap(self, name: str, t: float) -> float:
        lo, hi = self.gap_range(name)
        return lo + t * (hi - lo)

    def gap_range(self, name: str) -> tuple[float, float]:
        """The distance of the résumé it follows; of a kind it does not have, that of the nearest kind, and in the end the least of
        all its distances (one row of text to the next). The proof knows the same rule (proof._like_gap)."""
        for _ in range(4):
            if name in self.gaps:
                return self.gaps[name]
            above, _, below = name.partition(">")
            kin = sorted(v for k, v in self.gaps.items() if below in ("heading", "section") and above in ("line", *HEADS)
                         and k in (f"{x}>{below}" for x in ("line", *HEADS)))
            if kin:                                          # (what stands above a heading, or a title, is one kind then)
                return kin[(len(kin) - 1) // 2]
            name = FALLBACK.get(name, "line>bullet")
        return self.gaps.get("line>bullet") or min(self.gaps.values())

    def dress(self, part: str, runs: list[Run]) -> list[Run]:
        """The same words in this part's house font and size (bold, italic, colour, links and underlines stay)."""
        out = []
        for r in runs:
            size = self.sizes.get((part, r.bold, r.italic)) or self.sizes.get((part, False, False)) \
                or next((v for (p, *_), v in self.sizes.items() if p == part), r.size)
            out.append(replace(r, size=size, serif=self.serif.get(part, False)))
        return out


def _mode(values: list[float]) -> float:
    return collections.Counter(round(v, 2) for v in values).most_common(1)[0][0]


def _facts(r: Resume) -> dict[str, list]:
    """What one stored résumé shows of its format, piece by piece."""
    f: dict = collections.defaultdict(list, page=[r.page_size], sizes=collections.defaultdict(list),
                                      serif=collections.defaultdict(list), at=collections.defaultdict(list),
                                      ink=collections.defaultdict(list))
    for ln in r.lines:
        part = "bullet" if ln.kind == "cont" else ln.kind
        for run in ln.left + ln.right:
            f["sizes"][(part, run.bold, run.italic)] += [run.size] * len(run.text)
            f["serif"][part] += [run.serif] * len(run.text)
        if ln.kind in PLACED:
            f["at"][ln.kind].append(None if abs((ln.x0 + ln.x1) / 2 - r.page_size[0] / 2) <= 1 else ln.x0)
        if ln.kind == "section":
            f["ink"]["section"] += [run.color for run in ln.left]
        if ln.kind == "heading" or ln.kind == "section" and f["at"]["section"][-1] is not None:
            f["left"].append(ln.x0)
        elif ln.kind in ("text", "second"):
            f["left"].append(ln.x0)
        elif ln.kind == "detail":
            f["detail"].append(ln.x0)
        elif ln.kind in ("bullet", "cont"):
            f["text"].append(ln.x0)
        if ln.right:
            f["right"].append(ln.right_x1)
        if ln.marker:
            m = ln.marker
            if m[0] == "rect":
                f["rects"].append(m[1:])
            elif m[0] == "square":                          # a small square of a symbol font: the same square drawn
                f["rects"].append((m[2] + 0.0714 * m[3], 0.2857 * m[3], 0.2976 * m[3], 0.5238 * m[3]))
            else:
                f["chars"].append((m[2], m[3]))
                f["signs"] = sorted({*f["signs"], m[1]})
    f["inks"] = _dots(r)
    f["ink"]["rule"], f["ink"]["bullet"] = list(r.colors.get("rule", [])), [ln.dot for ln in r.lines if ln.dot]
    f["lined"] = [(SORT.get(ln.kind, "line"), run.text.strip().lower(), run.under) for ln in r.lines for run in ln.left + ln.right if run.uri]
    f["dyed"] = [ln.dot == ln.left[0].color for ln in r.lines if ln.dot]
    mine = []
    for x0, x1, top, h in r.rules:
        title = next((ln for ln in r.lines if ln.kind == "section" and 0 < top - ln.y < 12), None)
        if title:
            mine.append((x0, x1, top - title.y, h))
    if mine:
        f["rules"].append(tuple(statistics.median(v) for v in zip(*mine)))
    for x0, x1, top, h in r.underlines:
        near = next((ln for ln in r.lines if 0 < top - ln.y < LOW * ln.left[0].size), None)
        if near:
            f["unders"].append((top - near.y, h))
    return f


def _format(files: list[dict[str, list]], all_: list[dict[str, list]] = ()) -> Style:
    """One format, from the pieces of all files that have it. all_: every stored file; where those underline nothing, the others say
    how low and how thick such a line is."""
    def every(k: str) -> list:
        return [v for f in files for v in f[k]]

    def each(k: str) -> dict[object, list]:
        return {x: [v for f in files for v in f[k].get(x, ())] for x in dict.fromkeys(x for f in files for x in f[k])}
    page = collections.Counter(every("page")).most_common(1)[0][0]
    left, detail, right, rects, chars, rules = (every(k) for k in ("left", "detail", "right", "rects", "chars", "rules"))
    unders = every("unders") or [v for f in all_ for v in f["unders"]]
    edge = _mode(left or every("text"))
    return Style(
        page=page, sizes={k: _mode(v) for k, v in each("sizes").items()},
        serif={k: sum(v) * 2 > len(v) for k, v in each("serif").items()},
        left=edge, detail_x=statistics.median(detail) if detail else edge,
        text_x=_mode(every("text")), right=_mode(right) if right else page[0] - edge,
        marker=("rect", *(statistics.median(v) for v in zip(*rects))) if len(rects) >= len(chars) else _typed(chars, every("inks")),
        rule=tuple(statistics.median(v) for v in zip(*rules)) if rules else None,
        underline=tuple(statistics.median(v) for v in zip(*unders)) if unders else (1.16, 0.6),
        gaps={}, white=(0.0, 0.0),
        at={k: None if v.count(None) * 2 > len(v) else _mode([x for x in v if x is not None]) for k, v in each("at").items()},
        ink={k: collections.Counter(v).most_common(1)[0][0] for k, v in each("ink").items() if v})


def _alike(a: Style, b: Style) -> bool:
    """Do two files have the same format? (Their distances and white space may differ: a page follows one file in those.)"""
    def near(x, y, most: float) -> bool:
        return x is y or x is not None and y is not None and all(abs(v - w) <= most for v, w in zip(x, y))
    return (a.page == b.page and a.marker[0] == b.marker[0] and near(a.marker[2:4], b.marker[2:4], 0.35)
            and near((a.left, a.text_x, a.right, a.marker[1]), (b.left, b.text_x, b.right, b.marker[1]), 1.5)
            and near(a.rule and a.rule[2:], b.rule and b.rule[2:], 0.35) and near(a.rule and a.rule[:2], b.rule and b.rule[:2], 1.5)
            and all((a.at.get(k) is None) == (b.at.get(k) is None) for k in PLACED)
            and all(abs(v - b.sizes[k]) <= 0.1 for k, v in a.sizes.items() if k in b.sizes)
            and all(v == b.serif[k] for k, v in a.serif.items() if k in b.serif)
            and all(near(v, b.ink[k], 0.01) for k, v in a.ink.items() if k in b.ink))


def measure(resumes: list[Resume]) -> Style:
    """The format of every stored résumé (Style.like: the one to follow), each measured over all files that have the same one."""
    groups: list[list[tuple[Resume, dict]]] = []
    for r in resumes:
        mine = _facts(r)
        # (a ring is as wide and as high as a dot: the signs themselves are compared)
        home = next((g for g in groups if g[0][1]["signs"] == mine["signs"] and _alike(_format([g[0][1]]), _format([mine]))), None)
        if home is None:
            groups.append([(r, mine)])
        else:
            home.append((r, mine))
    models = {}
    for g in groups:
        whites = {r.key: white_space(r.data, 4, r.pictures) for r, _ in g}
        middle = {k: (w[1] + w[3]) / 2 for k, w in whites.items() if abs(w[1] - w[3]) <= IN_THE_MIDDLE}
        both = (min(middle.values()), max(middle.values())) if middle else (0.0, 0.0)
        for r, mine in g:
            left, top, right, low = whites[r.key] if r.key in middle else white_space(r.data, 8, r.pictures)
            of_all, own = _format([f for _, f in g], [f for x in groups for _, f in x]), _format([mine])
            models[r.key] = replace(
                of_all, white=both, model=r.key, ink={**of_all.ink, **own.ink}, underline=own.underline if mine["unders"] else of_all.underline,
                lined=mine["lined"], dyed=len(set(mine["ink"]["bullet"])) > 1 and all(mine["dyed"]),
                gaps={k: (usual(v) * (1 - PLAY), usual(v) * (1 + PLAY)) for k, v in gaps_of(r.lines).items()},
                top=None if r.key in middle else top, low=min(top, low))
    return replace(models[resumes[0].key], models=models)
