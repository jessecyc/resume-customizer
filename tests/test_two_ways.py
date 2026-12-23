"""What two files say or draw in two ways, and what a page made from both shows of it: one fact once, the person's own details as most
files have them, the links as the followed file has them. Each case was once a page that should not have passed, or a good file that
was refused."""
import os

import pytest
from ordinary import JOBS, MAIL, PROJECTS, SCHOOL, write
from test_row_by_row import BLUE, RUIZ, _files, _formats, _job, _notes, _pages

from resume_tailor import engine, proof
from resume_tailor.feedback import Want
from resume_tailor.planner import Scores

DEGREE = SCHOOL[2].partition(",")[0]
BEFORE = ("Treasure Valley Community College", "Ontario, OR", "Associate of Arts in Business", "May 2025", ["Dean's List in four terms"])
PHONE = "(555) 014-2276"
TOWN = ("Boise, ID", PHONE)
LEADS = ["Treasurer of the Hiking Club, kept a budget of $4,000", "Mentor of six new students in their first term"]


def _texts(folder, like: str, n: int = 3, best: tuple = ()) -> list[list[str]]:
    """The rows of the pages made like this file."""
    return [[p.row.text for p in page.parts] for _, page in _pages(folder, like, n, best)[1]]


def _contact(folder, like: str) -> tuple[str, list[str]]:
    """-> (the contact row of a page made like it, where its links lead)"""
    (_, page), = _pages(folder, like, 1)[1]
    return next(p.row.text for p in page.parts if p.kind == "contact"), [x[4] for x in page.links]


# ---- one fact, once ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said", ["{} (GPA {})", "{}, GPA {}"])
def test_every_page_has_the_university_with_the_grade_that_is_believed(said, tmp_path):
    """… whichever file it is made like, and in whatever way the grade is written behind the degree."""
    learned = ["Coursework: Statistics, Accounting", "Coursework: Market Research, Econometrics", "Coursework: Market Research, Econometrics"]
    _files(tmp_path, *(dict(degree=said.format(DEGREE, grade), studies=[course], before=BEFORE if n < 3 else (), jobs=JOBS[n % 2:])
                       for n, (grade, course) in enumerate(zip(("3.6", "3.7", "3.7"), learned), 1)))
    assert not any(_formats(tmp_path).values())
    for n in (1, 2, 3):
        for rows in _texts(tmp_path, f"Resume_{n}"):
            assert sum(SCHOOL[0] in x and "Library" not in x for x in rows) == 1
            assert any("GPA 3.7" in x for x in rows) and not any("GPA 3.6" in x for x in rows)


MATHS = [(f"Mathematics ({name}), GPA {grade}", end) for name, grade, end in (("M.Sc.", "3.9", "May 2027"), ("B.Sc.", "3.7", "May 2025"))]
THESIS = "Thesis on queues at the bakery counters of Boise"


@pytest.mark.parametrize("newer", [["Coursework: Stochastic Processes, Optimization"], []])
def test_two_degrees_at_one_school_are_two_though_only_brackets_tell_them_apart(newer, tmp_path):
    """The bachelor's thesis never stands under the master's degree; and an old file with the bachelor's alone can be followed."""
    (master, end), (bachelor, before) = MATHS
    _files(tmp_path, dict(degree=bachelor, end=before, studies=[THESIS]), dict(degree=master, end=end, studies=newer or [
        "Wrote a study of flight delays in the northwest"], before=(SCHOOL[0], "Boise, ID", bachelor, before, [THESIS] if newer else []), jobs=JOBS[1:]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for rows in _texts(tmp_path, like, 3, ("Thesis", "flight delays")):
            degrees = [i for i, x in enumerate(rows) if "Sc.)" in x]
            assert [rows[i].split(")")[0] for i in degrees] == ["Mathematics (M.Sc.", "Mathematics (B.Sc."]
            assert THESIS not in rows[degrees[0]:degrees[1]]


@pytest.mark.parametrize("worth", [-30, 0, 30])
def test_no_degree_is_left_out_because_the_job_does_not_ask_for_it(worth, tmp_path):
    """The newer degree stands on every page, made like the file that has it or like the older one."""
    (master, end), (bachelor, before) = MATHS
    _files(tmp_path, dict(degree=bachelor, end=before, studies=[THESIS]), dict(degree=master, end=end, studies=["Coursework: Optimization"], before=(
        SCHOOL[0], "Boise, ID", bachelor, before, [THESIS]), jobs=JOBS[1:]))
    bank, style = engine.open_storage(tmp_path)
    scores = {i: worth if "Optimization" in bank.line(i).text else 80 for i in bank.line_ids}
    for like in ("Resume_1", "Resume_2"):
        plan, _ = engine.choose(bank, style, Scores(scores, {}, {}, like), Want(like=like))
        assert "M.Sc." in dict(plan.sections)["EDUCATION"][0].header.header.text


def test_a_degree_without_a_line_beside_one_with_a_line_is_no_reason(tmp_path):
    (master, end), (bachelor, before) = MATHS
    _files(tmp_path, *(dict(degree=master, end=end, studies=["Coursework: Optimization"], before=(SCHOOL[0], "Boise, ID", bachelor, before, []),
                            jobs=x) for x in (JOBS, JOBS[1:])))
    assert not any(_formats(tmp_path).values())


def test_one_section_under_two_titles_stands_on_a_page_once(tmp_path):
    """AWARDS in one file, HONORS & AWARDS in the other: a page has the title of the file it is made like."""
    _files(tmp_path, dict(jobs=JOBS[:2], more={"Awards": ["Dean's Prize for the best paper of the year"]}), dict(jobs=JOBS[:2], more={
        "Honors & Awards": ["First prize at the regional chess cup, 40 teams"]}))
    assert not any(_formats(tmp_path).values())
    bank, style = engine.open_storage(tmp_path)
    for like, title in (("Resume_1", "AWARDS"), ("Resume_2", "HONORS & AWARDS")):
        for closest in ("Resume_1", "Resume_2"):
            plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 60), {}, {}, closest), Want(like=like))
            page = proof.read("the page", engine.draw(bank, look, plan)[0])
            assert [x for x in page.titles if "AWARDS" in x] == [title]


@pytest.mark.parametrize("title", ["Skills", "Skills & Activities"])
def test_an_office_among_the_skills_and_in_a_section_stands_on_a_page_once(title, tmp_path, monkeypatch):
    monkeypatch.setattr("ordinary.SKILLS", [("Tools", "Excel, Tableau, Canva"), ("Activities", "Hiking Club (treasurer), Chess Club")])
    _files(tmp_path, dict(called_so={"Skills": title}))
    monkeypatch.setattr("ordinary.SKILLS", [("Tools", "Excel, Tableau, Canva")])
    habits = dict(more={"Leadership": LEADS}, jobs=JOBS[:2], called_so={"Skills": title})
    os.utime(write(tmp_path, "Resume_2.pdf", **habits), (1_750_000_200,) * 2)
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for rows in _texts(tmp_path, like, 3, ("Hiking Club",)):
            assert sum("Hiking Club" in x for x in rows) == 1


def test_a_semester_abroad_under_two_titles_is_no_question_of_room(tmp_path):
    leeds = ("University of Leeds", "Leeds, England", "Exchange Student", "Jan 2025 – May 2025", ["Coursework: European Markets, Trade Law"])
    _files(tmp_path, dict(before=leeds), dict(jobs=JOBS[1:], more={"International Experience": [leeds]}))
    for said in _formats(tmp_path).values():
        assert "no room" not in said and (not said or "not under titles of one kind" in said)


def test_an_office_in_a_line_of_activities_and_in_a_section_stands_on_a_page_once(tmp_path):
    _files(tmp_path, dict(studies=[SCHOOL[4][0], "Activities: Treasurer of the Hiking Club, Mentor of new students, Chess Club"]), dict(
        more={"Leadership": LEADS}, jobs=JOBS[:2]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for rows in _texts(tmp_path, like, 4, ("Hiking Club",)):
            assert sum("Hiking Club" in x for x in rows) == 1


def test_projects_of_two_files_stand_under_one_title(tmp_path):
    """One file says "Projects", the other one "Academic Projects": no page has both."""
    _files(tmp_path, dict(projects=PROJECTS[:1]), dict(projects=PROJECTS[1:], called_so={"Projects": "Academic Projects"}))
    assert not any(_formats(tmp_path).values())
    for like, title in (("Resume_1", "PROJECTS"), ("Resume_2", "ACADEMIC PROJECTS")):
        for rows in _texts(tmp_path, like):
            assert [x for x in rows if x.endswith("PROJECTS")] == [title]


def test_a_season_behind_the_name_stays_where_the_followed_file_has_it(tmp_path):
    """The other file says the same project in two rows: a page keeps the form of the file it is made like."""
    lines = ["Built a map of free parking near the campus in 24 hours", "Won the second prize of 31 teams for it"]
    bot = ("Menu Bot (Fall 2024)", "", "", "", ["Wrote a bot that reads menus aloud for blind guests"])
    _files(tmp_path, dict(projects=[("Free Parking Map (Spring 2025)", "", "", "", lines), bot]), dict(projects=[(
        "Free Parking Map", "Boise, ID", "Class Project", "Spring 2025", lines), PROJECTS[1]]))
    assert not any(_formats(tmp_path).values())
    for like, name in (("Resume_1", "Free Parking Map (Spring 2025)"), ("Resume_2", "Free Parking Map | Boise, ID")):
        for rows in _texts(tmp_path, like, 2, ("free parking",)):
            assert [x for x in rows if x.startswith("Free Parking Map")] == [name]


def test_titles_in_capitals_and_in_words_do_not_make_two_things_of_one(tmp_path):
    _files(tmp_path, dict(), dict(titles="words", jobs=JOBS[1:], more={"Leadership": LEADS}))
    assert not any(_formats(tmp_path).values()) and not any("two ways" in x for x in _notes(tmp_path))


def test_volunteer_work_stands_newest_first(tmp_path):
    old, new = (("Foothills Food Bank", "Nampa, ID", "Driver", "Jan 2022 – Apr 2022", ["Drove 90 boxes of food to 40 homes each week"]),
                ("Owyhee Shelter", "Boise, ID", "Night Helper", "Sep 2024 – Dec 2024", ["Kept the house of 30 guests open on 22 nights"]))
    oldest = ("Nampa Library", "Nampa, ID", "Reader", "Sep 2021 – Dec 2021", ["Read to 12 children on Saturdays"])
    _files(tmp_path, dict(jobs=JOBS[:2], more={"Volunteer Experience": [old, oldest]}), dict(jobs=JOBS[:2], more={"Volunteer Experience": [new]}))
    assert not any(_formats(tmp_path).values())
    both = 0
    for rows in _texts(tmp_path, "Resume_1", 3, ("40 homes", "22 nights")):
        here = [x for x in rows if x.startswith((old[0], new[0]))]
        both += len(here) == 2
        assert [x[:6] for x in here] in (["Owyhee", "Foothi"], ["Owyhee"], ["Foothi"])
    assert both


def test_a_section_that_only_the_closest_file_has_stops_no_format(tmp_path):
    """The rehearsal tries it: a job may be closest to the file whose section this one lacks."""
    _files(tmp_path, dict(), dict(jobs=JOBS[1:], more={"Leadership": LEADS}), dict(jobs=JOBS[:2], more={"Volunteer Experience": [JOBS[2]]}))
    assert not any(_formats(tmp_path).values())
    bank, style = engine.open_storage(tmp_path)
    engine.rehearsed(bank, style, None)
    stored = [(r.path.name, r.data) for r in bank.resumes]
    for like in ("Resume_1", "Resume_2", "Resume_3"):
        for closest in ("Resume_1", "Resume_2", "Resume_3"):
            of_it = {i: 90 if closest in bank.line(i).sources else 20 for i in bank.line_ids}
            plan, look = engine.choose(bank, style, Scores(of_it, {}, {}, closest), Want(like=like))
            assert not [c for c in proof.prove(engine.draw(bank, look, plan)[0], stored, like, ("picture",))[0] if not c.ok]


# ---- the person's own details --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_of_two_addresses_the_newer_one_is_believed_whatever_the_files_are_called(order, tmp_path):
    mails = ["priya.old@example.org", "priya.new@example.org"]
    _files(tmp_path, *(dict(links=BLUE, contact=(*TOWN, f"‹{mails[i]}›"), jobs=JOBS[i:]) for i in order))
    newest = mails[order[1]]
    assert {_contact(tmp_path, like)[0] for like in ("Resume_1", "Resume_2")} == {" | ".join((*TOWN, newest))}
    assert any(mails[order[0]] in x and x.endswith(newest) for x in _notes(tmp_path))


def test_most_files_decide_in_whatever_order_they_write_it(tmp_path):
    old, new = "priya.old@example.org", "priya.new@example.org"
    _files(tmp_path, dict(links=BLUE, contact=(*TOWN, f"‹{new}›")), dict(links=BLUE, contact=(f"‹{new}›", *TOWN), jobs=JOBS[1:]), dict(
        links=BLUE, contact=(*TOWN, f"‹{old}›"), jobs=JOBS[:2]))
    assert all(new in _contact(tmp_path, like)[0] for like in ("Resume_1", "Resume_2", "Resume_3"))


def test_an_old_profile_does_not_stay_because_the_newest_file_has_none(tmp_path):
    _files(tmp_path, *(dict(links=BLUE, contact=(*TOWN, f"‹{MAIL}›", *x), jobs=j) for x, j in (
        (["‹github.com/priya-old›"], JOBS), (["‹github.com/priya-new›"], JOBS[1:]), ([], JOBS[:2]))))
    assert ["github.com/priya-old" in _contact(tmp_path, f"Resume_{n}")[0] for n in (1, 2, 3)] == [False] * 3
    assert "github.com/priya-new" in _contact(tmp_path, "Resume_2")[0]


@pytest.mark.parametrize("others", [["github.com/priyac"], ["github.com/priyac/portfolio", "github.com/priyac"]])
def test_two_addresses_at_one_site_are_two(others, tmp_path):
    def row(some: list[str]) -> tuple:
        return (*TOWN, f"‹{MAIL}›", *(f"‹{x}=>https://{x}›" for x in some))
    _files(tmp_path, dict(links=BLUE, contact=row(["github.com/priyac", "github.com/priyac/portfolio"])), *(
        dict(links=BLUE, contact=row(others), jobs=x) for x in (JOBS[1:], JOBS[:2])))
    assert not any(_formats(tmp_path).values()) and not any("has another address" in x for x in _notes(tmp_path) if len(others) == 2)


def test_a_word_that_is_a_link_and_the_address_itself_are_one_detail(tmp_path):
    """ "LinkedIn" here, "linkedin.com/in/priya" there: each page writes it as the file it is made like."""
    word, written = "‹LinkedIn=>https://linkedin.com/in/priya›", "‹linkedin.com/in/priya=>https://linkedin.com/in/priya›"
    _files(tmp_path, *(dict(links=BLUE, contact=(*TOWN, f"‹{MAIL}›", x), jobs=JOBS[n:]) for n, x in enumerate((word, written, written))))
    assert not any(_formats(tmp_path).values()) and not any("linkedin" in x.lower() for x in _notes(tmp_path))
    for like, last in (("Resume_1", "LinkedIn"), ("Resume_2", "linkedin.com/in/priya"), ("Resume_3", "linkedin.com/in/priya")):
        row, leads = _contact(tmp_path, like)
        assert row.endswith(last) and "https://linkedin.com/in/priya" in leads


def test_a_file_with_more_links_and_another_town_stops_only_itself(tmp_path):
    _files(tmp_path, dict(links=BLUE, contact=("Reno, NV", PHONE, f"‹{MAIL}›", "‹linkedin.com/in/priya›", "‹github.com/priyac›")), *(
        dict(contact=(*TOWN, MAIL), jobs=x) for x in (JOBS[1:], JOBS[:2])))
    state = _formats(tmp_path)
    assert "“Reno, NV” here, “Boise, ID” there" in state["Resume_1"] and state["Resume_2"] == state["Resume_3"] == ""


def test_the_notes_on_the_contact_lines_are_true(tmp_path):
    """What a note says of the pages is what the pages show."""
    _files(tmp_path, dict(links=BLUE, contact=("Open to work until June 2024", *TOWN, f"‹{MAIL}›")), dict(
        links=BLUE, contact=(*TOWN, f"‹{MAIL}›"), jobs=JOBS[1:]), dict(links=BLUE, contact=(*TOWN, f"‹{MAIL}›", "‹github.com/priyac›"), jobs=JOBS[:2]))
    assert not any(_formats(tmp_path).values())
    rows = {n: _contact(tmp_path, f"Resume_{n}")[0] for n in (1, 2, 3)}
    assert ["github" in rows[n] for n in rows] == [True, False, True] and not any("Open to work" in x for x in rows.values())
    assert [x.partition(": ")[2] for x in _notes(tmp_path)] == [
        "tailored résumés show it", "tailored résumés leave it out; write the contact lines the same way in all files",
        "a page made like Resume_2.pdf does not show it"]


# ---- links as the followed file has them ---------------------------------------------------------------------------------
@pytest.mark.parametrize("one, other", [(dict(links=BLUE, lined=True), dict(links=(0.0, 0.0, 0.0))), (dict(links=BLUE), dict(links=(0.0, 0.0, 0.0), lined=True))])
def test_a_link_of_another_file_looks_like_the_links_of_the_followed_one(one, other, tmp_path):
    """Its colour and the line under it."""
    contact = (*TOWN, f"‹{MAIL}›")
    _files(tmp_path, dict(**one, contact=contact, jobs=[JOBS[0], JOBS[2]]), dict(**other, contact=contact, jobs=[RUIZ, JOBS[2]]))
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 2, ("Ruiz",))[1]:
        links = [(g.color, x[4]) for p in page.parts for x in page.links for g in p.left.glyphs
                 if g.ch.strip() and x[0] - 0.5 < (g.x0 + g.x1) / 2 < x[2] + 0.5 and x[1] < g.y < x[3]]
        assert len({to for _, to in links}) == 2 and {c for c, _ in links} == {tuple(round(255 * v) for v in BLUE)}
        assert [len(page.signs[k]) for k in ("underline", "no underline")] == ([2, 0] if one.get("lined") else [0, 2])


def test_a_link_has_the_colour_of_the_links_in_such_rows(tmp_path):
    """A plain e-mail address beside blue underlined links in the body: what comes in from another file is blue and underlined, too."""
    contact, link = (*TOWN, f"‹{MAIL}›"), "‹Code=>https://example.org/code›"
    _files(tmp_path, dict(links=BLUE, lined="body", contact=contact, projects=[(f"{PROJECTS[0][0]} | {link}", *PROJECTS[0][1:]), PROJECTS[1]]), dict(
        links=(0.0, 0.0, 0.0), contact=contact, projects=[PROJECTS[0], (f"{PROJECTS[1][0]} | {link}", *PROJECTS[1][1:])], jobs=JOBS[1:]))
    assert not any(_formats(tmp_path).values()) and not any("never shows" in x for f in engine.storage_state(tmp_path)["formats"] for x in f["notes"])
    for _, page in _pages(tmp_path, "Resume_1", 2, ("rents of 310",))[1]:
        rows = [p for p in page.parts if "Code" in p.row.text]
        assert rows and all({g.color for g in p.left.glyphs if g.ch in "Code" and g.x0 > p.left.x0 + 150} == {
            tuple(round(255 * v) for v in BLUE)} for p in rows) and len(page.signs["underline"]) == len(rows)


def test_only_the_links_that_are_underlined_there_are_underlined_here(tmp_path):
    contact = (*TOWN, f"‹{MAIL}›")
    _files(tmp_path, dict(links=BLUE, lined="mail", contact=contact, jobs=[RUIZ, JOBS[2]]), dict(links=BLUE, lined=True, contact=contact, jobs=JOBS))
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 2, ("Ruiz",))[1]:
        assert ([MAIL in q.row.text for _, q in page.signs["underline"]], len(page.signs["no underline"])) == ([True], 1)


@pytest.mark.parametrize("size", [9.5, 10.5, 12.0])
def test_a_line_that_hangs_low_under_a_link_is_its_underline(size, tmp_path):
    """LaTeX draws it below the feet of "p", "y" and "g"."""
    names = [(f"{PROJECTS[0][0]} | ‹Slides by Priya=>https://example.org/s›", *PROJECTS[0][1:]), PROJECTS[1]]
    _files(tmp_path, *(dict(size=size, margin=40.0, links=BLUE, lined="deep", contact=(*TOWN, f"‹{MAIL}›", "‹LinkedIn=>https://linkedin.com/in/priya›"),
                            projects=names, jobs=x) for x in (JOBS, JOBS[1:])))
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 1, ("38 percent",))[1]:
        assert len(page.signs["underline"]) == 3 and not page.signs["no underline"]


def test_a_link_of_one_letter_is_a_link(tmp_path):
    _files(tmp_path, *(dict(links=BLUE, lined=True, contact=(*TOWN, f"‹{MAIL}›", "‹X=>https://x.com/priya›"), jobs=x) for x in (JOBS, JOBS[1:])))
    assert not any(_formats(tmp_path).values())
    row, leads = _contact(tmp_path, "Resume_1")
    assert row.endswith("| X") and "https://x.com/priya" in leads
