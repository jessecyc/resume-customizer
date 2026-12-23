"""Who is let into the storage. A tailored résumé is a copy, so a stored file that is read wrongly would be copied wrongly
for ever. Every file is therefore read twice, by two programs that share no code (reader.py and witness.py), and let in only
when both agree on every row — and when nothing on it could be understood in two ways. What is wrong is said in plain words,
with the place, so that you can correct the file.

    examine(resume) -> (what is wrong, was the picture proven to show exactly the text?, what a page made like it will not
                        have)

A file whose fonts are not among the program's own cannot be drawn again; its picture is proven by the proofreader instead,
once for each file (engine.certified)."""
from __future__ import annotations

import collections
import re

from . import proof, witness
from .reader import Resume

KINDS = {"section": "title", "cont": "more"}
ACCENTS = set("\u00a8\u00b4\u0060\u02c6\u02dc\u00b8\u02da\u00af")      # an accent that stands alone: its letter lost it
FAMILIES = set(witness.TWINS[k] for k in ("calibri", "timesnewroman"))      # what a page can be drawn in (fonts/)
MANY = "it has {} pages, and a résumé here has one: use a version of it with one page"
PHOTO = "The photo or picture on it is left out: a page made here holds text only."
AGAIN = "save it as a PDF again from the program it was written in"
ROOM = 8.0                          # points: a word that would have fitted on the row above by so much was not wrapped there


def examine(resume: Resume) -> tuple[list[str], bool, list[str]]:
    sheet = witness.look(resume.data)
    bad: list[str] = []
    if sheet.pages != 1:
        return [MANY.format(sheet.pages)], False, []
    try:
        page = proof.paper(resume.path.name, sheet)
    except proof.NoPaper as e:
        return [f"{str(e).removeprefix(f'{resume.path.name}: ')}: {AGAIN}"], False, []
    bad += _fonts(page)
    bad += _same_reading(resume, page)
    hidden = witness.unseen(sheet)
    if hidden:
        bad.append(f"it holds text nobody can see (“{''.join(g.ch for g in hidden)[:40]}”): remove it")
    bad += _doubtful(page) + _links(page)
    wrong, notes = _drawings(page)
    bad += wrong
    odd = proof.uneven(page)
    if len(odd) == 1:                                        # (more of them: no page is made in its format, proof.no_copy)
        notes.append(f"“{odd[0][2][:45]}” stands {odd[0][0]:.0f} pt below the row above it, others of its kind {odd[0][1]:.0f}: on a page "
                     "made like it all stand alike.")
    drawn = all(witness.has_face(g) for g in sheet.glyphs)
    if drawn and not bad:                                    # (a photo is known: it is said, and left out)
        photos = [s for s in sheet.shapes if s.kind == "image"]
        said = {witness.UNSEEN: "a part of its text cannot be seen", witness.STRAY: "something is drawn on it that is not its text"}
        odd = [(x, y, what) for x, y, what in witness.mismatch(sheet)
               if not any(s.x0 - 1 <= x <= s.x1 + 1 and s.top - 1 <= y <= s.bottom + 1 for s in photos)]
        tied = [_tied(sheet, x, y) for x, y, _ in odd]
        bad += list(dict.fromkeys(t for t in tied if t)) or [
            f"{said[what]} (at {x:.0f} / {y:.0f} pt from its upper left corner): remove what is there" for x, y, what in odd][:3]
    return bad, drawn, notes


def _tied(sheet: witness.Sheet, x: float, y: float) -> str:
    """Is it two letters joined to one sign that stand at this place?"""
    for a, b in zip(sheet.glyphs, sheet.glyphs[1:]):
        if (a.x, a.y) == (b.x, b.y) and a.x0 - 4 <= x <= b.x1 + 4 and a.y - a.size - 2 <= y <= a.y + 4:
            return (f"letters are joined to one sign (“{a.ch}{b.ch}”): turn ligatures off in the program it was written in, and save it "
                    "as a PDF again")
    return ""


def _drawings(page: proof.Paper) -> tuple[list[str], list[str]]:
    """What is on it beside its text, the lines under its titles, its bullets and the lines under its links: a page made here has
    none of it. Said, never left out in silence. -> (what no copy can be made of, what is left out)"""
    bad, notes = [], []
    for s in page.sheet.shapes:
        if s.kind != "image" and (s.color[3] == 0 or sum(s.color[:3]) > 740 or proof._dot(s)):
            continue                                         # (white or invisible: some programs lay it under the whole page)
        on = [g for g in page.sheet.glyphs if s.x0 < (g.x0 + g.x1) / 2 < s.x1 and s.top < g.y - 0.3 * g.size < s.bottom]
        over = [g for g in page.sheet.glyphs if s.x0 < (g.x0 + g.x1) / 2 < s.x1 and 0 < s.top - g.y < proof.UNDER * g.size]
        if on:
            under = "picture" if s.kind == "image" else "coloured area"
            bad.append(f"“{''.join(g.ch for g in on)[:40]}” stands on a {under}: put the text on plain white paper")
        elif s.kind == "image":
            notes.append(PHOTO)
        elif proof._wide(s, page.sheet.width):
            if not any(p.kind == "title" and 0 < s.top - p.row.y < 12 for p in page.parts):
                notes.append("A line across it that is not under a section title is left out of a page made like it.")
        elif over and s.bottom - s.top < 1.6:
            if not all(proof.address(g, page.links) for g in over):
                notes.append(f"“{''.join(g.ch for g in over)[:40]}” is underlined on it: a page made here underlines links only.")
        else:
            notes.append("A drawing on it is left out: a page made here holds text only.")
    return bad, list(dict.fromkeys(notes))


def _fonts(page: proof.Paper) -> list[str]:
    """A page in another font could never be copied "in exactly the same format": said here, before an AI is paid."""
    used = collections.Counter(g.font for p in page.parts for c in (p.left, p.right) if c for g in c.glyphs)
    other = [f for f, n in used.most_common() if witness.family(f) not in FAMILIES]
    if sum(used[f] for f in other) <= 0.05 * used.total():             # (a single sign of another font)
        return []
    names = list(dict.fromkeys(re.sub(r"(PS|MT|PSMT)$", "", re.split(r"[-,]", f.split("+")[-1])[0]) for f in other))
    return [f"it is set in {' and '.join(names[:2])}: a page can only be made in Calibri and Times New Roman so far; change its "
            "font and save it as a PDF again"]


def _same_reading(resume: Resume, page: proof.Paper) -> list[str]:
    def side(runs) -> tuple:
        return tuple((ch, r.bold, r.italic, r.uri) for r in runs for ch in r.text if not ch.isspace())
    mine = [(ln.kind, witness.same_text(ln.text), witness.same_text(ln.right_text), side(ln.left), side(ln.right))
            for ln in resume.lines]
    theirs = [(p.kind, p.left.text, p.right.text if p.right else "", proof.marks(p.left, page.links),
               proof.marks(p.right, page.links)) for p in page.parts]
    out = []
    if len(mine) != len(theirs):
        out.append(f"two readers find {len(mine)} and {len(theirs)} rows on it: {AGAIN}")
    for (k, a, b, ma, mb), (k2, a2, b2, ma2, mb2) in zip(mine, theirs):
        if (KINDS.get(k, k), a, b) != (k2, a2, b2):
            out.append(f"two readers differ on “{(a or a2)[:60]}”: {AGAIN}")
        elif (ma, mb) != (ma2, mb2):
            out.append(f"two readers see other bold, italics or links in “{a[:60]}”: {AGAIN}")
    return out[:3]


def _doubtful(page: proof.Paper) -> list[str]:
    """What both readers take for plain text although a person would read something else."""
    # (bullets with an indent at the right wrap at an edge of their own; the page can only be no copy of it: proof.no_copy)
    out, edge = [], proof.indented(page) or max((p.right or p.left).x1 for p in page.parts)
    capital = all(b.left.text[:1].upper() == b.left.text[:1] for b in page.parts if b.kind == "bullet")
    for p in page.parts:
        for cell in (p.left, p.right):
            for a, g in zip([None, *cell.glyphs], cell.glyphs) if cell else ():
                if g.ch in ACCENTS:
                    out.append(f"an accent stands apart from its letter in “{cell.text[:50]}”: type that word again")
                elif a and (g.size < 0.8 * a.size and g.ch.isalnum() and not (g.ch.isupper() and a.ch.isupper())
                            or abs(g.y - a.y) > 0.8):        # (small capitals are read as capitals)
                    out.append(f"“{g.ch}” is raised or small in “{cell.text[:50]}”: write it in normal size (a power or a "
                               "footnote would be read as text)")
        text = p.left.text
        odd = [ch for ch in p.row.text.replace(" ", "") if not proof.plain_sign(ch) and ch != "|"]
        if odd:
            out.append(f"“{text[:50]}” holds a sign that programs which read applications may not know ({odd[0]}): write it in "
                       "Latin letters or leave it out")
        if p.kind in ("bullet", "more") and re.match(r"([-–—*o] )", text):
            out.append(f"“{text[:50]}” looks like a point under a point: use one level of bullet points")
        if p.kind == "more":
            if proof._fitted(page, p, edge) > ROOM and not (capital and text[:1].islower()):   # (such a row goes on: no point)
                out.append(f"“{text[:50]}” may be a point of its own that lost its bullet (it would have fitted on the row "
                           "above): give it its bullet, or join the two rows")
    for word in [w for b in page.blocks for it in b.items for w in it.torn]:
        out.append(f"“{word}” goes on in the next row after its hyphen, and nobody can tell whether the hyphen belongs to it or only "
                   "broke the word there: let it stand whole on one row")
    return list(dict.fromkeys(out))[:3]


def _links(page: proof.Paper) -> list[str]:
    out = []
    for link in page.links:
        under = "".join(g.ch for g in page.sheet.glyphs if proof.address(g, [link]))
        if proof.leads_elsewhere(under, link[4]):
            out.append(f"the link under “{under[:50]}” leads to {link[4][:60]}: correct the link")
    return out
