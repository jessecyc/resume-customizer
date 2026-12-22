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
    x0: float                      # its box
    x1: float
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


def family(font: str) -> str:
    """"ABCDEE+Calibri-Bold" -> "carlito" (the family as it is seen)."""
    name = re.sub(r"[^a-z]", "", re.split(r"[-,]", font.split("+")[-1].lower())[0])
    name = re.sub(r"(regular|bold|italic|mt|psmt|ps)+$", "", name) or name
    return TWINS.get(name, name)


def has_face(g: Glyph) -> bool:
    """Is its very font here (not only one with the same widths), so that it can be drawn again exactly?"""
    name = re.sub(r"[^a-z]", "", re.split(r"[-,]", g.font.split("+")[-1].lower())[0])
    return re.sub(r"(regular|bold|italic)+$", "", name) in EXACT


def same_text(text: str) -> str:
    """One spelling of the same words: single spaces, no ligature signs, no bidi marks."""
    text = "".join(LIGATURES.get(c, c) for c in unicodedata.normalize("NFC", text))
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


# ---- reading -------------------------------------------------------------------------------------------------------
def _floats(n: int):
    return [ctypes.c_double() for _ in range(n)]


def _glyphs(raw, textpage, height: float) -> list[Glyph]:
    out = []
    for i in range(raw.FPDFText_CountChars(textpage)):
        code = raw.FPDFText_GetUnicode(textpage, i)
        ch = chr(code) if code else "\ufffd"
        if raw.FPDFText_IsGenerated(textpage, i) == 1 or ch.isspace() or not ch.isprintable() and code < 32:
            continue                                        # (spaces are found from the distances, see _cell)
        ox, oy = _floats(2)
        raw.FPDFText_GetCharOrigin(textpage, i, ox, oy)
        box = raw.FS_RECTF()
        raw.FPDFText_GetLooseCharBox(textpage, i, box)
        flags = ctypes.c_int()
        n = raw.FPDFText_GetFontInfo(textpage, i, None, 0, flags)
        buf = ctypes.create_string_buffer(max(n, 1))
        raw.FPDFText_GetFontInfo(textpage, i, buf, n, flags)
        font = buf.value.decode("utf-8", "replace")
        rgba = [ctypes.c_uint() for _ in range(4)]
        raw.FPDFText_GetFillColor(textpage, i, *rgba)
        matrix = raw.FS_MATRIX()
        raw.FPDFText_GetMatrix(textpage, i, matrix)
        obj = raw.FPDFText_GetTextObject(textpage, i)
        mode = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0
        low = font.lower()
        size = raw.FPDFText_GetFontSize(textpage, i) * abs(matrix.d or 1.0)
        out.append(Glyph(
            ch=ch, x=ox.value, y=height - oy.value, x0=box.left, x1=box.right, size=round(size, 2), font=font,
            bold=bool(re.search(r"bold|black|heavy", low)), italic=bool(re.search(r"ital|obliq", low)),
            color=tuple(v.value for v in rgba[:3]), alpha=rgba[3].value, painted=mode in (0, 2),
            turned=abs(matrix.b) > 1e-3 or abs(matrix.c) > 0.35 or matrix.a <= 0 or matrix.d <= 0,
            guessed=raw.FPDFText_HasUnicodeMapError(textpage, i) == 1 or not code))
    return out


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
        out.append(Shape(kind, left, height - top, right, height - bottom, tuple(v.value for v in rgba), i))
    return out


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


def redraw(sheet: Sheet):
    """The page drawn again from nothing but its text (sign, place, font, size) and its rectangles."""
    from PIL import Image, ImageDraw
    im = Image.new("L", sheet.picture.size, 255)
    d = ImageDraw.Draw(im)
    for g in sheet.glyphs:
        if not has_face(g):
            continue
        fam = family(g.font)
        shade = round(0.299 * g.color[0] + 0.587 * g.color[1] + 0.114 * g.color[2])
        d.text((g.x * SCALE, g.y * SCALE), g.ch, fill=min(shade, 120), anchor="ls",
               font=_face(fam, g.bold, g.italic, round(g.size * SCALE, 2)))
    for s in sheet.shapes:
        if s.kind == "rect" and sum(s.color[:3]) < 600:
            d.rectangle((s.x0 * SCALE, s.top * SCALE, max(s.x1 * SCALE - 1, s.x0 * SCALE), max(s.bottom * SCALE - 1, s.top * SCALE)),
                        fill=0)
    return im


def _grow(im, n: int):
    """Every dark point made n points wider on all sides (the same as a MaxFilter of 2n + 1, six times faster)."""
    from PIL import ImageChops
    for dx, dy in ((1, 0), (0, 1)):
        wide = im
        for k in range(1, n + 1):
            for s in (k, -k):
                wide = ImageChops.lighter(wide, ImageChops.offset(im, dx * s, dy * s))
        im = wide
    return im


def unseen(sheet: Sheet) -> list[Glyph]:
    """Signs of the text without any dark ink at their place: covered, white or invisible."""
    out = []
    for g in sheet.glyphs:
        box = tuple(int(v * SCALE) for v in (g.x0, g.y - 0.78 * g.size, g.x1, g.y + 0.25 * g.size))
        if box[2] <= box[0] or not g.painted or g.alpha < 128 or sheet.picture.crop(box).getextrema()[0] > 170:
            out.append(g)
    return out


def mismatch(sheet: Sheet, play: int = 2) -> list[tuple[float, float, str]]:
    """Places where the page and its redrawing differ by more than `play` picture points (a quarter of a PDF point): ink that no
    sign explains, or a sign without its ink. -> [(x, y in points, what)], the largest first."""
    from PIL import ImageChops
    drawn = redraw(sheet)
    dark, any_ink = (lambda im: im.point(lambda v: 255 if v < 170 else 0)), (lambda im: im.point(lambda v: 255 if v < 244 else 0))
    out = []
    # the faintest mark counts as ink that must be explained; a sign must be there clearly, not faintly
    for a, b, what in ((any_ink(sheet.picture), any_ink(drawn), "ink that is not the text"),
                       (dark(sheet.picture), dark(drawn), "ink that is not the text"),
                       (dark(drawn), dark(sheet.picture), "text that is not to be seen")):
        rest = ImageChops.subtract(a, _grow(b, play))
        out += [(x / SCALE, y / SCALE, what, n) for x, y, n in _spots(rest)]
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
