"""Ordinary résumés (ordinary.py): what a page made like each of them keeps, what is said before anything costs money, and why
a file cannot be used. The damages of these formats are in damage.py."""
import datetime as dt
import io
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from made_up import POSTING, fake
from ordinary import JOBS, MAIL, SUMMARY, Habits, _fonts, draw, in_the_middle, write

from resume_tailor import Job, ats, audit, engine, proof, tailor, witness
from resume_tailor.errors import BadStorage, ModelUnavailable, NotApproved
from resume_tailor.feedback import Want
from resume_tailor.planner import Scores
from resume_tailor.reader import Run, names_a_section, plain, read_resume
from resume_tailor.render import TIGHTEST, Spec, _draw, flow, width
from resume_tailor.storage import parse_dates, phone_of
from resume_tailor.style import white_space

# ---- one habit at a time: every check of the program passes on a page made like it -------------------------------------
HABITS = {
    "upright dates": dict(slanted=False),
    "an italic date that ends with a 7": dict(),
    "May 2027 (Expected)": dict(end="May 2027 (Expected)"),
    "Expected May 2027": dict(end="Expected May 2027", slanted=False),
    "Jun – Aug 2025": dict(dates="Jun – Aug 2025"),
    "Jun 2025 to Aug 2025": dict(dates="Jun 2025 to Aug 2025"),
    "Summer 2025": dict(dates="Summer 2025"),
    "06/2025 – 08/2025": dict(dates="06/2025 – 08/2025"),
    "a year in the name of the job": dict(role="2025 Summer Analyst"),
    "a bullet that ends with a year": dict(last="Planned the opening of the second shop, which opened in 2025"),
    "dates beside the employer": dict(rows="one"),
    "lines drawn with a pen": dict(rule="stroke"),
    "no lines": dict(rule=""),
    "Times": dict(family="Tinos"),
    "Times on A4, which is no whole number of points": dict(family="Tinos", paper=(595.2756, 841.8898)),
    "Calibri itself": dict(called="Calibri"),
    "a large round bullet": dict(bullet=("•", "Tinos", 12.5, 0.7)),
    "coloured titles and lines": dict(colour=(0.1, 0.25, 0.5)),
    "no phone number": dict(contact=("Boise, ID", MAIL)),
    "a number of London": dict(contact=("London", "020 7946 0018", MAIL)),
    "a number of Osaka": dict(contact=("Osaka", "06-1234-5678", MAIL)),
    "a link that is not underlined": dict(linked=True),
    "name and contact at the left": dict(beside=True),
    "a contact line longer than the text": dict(size=12.5, margin=54.0, top=60.0),
    "titles in words": dict(titles="words"),
    "titles in words, in the middle": dict(titles="words", middle=True, family="Tinos"),
    "titles in capitals, in the middle": dict(middle=True),
    "a summary": dict(summary=SUMMARY),
    "a plain list of skills": dict(skills="line"),
    "skills with bold names": dict(skills="labels"),
    "a photo": dict(photo=True, beside=True),
    "a slanted A at the left edge, which leans over it": dict(family="Tinos", size=11.5, role="Assistant"),
    "a role in bold": dict(rows="bold"),
    "space between the entries, and rows of skills": dict(apart=6.0, skills="labels"),
    "bullets that end before the edge": dict(indent=60.0),
    "one line, under the contact": dict(rule="contact"),
    "joined letters": dict(last="Rode the bu\ufb00alo of the fair twice"),
}


def _state(folder: Path, **habits) -> dict:
    write(folder, **habits)
    return engine.storage_state(folder)


@pytest.mark.parametrize("habit", HABITS)
def test_a_page_can_be_made_in_this_format(habit, tmp_path):
    state = _state(tmp_path, **HABITS[habit])
    assert state["ready"] and state["formats"][0]["ok"], state["formats"]


def _page(folder: Path, want: Want = Want()):
    """A page of the storage without any AI. -> (the bank, the plan, its format, the PDF)"""
    bank, style = engine.open_storage(folder)
    plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}, bank.resumes[0].key), want)
    return bank, plan, look, engine.draw(bank, look, plan)[0]


def test_dates_that_end_a_line():
    """The same for the reader that fills in the fields, for the planner and for the proof."""
    for text, first, last in (("Jun 2025 – Aug 2025", "2025-06-01", "2025-08-01"), ("Jun – Aug 2025", "2025-06-01", "2025-08-01"),
                              ("Jun 2025 to Aug 2025", "2025-06-01", "2025-08-01"), ("Summer 2025", "2025-06-01", "2025-08-01"),
                              ("Expected May 2027", "2027-05-01", "2027-05-01"), ("May 2027 (Expected)", "2027-05-01", "2027-05-01"),
                              ("06/2025 – 08/2025", "2025-06-01", "2025-08-01"), ("2024 – 2025", "2024-01-01", "2025-01-01"),
                              ("September 2024 – Present", "2024-09-01", "9999-01-01")):
        line = f"Desk Clerk {text}"
        assert ats.dated(line)[0] == "Desk Clerk", text
        assert parse_dates(text) == (dt.date.fromisoformat(first), dt.date.fromisoformat(last)), text
    for text in ("Counted 2,300 books", "Desk Clerk", "May I help", "Room 2025 was painted", "Marched 40 miles"):
        assert ats.dated(text) is None, text
    assert ats.dated("2025 Summer Analyst Jun 2025 – Aug 2025") == ("2025 Summer Analyst", "Jun 2025", "Aug 2025")
    assert ats.dated("which opened in 2025")[0] == "which opened in"


def test_phone_numbers_of_any_country(tmp_path):
    for text, number in (("Boise | (555) 014-2276 | a@b.org", "(555) 014-2276"), ("London | 020 7946 0018", "020 7946 0018"),
                         ("Osaka | 06-1234-5678 | x", "06-1234-5678"), ("+49 30 901820 | Berlin", "+49 30 901820"),
                         ("Boise, ID 83702-1234 | a@b.org", ""), ("2024-2025 | example.org/p/12345678", "")):
        assert ats.phone(text) == number, text
        got = phone_of([[Run(text)]])
        assert re.sub(r"\D", "", got) == re.sub(r"\D", "", number), text


def test_a_sign_ends_where_the_next_one_would_be_set():
    """Not where its ink ends: a slanted 7 leans over the right edge, a slanted f over the space behind it."""
    for family in ("Carlito", "Tinos"):
        sheet = witness.look(draw(Habits(family=family)), picture=False)
        for g in sheet.glyphs:
            wide = witness._face(family.lower(), g.bold, g.italic, 1000.0).getlength(g.ch) * g.size / 1000
            assert abs(g.x1 - g.x - wide) < 0.03, (family, g)


@pytest.mark.skipif(not Path("C:/Windows/Fonts/timesi.ttf").is_file(), reason="Times New Roman itself is not on this computer")
def test_the_space_after_a_slanted_f():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("Times of this computer", "C:/Windows/Fonts/timesi.ttf"))
    out = io.BytesIO()
    c = canvas.Canvas(out)
    c.setFont("Times of this computer", 10.5)
    c.drawString(72, 700, "Bachelor of Business Administration, Bachelor of Science")
    c.save()
    assert witness.look(out.getvalue(), picture=False).rows[0].text == "Bachelor of Business Administration, Bachelor of Science"


# ---- the format is the stored one ----------------------------------------------------------------------------------
def test_a_short_resume_keeps_its_place_at_the_top(tmp_path):
    """No inches of white above the name; the card says that the page is not full."""
    path = write(tmp_path / "in")
    _, _, look, pdf = _page(tmp_path / "in")
    want, got = white_space(path.read_bytes()), white_space(pdf)
    assert abs(want[1] - got[1]) <= 0.5 and got[3] > 200
    assert engine.full(pdf, look) == engine.full(path.read_bytes(), look) < engine.FULL
    assert re.match(r"Its page is \d\d % full: ", engine.storage_state(tmp_path / "in")["formats"][0]["notes"][0])


@pytest.mark.parametrize("family", ["Carlito", "Tinos"])
def test_a_bullet_set_as_close_as_the_program_may_is_allowed_by_the_proof(family, tmp_path):
    """The last step of render.flow: one bullet that needs it must not cost the whole format."""
    _, _, look, _ = _page(write(tmp_path, family=family).parent)
    text = "Lowered the share of spoiled trays from 9 to 3 percent with a new cleaning plan for two growth chambers"
    for size in (9.75, 10, 10.5, 11, 11.25, 11.5, 12):
        run = Run(text, size=size, serif=family == "Tinos")
        (line,), track = flow([run], width([run], TIGHTEST * 0.97), 1)
        assert track == max(TIGHTEST, -0.078)
        row, = witness.look(_draw([Spec("bullet", line, [], y=100, track=track)], look, {"title": "x", "author": "x"}), False).rows
        assert not proof._set(SimpleNamespace(parts=[SimpleNamespace(kind="bullet", left=row.cells[-1], right=None)]), 1e9)[0], size


def test_a_page_is_centred_where_the_stored_one_is(tmp_path):
    in_the_middle(tmp_path)
    _, _, look, pdf = _page(tmp_path)
    got = white_space(pdf)
    assert look.top is None and abs(got[1] - got[3]) <= 0.5 and engine.full(pdf, look) == 100


def test_the_bullet_is_the_stored_one(tmp_path):
    """The dot of the house font that is nearest, in the size and at the height that give the same ink."""
    write(tmp_path, bullet=("•", "Tinos", 13.0, 0.7))
    pdf = _page(tmp_path)[3]
    stored = (tmp_path / "Resume_One.pdf").read_bytes()
    mine, theirs = (proof._signs(proof.read("a", data))["bullet"][0][0] for data in (pdf, stored))
    assert max(abs(a - b) for a, b in zip(mine, theirs)) <= 0.15


@pytest.mark.parametrize("size", (10.5, 13.07, 14.71, 15.26))
def test_a_bullet_of_any_size_is_known_again(size):
    """The picture check draws every sign again: a font's hints would set a dot of some sizes beside its place."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792), initialFontName=_fonts("Tinos", "")[0], initialFontSize=size)
    for k in range(40):
        c.drawString(50 + k * 0.031, 750 - k * 18.03, "•")
    c.save()
    assert witness.mismatch(witness.look(buf.getvalue())) == []


def test_which_words_name_a_section():
    for title in ("Education", "Work Experience", "Skills & Interests", "Honors and Awards", "Relevant Coursework:"):
        assert names_a_section(title), title
    for other in ("Community Service Desk Clerk", "Campus Student", "Research Assistant", "Education Desk", ""):
        assert not names_a_section(other), other


def test_an_employer_in_capitals_is_no_title(tmp_path):
    write(tmp_path, titles="words", jobs=[("NORTHWIND", "", *JOBS[0][2:]), *JOBS[1:]])
    r = read_resume(tmp_path / "Resume_One.pdf")
    assert [s.title for s in r.sections] == ["Education", "Experience", "Projects", "Skills"]
    assert plain(r.sections[1].entries[0].header.left) == "NORTHWIND" and engine.storage_state(tmp_path)["ready"]


def test_titles_in_capitals_and_in_words_are_never_mixed(tmp_path):
    write(tmp_path, "Resume_Big.pdf", projects=[])
    write(tmp_path, "Resume_Small.pdf", titles="words", jobs=JOBS[:2])
    state = engine.storage_state(tmp_path)
    assert [f["ok"] for f in state["formats"]] == [True, True]
    for like in ("Resume_Big", "Resume_Small"):
        titles = [t for t, _ in _page(tmp_path, Want(like=like))[1].sections]
        assert {t.isupper() for t in titles} == {like == "Resume_Big"}, titles


def test_a_paragraph_stands_on_the_pages_made_like_its_resume_as_it_is_there(tmp_path):
    other = "Student of business who likes counting things, writing them down and telling others what they mean for a small shop."
    write(tmp_path, "Resume_One.pdf", summary=SUMMARY)
    write(tmp_path, "Resume_Two.pdf", summary=other)
    for like, words in (("Resume_One", SUMMARY), ("Resume_Two", other)):
        bank, plan, _, pdf = _page(tmp_path, Want(like=like))
        shown = [ln for t, ps in plan.sections for p in ps for ln in p.lines if ln.rows]
        assert [ln.text for ln in shown] == [words] and shown[0].sources == [like]
        rows = lambda data: [p.left.text for p in proof.read("a", data).parts if p.kind == "text"]                  # noqa: E731
        assert rows(pdf) == rows((tmp_path / f"{like}.pdf").read_bytes())
        assert f"\n{words}\n" in audit.plain_text(plan.sections, bank)                      # (no bullet that is not there)


# ---- before anything is paid for -----------------------------------------------------------------------------------
TWICE = dict(jobs=[JOBS[0], JOBS[1], JOBS[0]])
NO_DATE = dict(dates="2025, until the shop closed for the whole winter")


def test_no_page_in_this_format_is_said_before_the_ai_is_asked(tmp_path):
    write(tmp_path / "in", **TWICE)
    ai = fake(engine.open_storage(tmp_path / "in")[0])
    for _ in range(2):
        with pytest.raises(BadStorage) as e:
            tailor(Job(POSTING, "Northwind"), tmp_path / "in", tmp_path / "out", ai.claude())
        assert str(e.value) == ("No usable résumé in the storage — Resume_One.pdf: No page can be made in its format: “Juniper "
                                "Bakery Group” stands on it twice; leave it there once.")
    assert not ai.asked and not audit.costs(tmp_path / "out")


def test_the_reason_is_one_sentence_with_the_next_step(tmp_path):
    f, = _state(tmp_path, **NO_DATE)["formats"]
    assert not f["ok"] and f["file"] == "Resume_One.pdf" and f["said"] == (
        "No page can be made in its format: programs that read applications do not find the dates of “Marketing Assistant 2025, "
        "until the shop closed for the whol”; let the line under the employer's or school's name end with them, like “Jun. 2025 – "
        "Aug. 2025”.")


def test_a_format_that_cannot_be_made_is_not_followed_but_its_lines_stay(tmp_path):
    """The other file's format is used, whoever is closest to the job; what you say about it has the real reason."""
    twice = ("Tamarack Coffee", "Boise, ID", "Barista", "May 2023 – Aug 2024", [
        "Baked 80 loaves of bread before six each morning", "Baked 80 loaves of bread before six each morning."])
    write(tmp_path / "in", "Resume_Bad.pdf", jobs=[*JOBS[:2], twice, twice])
    write(tmp_path / "in", "Resume_Good.pdf", beside=True)
    state = engine.storage_state(tmp_path / "in", tmp_path / "out")
    assert {f["file"]: f["ok"] for f in state["formats"]} == {"Resume_Bad.pdf": False, "Resume_Good.pdf": True} and state["ready"]
    bank, style = engine.open_storage(tmp_path / "in")
    ready = engine._usable(bank, style, tmp_path / "out")
    same = Scores({i: 90 if "loaves" in bank.line(i).text else 40 for i in bank.line_ids}, {}, {}, "Resume_Bad")
    plan, look = engine.choose(ready, style, same)
    assert look.model == "Resume_Good" and any("Resume_Good" not in bank.line(i).sources for i in plan.line_ids)
    with pytest.raises(NotApproved, match="stands on it twice"):
        engine.choose(ready, style, same, Want(like="Resume_Bad"))


def test_a_rehearsal_is_made_once_for_each_state_of_the_files(tmp_path, monkeypatch):
    drawn, real = [], engine.draw
    monkeypatch.setattr(engine, "draw", lambda *a: drawn.append(1) or real(*a))
    write(tmp_path / "in", size=10.2)
    assert engine.storage_state(tmp_path / "in", tmp_path / "out")["ready"] and drawn
    drawn.clear()
    monkeypatch.setattr(engine, "_rehearsed", {})                              # (another day: it stands in the folder)
    assert engine.storage_state(tmp_path / "in", tmp_path / "out")["ready"] and not drawn
    monkeypatch.setattr(engine, "_rehearsed", {})
    monkeypatch.setattr(engine, "VERSION", "of tomorrow")
    engine.storage_state(tmp_path / "in", tmp_path / "out")
    assert drawn
    drawn.clear()
    write(tmp_path / "in", size=10.4)
    engine.storage_state(tmp_path / "in", tmp_path / "out")
    assert drawn


def test_each_page_that_is_tried_is_said_before_it_is_drawn(tmp_path, monkeypatch):
    """A caller has other things to do meanwhile: say(sentence) comes before each page, and never where nothing is tried."""
    told, real = [], engine.draw
    monkeypatch.setattr(engine, "draw", lambda *a: told.append("a page") or real(*a))
    write(tmp_path / "in", "Resume_DS.pdf", size=10.6)
    write(tmp_path / "in", "Resume_Shop.pdf", size=10.6, beside=True)
    engine.storage_state(tmp_path / "in", tmp_path / "out", say=told.append)
    said = [x for x in told if x != "a page"]
    assert told[::2] == said and told[1::2] == ["a page"] * len(said)
    assert [x for x in said if ", page" not in x] == [f"Trying the format of {f} (no AI)" for f in ("Resume_DS.pdf", "Resume_Shop.pdf")]
    assert all(re.fullmatch(r"Trying the format of Resume_(DS|Shop)\.pdf \(no AI\)(, page [2-9])?", x) for x in said)
    told.clear()
    engine.storage_state(tmp_path / "in", tmp_path / "out", say=told.append)
    assert not told                                                            # (it is known)
    write(tmp_path / "in", "Resume_Shop.pdf", size=10.7, beside=True)
    ai = fake(engine.open_storage(tmp_path / "in")[0])
    with pytest.raises(ModelUnavailable):                                      # (the stand-in knows no answer for these files)
        tailor(Job(POSTING, "Northwind"), tmp_path / "in", tmp_path / "out", ai.claude(), say=told.append)
    assert told[0] == "Reading your stored résumés" and "Trying the format of Resume_DS.pdf (no AI)" in told


def test_a_rehearsal_that_broke_down_says_nothing(tmp_path, monkeypatch):
    write(tmp_path, size=10.3)
    monkeypatch.setitem(proof.JOBS, "look", lambda c: 1 / 0)
    assert engine.storage_state(tmp_path, tmp_path / "out")["ready"]
    assert not (tmp_path / "out" / "formats.json").exists()                    # (and is asked again next time)


# ---- what a page made like it will not have ------------------------------------------------------------------------------
def test_a_photo_is_said_and_left_out(tmp_path):
    f, = _state(tmp_path, photo=True, beside=True)["formats"]
    assert f["ok"] and "The photo or picture on it is left out: a page made here holds text only." in f["notes"]
    top = white_space((tmp_path / "Resume_One.pdf").read_bytes())[1]
    _, _, look, pdf = _page(tmp_path)
    assert not witness.look(pdf, False).shapes[0].kind == "image" and white_space(pdf)[1] > top + 2      # (the place of its text)
    with pytest.raises(BadStorage, match="stands on a picture: put the text on plain white paper"):
        _state(tmp_path / "over", photo=True)


@pytest.mark.parametrize("habits, note", [
    (dict(apart=9.0, close=("Projects",)), "“Price Watch for Student Housing | Boise, ID” stands 13 pt below the row above it, others of its "
     "kind 22: on a page made like it all stand alike."),
    (dict(rule="contact"), "A line across it that is not under a section title is left out of a page made like it.")], ids=["space", "line"])
def test_what_stands_otherwise_on_a_page_made_like_it_is_said(habits, note, tmp_path):
    f, = _state(tmp_path, **habits)["formats"]
    assert f["ok"] and note in f["notes"]


def _over(path: Path, paint) -> Path:
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792))
    paint(c)
    c.save()
    w = PdfWriter(clone_from=PdfReader(path))
    w.pages[0].merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0], over=False)
    w.write(path)
    return path


def test_drawings_and_underlined_words_are_said(tmp_path):
    """In a font the program does not have, nothing else would tell that they are lost."""
    sheet = witness.look(write(tmp_path, called="Calibri").read_bytes(), False)
    row = next(r for r in sheet.rows if "Set up a sheet" in r.text)
    _over(tmp_path / "Resume_One.pdf", lambda c: (
        c.rect(300, 60, 40, 40), c.rect(row.cells[0].x0, 792 - row.y - 1.6, 60, 0.5, stroke=0, fill=1)))
    notes = engine.storage_state(tmp_path)["formats"][0]["notes"]
    assert "A drawing on it is left out: a page made here holds text only." in notes
    assert any(n.startswith("“Set") and n.endswith("” is underlined on it: a page made here underlines links only.") for n in notes)
    write(tmp_path, called="Calibri")
    _over(tmp_path / "Resume_One.pdf", lambda c: (
        c.setFillColorRGB(0.8, 0.9, 1), c.rect(40, 792 - row.y - 4, 500, 15, stroke=0, fill=1)))
    with pytest.raises(BadStorage, match="stands on a coloured area"):
        engine.open_storage(tmp_path)


# ---- why a file cannot be used -------------------------------------------------------------------------------------
def _locked(path: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(draw(Habits()))))
    w.encrypt("a-password")
    w.write(path)


def _scan(path: Path) -> None:
    from PIL import Image
    Image.new("L", (612, 792), 200).save(path, "PDF")


def _joined(path: Path) -> None:
    """A "ti" joined to one sign, as Calibri has it: no character stands for it, so no page can be drawn with it."""
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(draw(Habits(last="Greeted 40 pa\ufb00ents of the ward a day")))))
    for font in w.pages[0]["/Resources"]["/Font"].values():
        if known := font.get_object().get("/ToUnicode"):
            known.get_object().set_data(known.get_object().get_data().replace(b"<FB00>", b"<00740069>"))
    w.write(path)


SAID = {
    "joined letters": (_joined, "letters are joined to one sign (“ti”): turn ligatures off in the program it was written in, and save it as a "
                                "PDF again"),
    "a password": (_locked, "it has a password: save it as a PDF without one"),
    "nothing in it": (lambda p: p.write_bytes(b""), "the file is empty: save your résumé as a PDF again and use that file"),
    "a web page": (lambda p: p.write_bytes(b"<html>Priya</html>"),
                   "it is not a PDF, only its name says so: open it in the program it was written in and save it as a PDF"),
    "a broken file": (lambda p: p.write_bytes(draw(Habits())[:900]),
                      "it cannot be opened, the file is damaged: save your résumé as a PDF again"),
    "a scan": (_scan, "it has no text, only a picture of it (a scan?): save it as a PDF from the program it was written in"),
}


@pytest.mark.parametrize("case", SAID)
def test_the_reason_a_file_is_not_used(case, tmp_path):
    make, said = SAID[case]
    make(tmp_path / "Resume_One.pdf")
    with pytest.raises(BadStorage) as e:
        engine.open_storage(tmp_path)
    assert str(e.value) == f"No usable résumé in the storage — Resume_One.pdf: {said}"
