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
from ordinary import JOBS, MAIL, PROJECTS, SCHOOL, SUMMARY, write  # noqa: E402

from resume_tailor import checks, engine, proof, render  # noqa: E402
from resume_tailor.analyst import scores_of  # noqa: E402
from resume_tailor.planner import Picked, Plan, Planner, Scores  # noqa: E402
from resume_tailor.reader import Run, plain  # noqa: E402

DAMAGE: dict = {}
PLAIN = render._font(Run("x"))                 # (the name of the plain font of the page)
_ALL = [("line", "", True)]                    # (Style.lined: every link is underlined)


class Good:
    """A page that passes everything. files: the habits of ordinary résumés (ordinary.py), one of whose formats it then has."""

    def __init__(self, *files: dict):
        self.folder = Path(tempfile.mkdtemp(prefix="stored-"))
        if files:
            for n, habits in enumerate(files, 1):
                write(self.folder, f"Resume_{n}.pdf", **habits)
            self.bank, style = engine.open_storage(self.folder)
            self.plan, self.style = engine.choose(self.bank, style, Scores(dict.fromkeys(self.bank.line_ids, 50), {}, {}))
        else:
            write_resumes(self.folder)
            self.bank, style = engine.open_storage(self.folder)
            facts = analysis(self.bank, WATER)
            harbor = next(e for e in self.bank.entries if e.name.startswith("Harbor"))
            self.style = style.like("Resume_Design")
            self.plan = Planner(self.bank, self.style, scores_of(facts, self.bank, "")).plan(forced={harbor.lines[0].id})
        self.pdf, self.specs = engine.draw(self.bank, self.style, self.plan)
        self.stored = [proof.read(r.path.name, r.data) for r in self.bank.resumes]

    # ---- ways to damage it
    def draw(self, specs, **style) -> bytes:
        """style: what is drawn in another way than the format says"""
        who = plain(self.bank.person.name)
        return render._draw(specs, replace(self.style, **style), {"title": f"{who} - Resume", "author": who})

    def but(self, k: int, **style) -> bytes:
        """The same page with one row drawn in another way than the rest."""
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter(clone_from=io.BytesIO(self.draw(self.specs[:k] + self.specs[k + 1:])))
        w.pages[0].merge_page(PdfReader(io.BytesIO(self.draw(self.specs[k:k + 1], **style))).pages[0])
        return self.saved(w)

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

    def link(self, words: str, uri: str) -> bytes:
        """The link in this row leads elsewhere (uri "": nowhere), and looks as before."""
        specs, i = self.copy(), self.at(words)
        specs[i] = replace(specs[i], left=[replace(r, uri=uri and r.uri and uri) for r in specs[i].left])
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
        buf, w = io.BytesIO(), PdfWriter(clone_from=io.BytesIO(self.pdf))
        size = [float(v) for v in w.pages[0].mediabox[2:]]
        c = canvas.Canvas(buf, pagesize=size, initialFontName=PLAIN, initialFontSize=8)
        paint(c, lambda y: size[1] - y)
        c.save()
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
def good(form: str = "") -> Good:
    return Good(*FILES[form] if form in FILES else [FORMATS[form]]) if form else Good()


def refused(pdf: bytes, g: Good | None = None) -> dict[str, str]:
    """The checks that refuse these bytes, with what they say."""
    g = g or good()
    got = checks.run_checks(pdf, g.specs, g.plan, g.bank, g.style) + proof.prove(pdf, g.stored, g.style.model)[0]
    return {c.id: c.detail for c in got if not c.ok}


def damage(*needed: str):
    def keep(fn):
        DAMAGE[fn.__name__.replace("_", " ")] = (fn, set(needed))
        return fn
    return keep


# ---- the words -----------------------------------------------------------------------------------------------------
WORDS = {
    "a figure": ("38%", "83%"), "a year": ("Feb. 2026", "Feb. 2027"), "a month": ("Oct. 2025", "Dec. 2025"),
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
@damage("signs")
def small_blocks_beside_the_text(g):
    def paint(c, y):
        c.setFillColorRGB(0.8, 0.1, 0.1)
        for k, words in enumerate(("Harbor", "Tel:", "Portfolio")):
            c.rect(560 - 12 * k, y(g.y(words)), 5, 5, stroke=0, fill=1)
    return g.over(paint)


@damage("signs")
def a_short_bar_on_the_empty_foot(g):
    return g.over(lambda c, y: c.rect(300, y(max(s.y for s in g.specs) + 14), 1, 6.9, stroke=0, fill=1))


@damage("signs")
def a_line_under_words_that_are_no_link(g):
    return g.over(lambda c, y: c.rect(33, y(g.y("Harbor") + 1.8), 90, 0.6, stroke=0, fill=1))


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


# ---- the formats of ordinary résumés, each with damages of its own ------------------------------------------------------
FORMATS = {
    "slanted dates": dict(slanted=True),
    "Times": dict(family="Tinos", paper=(595.2, 841.8)),
    "dates beside the employer": dict(rows="one", dates="Summer 2025", linked=True),
    "months of one year, another country's number": dict(dates="Jun – Aug 2025", contact=("London", "020 7946 0018", MAIL)),
    "lines drawn with a pen": dict(rule="stroke", colour=(0.1, 0.25, 0.5)),
    "no lines, no number": dict(rule="", contact=("Boise, ID", MAIL)),
    "a large round bullet": dict(bullet=("•", "Tinos", 13.0, 0.7)),
    "titles in words, at the left": dict(titles="words", beside=True, summary=SUMMARY, skills="line"),
    "titles in words, in the middle": dict(titles="words", middle=True, skills="labels", rule="stroke"),
    "the role in bold too": dict(rows="bold"),
}


def _of_format(form: str) -> dict:
    """damage -> (how it is done, the checks that must see it), for a page of this format"""
    h, last = FORMATS[form], lambda g: g.at("Tamarack Coffee")

    def bullets(k, change):                                  # (k: x, size, rise or font of the "•")
        return lambda g: g.draw(g.specs, marker=tuple(change(v) if i == k else v for i, v in enumerate(g.style.marker)))

    def lines(k, by):                                        # (k: x0, x1, distance or height of the lines under the titles)
        return lambda g: g.draw(g.specs, rule=tuple(v + by * (i == k) for i, v in enumerate(g.style.rule)))
    def beside(g):                                           # one date a little to the left
        specs, i = g.copy(), next(k for k, s in enumerate(g.specs) if s.right and k > 6)
        *most, last_ = specs[i].right
        specs[i] = replace(specs[i], right=[*most, replace(last_, text=last_.text + "  ")])
        return g.draw(specs)

    def rings(g):                                            # a hole in every bullet
        page = proof.read("the page", g.pdf)
        rows = zip([p for p in page.parts if p.kind == "bullet"], proof._signs(page)["bullet"])
        return g.over(lambda c, y: [c.setFillColorRGB(1, 1, 1)] + [
            c.circle(x + wide / 2, y(p.row.y) + (low + high) / 2, 0.3 * wide, stroke=0, fill=1)
            for p, ((x, wide, low, high, _), _) in rows])

    def first(g, kind):
        return next(k for k, s in enumerate(g.specs) if s.kind == kind)

    def stretched(g):                                        # one row to the right edge, as in justified text
        wide = {k: render.width(s.left) for k, s in enumerate(g.specs) if s.kind == "bullet"}
        specs, k = g.copy(), max(wide, key=wide.get)
        room = g.style.right - g.style.text_x - wide[k]
        specs[k] = replace(specs[k], track=room / (len(plain(specs[k].left)) - 1))
        return g.draw(specs)

    def role_above(g):
        specs, k = g.copy(), last(g)
        specs[k] = replace(specs[k], left=[*specs[k].left, Run("          ", size=10.5), *specs[k + 1].left], right=specs[k + 1].right)
        return g.draw(specs[:k + 1] + specs[k + 2:])

    def roles_exchanged(g):
        specs, a, z = g.copy(), first(g, "bullet"), last(g) + 1
        a = next(k for k, s in enumerate(specs) if k > a and s.kind in ("second", "detail"))
        specs[a], specs[z] = replace(specs[z], y=specs[a].y), replace(specs[a], y=specs[z].y)
        return g.draw(specs)

    def doubled(g):
        x0, x1, down, thick = g.style.rule
        return g.over(lambda c, y: c.rect(x0, y(g.specs[first(g, "section")].y + down + 2.4), x1 - x0, thick, stroke=0, fill=1))

    def title(**kw):
        def change(g):
            specs, i = g.copy(), next(k for k, s in enumerate(g.specs) if s.kind == "section")
            specs[i] = replace(specs[i], left=[replace(r, **{k: v(r) if callable(v) else v for k, v in kw.items()})
                                               for r in specs[i].left])
            return g.draw(specs)
        return change
    out = {
        "a date changed": (lambda g: g.words("2024", "2023"), {"rows", "copied"}),
        "a space lost": (lambda g: g.words("Boise, ID" if h.get("rows") != "one" else "Clerk, S",
                                           "Boise,ID" if h.get("rows") != "one" else "Clerk,S"), {"rows", "order"}),
        "a space lost in italics": (lambda g: g.words("of Business", "ofBusiness"), {"rows", "order"}),
        "a date moved": (beside, {"columns", "edges"}),
        "all bullets moved": (bullets(1, lambda x: x + 0.6), {"signs"}),
        "bullets too small": (bullets(2, lambda size: 0.8 * size), {"signs"}),
        "bullets tiny": (bullets(2, lambda size: 3.0), {"signs"}),
        "bullets too high": (bullets(3, lambda rise: rise + 0.6), {"signs"}),
        "bullets as rings": (rings, {"signs"}),
        "bullets of the other font": (bullets(4, lambda serif: not serif), {"signs"}),
        "a title moved": (title(text=lambda r: r.text + "  " if h.get("middle") else "  " + r.text), {"columns", "edges"}),
        "a title in green": (title(color=(0.0, 0.5, 0.2)), {"look"}),
        "all of it lower": (lambda g: g.moved(0, 999, 1.0), {"middle", "centred"}),
        "an entry lower": (lambda g: g.moved(last(g), 999, 0.8), {"distances", "spacing"}),
        "one bullet at another indent": (lambda g: g.but(first(g, "bullet"), text_x=g.style.text_x + 4, marker=(
            g.style.marker[0], g.style.marker[1] + 4, *g.style.marker[2:])), {"signs", "columns", "edges"}),
        "the contact details larger": (lambda g: g.draw([replace(s, left=[replace(r, size=r.size + 1) for r in s.left])
                                                         if s.kind == "contact" else s for s in g.specs]), {"look", "fonts"}),
        "one row stretched": (stretched, {"columns", "edges"}),
    }
    if h.get("rows") != "one":
        out["a role beside its employer"] = role_above, {"rows", "columns", "copied"}
        out["the role and dates of another job"] = roles_exchanged, {"rows", "copied"}
    if h.get("rule", "filled"):
        out["the line under one title missing"] = lambda g: g.but(first(g, "section"), rule=None), {"rows", "rules"}
        out["the line under one title doubled"] = doubled, {"signs", "rules"}
        out["the lines missing"] = lambda g: g.draw(g.specs, rule=None), {"signs", "rules"}
        out["the lines too low"] = lines(2, 0.6), {"signs"}
        out["the lines too thick"] = lines(3, 0.6), {"signs"}
        out["the lines too long"] = lines(1, 3), {"signs"}
        out["the lines in red"] = lambda g: g.draw(g.specs, ink={**g.style.ink, "rule": (0.8, 0.0, 0.0)}), {"signs"}
    else:
        out["lines nobody has"] = lambda g: g.draw(g.specs, rule=(50.0, 562.0, 3.0, 0.5)), {"signs", "rules"}
    if h.get("titles") == "words":
        out["a title in capitals"] = title(text=lambda r: r.text.upper()), {"rows", "copied"}
    if h.get("summary"):
        def broken_elsewhere(g):
            specs, i = g.copy(), next(k for k, s in enumerate(g.specs) if s.kind == "text")
            a, b_ = plain(specs[i].left).rsplit(" ", 1)
            specs[i] = replace(specs[i], left=[replace(specs[i].left[0], text=a)])
            specs[i + 1] = replace(specs[i + 1], left=[replace(specs[i + 1].left[0], text=f"{b_} {plain(specs[i + 1].left)}")])
            return g.draw(specs)
        out["a paragraph broken elsewhere"] = broken_elsewhere, {"rows", "copied"}
        out["a row of a paragraph missing"] = lambda g: g.draw([s for k, s in enumerate(g.specs) if k != next(
            i for i, s in enumerate(g.specs) if s.kind == "text")]), {"rows", "copied"}
    if h.get("contact"):
        out["a number nobody has"] = (lambda g: g.words(h["contact"][-1], f"(555) 014-2276 | {h['contact'][-1]}"),
                                      {"rows", "copied", "contact"})
    if h.get("linked"):
        out["a link underlined"] = lambda g: g.draw(g.specs, lined=_ALL, underline=(1.16, 0.6)), {"signs"}
    return out


for _form in FORMATS:
    for _name, _how in _of_format(_form).items():
        DAMAGE[f"{_form}: {_name}"] = _how


# ---- one job, two files -------------------------------------------------------------------------------------------------
_ONE = JOBS[0]                       # ("Juniper Bakery Group", …, "Marketing Assistant", its dates, its lines)
_POSTS, _CLUB = "Leadership and Activities", ("Student Investment Club", "Boise, ID", "Treasurer", "Sep 2024 – May 2025", [
    "Kept the books of a fund of $12,000 without a mistake"])
_BLUE = dict(links=(0.02, 0.39, 0.76), contact=("Boise, ID", "(555) 014-2276", f"‹{MAIL}›"))
_DEGREE = SCHOOL[2].partition(",")[0]
_BEFORE = ("Treasure Valley Community College", "Ontario, OR", "Associate of Arts in Business", "May 2025", [
    "Dean's List in four terms, member of the student council"])


def _guide(at: str) -> tuple:
    return *JOBS[1][:4], [f"Answered 60 questions a day with the ‹guide=>https://example.org/{at}› for new clerks", JOBS[1][4][1]]


FILES = {
    "a job in one row and in two": [dict(), dict(rows="one")],
    "a job under a shorter name": [dict(), dict(jobs=[("Juniper Bakery", _ONE[1], "Intern", *_ONE[3:]), *JOBS[1:]])],
    "a job with other dates": [dict(), dict(jobs=[(*_ONE[:3], "Jun 2025 – Dec 2025", _ONE[4]), *JOBS[1:]])],
    "a bullet that is a row elsewhere": [dict(), dict(skills="labels")],
    "an employer in two spellings": [dict(), dict(jobs=[("Juniper Bakeries of Boise", _ONE[1], "Intern", "Jun 2025 – Present", [
        "Baked 80 loaves of bread before six each morning", *_ONE[4][1:]]), *JOBS[1:]])],
    "a project without dates under two titles": [dict(rows="one", projects=[(t, "", "", "", [x])]) for t, x in (
        ("Seed Counter from a Phone Picture", "Counted the seeds of 60 pictures"), ("Counting Seeds by Phone", "Showed it to two classes"))],
    "two roles in the same months": [dict(), dict(jobs=[(*_ONE[:2], "Counter Clerk", _ONE[3], [
        "Sold bread to 90 guests a day", "Closed the register each evening"]), *JOBS[1:]])],
    "a GPA in the heading and in a line": [dict(), dict(degree="Bachelor of Business Administration in Marketing", studies=[
        "GPA: 3.9/4.0; Dean's List in three terms", *SCHOOL[4]])],
    "a line under two jobs": [dict(), dict(jobs=[(*_ONE[:4], _ONE[4][:2]), JOBS[1], (*JOBS[2][:4], [
        *JOBS[2][4][:2], f"{_ONE[4][2]} and three soups"])])],
    "an office in a heading and in a line": [dict(jobs=[*JOBS[:2], _CLUB], more={_POSTS: ["Sang in the choir of the city for two winters"]}),
                                             dict(more={_POSTS: ["Treasurer of the Student Investment Club for two terms"]})],
    "a prize under two titles": [dict(more={"Honors and Awards": ["Won the first prize of 40 teams at the regional chess cup"]}), dict(
        studies=["First prize at the regional chess cup, 40 teams", *SCHOOL[4]])],
    "a minor in the heading and in a line": [dict(degree=f"{SCHOOL[2]}, Minor in Statistics"), dict(
        studies=["Minor in Statistics; two scholarships of the state", *SCHOOL[4]])],
    "two jobs in the very same months": [dict(), dict(jobs=[("Lakeside Pool", _ONE[1], "Swim Instructor", _ONE[3], [
        "Taught 60 children to swim in groups of six"]), *JOBS[1:]])],
    # (the page follows the first one)
    "names in capitals, dates in figures": [dict(), dict(loud=True), dict(dating="06/2025 – 08/2025"), dict(dating="June 2025 – August 2025")],
    "a file with other colours": [dict(**_BLUE, lined=True, jobs=[_ONE, _guide("old"), JOBS[2]]), *(dict(
        **_BLUE, colour=_BLUE["links"], tints={"dots": _BLUE["links"]}, jobs=[*some, _guide("new"), JOBS[2]]) for some in ([_ONE], []))],
    "two links behind a name": [dict(**_BLUE, projects=[(f"{PROJECTS[0][0]} | ‹Code=>https://example.org/code› | ‹Demo=>https://demo.example.net›",
                                                         *PROJECTS[0][1:]), PROJECTS[1]]), dict(**_BLUE, jobs=JOBS[1:], projects=PROJECTS[1:])],
    "two schools, the grade in brackets": [dict(degree=f"{_DEGREE} (GPA {grade})", studies=[learned], before=_BEFORE, jobs=JOBS[n:]) for n, (
        grade, learned) in enumerate((("3.6", SCHOOL[4][0]), ("3.7", "Coursework: Market Research, Econometrics, Data Visualization")))],
    "a newer degree in one file": [dict(degree="Mathematics (M.Sc.)", end="May 2027", studies=["Coursework: Stochastic Processes, Optimization"], before=(
        SCHOOL[0], "Boise, ID", "Mathematics (B.Sc.)", "May 2025", ["Thesis on queues at the bakery counters of Boise"])), dict(
            degree="Mathematics (B.Sc.)", end="May 2025", studies=["Thesis on queues at the bakery counters of Boise"], jobs=JOBS[1:])],
    "two files with habits of their own": [dict(), dict(name="PRIYA N. CASTELLANO", rows="one", called_so={"Projects": "Research"}, order=(
        "Education", "Projects", "Experience", "Skills"))],
}


def _both(name: str):
    """What only one of may stand on a page: the entry of this name as each file has it, one under the other."""
    def change(g):
        def both(sections):
            out = []
            for t, ps in sections:
                k = next((k for k, p in enumerate(ps) if name in " ".join([p.entry.name, *(ln.text for ln in p.lines)])), None)
                if k is not None:
                    p, more = ps[k], ps[k].lines[1:] if ps[k].header else []         # (no line twice: only the job)
                    ways = [Picked(e, h, more) for e in g.bank.entries for h in e.headers
                            if name in h.header.text and h is not p.header]
                    ps = [*ps[:k], replace(p, lines=p.lines[:1]) if more else p, ways[0], *ps[k + 1:]]
                out.append((t, ps))
            return out
        return g.planned(both)
    return change


DAMAGE["a job in one row and in two: it stands there in both ways"] = _both("Juniper Bakery"), {"complete", "copied"}
DAMAGE["a job under a shorter name: it stands there under both"] = _both("Juniper Bakery"), {"complete", "copied"}
DAMAGE["a job with other dates: it stands there with both"] = _both("Juniper Bakery"), {"complete", "copied"}
DAMAGE["a bullet that is a row elsewhere: it stands there as both"] = _both("Languages"), {"complete", "copied"}
DAMAGE["an employer in two spellings: it stands there in both"] = _both("Juniper Baker"), {"complete", "copied"}
DAMAGE["a project without dates under two titles: it stands there under both"] = _both("Phone"), {"complete", "copied"}


DAMAGE["a file with other colours: the links have no lines, as there"] = lambda g: g.draw(g.specs, lined=[]), {"signs"}
DAMAGE["a file with other colours: one link has no line"] = lambda g: g.but(g.at("guide"), lined=[]), {"signs"}
DAMAGE["a file with other colours: the lines under the titles are as blue as there"] = lambda g: g.draw(
    g.specs, ink={**g.style.ink, "rule": _BLUE["links"]}), {"signs"}
DAMAGE["a file with other colours: the bullets are as blue as there"] = lambda g: g.draw(
    g.specs, dyed=False, ink={**g.style.ink, "bullet": _BLUE["links"]}), {"signs"}
DAMAGE["a file with other colours: one bullet is as blue as there"] = lambda g: g.but(
    g.at("guide"), dyed=False, ink={**g.style.ink, "bullet": _BLUE["links"]}), {"signs"}
DAMAGE["a file with other colours: a link is black like its line"] = lambda g: g.runs("guide", color=(0, 0, 0)), {"look"}
DAMAGE["a file with other colours: a link leads to the older page"] = lambda g: g.link("guide", "https://example.org/old"), {"contact", "copied"}
DAMAGE["a file with other colours: a link in a line leads nowhere"] = lambda g: g.link("guide", ""), {"contact", "copied"}
DAMAGE["a file with other colours: the e-mail address leads nowhere"] = lambda g: g.link(MAIL, ""), {"contact", "copied"}


def _under_both(words: str):
    """Each entry that has a line with these words in a file, with that line."""
    def change(g):
        def its(p: Picked) -> list:
            return [*(ln for ln in p.lines if words not in ln.text), *(ln for ln in p.entry.lines if words in ln.text)]
        return g.planned(lambda sections: [(t, [replace(p, lines=its(p)) for p in ps]) for t, ps in sections])
    return change


def _also(*words: str):
    """What only one of may stand on a page, under two titles: every heading and every line that has one of these words."""
    def its(p: Picked) -> Picked:
        return replace(p, header=next((h for h in p.entry.headers if any(w in h.header.text for w in words)), p.header), lines=[
            *p.lines, *(ln for ln in p.entry.lines if ln not in p.lines and any(w in ln.text for w in words))])

    def change(g):
        there = {p.entry.id for _, ps in g.plan.sections for p in ps}
        more = [Picked(e, h, e.lines) for e in g.bank.entries if e.id not in there for h in e.headers
                if any(w in h.header.text for w in words)]

        def with_more(ps: list[Picked]) -> list[Picked]:
            here = [m for m in more if m.entry.kind == ps[0].entry.kind]
            return sorted([*ps, *here], key=lambda p: p.entry.dates[::-1], reverse=True) if here else ps              # (newest first)
        return g.planned(lambda sections: [(t, [its(p) for p in with_more(ps)]) for t, ps in sections])
    return change


def _as_in(file: str, name: str):
    """One heading as another file writes it."""
    def its(p: Picked) -> Picked:
        return replace(p, header=next(h for h in p.entry.headers if file in h.sources)) if p.entry.name == name else p
    return lambda g: g.planned(lambda sections: [(t, [its(p) for p in ps]) for t, ps in sections])


def _unlinked(words: str):
    """One link of a heading leads nowhere, and looks as before."""
    def change(g):
        specs, i = g.copy(), g.at(words)
        specs[i] = replace(specs[i], left=[replace(r, uri="" if words in r.text else r.uri) for r in specs[i].left])
        return g.draw(specs)
    return change


DAMAGE["two links behind a name: the first one leads nowhere"] = _unlinked("Code"), {"contact", "copied"}
DAMAGE["two links behind a name: the second one leads nowhere"] = _unlinked("Demo"), {"contact", "copied"}
def _merged_schools(g) -> bytes:
    """The heading of the newer degree with the lines of the older one."""
    def change(sections):
        return [(t, [replace(ps[0], lines=ps[1].lines), *ps[2:]] if t == "EDUCATION" else ps) for t, ps in sections]
    return g.planned(change)


DAMAGE["two schools, the grade in brackets: the university is missing"] = lambda g: g.planned(lambda sections: [
    (t, [p for p in ps if SCHOOL[0] not in p.header.header.text] if t == "EDUCATION" else ps) for t, ps in sections]), {"complete"}
DAMAGE["a newer degree in one file: it is missing"] = lambda g: g.planned(lambda sections: [
    (t, [p for p in ps if "M.Sc." not in p.header.header.text] if t == "EDUCATION" else ps) for t, ps in sections]), {"complete"}
DAMAGE["a newer degree in one file: the thesis of the older one under it"] = _merged_schools, {"belongs", "copied"}
DAMAGE["two schools, the grade in brackets: it stands there with both grades"] = _both(SCHOOL[0]), {"complete", "copied"}
DAMAGE["an office in a heading and in a line: both stand there"] = _also("Student Investment Club"), {"complete", "copied"}
DAMAGE["a prize under two titles: it stands there under both"] = _also("egional chess cup"), {"complete", "copied"}
DAMAGE["a minor in the heading and in a line: both stand there"] = _also("Minor in Statistics"), {"complete", "copied"}
DAMAGE["two jobs in the very same months: both stand there"] = _also("Juniper", "Lakeside"), {"complete", "copied"}
DAMAGE["names in capitals, dates in figures: one name in capitals"] = _as_in("Resume_2", "Tamarack Coffee"), {"look", "copied"}
DAMAGE["names in capitals, dates in figures: one date in figures"] = _as_in("Resume_3", "Tamarack Coffee"), {"look", "copied"}
DAMAGE["names in capitals, dates in figures: one month in full"] = _as_in("Resume_4", "Tamarack Coffee"), {"look", "copied"}


def _merged(g) -> bytes:
    """The heading of one role, the lines of the other one at the same employer."""
    def other(p: Picked):
        return next((e.lines for e in g.bank.entries if e.name == p.entry.name and e is not p.entry), p.lines)
    return g.planned(lambda sections: [(t, [replace(p, lines=other(p)) for p in ps]) for t, ps in sections])


def _in_one_row(g) -> bytes:
    def change(p: Picked):
        return replace(p, header=next(h for h in p.entry.headers if len(h.header.rows) == 1)) if "Tamarack" in p.entry.name else p
    return g.planned(lambda sections: [(t, [change(p) for p in ps]) for t, ps in sections])


def _employer_gone(g) -> bytes:
    """What stands under the bullets of the job above is then read as another role there."""
    k = g.at("Tamarack Coffee")
    up = g.specs[k + 1].y - g.specs[k].y
    return g.draw([*g.specs[:k], *(replace(s, y=s.y - up) for s in g.specs[k + 1:])])


DAMAGE["the role in bold too: a role without its employer"] = _employer_gone, {"rows", "copied"}
DAMAGE["two roles in the same months: the lines of the other role"] = _merged, {"belongs", "copied"}
DAMAGE["a GPA in the heading and in a line: both stand there"] = lambda g: g.planned(lambda s: [(s[0][0], [
    replace(p, header=p.entry.headers[0], lines=list(p.entry.lines)) for p in s[0][1]]), *s[1:]]), {"complete", "copied"}
DAMAGE["a line under two jobs: it stands there under both"] = _under_both("new breakfast menu"), {"complete", "copied"}
DAMAGE["two files with habits of their own: a heading as the other one has it"] = _in_one_row, {"columns", "copied"}
DAMAGE["two files with habits of their own: a title as the other one has it"] = lambda g: g.words("PROJECTS", "RESEARCH"), {"complete", "copied"}
DAMAGE["two files with habits of their own: the order of the other one"] = lambda g: g.planned(
    lambda s: [s[0], s[2], s[1], s[3]]), {"complete"}
DAMAGE["two files with habits of their own: the name as the other one has it"] = lambda g: g.words(
    "Priya N. Castellano", "PRIYA N. CASTELLANO"), {"look"}


# ---- all of them, several at the same time ---------------------------------------------------------------------------
def _one(name: str) -> tuple[str, dict[str, str]]:
    g = good(name.partition(": ")[0] if ": " in name else "")
    try:
        return name, refused(DAMAGE[name][0](g), g)
    except Exception as e:
        return name, {"error": f"{type(e).__name__}: {e}"}


def everything(names=None) -> dict[str, dict[str, str]]:
    """name -> the checks that refuse the page, with what they say"""
    names = list(names or DAMAGE)
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        return dict(pool.map(_one, names))


if __name__ == "__main__":
    for _form in ("", *FORMATS, *FILES):
        print(f"the good page ({_form or 'the made-up storage'}):", refused(good(_form).pdf, good(_form)) or "passes")
    for name, got in everything(sys.argv[1:]).items():
        needed = DAMAGE[name][1]
        print(f"{'ok ' if needed <= set(got) else 'NOT SEEN BY ' + str(needed - set(got))} {name}: {' '.join(got)}"
              + (f"  {got['error']}" if "error" in got else ""))
