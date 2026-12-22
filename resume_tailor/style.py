"""The house format, measured from the stored résumés themselves: fonts and sizes of every part, the left / right edges,
the bullet square, the rules under the section titles, every vertical distance, and the white space above and below.

Every page follows ONE stored résumé in all its distances (Style.like): mixing the tightest distances of several would give
a page that is denser than any of them. All distances are stretched or drawn together by the same share, at most PLAY, so
that the text fills the page and sits exactly in its vertical middle."""
from __future__ import annotations

import collections
import statistics
from dataclasses import dataclass, field, replace

from .errors import BadStorage
from .pdfium import opened
from .reader import Line, Resume, Run

# play in every measured distance: 1 % — 0.13 points on a line, not visible (stored résumés vary more than that within
# one page)
PLAY = 0.01
# a kind of distance no stored résumé shows -> the nearest kind
FALLBACK = {"section>bullet": "section>heading", "section>heading": "section>bullet", "heading>bullet": "heading>detail",
            "heading>detail": "heading>bullet", "detail>detail": "heading>detail", "detail>bullet": "heading>bullet",
            "line>heading": "line>section", "bullet>cont": "line>bullet", "contact>contact": "name>contact"}


def gap_name(prev: str, this: str) -> str:
    """The name of the distance between two lines that follow each other."""
    if this in ("heading", "section") and prev not in ("section", "contact", "name"):
        return f"line>{this}"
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


def white_space(data: bytes, scale: int = 8) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) white margins of page 1 in points, measured on the printed page."""
    with opened(data) as pdf:
        im = pdf[0].render(scale=scale, grayscale=True).to_pil().convert("L")
    box = im.point(lambda v: 255 if v < 128 else 0).getbbox()
    if not box:
        raise BadStorage("the page is empty")
    return (box[0] / scale, box[1] / scale, (im.width - box[2]) / scale, (im.height - box[3]) / scale)


@dataclass
class Style:
    page: tuple[float, float]
    sizes: dict[tuple[str, bool, bool], float]      # (part, bold, italic) -> font size
    serif: dict[str, bool]                          # part -> Times-like?
    left: float
    detail_x: float
    text_x: float
    right: float
    marker: tuple                                   # ("rect", x, width, height, rise) or ("char", x, size)
    rule: tuple[float, float, float, float] | None  # (x0, x1, distance below the title's baseline, height)
    underline: tuple[float, float]                  # (distance below the baseline, height)
    gaps: dict[str, tuple[float, float]]            # kind of distance -> (least, most), of the résumé it follows
    white: tuple[float, float]                      # white space above = below: (least, most)
    models: dict[str, dict] = field(default_factory=dict)      # résumé -> its distances
    model: str = ""                                 # the résumé whose distances these are

    def like(self, key: str) -> "Style":
        return replace(self, gaps=self.models[key], model=key)

    def gap(self, name: str, t: float) -> float:
        lo, hi = self.gap_range(name)
        return lo + t * (hi - lo)

    def gap_range(self, name: str) -> tuple[float, float]:
        for _ in range(4):
            if name in self.gaps:
                return self.gaps[name]
            name = FALLBACK.get(name, "line>bullet")
        return self.gaps["line>bullet"]

    def dress(self, part: str, runs: list[Run]) -> list[Run]:
        """The same words in this part's house font and size (bold, italic, colour and links stay)."""
        out = []
        for r in runs:
            size = self.sizes.get((part, r.bold, r.italic)) or self.sizes.get((part, False, False)) \
                or next((v for (p, *_), v in self.sizes.items() if p == part), r.size)
            out.append(replace(r, size=size, serif=self.serif.get(part, False)))
        return out


def _mode(values: list[float]) -> float:
    return collections.Counter(round(v, 2) for v in values).most_common(1)[0][0]


def measure(resumes: list[Resume]) -> Style:
    first = resumes[0]
    page = collections.Counter(r.page_size for r in resumes).most_common(1)[0][0]
    sizes, serif = collections.defaultdict(list), collections.defaultdict(list)
    models: dict[str, dict] = {}
    left, detail, text, right, rules, unders, whites = [], [], [], [], [], [], []
    rects, chars = [], []
    for r in resumes:
        for ln in r.lines:
            part = "bullet" if ln.kind == "cont" else ln.kind
            for run in ln.left + ln.right:
                sizes[(part, run.bold, run.italic)] += [run.size] * len(run.text)
                serif[part] += [run.serif] * len(run.text)
            if ln.kind in ("section", "heading"):
                left.append(ln.x0)
            elif ln.kind == "detail":
                detail.append(ln.x0)
            elif ln.kind in ("bullet", "cont"):
                text.append(ln.x0)
            if ln.right:
                right.append(ln.right_x1)
            if ln.marker:
                m = ln.marker
                if m[0] == "rect":
                    rects.append(m[1:])
                elif m[0] == "square":                      # a small square of a symbol font: the same square drawn
                    rects.append((m[2] + 0.0714 * m[3], 0.2857 * m[3], 0.2976 * m[3], 0.5238 * m[3]))
                else:
                    chars.append((m[2], m[3]))
        models[r.key] = {k: (statistics.median(v) * (1 - PLAY), statistics.median(v) * (1 + PLAY))
                         for k, v in gaps_of(r.lines).items()}
        mine = []
        for x0, x1, top, h in r.rules:
            title = next((ln for ln in r.lines if ln.kind == "section" and 0 < top - ln.y < 12), None)
            if title:
                mine.append((x0, x1, top - title.y, h))
        if mine:
            rules.append(tuple(statistics.median(v) for v in zip(*mine)))
        for x0, x1, top, h in r.underlines:
            near = next((ln for ln in r.lines if 0 < top - ln.y < 3), None)
            if near:
                unders.append((top - near.y, h))
        lm, tm, rm, bm = white_space(r.data, 4)
        whites.append((tm + bm) / 2)
    if len(rects) >= len(chars):
        marker = ("rect", *(statistics.median(v) for v in zip(*rects)))
    else:
        marker = ("char", *(statistics.median(v) for v in zip(*chars)))
    return Style(
        page=page, sizes={k: _mode(v) for k, v in sizes.items()},
        serif={k: sum(v) * 2 > len(v) for k, v in serif.items()},
        left=_mode(left), detail_x=statistics.median(detail) if detail else _mode(left),
        text_x=_mode(text), right=_mode(right) if right else first.page_size[0] - _mode(left),
        marker=marker, rule=tuple(statistics.median(v) for v in zip(*rules)) if rules else None,
        underline=tuple(statistics.median(v) for v in zip(*unders)) if unders else (1.16, 0.6),
        gaps=models[first.key], white=(min(whites), max(whites)), models=models, model=first.key)
