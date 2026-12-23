"""Draws a résumé as a PDF in the house format: real text in reading order (what an ATS reads), embedded fonts, live
links. Positions come from Style; the white space above and below is measured on the drawn page and made equal
(or, for a résumé that begins at the top of its paper, the white space above is made that of the stored one)."""
from __future__ import annotations

import io
import re
import threading
from dataclasses import dataclass, replace
from functools import lru_cache

from .errors import NotApproved
from .reader import Run, plain
from .style import FONTS, Style, gap_name, white_space

_ready = False
_lock = threading.Lock()


@dataclass
class Spec:
    """One line to draw."""
    kind: str                      # name | contact | section | heading | second | detail | bullet | cont | text
    left: list[Run]
    right: list[Run]
    y: float = 0.0
    origin: str = ""               # the bank id its text comes from
    track: float = 0.0             # letters set closer by this many points (see flow)


def _load_fonts() -> None:
    global _ready
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    with _lock:                                    # (two résumés can be made at the same moment)
        if not _ready:
            for fam in ("Carlito", "Tinos"):
                for face in ("Regular", "Bold", "Italic", "BoldItalic"):
                    pdfmetrics.registerFont(TTFont(f"{fam}-{face}", str(FONTS / f"{fam}-{face}.ttf")))
            _ready = True


def _font(run: Run) -> str:
    if not _ready:
        _load_fonts()
    face = {(False, False): "Regular", (True, False): "Bold", (False, True): "Italic", (True, True): "BoldItalic"}
    return f"{'Tinos' if run.serif else 'Carlito'}-{face[(run.bold, run.italic)]}"


@lru_cache(maxsize=16384)                                    # (the same words, line after line and page after page)
def _wide(text: str, font: str, size: float) -> float:
    from reportlab.pdfbase import pdfmetrics
    return pdfmetrics.stringWidth(text, font, size)


def width(runs: list[Run], track: float = 0.0) -> float:
    return sum(_wide(r.text, _font(r), r.size) + track * len(r.text) for r in runs)


@lru_cache(maxsize=4096)
def _read_short(runs: tuple[Run, ...]) -> float:
    """How much shorter Chrome shows a text than it is: it takes the letters' widths in whole thousandths of the size."""
    from reportlab.pdfbase import pdfmetrics
    return sum(pdfmetrics.getFont(_font(r)).face.getCharWidth(ord(c)) % 1 * r.size / 1000 for r in runs for c in r.text)


def missing_glyphs(runs: list[Run]) -> str:
    from reportlab.pdfbase import pdfmetrics
    return "".join(sorted({c for r in runs for c in r.text
                           if ord(c) not in pdfmetrics.getFont(_font(r)).face.charToGlyph}))


def _merge(runs: list[Run]) -> list[Run]:
    out: list[Run] = []
    for r in runs:
        if out and replace(out[-1], text="") == replace(r, text=""):
            out[-1] = replace(r, text=out[-1].text + r.text)
        elif r.text:
            out.append(r)
    return out


def wrap(runs: list[Run], room: float, track: float = 0.0) -> list[list[Run]]:
    """The text broken into lines of at most `room` points, between words only (a hyphenated word stays whole: an ATS
    reads "add-on", never "add-" and "on")."""
    tokens: list[list[Run]] = [[]]
    spaces: list[Run] = []
    for r in runs:
        for piece in re.split(r"( +)", r.text):
            if not piece:
                continue
            if piece.isspace():
                spaces.append(replace(r, text=" "))
                tokens.append([])
            else:
                tokens[-1].append(replace(r, text=piece))
    lines: list[list[Run]] = [list(tokens[0])]
    for space, tok in zip(spaces, tokens[1:]):
        if width([*lines[-1], space, *tok], track) <= room + 0.01:
            lines[-1] += [space, *tok]
        else:
            lines.append(list(tok))
    return [_merge(ln) for ln in lines]


TIGHTEST = -0.08                   # points per letter: under 1 % of the font size, not visible


def flow(runs: list[Run], room: float, printed: int) -> tuple[list[list[Run]], float]:
    """The bullet's lines. Calibri (some stored résumés) joins letter pairs, so its lines are up to 7 points narrower than
    the same text in Carlito, its metric twin: a bullet that would spill a word onto one more line than on the stored
    résumé has its letters set closer by the least amount that keeps the stored number of lines."""
    lines, track = _flow(tuple(runs), room, printed)
    return [list(ln) for ln in lines], track


@lru_cache(maxsize=4096)
def _flow(runs: tuple[Run, ...], room: float, printed: int) -> tuple[list[list[Run]], float]:
    first = wrap(runs, room)
    if len(first) <= printed:
        return first, 0.0
    for step in range(1, 9):
        track = max(TIGHTEST * step / 8, -0.078)            # (the last step a hair less: a printed letter's place is rounded)
        lines = wrap(runs, room, track)
        if len(lines) <= printed:
            return lines, track
    return first, 0.0


def text_height(kinds: list[str], style: Style, t: float) -> float:
    """From the first line's baseline to the last one's."""
    return sum(style.gap(gap_name(a, b), t) for a, b in zip(kinds, kinds[1:]))


def _draw(specs: list[Spec], style: Style, meta: dict) -> bytes:
    from reportlab.pdfgen import canvas
    w, h = style.page
    buf = io.BytesIO()
    # (its own first font: else the library names Helvetica in the file, a font that is used nowhere and not embedded)
    c = canvas.Canvas(buf, pagesize=(w, h), pageCompression=1, lang="en-US",
                      initialFontName=_font(specs[0].left[0]), initialFontSize=specs[0].left[0].size)
    c.setTitle(meta["title"])
    c.setAuthor(meta["author"])
    c.setSubject("Resume")
    c.setCreator("")
    c.setProducer("")

    def text(part: str, runs: list[Run], x: float, y: float, track: float = 0.0, until: float = 0.0, end: float = 0.0) -> None:
        # until: the gap up to there is filled with spaces, as Word does it — a reader of the bare text then sees where an
        # employer ends and its city begins. end: the size of the closing space (small after the name: a big one makes a
        # reader take the contact line for the same line)
        # one text object for the whole stretch: written piece by piece, a reader sees a gap where bold text ends
        # ("3.9/4.0 ; Received"). It ends with a space, as Word writes it: a reader that takes two close lines for one
        # still finds "Example Tel:", never "ExampleTel:"
        out = c.beginText(x, h - y)
        out.setCharSpace(track)
        for i, r in enumerate(runs):
            out.setFont(_font(r), r.size)
            out.setFillColorRGB(*r.color)
            out.textOut(r.text)
        last = replace(runs[-1], text=" ", **({"size": end} if end else {}))
        out.setFont(_font(last), last.size)
        room = until - x - width(runs, track) if until else 0.0
        out.textOut(" " * max(1, int(room / width([last])) - 2))
        c.drawText(out)
        for r in runs:
            if r.uri:
                lead = len(r.text) - len(r.text.lstrip())
                x0 = x + (width([replace(r, text=r.text[:lead])], track) if lead else 0)
                x1 = x0 + width([replace(r, text=r.text.strip())], track)
                if style.under(part, r.text):
                    down, thick = style.underline
                    c.setFillColorRGB(*r.color)
                    c.rect(x0, h - y - down - thick, x1 - x0, thick, stroke=0, fill=1)
                c.linkURL(r.uri, (x0, h - y - 0.25 * r.size, x1, h - y + 0.8 * r.size), relative=0, thickness=0)
            x += width([r], track)

    black = (0.0, 0.0, 0.0)
    for s in specs:
        if s.kind in ("name", "contact"):
            at = style.at.get(s.kind)
            text(s.kind, s.left, (w - width(s.left)) / 2 if at is None else at, s.y, end=8.0)
            continue
        x = {"section": style.left, "heading": style.left, "second": style.left, "text": style.left,
             "detail": style.detail_x}.get(s.kind, style.text_x)
        if s.kind == "section" and style.at.get("section", style.left) is None:
            x = (w - width(s.left)) / 2
        if s.kind == "bullet":
            dot = s.left[0].color if style.dyed else style.ink.get("bullet", black)
            c.setFillColorRGB(*dot)
            if style.marker[0] == "rect":
                _, mx, mw, mh, rise = style.marker
                c.rect(mx, h - (s.y - rise + mh), mw, mh, stroke=0, fill=1)
            else:
                _, mx, size, rise, serif = style.marker
                text(s.kind, [Run("•", size=size, serif=serif, color=dot)], mx, s.y - rise)
        text(s.kind, s.left, x, s.y, s.track, until=style.right - width(s.right) if s.right else 0.0)
        if s.right:
            # ("September 2022 – December 2022" would end visibly before the row above it there: half of that to each side)
            short = _read_short(tuple(s.right))
            text(s.kind, s.right, style.right - width(s.right) + (short / 2 if short > 0.1 else 0.0), s.y)
        if s.kind == "section" and style.rule:
            x0, x1, down, thick = style.rule
            c.setFillColorRGB(*style.ink.get("rule", black))
            c.rect(x0, h - (s.y + down + thick), x1 - x0, thick, stroke=0, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()


def fit(kinds: list[str], style: Style, cap: float, drop: float) -> tuple[float, float]:
    """-> (t, white): the one stretch (0..1) of all distances, and the white space above and below, that fill the page.
    cap / drop: the ink above the first baseline and below the last. Outside 0..1: too much / too little text. (A page that
    begins at the top keeps the distances as they are, or closer if its text would run too low: it need not be full.)"""
    if style.top is not None:
        h0, h1 = text_height(kinds, style, 0), text_height(kinds, style, 1)
        return min(0.5, (style.page[1] - style.top - style.low - cap - drop - h0) / max(h1 - h0, 1e-6)), style.top
    lo, hi = style.white
    best = None
    for white in sorted({(lo + hi) / 2, lo, hi}, key=lambda v: abs(v - (lo + hi) / 2)):
        room = style.page[1] - 2 * white - cap - drop
        h0, h1 = text_height(kinds, style, 0), text_height(kinds, style, 1)
        t = (room - h0) / (h1 - h0) if h1 - h0 > 1e-6 else (0.0 if abs(room - h0) < 0.5 else 9.0 if room > h0 else -9.0)
        miss = max(-t, t - 1, 0)
        if best is None or miss < best[0] - 1e-9:
            best = (miss, t, white)
        if miss == 0:
            return t, white
    # (files of one format may leave very different white: then the right one lies between these)
    h0, h1 = text_height(kinds, style, 0), text_height(kinds, style, 1)
    white = min(hi, max(lo, (style.page[1] - cap - drop - (h0 + h1) / 2) / 2))
    t = (style.page[1] - 2 * white - cap - drop - h0) / (h1 - h0) if h1 - h0 > 1e-6 else 0.0
    return (t, white) if max(-t, t - 1, 0) < best[0] else best[1:]


CAP, DROP = 11.1, 2.2              # ink above the name's baseline / below the last line's (corrected on the drawn page)


def ink(runs: list[Run]) -> tuple[float, float]:
    """How far the letters of a line reach above and below its baseline."""
    from PIL import ImageFont
    out = [(0.0, 0.0)]
    for r in (r for r in runs if r.text.strip()):
        _, top, _, low = ImageFont.truetype(str(FONTS / f"{_font(r)}.ttf"), 1000).getbbox(r.text, anchor="ls")
        out.append((-top * r.size / 1000, low * r.size / 1000))
    return max(a for a, _ in out), max(b for _, b in out)


def compose(specs: list[Spec], style: Style, meta: dict) -> tuple[bytes, float]:
    """Places and draws the lines -> (the PDF, the stretch used). The page is drawn, its white space above and below
    measured, and drawn again until both are the same (or the one above is that of the résumé it follows)."""
    kinds = [s.kind for s in specs]
    cap, drop = CAP, DROP
    play = text_height(kinds, style, 1) - text_height(kinds, style, 0)
    for n in range(4):
        asked, white = fit(kinds, style, cap, drop)
        if n and max(-asked, asked - 1) * play > 0.25:       # (the first time the ink is only guessed)
            raise NotApproved(f"The chosen lines are too {'many' if asked < 0 else 'few'} for one page in the house format")
        t = min(1.0, max(0.0, asked))
        y = white + cap
        for i, s in enumerate(specs):
            if i:
                y += style.gap(gap_name(kinds[i - 1], s.kind), t)
            s.y = y
        data = _draw(specs, style, meta)
        _, top, _, bottom = white_space(data)
        if abs(top - white) <= 0.25 and (bottom >= style.low - 0.25 if style.top is not None else abs(top - bottom) <= 0.25):
            break
        cap += white - top if abs(top - white) < 6 else 0
        # (what the distances could not give is missing below: it is no ink)
        below = (white if style.top is None else max(style.low, bottom) if asked >= 0 else style.low) + (asked - t) * play
        drop += below - bottom if abs(bottom - below) < 6 else 0
    return data, t


def specs_for(name: list[Run], contact: list[list[Run]], sections: list[tuple], style: Style) -> list[Spec]:
    """sections: [(title, [(Header | None, header id, [(line id, runs, printed lines — or the lines of a paragraph)])])] -> the
    lines to draw."""
    out = [Spec("name", style.dress("name", name), [])]
    out += [Spec("contact", style.dress("contact", c), []) for c in contact]
    title_size = next((v for (p, *_), v in style.sizes.items() if p == "section"), 12.0)
    for title, entries in sections:
        out.append(Spec("section", [Run(title, bold=True, size=title_size, serif=style.serif.get("section", False),
                                        color=style.ink.get("section", (0.0, 0.0, 0.0)))], []))
        for header, hid, bullets in entries:
            if header is not None:
                out += [Spec(k, style.dress(k, a), style.dress(k, b), origin=hid) for k, a, b in header.rows]
            for lid, runs, printed in bullets:
                if isinstance(printed, list):
                    out += [Spec("text", style.dress("text", row), [], origin=lid) for row in printed]
                    continue
                lines, track = flow(style.dress("bullet", runs), style.right - style.text_x, printed)
                out += [Spec("cont" if i else "bullet", ln, [], origin=lid, track=track) for i, ln in enumerate(lines)]
    lost = missing_glyphs([r for s in out for r in s.left + s.right])
    if lost:
        raise NotApproved(f"The house fonts have no sign for: {lost}")
    return out


def spec_text(s: Spec) -> str:
    return " ".join(x for x in (plain(s.left), plain(s.right)) if x)
