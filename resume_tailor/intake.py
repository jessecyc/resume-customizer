"""Who is let into the storage. A tailored résumé is a copy, so a stored file that is read wrongly would be copied wrongly
for ever. Every file is therefore read twice, by two programs that share no code (reader.py and witness.py), and let in only
when both agree on every row — and when nothing on it could be understood in two ways. What is wrong is said in plain words,
with the place, so that you can correct the file.

    examine(resume) -> (what is wrong, was the picture proven to show exactly the text?)

A file whose fonts are not among the program's own cannot be drawn again; its picture is proven by the proofreader instead,
once for each file (engine._certified)."""
from __future__ import annotations

import collections
import re

from . import proof, witness
from .reader import Resume

KINDS = {"section": "title", "cont": "more"}
ACCENTS = set("\u00a8\u00b4\u0060\u02c6\u02dc\u00b8\u02da\u00af")      # an accent that stands alone: its letter lost it
FAMILIES = set(witness.TWINS[k] for k in ("calibri", "timesnewroman"))      # what a page can be drawn in (fonts/)
ROOM = 8.0                          # points: a word that would have fitted on the row above by so much was not wrapped there


def examine(resume: Resume) -> tuple[list[str], bool]:
    sheet = witness.look(resume.data)
    bad: list[str] = []
    if sheet.pages != 1:
        return [f"it has {sheet.pages} pages, and a résumé here has one"], False
    try:
        page = proof.paper(resume.path.name, sheet)
    except proof.NoPaper as e:
        return [str(e).removeprefix(f"{resume.path.name}: ")], False
    bad += _fonts(page)
    bad += _same_reading(resume, page)
    hidden = witness.unseen(sheet)
    if hidden:
        bad.append(f"it holds text nobody can see (“{''.join(g.ch for g in hidden)[:40]}”)")
    bad += _doubtful(page) + _links(page)
    drawn = all(witness.has_face(g) for g in sheet.glyphs)
    if drawn and not bad:
        bad += [f"{what} at {x:.0f} / {y:.0f} pt" for x, y, what in witness.mismatch(sheet)[:3]]
    return bad, drawn


def _fonts(page: proof.Paper) -> list[str]:
    """A page in another font could never be copied "in exactly the same format": said here, before an AI is paid."""
    used = collections.Counter(g.font for p in page.parts for c in (p.left, p.right) if c for g in c.glyphs)
    other = [f for f, n in used.most_common() if witness.family(f) not in FAMILIES]
    if sum(used[f] for f in other) <= 0.05 * used.total():             # (a single sign of another font)
        return []
    names = list(dict.fromkeys(re.sub(r"(PS|MT|PSMT)$", "", re.split(r"[-,]", f.split("+")[-1])[0]) for f in other))
    return [f"it is set in {' and '.join(names[:2])}: a page can only be made in Calibri and Times New Roman so far"]


def _same_reading(resume: Resume, page: proof.Paper) -> list[str]:
    def side(runs) -> tuple:
        return tuple((ch, r.bold, r.italic, r.uri) for r in runs for ch in r.text if not ch.isspace())
    mine = [(ln.kind, witness.same_text(ln.text), witness.same_text(ln.right_text), side(ln.left), side(ln.right))
            for ln in resume.lines]
    theirs = [(p.kind, p.left.text, p.right.text if p.right else "", proof.marks(p.left, page.links),
               proof.marks(p.right, page.links)) for p in page.parts]
    out = []
    if len(mine) != len(theirs):
        out.append(f"two readers find {len(mine)} and {len(theirs)} rows on it")
    for (k, a, b, ma, mb), (k2, a2, b2, ma2, mb2) in zip(mine, theirs):
        if (KINDS.get(k, k), a, b) != (k2, a2, b2):
            out.append(f"two readers differ on “{(a or a2)[:60]}”")
        elif (ma, mb) != (ma2, mb2):
            out.append(f"two readers see other bold, italics or links in “{a[:60]}”")
    return out[:3]


def _doubtful(page: proof.Paper) -> list[str]:
    """What both readers take for plain text although a person would read something else."""
    out, edge = [], max((p.right or p.left).x1 for p in page.parts)
    for i, p in enumerate(page.parts):
        for cell in (p.left, p.right):
            for a, g in zip([None, *cell.glyphs], cell.glyphs) if cell else ():
                if g.ch in ACCENTS:
                    out.append(f"an accent stands apart from its letter in “{cell.text[:50]}”")
                elif a and (g.size < 0.8 * a.size and g.ch.isalnum() or abs(g.y - a.y) > 0.8):
                    out.append(f"“{g.ch}” is raised or small in “{cell.text[:50]}” (a power or a footnote would be read as text)")
        text = p.left.text
        odd = [ch for ch in p.row.text.replace(" ", "") if not proof.plain_sign(ch) and ch != "|"]
        if odd:
            out.append(f"“{text[:50]}” holds a sign an ATS may not know (U+{ord(odd[0]):04X})")
        if p.kind in ("bullet", "more") and re.match(r"([-–—*o] )", text):
            out.append(f"“{text[:50]}” looks like a point under a point")
        if p.kind == "more":
            above, first = page.parts[i - 1].left, text.split(" ")[0]
            word = p.left.glyphs[:len(first)]
            if above.x1 + 0.25 * word[0].size + word[-1].x1 - word[0].x0 < edge - ROOM:
                out.append(f"“{text[:50]}” may be a point of its own that lost its bullet (it would have fitted on the row above)")
    return list(dict.fromkeys(out))[:3]


def _links(page: proof.Paper) -> list[str]:
    out = []
    for link in page.links:
        under = "".join(g.ch for g in page.sheet.glyphs if proof.address(g, [link]))
        if proof.leads_elsewhere(under, link[4]):
            out.append(f"the link under “{under[:50]}” leads to {link[4][:60]}")
    return out
