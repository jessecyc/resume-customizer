"""Reading the stored résumés, and what the program does with files that are odd, damaged or disagree."""
import datetime as dt
import itertools
import random
from dataclasses import replace
from pathlib import Path

import pytest
from made_up import CONTACT, HARBOR_A, NAME, RESUMES, with_line, write_resumes

from resume_tailor import audit, engine, feedback, planner
from resume_tailor.errors import BadStorage, NotApproved
from resume_tailor.reader import plain, read_resume
from resume_tailor.storage import load, parse_dates


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    return write_resumes(tmp_path_factory.mktemp("stored"))


def test_a_stored_resume_is_read_whole(stored):
    r = read_resume(stored / "Resume_Water.pdf")
    assert [s.kind for s in r.sections] == ["education", "skills", "work", "project"]
    assert plain(r.name) == "Mara J. Ellison" and [x.uri for x in r.contact[0] if x.uri] == [
        "mailto:mara@example.org", "https://www.example.org/mara"]
    first = r.sections[2].entries[0]
    assert first.header.text == ("Harbor & Mills (Regional Engineering Office) | Portland, ME / Design Intern | Tools: Civil 3D, "
                                 "SWMM | Oct. 2025 – Feb. 2026")
    assert [x.text for x in first.bullets] == list(HARBOR_A[1])


def _hand_made(path: Path, rows) -> Path:
    """rows: (x, y from the top, font, size, text), stored in the given order."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    for x, y, font, size, text in rows:
        c.setFont(font, size)
        c.drawString(x, 792 - y, text)
    c.save()
    return path


EDITED = [(250, 40, "Times-Bold", 16, "Mara J. Ellison"), (31, 75, "Helvetica-Bold", 12, "PROFESSIONAL EXPERIENCE"),
          (31, 90, "Helvetica-Bold", 11, "Harbor & Mills"), (36, 103, "Helvetica-Oblique", 10, "Design Intern"),
          (50, 116, "Helvetica", 10, "\u2022"), (67, 116, "Helvetica", 10, "Planned the pipes of an add-"),
          (90, 55, "Times-Roman", 10, "mara@example.org"),
          # added later: stored at the end of the file, shown in the middle of the page
          (500, 90, "Helvetica-Bold", 11, "Portland, ME"), (67, 129, "Helvetica", 10, "on district with a 9-"),
          (67, 142, "Helvetica", 10, "member team."), (480, 103, "Helvetica-Oblique", 10, "Sep. 2025")]


def test_an_edited_pdf_is_read_as_the_page_shows_it(tmp_path):
    """The order the PDF stores its text in, line-end hyphens and invisible filler spaces do not matter."""
    rows = EDITED + [(67 + 2.4 * i, 142, "Helvetica", 10, " ") for i in range(25)]
    e = read_resume(_hand_made(tmp_path / "edited.pdf", rows)).sections[0].entries[0]
    assert e.header.text == "Harbor & Mills | Portland, ME / Design Intern | Sep. 2025"
    assert e.bullets[0].text == "Planned the pipes of an add-on district with a 9-member team."


def test_a_page_that_fits_no_pattern_is_refused_not_guessed(tmp_path):
    with pytest.raises(BadStorage, match="fits none of the parts a résumé here has: under a section title, write"):
        read_resume(_hand_made(tmp_path / "odd.pdf", EDITED + [(200, 300, "Helvetica", 10, "A floating remark")]))
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 nothing")
    with pytest.raises(BadStorage):
        read_resume(tmp_path / "broken.pdf")


def test_a_second_page_is_the_reason_that_is_said(stored, tmp_path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "Resume_Long.pdf"), pagesize=(612, 792))
    for text in ("Mara J. Ellison", "and more of the same"):
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    bank = load([*stored.glob("*.pdf"), tmp_path / "Resume_Long.pdf"])
    assert bank.skipped == [("Resume_Long.pdf", "it has 2 pages, and a résumé here has one: use a version of it with one page")]
    assert len(bank.resumes) == len(RESUMES)


def test_dates():
    assert parse_dates("Jun. 2024 – Nov. 2024") == (dt.date(2024, 6, 1), dt.date(2024, 11, 1))
    assert parse_dates("Mar 2025 - Present")[1].year == 9999 and parse_dates("Portland, ME") is None


# ---- one job told differently in several résumés -------------------------------------------------------------------
def _harbor(bank):
    e = next(e for e in bank.entries if e.name.startswith("Harbor"))
    return e, {ln.id: ln for ln in e.lines}


def test_every_wording_is_a_candidate_of_its_own(stored):
    """The same job in three résumés is one entry; a line written differently is another line, and both can be chosen."""
    bank, _ = engine.open_storage(stored)
    e, lines = _harbor(bank)
    assert set(e.seen_in) == set(RESUMES) and len(e.lines) == 4 and len(e.headers) == 2
    assert set(HARBOR_A[1]) < {ln.text for ln in e.lines}
    pairs = [sorted(p, key=lambda i: lines[i].text) for p in bank.overlaps if p <= set(lines)]
    told = {tuple(lines[i].text.split()[0] for i in p) for p in pairs}
    assert told == {("Modelled", "Sized"), ("Drew", "Prepared")}        # the same achievement in other words: never both
    assert len(bank.entries) == 13 and not bank.skipped


def test_a_really_different_line_of_the_same_job_is_never_dropped(tmp_path):
    """A line about other work at the same employer overlaps with nothing: it may stand beside each of the others."""
    other = ("Surveyed 5 kilometers of river bank with a total station and a drone, processed the point clouds, and delivered "
             "the terrain model that every later design of the office's flood wall was built on.")
    write_resumes(tmp_path, content=with_line("Resume_Site", "Harbor & Mills", 0, other))
    bank, style = engine.open_storage(tmp_path)
    e, lines = _harbor(bank)
    mine = next(i for i, ln in lines.items() if ln.text == other)
    first = next(i for i, ln in lines.items() if ln.text.startswith("Modelled"))
    assert len(e.lines) == 4 and not any(mine in p for p in bank.overlaps)
    from made_up import analysis
    from resume_tailor.analyst import scores_of
    plan, _ = engine.choose(bank, style, scores_of(analysis(bank, "Surveyed|point clouds|terrain|flood wall|Modelled|detention|crossing|ten-year"), bank, ""))
    assert {mine, first} <= set(plan.line_ids)


def test_a_line_changed_in_one_word_is_still_another_line(tmp_path):
    text = HARBOR_A[1][0].replace("lowered", "reduced")
    write_resumes(tmp_path, content=with_line("Resume_Site", "Harbor & Mills", 0, text))
    bank, _ = engine.open_storage(tmp_path)
    e, lines = _harbor(bank)
    a, z = (next(i for i, ln in lines.items() if ln.text == t) for t in (HARBOR_A[1][0], text))
    assert a != z and frozenset((a, z)) in bank.overlaps


@pytest.mark.parametrize("wanted", ["HEC-RAS|flood|river", "bridge|SAP2000|steel", "budget|schedule|council|client", "nothing at all"])
def test_never_one_achievement_twice_and_always_exactly_one_page(stored, wanted):
    from made_up import analysis
    from resume_tailor import proof
    from resume_tailor.analyst import scores_of
    bank, style = engine.open_storage(stored)
    plan, like = engine.choose(bank, style, scores_of(analysis(bank, wanted), bank, ""))
    ids = set(plan.line_ids)
    assert not any(p <= ids for p in bank.overlaps)
    pdf, _ = engine.draw(bank, like, plan)
    from pypdf import PdfReader
    import io
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 1
    checks, _ = proof.prove(pdf, [(r.path.name, r.data) for r in bank.resumes])
    assert [c.id for c in checks if not c.ok] == []


@pytest.mark.parametrize("names", [tuple(RESUMES), ("Resume_Design", "Resume_Site"), ("Resume_Site",)], ids=len)
def test_no_number_of_notes_leaves_no_page(tmp_path, monkeypatch, names):
    """An auditor may call any two lines of different résumés the same achievement, as often as it likes: each of your
    résumés by itself stays a possible page. (All such pairs at once, and many of them by chance.)"""
    from made_up import analysis
    from resume_tailor.analyst import scores_of
    bank, style = engine.open_storage(write_resumes(tmp_path, names))
    lines = [ln.id for e in bank.entries for ln in e.lines]
    pairs = [frozenset(p) for p in itertools.combinations(lines, 2)]
    dice, scores = random.Random(7), scores_of(analysis(bank), bank, "")
    for share in (1.0, 0.9, 0.7, 0.7, 0.5, 0.5, 0.3, 0.3, 0.15):
        audit.note_pairs(tmp_path / f"{share}", bank, {p: True for p in pairs if dice.random() < share}, "an auditor")
        noted = {p for p, same in audit.judged(tmp_path / f"{share}", bank).items() if same}
        assert not any(bank.together(*p) for p in noted) and (noted or len(names) == 1)
        plan, _ = engine.choose(replace(bank, overlaps=bank.overlaps | noted), style, scores)
        assert not any(p <= set(plan.line_ids) for p in noted)
    monkeypatch.setattr(planner, "KEEP", 1)                  # (the search keeps the best parts only: here it goes astray often)
    pairs = [p for p in pairs if not bank.together(*p)]
    for share in (0.2, 0.4, 0.4, 0.6, 0.6) * 6:
        noted = {p for p in pairs if dice.random() < share}
        plan, _ = engine.choose(replace(bank, overlaps=bank.overlaps | noted), style, scores)
        assert not any(p <= set(plan.line_ids) for p in noted)


def test_why_no_page_is_possible_is_said_in_plain_words(stored):
    from made_up import analysis
    from resume_tailor.analyst import scores_of
    bank, style = engine.open_storage(stored)
    for kind, words in (("skills", "the skills list needs 3 lines, and 6 of its 6 are left out"),
                        ("work", "the section “.*” has at least 2 entries on your résumés, and only 0 can be shown — Harbor & Mills "
                                 ".* needs 2 lines, and 4 of its 4 are left out")):
        hide = {ln.id for e in bank.entries if e.kind == kind for ln in e.lines}
        with pytest.raises(NotApproved, match=f"No page is possible: {words}"):
            engine.choose(bank, style, scores_of(analysis(bank), bank, ""), feedback.Want(hide=hide))
    e = next(e for e in bank.entries if e.kind == "skills")
    apart = {frozenset(p) for p in itertools.combinations([ln.id for ln in e.lines], 2)}
    with pytest.raises(NotApproved, match="the skills list needs 3 lines, and no 3 of the 6 that are left may stand together"):
        engine.choose(replace(bank, overlaps=apart), style, scores_of(analysis(bank), bank, ""))


# ---- a folder with something wrong in it ---------------------------------------------------------------------------
def test_the_storage_says_what_it_does_not_use(stored, tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    for p in stored.glob("*.pdf"):
        (folder / p.name).write_bytes(p.read_bytes())
    (folder / "transcript.pdf").write_bytes(b"%PDF-1.4")
    (folder / "scan.pdf").write_bytes(b"%PDF-1.4")
    bank = load(folder)
    assert len(bank.resumes) == 3 and {n for n, _ in bank.skipped} == {"transcript.pdf", "scan.pdf"}
    write_resumes(folder, ["Resume_Water"], name=[replace(NAME[0], text="Sam Other")])
    with pytest.raises(BadStorage, match="different people"):
        load(folder)
    with pytest.raises(BadStorage, match="does not exist"):
        load(tmp_path / "nowhere")
    (tmp_path / "empty").mkdir()
    with pytest.raises(BadStorage, match="no PDF"):
        load(tmp_path / "empty")


def test_white_text_and_odd_signs_in_a_stored_file_are_refused(tmp_path):
    """What nobody can see on a stored résumé must not come out as text (or as a white line) on a tailored one."""
    import damage
    g = damage.good()
    for n, pdf in enumerate((g.runs("SWMM", color=(1.0, 1.0, 1.0)), g.words("SWMM", "SW\u00adMM"))):
        folder = write_resumes(tmp_path / str(n), ["Resume_Water", "Resume_Site"])
        (folder / "Resume_Odd.pdf").write_bytes(pdf)
        bank = load(folder)
        assert [n for n, _ in bank.skipped] == ["Resume_Odd.pdf"], bank.skipped


def test_another_phone_number_on_one_resume_is_said_and_never_used(tmp_path):
    write_resumes(tmp_path)
    other = [[replace(CONTACT[0][0], text="Tel: (+44)700-000-000 | Email: "), *CONTACT[0][1:]]]
    write_resumes(tmp_path, ["Resume_Design"], contact=other)                   # (the first file of the folder)
    same = [[replace(CONTACT[0][0], text="Tel: (555)010-0142 | Email: "), *CONTACT[0][1:]]]
    write_resumes(tmp_path, ["Resume_Site"], contact=same)                      # only written differently: no conflict
    bank, style = engine.open_storage(tmp_path)
    assert len(bank.conflicts) == 1 and "Resume_Design.pdf has another phone number ((+44)700-000-000)" in bank.conflicts[0]
    from made_up import analysis
    from resume_tailor.analyst import scores_of
    plan = planner.Planner(bank, style, scores_of(analysis(bank), bank, "")).plan()
    assert "+44" not in audit.plain_text(plan.sections, bank)


def test_a_resume_in_another_font_is_left_out_with_the_reason(tmp_path):
    """It could never be copied "in exactly the same format" — said before an AI is asked."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject
    folder = write_resumes(tmp_path / "in")
    pdf = folder / "Resume_Design.pdf"
    w = PdfWriter(clone_from=PdfReader(pdf))
    for page in w.pages:
        for f in page["/Resources"]["/Font"].values():
            f = f.get_object()
            f[NameObject("/BaseFont")] = NameObject(str(f["/BaseFont"]).replace("Carlito-", "Arial-"))
            deep = f["/DescendantFonts"][0].get_object() if "/DescendantFonts" in f else f
            for o in (deep, deep["/FontDescriptor"].get_object()):
                for k in ("/BaseFont", "/FontName"):
                    if k in o:
                        o[NameObject(k)] = NameObject(str(o[k]).replace("Carlito-", "Arial-"))
    w.write(pdf)
    bank = engine.open_storage(folder)[0]
    assert [r.key for r in bank.resumes] == ["Resume_Site", "Resume_Water"]
    assert bank.skipped == [("Resume_Design.pdf", "it is set in Arial: a page can only be made in Calibri and Times New Roman "
                             "so far; change its font and save it as a PDF again")]
