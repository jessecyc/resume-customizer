"""Ordinary résumés of a made-up student, as a word processor or a template writes them: each habit is one switch, so a test
can say which habit it is about. They are drawn straight onto the page, not by render.py: the reader, the measuring and the
proof meet pages this program did not draw.

    write(folder, "Resume_One.pdf", rule="stroke", dates="Summer 2025") -> the file
    by_chance(folder, 7) -> a storage of one to three such files, always the same for the same number; of every entry on them it
                            says which job, project or school it IS, however its file tells it"""
from __future__ import annotations

import io
import random
import re
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from resume_tailor.render import FONTS

FACES = ("Regular", "Bold", "Italic", "BoldItalic")
STUDENT = "Priya N. Castellano"
MAIL = "priya.castellano@example.org"
JOBS = [
    ("Juniper Bakery Group", "Boise, ID", "Marketing Assistant", "Jun 2025 – Aug 2025", [
        "Planned and wrote 24 posts for three channels, which raised weekly visits from 900 to 1,450",
        "Set up a sheet that shows the return of every campaign, used by two managers each Monday",
        "Talked with 40 customers in the shop and turned their answers into a new breakfast menu"]),
    ("Sagebrush State University Library", "Boise, ID", "Desk Clerk", "Sep 2024 – May 2025", [
        "Answered about 60 questions a day at the desk and trained four new clerks",
        "Sorted 2,300 returned books a month and cut the time to the shelf from two days to one"]),
    ("Tamarack Coffee", "Boise, ID", "Barista", "May 2023 – Aug 2024", [
        "Served up to 200 guests a day and closed the register without a difference on 96 of 100 evenings",
        "Wrote the guide for new staff, which cut their training from three weeks to two"])]
PROJECTS = [
    ("Campus Food Waste Survey", "Boise, ID", "Class Project", "Jan 2025 – Apr 2025", [
        "Counted the waste of three dining halls for ten weeks and found that 38 percent was bread",
        "Presented the results to the dining office, which now bakes twice a day"]),
    ("Price Watch for Student Housing", "Boise, ID", "Class Project", "Sep 2024 – Dec 2024", [
        "Collected the rents of 310 rooms near the campus and drew a map of them for the student council",
        "Wrote a two page guide for new students and printed 500 copies of it"])]
MORE_JOBS = [*JOBS,
    ("Foothills Food Bank", "Nampa, ID", "Volunteer Lead", "Jan 2023 – Apr 2023", [
        "Led 14 volunteers each Saturday and packed 3,200 boxes of food in four months",
        "Wrote the plan for the drivers, which cut the way of each car by a third"]),
    ("Owyhee Theatre", "Boise, ID", "Ticket Clerk", "Sep 2022 – Dec 2022", [
        "Sold 5,100 tickets and answered questions of guests in English and Spanish at the window and by phone every evening of "
        "the season",
        "Counted the money of each evening with the manager"])]
SECOND_ROLE = ("Tamarack Coffee", "Boise, ID", "Shift Lead", "Jan 2022 – Aug 2022", [
    "Opened the shop at six with two baristas and counted the money of 210 mornings"])
MORE_PROJECTS = [*PROJECTS,
    ("Bus Stop Shade Study", "Boise, ID", "Class Project", "Sep 2023 – Dec 2023", [
        "Measured the shade of 44 bus stops at noon and named the nine that need a roof first"])]
SCHOOL = ("Sagebrush State University", "Boise, ID", "Bachelor of Business Administration in Marketing, GPA 3.7", "May 2027", [
    "Coursework: Statistics, Consumer Behavior, Accounting, Business Writing"])
SKILLS = [("Tools", "Excel, Tableau, Canva, Google Analytics, SQL (basic)"), ("Languages", "English (native), Spanish (fluent)")]
SUMMARY = ("Business student with two years of part-time work in marketing and customer service. Careful with numbers, quick to "
           "learn new tools, and happy to talk with people of every age.")


@dataclass
class Habits:
    family: str = "Carlito"
    called: str = ""                       # the name its fonts have in the file ("Calibri": a font the program has not)
    size: float = 10.5
    margin: float = 50.0
    top: float = 48.0                      # the baseline of the name
    paper: tuple = (612.0, 792.0)
    titles: str = "caps"                   # caps | words
    bigger: float = 1.0                    # points that the titles are larger than the text
    middle: bool = False                   # the titles stand in the middle
    colour: tuple = (0.0, 0.0, 0.0)        # of the titles and of the lines under them
    rule: str = "filled"                   # filled | stroke | double | above (over the titles) | contact (one, under it) | "" (none)
    bullet: tuple = ("•", "", 0.0, 0.0)    # the sign, its font family ("" = the text's), its size (0 = the text's), its rise
    slanted: bool = True                   # the dates are in italics, as the role is
    rows: str = "two"                      # two | bold (the role in bold too) | one: "Role, Employer … dates" in one row |
                                           # three: employer, role and dates side by side
    tab: float = 0.0                       # where the places and dates begin (0: they end at the right edge)
    justified: bool = False                # the rows of a bullet are stretched to the full width
    spaced: float = 0.0                    # points between the letters of the name and the titles
    apart: float = 0.0                     # more space above each entry that follows another one, a skills row too
    close: tuple = ()                      # … but not in these sections
    small: float = 0.0                     # small capitals: the size of the titles' letters after the first one of a word
    name_sizes: tuple = ()                 # the first name in one size, the last name in another
    loud: bool = False                     # the names of schools, employers and projects are in capitals
    dating: str = ""                       # the dates of the entries in another form, a key of DATINGS
    indent: float = 0.0                    # the bullets end so far before the right edge
    order: tuple = ()                      # the sections in another order
    called_so: dict = field(default_factory=dict)      # … and with other titles, {"Skills": "Technical Skills"}
    bare: tuple = ()                       # the titles that have no line under them, though the others have
    other: tuple = ()                      # the titles that are as small as the text, though the others are larger
    skills: str = "bullets"                # bullets | labels | line | small (smaller bullets with another indent)
    skills_title: str = "Skills"           # (another one stands there as it is given, not in capitals)
    tagline: str = ""                      # a larger line under the name
    sides: bool = False                    # the name at the left, the contact details at the right of its row
    summary: str = ""
    name: str = STUDENT
    contact: tuple = ("Boise, ID", "(555) 014-2276", MAIL, "linkedin.com/in/priya-castellano-example")
    linked: bool = False                   # the e-mail address is a link, and nothing is underlined
    links: tuple = (0.27, 0.47, 0.53)      # the colour of a ‹link› in any row, of a ‹link=>its address›, and of a ‹!link› that leads nowhere
    lined: bool | str = False              # every ‹link› has a line under it | "mail": the e-mail address only | "deep": as LaTeX
                                           # draws it, further down under a word with a letter like "g" | "body": all but the
                                           # e-mail address, which is black
    tints: dict = field(default_factory=dict)          # name, place, role, dates, lines, skills, summary, dots -> its colour; in
                                           # one section only: "Projects lines"
    below: float = 0.0                     # more space between a heading and its first bullet
    beside: bool = False                   # name and contact stand at the left edge
    photo: bool = False
    school: str = SCHOOL[0]
    degree: str = SCHOOL[2]
    end: str = SCHOOL[3]
    studies: list = field(default_factory=lambda: SCHOOL[4])     # the lines under the school
    before: tuple = ()                     # an earlier school: its name, place, degree, end and lines
    role: str = ""                         # of the first job, its dates and its last line, where they are not the usual ones
    dates: str = ""
    last: str = ""
    jobs: list = field(default_factory=lambda: JOBS)
    projects: list = field(default_factory=lambda: PROJECTS)
    more: dict = field(default_factory=dict)           # more sections, above the skills: title -> its entries, or its lines

    def named(self, where: str) -> str:
        return where.upper() if self.loud else where

    def dated(self, dates: str) -> str:
        return DATINGS[self.dating](dates) if self.dating else dates


def _fonts(family: str, called: str) -> list[str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    out = []
    for face in FACES:
        name = f"{called or family} of the tests-{face}"
        if name not in pdfmetrics.getRegisteredFontNames():
            font = TTFont(name, str(FONTS / f"{family}-{face}.ttf"))
            if called:
                font.face.name = f"{called}-{face}".encode()
            pdfmetrics.registerFont(font)
        out.append(name)
    return out


def _unmarked(words: str) -> str:
    return re.sub("=>[^›]*|‹!?|›", "", words)


class _Page:
    def __init__(self, h: Habits):
        from reportlab.pdfgen import canvas
        self.h, self.out = h, io.BytesIO()
        self.plain, self.bold, self.italic, _ = self.fonts = _fonts(h.family, h.called)
        self.c = canvas.Canvas(self.out, pagesize=h.paper, initialFontName=self.plain)
        self.w, self.y, self.ink, self.section = h.paper[0], h.top, (0, 0, 0), ""

    def tint(self, part: str = "") -> None:
        self.ink = self.h.tints.get(f"{self.section} {part}", self.h.tints.get(part, (0, 0, 0)))
        self.c.setFillColorRGB(*self.ink)

    def text(self, x: float, words: str, font: str = "", size: float = 0.0, right: bool = False, centre: bool = False,
             rise: float = 0.0, spaced: float = 0.0) -> float:
        """-> where it ends"""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        font, size = font or self.plain, size or self.h.size
        if "‹" in words:
            x = (self.w - stringWidth(_unmarked(words), font, size)) / 2 if centre else x
            for i, part in enumerate(re.split("[‹›]", words)):
                self.c.setFillColorRGB(*self.h.links if i % 2 and not (self.h.lined == "body" and "@" in part) else self.ink)
                part, _, to = part.partition("=>") if i % 2 else (part, "", "")
                at, x = x, self.text(x, part.lstrip("!") if i % 2 else part, font, size) if part else x
                if i % 2 and part[0] != "!":
                    y = self.h.paper[1] - self.y
                    self.c.linkURL(to or (f"mailto:{part}" if "@" in part else "https://example.org/here"), (at, y - 2, x, y + 8), relative=0, thickness=0)
                    if self.h.lined and ("@" in part) is not {"mail": False, "body": True}.get(self.h.lined):
                        deep = 0.2 * size if self.h.lined == "deep" and re.search("[gjpqy(/]", part) else 0
                        self.c.rect(at, y - 1.6 - deep, x - at, 0.6, stroke=0, fill=1)
            self.c.setFillColorRGB(*self.ink)
            return x
        wide = stringWidth(words, font, size) + spaced * (len(words) - 1)
        x = self.w - self.h.margin - wide if right else (self.w - wide) / 2 if centre else x
        self.c.setFont(font, size)
        self.c.drawString(x, self.h.paper[1] - self.y + rise, words, charSpace=spaced)
        return x + wide

    def pieces(self, x: float, words: list[tuple[str, float]], centre: bool) -> None:
        """One row in letters of several sizes: [(text, size)]"""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        at = (self.w - sum(stringWidth(t, self.bold, size) for t, size in words)) / 2 if centre else x
        for t, size in words:
            at = self.text(at, t, self.bold, size)

    def down(self, share: float = 1.28) -> None:
        self.y += self.h.size * share

    def title(self, words: str) -> None:
        h, m, self.section = self.h, self.h.margin, words
        self.y += 5
        self.c.setFillColorRGB(*h.colour)
        self.c.setStrokeColorRGB(*h.colour)
        said = words.upper() if h.titles == "caps" and words in (*TITLES, *h.called_so.values(), *h.more) else words
        if h.small:
            self.pieces(m, [v for w in said.split() for v in ((w[0], h.size + 1), (w[1:] + " ", h.small))], h.middle)
        else:
            self.text(m, said, self.bold, h.size + (h.bigger if words not in h.other else 0), centre=h.middle, spaced=h.spaced)
        y, rule = h.paper[1] - self.y, "" if words in h.bare else h.rule
        if rule == "above":
            self.c.rect(m, y + h.size, self.w - 2 * m, 0.5, stroke=0, fill=1)
        for down in {"filled": (3.4,), "double": (2.6, 4.4)}.get(rule, ()):
            self.c.rect(m, y - down, self.w - 2 * m, 0.5, stroke=0, fill=1)
        if rule == "stroke":
            self.c.setLineWidth(0.6)
            self.c.line(m, y - 3, self.w - m, y - 3)
        self.tint()
        self.down(1.5)

    def row(self, left: str, right: str = "", face: str = "", other: str = "", what: tuple = ("name", "place")) -> None:
        for part in left.split("\n"):
            self.tint(what[0])
            self.text(self.h.margin, part, face or self.bold)
            if right:
                self.tint(what[1])
                self.text(self.h.tab, right, other, right=not self.h.tab)
            self.tint()
            self.down()
            right = ""

    def wrapped(self, words: str, x: float, sign: tuple = ()) -> None:
        from reportlab.pdfbase.pdfmetrics import stringWidth
        rows, room = [], self.w - self.h.margin - x - self.h.indent * bool(sign)
        for part in words.split("\n"):
            rows.append("")
            for w in part.split():
                longer = f"{rows[-1]} {w}".strip()
                if stringWidth(_unmarked(longer), self.plain, self.h.size) > room:
                    rows.append(w)
                else:
                    rows[-1] = longer
        for i, r in enumerate(rows):
            if sign and not i:
                ch, family, size, rise = sign
                self.c.setFillColorRGB(*self.h.tints.get("dots", self.ink))
                self.text(x - 12, ch, _fonts(family, "")[0] if family else "", size, rise=rise)
                self.c.setFillColorRGB(*self.ink)
            words, at = r.split(), x
            more = (room - stringWidth(r, self.plain, self.h.size)) / max(1, len(words) - 1)
            if self.h.justified and i < len(rows) - 1:
                for w in words:
                    at = self.text(at, w) + stringWidth(" ", self.plain, self.h.size) + more
            else:
                self.text(x, r)
            self.down()

    def bullets(self, lines, what: str = "lines") -> None:
        self.tint(what)
        for t in lines:
            self.wrapped(t, self.h.margin + 18, self.h.bullet)
        self.tint()


TITLES = ("Summary", "Education", "Experience", "Projects", "Skills")
MONTHS = "January February March April May June July August September October November December".split()
_MONTH = re.compile(rf"\b({'|'.join(m[:3] for m in MONTHS)}) (?=\d{{4}})")
DATINGS = {"06/2025 – 08/2025": lambda t: _MONTH.sub(lambda m: f"{[x[:3] for x in MONTHS].index(m[1]) + 1:02}/", t),
           "June 2025 – August 2025": lambda t: _MONTH.sub(lambda m: next(x for x in MONTHS if x[:3] == m[1]) + " ", t),
           "Jun. 2025 – Aug. 2025": lambda t: _MONTH.sub(lambda m: m[1] + (" " if m[1] == "May" else ". "), t),
           "Jun 2025 - Aug 2025": lambda t: t.replace(" – ", " - "), "Jun 2025 to Aug 2025": lambda t: t.replace(" – ", " to ")}


def draw(h: Habits) -> bytes:
    p, slant = _Page(h), lambda p: p.italic if h.slanted else p.plain
    if h.photo:
        from PIL import Image
        from reportlab.lib.utils import ImageReader
        p.c.drawImage(ImageReader(Image.new("RGB", (120, 140), (60, 80, 120))), p.w - h.margin - 46, h.paper[1] - 86, 46, 55)
    if h.name_sizes:
        first, _, last = h.name.rpartition(" ")
        p.pieces(h.margin, [(f"{first} ", h.name_sizes[0]), (last, h.name_sizes[1])], not h.beside)
    else:
        p.text(h.margin, h.name, p.bold, 18, centre=not h.beside and not h.sides, spaced=h.spaced)
    p.y += 0 if h.sides else 17
    if h.tagline:
        p.text(h.margin, h.tagline, size=h.size + 2.5, centre=not h.beside)
        p.y += 16
    line = " | ".join(h.contact)
    end = p.text(h.margin, line, centre=not h.beside, right=h.sides)
    if h.linked:
        from reportlab.pdfbase.pdfmetrics import stringWidth
        at = end - stringWidth(line[line.index(MAIL):], p.plain, h.size)
        y = h.paper[1] - p.y
        p.c.linkURL(f"mailto:{MAIL}", (at, y - 2, at + stringWidth(MAIL, p.plain, h.size), y + 8), relative=0, thickness=0)
    p.down()
    if h.rule == "contact":
        p.c.rect(h.margin, h.paper[1] - p.y + 6, p.w - 2 * h.margin, 0.5, stroke=0, fill=1)
    if h.photo and h.beside:
        p.y += 30

    def summary() -> None:
        p.tint("summary")
        p.wrapped(h.summary, h.margin)
        p.tint()

    def education() -> None:
        p.row(h.named(h.school), SCHOOL[1])
        p.row(h.degree, h.dated(h.end), p.italic, slant(p), ("role", "dates"))
        p.y += h.below
        p.bullets(h.studies)
        if h.before:
            name, place, degree, end, lines = h.before
            p.row(h.named(name), place)
            p.row(degree, h.dated(end), p.italic, slant(p), ("role", "dates"))
            p.y += h.below
            p.bullets(lines)

    def entries(title: str) -> None:
        some = {"Experience": h.jobs, "Projects": h.projects, **h.more}[title]
        if some and isinstance(some[0], str):                # (lines without a heading)
            return p.bullets(some)
        for i, (where, place, role, dates, lines) in enumerate(some):
            if title == "Experience" and i == 0:
                role, dates, lines = h.role or role, h.dates or dates, [*lines[:-1], h.last or lines[-1]] if lines else []
            where, dates = h.named(where), h.dated(dates)
            p.y += h.apart if i and title not in h.close else 0
            if not where:                                    # (a second role, and its employer stands above the first one only)
                p.row(role, dates, p.bold, slant(p), ("role", "dates"))
            elif h.rows == "one":
                p.row(f"{role}, {where}" if title == "Experience" else where, dates, what=("name", "dates"))
            elif h.rows == "three":
                p.text(p.text(h.margin, where, p.bold) + 40, role, p.italic)
                p.text(0, dates, slant(p), right=True)
                p.down()
            else:
                p.row(where, place)
                if role or dates:                            # (a project may have a name only)
                    p.row(role, dates, p.bold if h.rows == "bold" else p.italic, slant(p), ("role", "dates"))
            p.y += h.below
            p.bullets(lines)

    def skills() -> None:
        if h.skills == "small":
            for a, b in SKILLS:
                p.text(h.margin, "•", size=9)
                p.text(h.margin + 10, f"{a}: {b}", size=9)
                p.down()
        elif h.skills == "bullets":
            p.bullets((f"{a}: {b}" for a, b in SKILLS), "skills")
        elif h.skills == "labels":
            for i, (a, b) in enumerate(SKILLS):
                p.y += h.apart if i and "Skills" not in h.close else 0
                p.text(p.text(h.margin, f"{a}:", p.bold) + 3, b)
                p.down()
        else:
            p.wrapped(", ".join(b for _, b in SKILLS), h.margin)
    for title in h.order or (*TITLES[:-1], *h.more, TITLES[-1]):
        if title != "Summary" or h.summary:
            p.title(h.skills_title if title == "Skills" and h.skills_title != title else h.called_so.get(title, title))
            {"Summary": summary, "Education": education, "Skills": skills}.get(title, partial(entries, title))()
    p.c.save()
    return p.out.getvalue()


def in_the_middle(folder: Path, file: str = "Resume_One.pdf", **habits) -> Path:
    """The same page with the same white above and below."""
    from resume_tailor.style import white_space
    top, bottom = white_space(write(folder, file, **habits).read_bytes())[1::2]
    return write(folder, file, **{**habits, "top": Habits.top + (bottom - top) / 2})


def write(folder: Path, file: str = "Resume_One.pdf", **habits) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file
    path.write_bytes(draw(Habits(**habits)))
    return path


USUAL = dict(family=("Carlito", "Tinos"), size=(10, 10.5, 11), margin=(45.0, 54.0, 60.0), titles=("caps", "words"),
             rule=("filled", "stroke", ""), slanted=(True, False), rows=("two", "two", "one", "bold"),
             skills=("bullets", "labels", "line"), summary=("", SUMMARY), beside=(True, False), middle=(False, False, True),
             apart=(0.0, 0.0, 3.0, 9.0))
# what a page made here cannot have: such a file is not followed
ODD = (dict(rule="double"), dict(justified=True), dict(tab=450.0), dict(rows="three"), dict(skills="small"),
       dict(tagline="Student of Business"), dict(bullet=("◦", "Tinos", 0.0, 0.0)), dict(skills_title="Key Skills"))


# ---- one thing told in two ways: how a person writes the same job, project or school the next time ----------------------
NAMES = {
    "Juniper Bakery Group": ("Juniper Bakery Group, Inc.", "The Juniper Bakery", "Juniper Bakeries of Boise"),
    "Sagebrush State University Library": ("Sagebrush State University Library, Main Desk", "Library of Sagebrush State University"),
    "Tamarack Coffee": ("Tamarack Coffee Roasters", "Tamarack Coffee Co."),
    "Foothills Food Bank": ("Foothills Food Bank of Idaho", "Foothills Foodbank"),
    "Owyhee Theatre": ("Owyhee Theater", "The Owyhee Theatre and Stage"),
    "Campus Food Waste Survey": ("Food Waste Survey", "Survey of Food Waste on Campus"),
    "Price Watch for Student Housing": ("Price Watch", "Student Housing Price Watch"),
    "Bus Stop Shade Study": ("Shade Study of 44 Bus Stops", "Bus Stop Shade"),
    "Sagebrush State University": ("Sagebrush State Univ.", "Sagebrush State University, School of Business")}
# the first is the same role in other words; the last one is another role in the same months
ROLES = {"Marketing Assistant": ("Assistant, Marketing", "Social Media Intern"), "Desk Clerk": ("Desk Clerk, Evenings", "Tutor"),
         "Barista": ("Barista and Trainer", "Cashier"), "Shift Lead": ("Lead of the Shift", "Night Manager"),
         "Volunteer Lead": ("Lead Volunteer", "Driver"), "Ticket Clerk": ("Clerk, Tickets", "Usher"),
         "Class Project": ("Project for a Class", "Research with Prof. Adair")}
# lines that keep eight words in a row of the first one, as a person shortens a line or adds to it
WORDS = {line: other for line, other in (
    (JOBS[0][4][0], "Wrote 24 posts for three channels, which raised weekly visits from 900 to 1,450 in one summer"),
    (JOBS[0][4][2], "Talked with 40 customers in the shop and turned their answers into two new dishes"),
    (JOBS[1][4][0], "Answered about 60 questions a day at the desk, by phone and by mail"),
    (JOBS[2][4][1], "Wrote the guide for new staff, which cut their training from three weeks to two, and led it"),
    (PROJECTS[0][4][0], "With two others, counted the waste of three dining halls for ten weeks and found that 38 percent was bread"),
    (PROJECTS[1][4][0], "Collected the rents of 310 rooms near the campus and drew a map of them"))}
STUDIES = ((SCHOOL[2], SCHOOL[4]),
           ("Bachelor of Business Administration in Marketing", ["GPA: 3.7/4.0, Dean's List in three terms", *SCHOOL[4]]),
           ("B.B.A. in Marketing, GPA: 3.70/4.00", SCHOOL[4]))


@dataclass
class Told:
    """One entry of one file. By construction it is known what it is."""
    file: str
    thing: str                             # which job, project or school it is: its first name
    role: str                              # which role of it
    head: str                              # its heading as it is printed, without spaces
    when: str
    lines: list[str]


def _told_again(of: random.Random, entry: tuple) -> tuple[tuple, str]:
    """An entry as the same person writes it the next time, with one or two changes. -> (it, its role: another one is a thing of
    its own)"""
    where, place, role, dates, lines = entry
    same = role
    for what in of.sample(("name", "name", "role", "dates", "dates", "lines"), of.choice((1, 1, 2))):
        if what == "name":
            where = of.choice(NAMES[entry[0]])
        elif what == "role":
            role = of.choice(ROLES[entry[2]])
            same = role if role == ROLES[entry[2]][-1] != ROLES["Class Project"][-1] else entry[2]    # ("Class Project" says nothing)
        elif what == "dates":
            start, _, end = entry[3].partition(" – ")
            dates = of.choice(("", end[-4:], f"{start} – {MONTH_AFTER[end[:3]]} {end[-4:]}"))
        else:
            lines = [WORDS.get(x, x) for x in lines]
    return (where, place, role, dates, lines), same


MONTH_AFTER = {"Apr": "May", "May": "Jun", "Aug": "Sep", "Dec": "Nov"}
# one thing under another title: a line -> the job or project it tells of ("": of none of them)
PRIZES = {"Volunteer Lead of the Foothills Food Bank, thanked by the mayor": "Foothills Food Bank",
          "First prize of 40 teams for the Campus Food Waste Survey": "Campus Food Waste Survey",
          "Price Watch for Student Housing: named project of the year": "Price Watch for Student Housing",
          "Award of the city for the Bus Stop Shade Study": "Bus Stop Shade Study",
          "Second place at the regional chess cup of 2023": "", "Letter of thanks from the fire station of Nampa": ""}
ADDED = ("Minor in Statistics", "magna cum laude")           # what a school's heading says here, and a line under it there


def _elsewhere(of: random.Random, h: dict, things: dict) -> None:
    """Prizes in lines, a job among the honorary posts, a minor in the degree's row or in a line; names in capitals, other dates."""
    h["loud"], n, h["more"] = of.random() < 0.2, of.random(), {}
    h["dating"] = list(DATINGS)[int(n * 25)] if n < 0.2 else ""
    if of.random() < 0.6:
        what, degree, studies = of.choice(ADDED), h.get("degree", SCHOOL[2]), h.get("studies", SCHOOL[4])
        if of.random() < 0.5:
            h["degree"] = f"{degree}, {what}"
        else:
            h["studies"] = [f"{what[0].upper()}{what[1:]}; two scholarships of the state", *studies]
    if len(h["jobs"]) > 2 and of.random() < 0.4:
        j = of.randrange(len(h["jobs"]))
        h["more"]["Volunteering"], things["Volunteering"] = [h["jobs"].pop(j)], [things["jobs"].pop(j)]
    if of.random() < 0.5:
        h["more"]["Honors and Awards"] = of.sample(list(PRIZES), of.randint(1, 3))


BLUE, GREY = (0.02, 0.39, 0.76), (0.4, 0.4, 0.4)
_THREE = ("Boise, ID", "(555) 014-2276", f"‹{MAIL}›")
# (colours and links, each habit as often as people have it)
INKS = dict(links=(BLUE, BLUE, (0.0, 0.0, 0.0)), colour=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), BLUE),
            contact=(Habits().contact, _THREE, (*_THREE, "‹linkedin.com/in/priya-castellano-example›"),
                     (*_THREE, "‹!linkedin.com/in/priya-castellano-example›")),
            tints=({}, {}, {}, {}, {"dates": GREY}, {"place": GREY, "dates": GREY}, {"role": GREY}, {"name": BLUE}, {"lines": GREY},
                   {"skills": GREY}, {"summary": GREY}))


def _in_colours(of: random.Random, all_: random.Random, h: dict) -> None:
    """Links, colours and projects with little in their heading. all_: what the files of one hand have in common."""
    h |= {k: (all_ if of.random() < 0.6 else of).choice(v) for k, v in INKS.items()}
    h["below"] = 3.0 if all_.random() < 0.15 else 0.0
    for k, share in (("jobs", 0.12), ("projects", 0.25)):
        h[k] = [(*e[:4], [_with_a_link(of, x) if of.random() < share else x for x in e[4]]) for e in h[k]]
    less, in_one_row = of.random(), h.get("rows") == "one"
    for j, (where, place, role, dates, lines) in enumerate(h["projects"]):
        where += " (‹Slides›)" if of.random() < 0.2 else ""
        h["projects"][j] = (where, *((place, role, dates) if less < 0.5 else ("" if in_one_row else Habits(dating=h["dating"]).dated(dates), "",
                                     dates if in_one_row else "") if less < 0.65 else (place, "", "") if less < 0.8 else ("", "", "")), lines)


def _with_a_link(of: random.Random, line: str) -> str:
    words = line.split()
    n = of.randrange(len(words))
    words[n] = f"‹{'!' if of.random() < 0.15 else ''}{words[n]}›"
    return " ".join(words)


def by_chance(folder: Path, seed: int, retold: int = 2) -> dict[str, tuple[bool, list[Told]]]:
    """One to three files of one person with some of the same jobs and lines, each file with habits of its own (or, half of the
    time, with the same ones), one in six of them with an odd one. retold: 1 = some of them tell a job, a project or the school in
    another way than the others, and a line may stand under another job there; 2 = and under other titles (_elsewhere); 3 = and with
    links and colours (_in_colours). -> file -> (has it an odd habit?, its entries)"""
    of = random.Random(seed)
    alike, out = {k: of.choice(v) for k, v in USUAL.items() if k != "apart"}, {}
    # (what was added later has numbers of its own, so that the older storages stay what they were)
    space = random.Random(f"space {seed}").choice(USUAL["apart"]) if retold else 0.0
    for i in range(of.choice((1, 2, 2, 3))):
        h, new = dict(alike) if of.random() < 0.5 else {k: of.choice(USUAL[k]) for k in alike}, random.Random(f"retold {seed} {i}")
        odd = of.random() < 1 / 6
        h |= of.choice(ODD) if odd else {}
        h["jobs"] = [(*MORE_JOBS[j][:4], of.sample(MORE_JOBS[j][4], of.randint(1, len(MORE_JOBS[j][4]))))
                     for j in sorted(of.sample(range(len(MORE_JOBS)), of.choice((2, 3, 4))))]
        if any(job[0] == SECOND_ROLE[0] for job in h["jobs"]) and random.Random(f"{seed} {i}").random() < 1 / 4:
            h["jobs"].append(SECOND_ROLE)
        h["projects"] = [MORE_PROJECTS[j] for j in sorted(of.sample(range(len(MORE_PROJECTS)), of.choice((1, 2))))]
        things = {k: [(e[0] + ", the first role" * (e is SECOND_ROLE), e[2]) for e in h[k]] for k in ("jobs", "projects")}
        if retold:
            h["apart"] = space if new.random() < 0.7 else new.choice(USUAL["apart"])
            for k, some in things.items():
                for j, e in enumerate(h[k]):
                    if new.random() < 0.4:
                        h[k][j], role = _told_again(new, e)
                        some[j] = (some[j][0], role)
            if new.random() < 0.2:                           # a line that stands under another job in this file
                line = new.choice([x for e in MORE_JOBS for x in e[4]])
                j = new.randrange(len(h["jobs"]))
                if not any(line in e[4] or WORDS.get(line) in e[4] for e in h["jobs"]):
                    h["jobs"][j] = (*h["jobs"][j][:4], [*h["jobs"][j][4], line])
            if new.random() < 0.4:
                h["school"] = new.choice((SCHOOL[0], *NAMES[SCHOOL[0]]))
                h["degree"], h["studies"] = new.choice(STUDIES)
                h["end"] = new.choice((SCHOOL[3], "Expected May 2027", "Jun 2027"))
        if retold > 1:
            _elsewhere(random.Random(f"elsewhere {seed} {i}"), h, things)
        if retold > 2:
            _in_colours(random.Random(f"colours {seed} {i}"), random.Random(f"colours {seed}"), h)
        name = (in_the_middle if of.random() < 0.3 else write)(folder, f"Resume_{i}.pdf", **h).name
        out[name] = (odd, _entries(name, Habits(**h), things))
    return out


def _entries(file: str, h: Habits, things: dict[str, list[tuple[str, str]]]) -> list[Told]:
    out = [Told(file, SCHOOL[0], "", _bare(h.named(h.school) + SCHOOL[1] + h.degree + h.dated(h.end)), h.end, [_bare(x) for x in h.studies])]
    for k, entries in (("jobs", h.jobs), ("projects", h.projects), *h.more.items()):
        if k not in things:                                  # (lines without a heading: they stand under their title)
            out.append(Told(file, k, "", _bare(k.upper() if h.titles == "caps" else k), "", [_bare(x) for x in entries]))
            continue
        for (where, place, role, dates, lines), (thing, which) in zip(entries, things[k]):
            where, dates = h.named(where), h.dated(dates)
            head = (f"{role}, {where}{dates}" if k == "jobs" else where + dates) if h.rows == "one" else (
                where + role + dates if h.rows == "three" else where + place + role + dates)
            out.append(Told(file, thing, which, _bare(head), dates, [_bare(x) for x in lines]))
    return out


def _bare(text: str) -> str:
    return "".join(re.sub("‹!?|›", "", text).split())
