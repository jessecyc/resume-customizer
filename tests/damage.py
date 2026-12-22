"""Every way we could think of in which a résumé could be wrong, done to a good page on purpose — and the checks that have to
refuse it. DAMAGE: name -> (how it is done, the checks that must see it). Used by test_gate.py; `python tests/damage.py`
prints which checks refuse which page."""
from __future__ import annotations

import io
import os
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "tests")) if p not in sys.path]

from made_up import STYLE, WATER, analysis, b, write_resumes  # noqa: E402

from resume_tailor import checks, engine, proof, render  # noqa: E402
from resume_tailor.analyst import scores_of  # noqa: E402
from resume_tailor.planner import Picked, Plan, Planner  # noqa: E402
from resume_tailor.reader import Run  # noqa: E402

DAMAGE: dict = {}
PLAIN = render._font(Run("x"))                 # (the name of the plain font of the page)


class Good:
    """A page that passes everything."""

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="stored-"))
        write_resumes(self.folder)
        self.bank, style = engine.open_storage(self.folder)
        facts = analysis(self.bank, WATER)
        harbor = next(e for e in self.bank.entries if e.name.startswith("Harbor"))
        self.style = style.like("Resume_Design")
        self.plan = Planner(self.bank, self.style, scores_of(facts, self.bank, "")).plan(forced={harbor.lines[0].id})
        self.pdf, self.specs = engine.draw(self.bank, self.style, self.plan)
        self.stored = [proof.read(r.path.name, r.data) for r in self.bank.resumes]

    # ---- ways to damage it
    def draw(self, specs) -> bytes:
        return render._draw(specs, self.style, {"title": "Mara J. Ellison - Resume", "author": "Mara J. Ellison"})

    def copy(self) -> list:
        return [replace(s) for s in self.specs]

    def at(self, words: str) -> int:
        return next(k for k, s in enumerate(self.specs) if words in render.spec_text(s))

    def words(self, old: str, new: str) -> bytes:
        """The same page with other words in one place."""
        specs, i = self.copy(), self.at(old)
        swap = lambda runs: [replace(r, text=r.text.replace(old, new)) for r in runs]                   # noqa: E731
        specs[i] = replace(specs[i], left=swap(specs[i].left), right=swap(specs[i].right))
        return self.draw(specs)

    def runs(self, words: str, **kw) -> bytes:
        """One row with another size, colour, font, link …"""
        specs, i = self.copy(), self.at(words)
        specs[i] = replace(specs[i], left=[replace(r, **kw) for r in specs[i].left])
        return self.draw(specs)

    def moved(self, first: int, last: int, by: float) -> bytes:
        return self.draw([replace(s, y=s.y + (by if first <= k < last else 0)) for k, s in enumerate(self.specs)])

    def planned(self, change) -> bytes:
        """Another choice of lines and entries, drawn perfectly."""
        return engine.draw(self.bank, self.style, Plan(change(self.plan.sections), 0, set()))[0]

    def over(self, paint, under: bool = False) -> bytes:
        """Something painted on top of the page (or below it)."""
        from pypdf import PdfReader, PdfWriter
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(612, 792), initialFontName=PLAIN, initialFontSize=8)
        paint(c, lambda y: 792 - y)
        c.save()
        w = PdfWriter(clone_from=io.BytesIO(self.pdf))
        w.pages[0].merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0], over=not under)
        return self.saved(w)

    def inside(self, change) -> bytes:
        """Something changed inside the file."""
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=io.BytesIO(self.pdf))
        change(w)
        return self.saved(w)

    @staticmethod
    def saved(w) -> bytes:
        out = io.BytesIO()
        w.write(out)
        return out.getvalue()

    def y(self, words: str) -> float:
        return self.specs[self.at(words)].y

    def bullet(self, n: int = 3):
        return [s for s in self.specs if s.kind == "bullet"][n]


@lru_cache
def good() -> Good:
    return Good()


def refused(pdf: bytes) -> dict[str, str]:
    """The checks that refuse these bytes, with what they say."""
    g = good()
    got = checks.run_checks(pdf, g.specs, g.plan, g.bank, g.style) + proof.prove(pdf, g.stored)[0]
    return {c.id: c.detail for c in got if not c.ok}


def damage(*needed: str):
    def keep(fn):
        DAMAGE[fn.__name__.replace("_", " ")] = (fn, set(needed))
        return fn
    return keep


# ---- the words -----------------------------------------------------------------------------------------------------
WORDS = {
    "a figure": ("38%", "83%"), "a year": ("Dec. 2025", "Dec. 2026"), "a month": ("Sep. 2025", "Feb. 2025"),
    "a verb": ("Modelled", "Invented"), "a place": ("Portland, ME", "Portland, OR"), "a tool": ("MODFLOW,", "MODPATH,"),
    "a small word": ("two detention", "ten detention"), "a comma": ("basins, and", "basins and"), "a capital": ("SWMM", "Swmm"),
    "a double letter": ("replacement", "replacment"), "an employer": ("Harbor & Mills", "Harbour & Mills"),
    "a degree": ("Master of Engineering", "Master of Science"), "a grade": ("3.8/4.0", "3.9/4.0"),
    "a dash": (" – ", " - "), "a word twice": ("the lowest", "the the lowest"),
}
for _name, (_old, _new) in WORDS.items():
    DAMAGE[f"{_name} changed"] = ((lambda old, new: lambda g: g.words(old, new))(_old, _new), {"rows", "copied"})
DAMAGE["the name changed"] = (lambda g: g.words("Mara J.", "Mary J."), {"rows", "copied", "contact"})
DAMAGE["the phone number changed"] = (lambda g: g.words("0142", "0124"), {"rows", "copied", "contact"})
DAMAGE["the e-mail changed"] = (lambda g: g.words("mara@", "mora@"), {"rows", "copied", "contact"})


@damage("rows", "copied", "added")
def a_line_invented(g):
    last = g.specs[-1]
    return g.draw(g.copy() + [render.Spec("bullet", STYLE.dress("bullet", b("Won the national prize")), [], y=last.y + 12.8)])


@damage("rows", "copied")
def a_line_broken_off(g):
    specs = g.copy()
    k = next(i for i, s in enumerate(specs) if s.kind == "cont" and i > 20)
    return g.draw(specs[:k] + specs[k + 1:])


@damage("rows", "copied")
def bold_lost(g):
    return g.runs("GPA", bold=False)


@damage("rows", "copied")
def italics_added(g):
    return g.runs("SWMM", italic=True)


@damage("contact", "copied")
def a_link_lost(g):
    return g.runs("Groundwater Model", uri="")


@damage("rows", "copied")
def a_link_to_another_page(g):
    specs, i = g.copy(), g.at("Groundwater Model")
    specs[i] = replace(specs[i], left=[replace(r, uri="https://example.net/other" if r.uri else "") for r in specs[i].left])
    return g.draw(specs)


# ---- what belongs together -----------------------------------------------------------------------------------------
@damage("belongs", "copied")
def lines_of_two_jobs_exchanged(g):
    def change(sections):
        jobs = next(ps for t, ps in sections if t == "PROFESSIONAL EXPERIENCE")
        a, z = jobs[0], jobs[1]
        a2, z2 = Picked(a.entry, a.header, [*a.lines[:-1], z.lines[-1]]), Picked(z.entry, z.header, [*z.lines[:-1], a.lines[-1]])
        return [(t, [a2, z2, *ps[2:]] if ps is jobs else ps) for t, ps in sections]
    return g.planned(change)


@damage("complete", "copied")
def jobs_in_the_wrong_order(g):
    return g.planned(lambda s: [(t, [ps[1], ps[0], *ps[2:]] if t == "PROFESSIONAL EXPERIENCE" else ps) for t, ps in s])


@damage("complete", "copied")
def a_job_twice(g):
    return g.planned(lambda s: [(t, [ps[0], ps[0], *ps[2:]] if t == "PROFESSIONAL EXPERIENCE" else ps) for t, ps in s])


@damage("complete", "copied")
def a_school_missing(g):
    def change(sections):
        return [(t, ps[1:] if t == "EDUCATION" else ps) for t, ps in sections]
    specs = engine.specs_for(g.bank.person.name, g.bank.person.contact, [
        (t, [(p.header.header if p.header else None, "x", [(ln.id, ln.runs, ln.printed) for ln in p.lines]) for p in ps])
        for t, ps in change(g.plan.sections)], g.style)
    for s, old in zip(specs, g.specs):
        s.y = old.y
    return g.draw(specs)


@damage("complete", "copied")
def a_section_missing(g):
    specs = [s for s in g.copy()]
    a = g.at("SKILLS")
    z = g.at("PROFESSIONAL EXPERIENCE")
    return g.draw(specs[:a] + [replace(s, y=s.y - (specs[z].y - specs[a].y)) for s in specs[z:]])


# ---- the look ------------------------------------------------------------------------------------------------------
@damage("look", "fonts")
def letters_too_big(g):
    return g.runs("SWMM", size=10.6)


@damage("look")
def a_red_line(g):
    return g.runs("SWMM", color=(0.8, 0.0, 0.0))


@damage("look")
def a_grey_line(g):
    return g.runs("SWMM", color=(0.45, 0.45, 0.45))


@damage("hidden")
def a_white_line(g):
    return g.runs("SWMM", color=(1.0, 1.0, 1.0))


@damage("look")
def another_font(g):
    return g.runs("SWMM", serif=True)


@damage("columns", "edges")
def a_line_not_at_its_edge(g):
    specs, i = g.copy(), g.at("SWMM, sized")
    specs[i] = replace(specs[i], left=[replace(specs[i].left[0], text="  " + specs[i].left[0].text), *specs[i].left[1:]])
    return g.draw(specs)


@damage("columns")
def letters_pushed_apart(g):
    specs, i = g.copy(), g.at("GPA")
    specs[i] = replace(specs[i], track=0.4)
    return g.draw(specs)


@damage("signs")
def a_bullet_missing(g):
    s = g.bullet()
    return g.over(lambda c, y: (c.setFillColorRGB(1, 1, 1), c.rect(48, y(s.y) - 1, 10, 9, stroke=0, fill=1)))


@damage("signs")
def a_bullet_too_big(g):
    s = g.bullet()
    return g.over(lambda c, y: c.rect(50.5, y(s.y) + 1, 5.5, 5.5, stroke=0, fill=1))


@damage("signs")
def a_line_under_a_title_missing(g):
    s = g.specs[g.at("SKILLS")]
    return g.over(lambda c, y: (c.setFillColorRGB(1, 1, 1), c.rect(30, y(s.y + 8.2), 553, 3, stroke=0, fill=1)))


@damage("signs", "rules")
def a_second_line_under_a_title(g):
    s = g.specs[g.at("SKILLS")]
    return g.over(lambda c, y: c.rect(31, y(s.y + 9.6), 550, 0.72, stroke=0, fill=1))


@damage("signs")
def a_line_under_a_title_too_thick(g):
    s = g.specs[g.at("SKILLS")]
    return g.over(lambda c, y: c.rect(31, y(s.y + 7.6), 550, 1.6, stroke=0, fill=1))


# ---- distances and place -------------------------------------------------------------------------------------------
@damage("distances", "spacing")
def one_line_a_little_too_low(g):
    k = next(i for i, s in enumerate(g.specs) if s.kind == "bullet" and i > 25)
    return g.moved(k, k + 1, 0.8)


@damage("distances", "spacing", "middle", "centred")
def a_gap_in_the_middle(g):
    k = next(i for i, s in enumerate(g.specs) if s.kind == "heading" and i > 25)
    return g.moved(k, 999, 3.0)


@damage("middle", "centred")
def everything_too_low(g):
    return g.moved(0, 999, 2.0)


@damage("middle", "centred")
def everything_too_high(g):
    return g.moved(0, 999, -1.5)


@damage("distances", "spacing")
def two_lines_touching(g):
    k = next(i for i, s in enumerate(g.specs) if s.kind == "cont" and i > 25)
    return g.moved(k, k + 1, -5.0)


# ---- what is not to be seen, and what the picture says ---------------------------------------------------------------
@damage("hidden")
def invisible_words(g):
    def paint(c, y):
        t = c.beginText(100, y(20))
        t.setTextRenderMode(3)
        t.textOut("river engineer hydraulics expert senior")
        c.drawText(t)
    return g.over(paint)


@damage("hidden")
def tiny_white_words(g):
    def paint(c, y):
        c.setFillColorRGB(1, 1, 1)
        c.setFont(PLAIN, 1)
        c.drawString(100, y(785), "river engineer hydraulics expert senior")
    return g.over(paint)


@damage("picture")
def a_word_covered_in_white(g):
    y0 = g.y("SWMM, sized")
    return g.over(lambda c, y: (c.setFillColorRGB(1, 1, 1), c.rect(120, y(y0) - 2, 30, 10, stroke=0, fill=1)))


@damage("signs", "hidden")
def a_word_covered_in_black(g):
    y0 = g.y("SWMM, sized")
    return g.over(lambda c, y: c.rect(120, y(y0) - 2, 30, 10, stroke=0, fill=1))


@damage("signs", "hidden")
def a_word_struck_through(g):
    y0 = g.y("SWMM, sized")
    return g.over(lambda c, y: c.rect(120, y(y0) + 2.5, 60, 0.6, stroke=0, fill=1))


@damage("hidden", "embedded")
def a_picture_on_the_page(g):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    return g.over(lambda c, y: c.drawImage(ImageReader(Image.new("RGB", (4, 4), "white")), 300, y(786), 4, 4))


@damage("picture")
def one_sign_drawn_as_another(g):
    """The text says 8, the page shows 3: the file's table from signs to letters is changed, not the picture."""
    from pypdf.generic import DecodedStreamObject, NameObject

    def change(w):
        for font in w.pages[0]["/Resources"]["/Font"].values():
            f = font.get_object()
            data = f["/ToUnicode"].get_object().get_data()
            new = re.sub(rb"<0033>", b"<0038>", data)
            if new != data:
                s = DecodedStreamObject()
                s.set_data(new)
                f[NameObject("/ToUnicode")] = w._add_object(s)
    return g.inside(change)


@damage("hidden")
def a_script_inside(g):
    return g.inside(lambda w: w.add_js("app.alert('hello')"))


@damage("hidden")
def a_file_attached(g):
    return g.inside(lambda w: w.add_attachment("notes.txt", b"not for the employer"))


@damage("hidden")
def a_note_on_the_page(g):
    from pypdf.annotations import Text
    return g.inside(lambda w: w.add_annotation(0, Text(text="check this", rect=(500, 700, 520, 720))))


@damage("contact")
def a_link_on_empty_space(g):
    from pypdf.annotations import Link
    return g.inside(lambda w: w.add_annotation(0, Link(url="https://example.net", rect=(300, 5, 340, 15))))


@damage("hidden", "page")
def a_second_page(g):
    return g.inside(lambda w: w.add_blank_page(612, 792))


@damage("hidden")
def turned_by_a_quarter(g):
    return g.inside(lambda w: w.pages[0].rotate(90))


@damage("hidden")
def another_persons_name_in_the_file(g):
    return g.inside(lambda w: w.add_metadata({"/Author": "Somebody Else"}))


@damage("order")
def stored_in_another_order(g):
    """Looks the same; a reader of the bare text gets the middle of the page first."""
    return g.draw(g.copy()[5:] + g.copy()[:5])


@damage("rows", "copied")
def words_run_together(g):
    return g.words("SWMM, sized", "SWMM,sized")


# ---- all of them, several at the same time ---------------------------------------------------------------------------
def _one(name: str) -> tuple[str, dict[str, str]]:
    try:
        return name, refused(DAMAGE[name][0](good()))
    except Exception as e:
        return name, {"error": f"{type(e).__name__}: {e}"}


def everything(names=None) -> dict[str, dict[str, str]]:
    """name -> the checks that refuse the page, with what they say"""
    names = list(names or DAMAGE)
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        return dict(pool.map(_one, names))


if __name__ == "__main__":
    print("the good page:", refused(good().pdf) or "passes")
    for name, got in everything(sys.argv[1:]).items():
        needed = DAMAGE[name][1]
        print(f"{'ok ' if needed <= set(got) else 'NOT SEEN BY ' + str(needed - set(got))} {name}: {' '.join(got)}"
              + (f"  {got['error']}" if "error" in got else ""))
