"""The second witness of the audit. It reads a PDF with another engine than the one that reads the storage and measures the
format (Chrome's pdfium instead of pdfminer), by its own method, and shares no code with the reader (but the lock around pdfium), the planner or the
program that draws the page: a mistake there cannot repeat itself here.

    look(data) -> Sheet: every sign on the page with its place, font, colour and how it is painted; the rows they form;
                  every shape, picture and link; and the page as a picture

    redraw(sheet) -> what the page MUST look like when its text is true: each sign drawn again from the font file, by a
                  third engine (FreeType). Compared with the picture of the page, a sign that shows something else than
                  its text says, a covered or invisible word, or any stray mark is found (see mismatch)."""
from __future__ import annotations

import ctypes
import functools
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .pdfium import opened

FONTS = Path(__file__).resolve().parent / "fonts"
LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}
SCALE = 8                          # picture points per PDF point (576 dpi): at 4, an I for an l can go unnoticed
# families that are drawn alike: the free twin has the same widths and proportions as the original
TWINS = {"calibri": "carlito", "carlito": "carlito", "timesnewroman": "tinos", "timesnewromanps": "tinos", "times": "tinos",
         "liberationserif": "tinos", "tinos": "tinos", "arial": "arial", "liberationsans": "arial"}
EXACT = {"carlito", "tinos", "liberationserif"}      # the fonts of fonts/ (Liberation Serif is Tinos under another name)


@dataclass(frozen=True)
class Glyph:
    ch: str
    x: float                       # where it is set (its origin), points from the left
    y: float                       # its baseline, points from the top
    x0: float                      # its box …
    x1: float                      # … up to where the next sign would be set (see _end)
    size: float
    font: str
    bold: bool
    italic: bool
    color: tuple[int, int, int]
    alpha: int
    painted: bool                  # its text object is filled (not invisible, not a clipping mask, not outlined)
    turned: bool
    guessed: bool = False          # its font gives no certain character for it


@dataclass
class Cell:
    """A stretch of a row without a wide gap in it."""
    glyphs: list[Glyph]
    text: str = ""

    @property
    def x0(self) -> float:
        return self.glyphs[0].x0

    @property
    def x1(self) -> float:
        return self.glyphs[-1].x1


@dataclass
class Row:
    y: float
    cells: list[Cell]
    symbol: str = ""               # a bullet sign in front of it

    @property
    def text(self) -> str:
        return " | ".join(c.text for c in self.cells)


@dataclass
class Shape:
    kind: str                      # rect | path | image | shading | form
    x0: float
    top: float
    x1: float
    bottom: float
    color: tuple[int, int, int, int]
    index: int = 0                 # its place in the order of drawing


@dataclass
class Sheet:
    width: float
    height: float
    pages: int
    glyphs: list[Glyph]
    rows: list[Row]
    shapes: list[Shape]
    links: list[tuple[float, float, float, float, str]]      # x0, top, x1, bottom, address
    other_annotations: int
    picture: object = None         # PIL image (grey), SCALE points per point
    notes: list[str] = field(default_factory=list)

    @property
    def scale(self) -> tuple[float, float]:
        """Picture points per point, across and down: a picture has whole ones, so an A4 page is stretched a little."""
        return self.picture.width / self.width, self.picture.height / self.height


@functools.lru_cache(maxsize=None)
def family(font: str) -> str:
    """"ABCDEE+Calibri-Bold" -> "carlito" (the family as it is seen)."""
    name = re.sub(r"[^a-z]", "", re.split(r"[-,]", font.split("+")[-1].lower())[0])
    name = re.sub(r"(regular|bold|italic|mt|psmt|ps)+$", "", name) or name
    return TWINS.get(name, name)


def has_face(g: Glyph) -> bool:
    """Is its very font here (not only one with the same widths), so that it can be drawn again exactly?"""
    return _exact(g.font)


@functools.lru_cache(maxsize=None)
def _exact(font: str) -> bool:
    name = re.sub(r"[^a-z]", "", re.split(r"[-,]", font.split("+")[-1].lower())[0])
    return re.sub(r"(regular|bold|italic)+$", "", name) in EXACT


def same_text(text: str) -> str:
    """One spelling of the same words: single spaces, no ligature signs, no bidi marks."""
    text = "".join(LIGATURES.get(c, c) for c in unicodedata.normalize("NFC", text))
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


# ---- reading -------------------------------------------------------------------------------------------------------
def _floats(n: int):
    return [ctypes.c_double() for _ in range(n)]


def _glyphs(raw, textpage, height: float) -> list[Glyph]:
    out, same = [], {}                                       # same: what all signs of one piece of text have in common
    for i in range(raw.FPDFText_CountChars(textpage)):
        code = raw.FPDFText_GetUnicode(textpage, i)
        if raw.FPDFText_IsHyphen(textpage, i) == 1:
            code = ord("-")                                 # (at the end of a row pdfium gives it a sign of its own)
        ch = chr(code) if code else "\ufffd"
        if raw.FPDFText_IsGenerated(textpage, i) == 1 or ch.isspace() or not ch.isprintable() and code < 32:
            continue                                        # (spaces are found from the distances, see _cell)
        ox, oy = _floats(2)
        raw.FPDFText_GetCharOrigin(textpage, i, ox, oy)
        box = raw.FS_RECTF()
        raw.FPDFText_GetLooseCharBox(textpage, i, box)
        matrix = raw.FS_MATRIX()
        raw.FPDFText_GetMatrix(textpage, i, matrix)
        obj = raw.FPDFText_GetTextObject(textpage, i)
        piece = ctypes.cast(obj, ctypes.c_void_p).value or -i
        if piece not in same:
            same[piece] = _dress(raw, textpage, i, obj)
        font, bold, italic, color, alpha, painted = same[piece]
        given = raw.FPDFText_GetFontSize(textpage, i)
        size = given * abs(matrix.d or 1.0)
        end = _end(raw, obj, code, given * abs(matrix.a or 1.0), ox.value, box.right)
        out.append(Glyph(
            ch=ch, x=ox.value, y=height - oy.value, x0=box.left, x1=end, size=round(size, 2), font=font,
            bold=bold, italic=italic, color=color, alpha=alpha, painted=painted,
            turned=abs(matrix.b) > 1e-3 or abs(matrix.c) > 0.35 or matrix.a <= 0 or matrix.d <= 0,
            guessed=raw.FPDFText_HasUnicodeMapError(textpage, i) == 1 or not code))
    return out


def _dress(raw, textpage, i: int, obj) -> tuple[str, bool, bool, tuple[int, int, int], int, bool]:
    """The font, bold, italic, colour, how solid, and painted at all, of a sign."""
    flags = ctypes.c_int()
    n = raw.FPDFText_GetFontInfo(textpage, i, None, 0, flags)
    buf = ctypes.create_string_buffer(max(n, 1))
    raw.FPDFText_GetFontInfo(textpage, i, buf, n, flags)
    font = buf.value.decode("utf-8", "replace")
    rgba = [ctypes.c_uint() for _ in range(4)]
    raw.FPDFText_GetFillColor(textpage, i, *rgba)
    mode, low = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0, font.lower()
    return (font, bool(re.search(r"bold|black|heavy", low)), bool(re.search(r"ital|obliq", low)), tuple(v.value for v in rgba[:3]),
            rgba[3].value, mode in (0, 2))


LEANS = 0.25                       # share of the size by which the ink of a slanted sign may go on after its end


def _end(raw, obj, code: int, size: float, x: float, right: float) -> float:
    """Where a sign ends: x + the width its font gives it. The box pdfium names (right) goes on to the end of the ink where that
    is farther: a slanted 7 leans over the right edge although it is set exactly at it, and an f over the space behind it. (A
    sign that several letters share, like "fi", ends with its box.)"""
    wide = ctypes.c_float()
    if obj and raw.FPDFFont_GetGlyphWidth(raw.FPDFTextObj_GetFont(obj), code, size, wide) and wide.value > 0:
        end = x + wide.value
        if end <= right + 0.01 and right - end < LEANS * size:
            return end
    return right


def _cell(glyphs: list[Glyph]) -> Cell:
    """One stretch of signs -> its text: a space wherever the next sign stands clearly behind the end of the last one."""
    text = glyphs[0].ch
    for a, b in zip(glyphs, glyphs[1:]):
        if b.x - a.x1 > 0.095 * max(a.size, b.size):
            text += " "
        text += b.ch
    return Cell(glyphs, same_text(text))


def _rows(glyphs: list[Glyph]) -> list[Row]:
    lines: list[list[Glyph]] = []
    for g in sorted(glyphs, key=lambda g: (round(g.y, 1), g.x)):
        home = next((ln for ln in reversed(lines[-3:]) if abs(ln[0].y - g.y) < 0.18 * g.size), None)
        if home is None:
            lines.append([g])
        else:
            home.append(g)
    out = []
    for ln in sorted(lines, key=lambda ln: ln[0].y):
        ln.sort(key=lambda g: g.x)
        symbol = ""
        if not ln[0].ch.isalnum() and ln[0].ch not in "(+$“\"'[#" and (len(ln) == 1 or ln[1].x - ln[0].x1 > 1.5):
            symbol, ln = ln[0].ch, ln[1:]                   # (a bullet, or what an edit left of one)
        if not ln:
            continue
        cells: list[list[Glyph]] = [[ln[0]]]
        for a, b in zip(ln, ln[1:]):
            if b.x - a.x1 > 1.4 * max(a.size, b.size):
                cells.append([])
            cells[-1].append(b)
        out.append(Row(ln[0].y, [_cell(c) for c in cells], symbol))
    return out


def _shapes(raw, page, height: float) -> list[Shape]:
    kinds = {raw.FPDF_PAGEOBJ_PATH: "path", raw.FPDF_PAGEOBJ_IMAGE: "image", raw.FPDF_PAGEOBJ_SHADING: "shading",
             raw.FPDF_PAGEOBJ_FORM: "form"}
    out = []
    for i in range(raw.FPDFPage_CountObjects(page)):
        obj = raw.FPDFPage_GetObject(page, i)
        kind = kinds.get(raw.FPDFPageObj_GetType(obj))
        if kind is None:
            continue
        box = [ctypes.c_float() for _ in range(4)]
        raw.FPDFPageObj_GetBounds(obj, *box)
        rgba = [ctypes.c_uint() for _ in range(4)]
        raw.FPDFPageObj_GetFillColor(obj, *rgba)
        if kind == "path":
            how, line = ctypes.c_int(), ctypes.c_int()
            raw.FPDFPath_GetDrawMode(obj, how, line)
            if not how.value and not line.value:
                continue                                    # (a path that only clips: nothing is drawn)
            if raw.FPDFPath_CountSegments(obj) in (4, 5):
                kind = "rect"
        left, bottom, right, top = (v.value for v in box)
        if kind == "path" and line.value and not how.value and (seen := _pen(raw, obj)):
            kind, (left, bottom, right, top) = "rect", seen
            raw.FPDFPageObj_GetStrokeColor(obj, *rgba)
        out.append(Shape(kind, left, height - top, right, height - bottom, tuple(v.value for v in rgba), i))
    return out


def _pen(raw, obj) -> tuple[float, float, float, float] | None:
    """A level line drawn with a pen from one point to another is the same bar to the eye as a filled one: its ends, and the
    pen's width around it (left, bottom, right, top). (The bounds pdfium names for it are wider than its ink.)"""
    if raw.FPDFPath_CountSegments(obj) != 2 or raw.FPDFPageObj_GetDashCount(obj) > 0:
        return None
    wide, m, points = ctypes.c_float(), raw.FS_MATRIX(), []
    raw.FPDFPageObj_GetStrokeWidth(obj, wide)
    raw.FPDFPageObj_GetMatrix(obj, m)
    for n in range(2):
        x, y = ctypes.c_float(), ctypes.c_float()
        raw.FPDFPathSegment_GetPoint(raw.FPDFPath_GetPathSegment(obj, n), x, y)
        points.append((m.a * x.value + m.c * y.value + m.e, m.b * x.value + m.d * y.value + m.f))
    (x0, y0), (x1, y1) = sorted(points)
    half = wide.value * abs(m.d or 1.0) / 2
    return (x0, y0 - half, x1, y0 + half) if abs(y0 - y1) < 0.05 and half > 0 else None


def _links(raw, doc, page, height: float):
    out, other = [], 0
    for i in range(raw.FPDFPage_GetAnnotCount(page)):
        annot = raw.FPDFPage_GetAnnot(page, i)
        try:
            link = raw.FPDFAnnot_GetLink(annot) if raw.FPDFAnnot_GetSubtype(annot) == raw.FPDF_ANNOT_LINK else None
            if not link:
                other += 1
                continue
            action = raw.FPDFLink_GetAction(link)
            n = raw.FPDFAction_GetURIPath(doc, action, None, 0) if action else 0
            buf = ctypes.create_string_buffer(max(n, 1))
            if n:
                raw.FPDFAction_GetURIPath(doc, action, buf, n)
            r = raw.FS_RECTF()
            raw.FPDFAnnot_GetRect(annot, r)
            lo, hi = sorted((r.bottom, r.top))
            out.append((min(r.left, r.right), height - hi, max(r.left, r.right), height - lo,
                        buf.value.decode("utf-8", "replace")))
        finally:
            raw.FPDFPage_CloseAnnot(annot)
    return out, other


def look(data: bytes, picture: bool = True, number: int = 0) -> Sheet:
    import pypdfium2.raw as raw
    with opened(data) as pdf:
        page = pdf[number]
        width, height = page.get_size()
        textpage = page.get_textpage()
        glyphs = _glyphs(raw, textpage.raw, height)
        links, other = _links(raw, pdf.raw, page.raw, height)
        im = page.render(scale=SCALE, grayscale=True).to_pil().convert("L") if picture else None
        return Sheet(width, height, len(pdf), glyphs, _rows(glyphs), _shapes(raw, page.raw, height), links, other, im)


# ---- what the eye sees = what the text says ------------------------------------------------------------------------
@functools.lru_cache(maxsize=64)
def _face(family_: str, bold: bool, italic: bool, size: float):
    from PIL import ImageFont
    face = {(False, False): "Regular", (True, False): "Bold", (False, True): "Italic", (True, True): "BoldItalic"}
    return ImageFont.truetype(str(FONTS / f"{family_.capitalize()}-{face[(bold, italic)]}.ttf"), size,
                              layout_engine=ImageFont.Layout.BASIC)


JOINED = {v: k for k, v in LIGATURES.items()}


def joined(glyphs: list[Glyph]) -> list[tuple[str, list[Glyph]]]:
    """The signs as they were set: letters that share one place are one joined sign ("ff" in Carlito). -> [(what to draw, its letters)]
    (One that no font here can draw alone, like a joined "ti", is drawn letter by letter, and seen as a difference.)"""
    out: list[tuple[str, list[Glyph]]] = []
    for g in glyphs:
        if out and (g.x, g.y, g.font) == (out[-1][1][0].x, out[-1][1][0].y, out[-1][1][0].font):
            out[-1][1].append(g)
        else:
            out.append((g.ch, [g]))
    signs = [(JOINED.get("".join(g.ch for g in gs)) if len(gs) > 1 else gs[0].ch, gs) for _, gs in out]
    return [v for sign, gs in signs for v in ([(sign, gs)] if sign else [(g.ch, [g]) for g in gs])]


def redraw(sheet: Sheet):
    """The page drawn again from nothing but its text (sign, place, font, size) and its rectangles."""
    from PIL import Image, ImageDraw
    im = Image.new("L", sheet.picture.size, 255)
    d = ImageDraw.Draw(im)
    wide, high = sheet.scale
    for text, (g, *_) in joined(sheet.glyphs):
        if not has_face(g):
            continue
        fam = family(g.font)
        shade = round(0.299 * g.color[0] + 0.587 * g.color[1] + 0.114 * g.color[2])
        if g.ch == "•":
            _dot(im, g, g.x * wide, g.y * high, min(shade, 120))
            continue
        d.text((g.x * wide, g.y * high), text, fill=min(shade, 120), anchor="ls",
               font=_face(fam, g.bold, g.italic, round(g.size * SCALE, 2)))
    for s in sheet.shapes:
        if s.kind == "rect" and sum(s.color[:3]) < 600:
            left, top = s.x0 * wide, s.top * high
            d.rectangle((left, top, max(s.x1 * wide - 1, left), max(s.bottom * high - 1, top)), fill=0)
    return im


def _dot(im, g: Glyph, x: float, y: float, shade: int) -> None:
    """A round bullet, drawn four times as large and made small again: a font's hints move a dot by whole picture points."""
    from PIL import Image, ImageChops, ImageDraw
    size = round(g.size * SCALE)
    left, top = int(x), int(y) - size
    big = Image.new("L", (4 * size, 8 * size), 255)
    ImageDraw.Draw(big).text((4 * (x - left), 4 * (y - top)), g.ch, fill=shade, anchor="ls",
                             font=_face(family(g.font), g.bold, g.italic, round(4 * g.size * SCALE, 2)))
    im.paste(ImageChops.darker(big.reduce(4), im.crop((left, top, left + size, top + 2 * size))), (left, top))


def _bits(im, level: int) -> int:
    """The points darker than `level`, one bit each, row after row in one long number: a whole page is compared at once."""
    return int.from_bytes(im.point([1] * level + [0] * (256 - level), "1").tobytes(), "big")


def _grow(bits: int, row: int, n: int) -> int:
    """Every point made n points wider on all sides (the same as a MaxFilter of 2n + 1). row: the bits of a row."""
    for step in (1, row):
        wide = bits
        for k in range(step, n * step + 1, step):
            wide |= bits << k | bits >> k
        bits = wide
    return bits


def unseen(sheet: Sheet) -> list[Glyph]:
    """Signs of the text without any dark ink at their place: covered, white or invisible."""
    out = []
    for g in sheet.glyphs:
        box = tuple(int(v * k) for v, k in zip((g.x0, g.y - 0.78 * g.size, g.x1, g.y + 0.25 * g.size), 2 * sheet.scale))
        if box[2] <= box[0] or not g.painted or g.alpha < 128 or sheet.picture.crop(box).getextrema()[0] > 170:
            out.append(g)
    return out


STRAY, UNSEEN = "ink that is not the text", "text that is not to be seen"


def mismatch(sheet: Sheet, play: int = 2) -> list[tuple[float, float, str]]:
    """Places where the page and its redrawing differ by more than `play` picture points (a quarter of a PDF point): ink that no
    sign explains, or a sign without its ink. -> [(x, y in points, what)], the largest first."""
    from PIL import Image
    seen, drawn, out = sheet.picture, redraw(sheet), []
    row = (seen.width + 7) // 8 * 8
    dark = [_bits(im, 170) for im in (seen, drawn)]
    # the faintest mark counts as ink that must be explained; a sign must be there clearly, not faintly
    for a, b, what in ((_bits(seen, 244), _bits(drawn, 244), STRAY), (*dark, STRAY), (*dark[::-1], UNSEEN)):
        if rest := a & ~_grow(b, row, play):
            left = Image.frombytes("1", seen.size, rest.to_bytes(row // 8 * seen.height, "big")).convert("L")
            out += [(x / sheet.scale[0], y / sheet.scale[1], what, n) for x, y, n in _spots(left)]
    out.sort(key=lambda s: -s[3])
    return [s[:3] for s in out]


def _spots(im, least: int = 3) -> list[tuple[float, float, int]]:
    """The connected patches (roughly: by cells of 16 picture points) of a black-and-white picture."""
    box = im.getbbox()
    if not box:
        return []
    out = []
    for top in range(box[1], box[3], 16):
        band = im.crop((box[0], top, box[2], min(top + 16, box[3])))
        if not band.getbbox():
            continue
        for left in range(0, band.width, 16):
            cell = band.crop((left, 0, min(left + 16, band.width), band.height))
            n = cell.histogram()[255]
            if n >= least:
                out.append((box[0] + left + 8, top + 8, n))
    return out
