"""The stored page is the measure, row by row: what a page made like it keeps, which formats are said to be not followed and in
which words, how one job written in two ways stays one job, and that nothing is torn apart. (The same for storages by chance:
test_by_chance.py. Damaged pages: damage.py.)"""
import os
import random
import re
from pathlib import Path

import pytest
from ordinary import DATINGS, JOBS, MAIL, MORE_JOBS, MORE_PROJECTS, PROJECTS, SCHOOL, STUDIES, SUMMARY, Habits, draw, in_the_middle, write

from resume_tailor import audit, engine, planner, proof, storage
from resume_tailor.checks import run_checks
from resume_tailor.errors import BadStorage
from resume_tailor.feedback import Want
from resume_tailor.planner import Picked, Plan, Scores
from resume_tailor.reader import plain, read_resume
from resume_tailor.render import ink
from resume_tailor.style import white_space

LONG = "Wrote a guide of the shop for new clerks and for the guests of the evening, who for years were seldom "
NO = "No page can be made in its format: "


def _files(folder: Path, *files: dict) -> Path:
    for i, habits in enumerate(files, 1):                    # (each saved a minute after the one before: the newest is believed)
        os.utime(write(folder, f"Resume_{i}.pdf", **habits), (1_750_000_000 + 60 * i,) * 2)
    return folder


def _formats(folder: Path) -> dict[str, str]:
    """file -> why no page can be made like it ("": one can)"""
    return {f["file"][:-4]: f["said"] for f in engine.storage_state(folder)["formats"]}


def _job(n: int, **other) -> tuple:
    return tuple({**dict(zip(("where", "place", "role", "dates", "lines"), JOBS[n])), **other}.values())


def _pages(folder: Path, like: str, n: int = 6, best: tuple = ()):
    """Pages in this format with the lines of all files, one for each of n sets of relevances by chance (best: what stands in the
    lines that suit the job most); every one is proven. -> (the bank, [(the plan, the page as the proof reads it)])"""
    bank, style = engine.open_storage(folder)
    stored, of, out = [proof.read(r.path.name, r.data) for r in bank.resumes], random.Random(like), []
    for _ in range(n):
        scores = {i: 95 if any(x in bank.line(i).text for x in best) else of.randint(0, 60 if best else 95) for i in bank.line_ids}
        plan, look = engine.choose(bank, style, Scores(scores, {}, {}, like), Want(like=like))
        pdf, specs = engine.draw(bank, look, plan)
        got = proof.prove(pdf, stored, like, ("picture",))[0] + run_checks(pdf, specs, plan, bank, look, {})
        assert [f"{c.id}: {c.detail}" for c in got if not c.ok] == []
        out.append((plan, proof.read("the page", pdf)))
    return bank, out


# ---- formats a page made here would not have: found by the proof, said in one sentence, and the lines are used all the same -----
NOT_FOLLOWED = {
    "dates at a tab stop": (dict(tab=450.0), "columns", "the dates and places at the right do not end at one edge (“Bachelor of Business "
                            "Administration in Market”); set them at a right-aligned tab stop."),
    "three texts side by side": (dict(rows="three"), "columns", "“Juniper Bakery Group Marketing Assistant | Ju” is a row of three texts side "
                                 "by side; let a row have two at most, one at the left edge and one at the right edge."),
    "stretched rows": (dict(justified=True, last=f"{LONG}told of the bread"), "columns", "its rows are stretched to the full width, like "
                       "“Wrote a guide of the shop for new clerks and ”; align the text at the left instead of justifying it."),
    "a larger row under the name": (dict(tagline="Student of Business"), "look", "“Student of Business” is not written like the other rows "
                                    "of its kind; give them one size and one colour."),
    "smaller skills at another indent": (dict(skills="small"), "signs", "“Tools: Excel, Tableau, Canva, Google Analytic” is not written like "
                                         "the other rows of its kind; give them one size and one colour."),
    "two lines under a title": (dict(rule="double"), "signs", "the lines under its section titles are not drawn once and all alike "
                                "(“EDUCATION”); draw one line under each title."),
    "titles in small capitals": (dict(small=9.0), "look", "“EDUCATION” has letters of two sizes (11.5 and 9 pt); give each row one size, "
                                 "without small capitals."),
    "a name in two sizes": (dict(name_sizes=(15.0, 20.0)), "look", "“Priya N. Castellano” has letters of two sizes (15 and 20 pt); give each "
                            "row one size, without small capitals."),
    "bullets with an indent at the right": (dict(indent=100.0), "columns", "its bullets have an indent at the right (“Planned and wrote 24 "
                                            "posts for three channels…” ends 101 pt before the right edge); take that indent away."),
    "a line above the titles": (dict(rule="above"), "signs", "its section titles have a line above them; draw the line under each title."),
    "space between the jobs, none between the projects": (
        dict(apart=9.0, close=("Projects",), projects=MORE_PROJECTS), "distances", "the space between its rows is uneven (“Sagebrush State "
        "University Library | Boise, I” stands 22.4 pt below the row above it, others of its kind 13.4); set one space between all entries, "
        "one between all bullets and one above all titles."),
    "a ring as bullet": (dict(bullet=("◦", "Tinos", 10.5, 0.0)), "signs", "its bullets are “◦”; use the round bullet “•”."),
    "a square as bullet": (dict(bullet=("▪", "Tinos", 10.5, 0.0)), "signs", "its bullets are “▪”; use the round bullet “•”."),
}


@pytest.mark.parametrize("habit", NOT_FOLLOWED)
def test_a_format_a_page_would_not_have_is_found_by_the_proof_and_said(habit, tmp_path):
    habits, check, said = NOT_FOLLOWED[habit]
    _files(tmp_path, habits)
    bank, style = engine.open_storage(tmp_path)
    plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}))
    checks = proof.prove(engine.draw(bank, look, plan)[0], [(r.path.name, r.data) for r in bank.resumes])[0]
    assert check in [c.id for c in checks if not c.ok]
    assert _formats(tmp_path) == {"Resume_1": NO + said}


def test_the_lines_of_a_file_that_is_not_followed_stand_on_the_pages_of_the_others(tmp_path):
    _files(tmp_path, dict(), dict(tab=450.0, jobs=[_job(0, lines=["Baked 80 loaves of bread before six each morning"]), *JOBS[1:]]))
    assert [bool(x) for x in _formats(tmp_path).values()] == [False, True]
    bank, pages = _pages(tmp_path, "Resume_1", 8)
    assert any(bank.line(i).sources == ["Resume_2"] for plan, _ in pages for i in plan.line_ids)


def test_a_role_in_bold_here_and_in_italics_there_is_written_as_in_the_file_that_is_followed(tmp_path):
    _files(tmp_path, dict(), dict(rows="bold"))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 2)[1]:
            assert {p.left.glyphs[0].bold for p in page.parts if p.left.text == "Barista"} <= {like == "Resume_2"}


def test_a_page_is_like_the_file_it_is_said_to_follow_not_like_any(tmp_path):
    _files(tmp_path, dict(), dict(margin=60.0))
    bank, style = engine.open_storage(tmp_path)
    plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}), Want(like="Resume_1"))
    pdf, stored = engine.draw(bank, look, plan)[0], [(r.path.name, r.data) for r in bank.resumes]
    refused = lambda like: [c.id for c in proof.prove(pdf, stored, like)[0] if not c.ok]                         # noqa: E731
    assert refused("Resume_1") == refused("") == [] and {"columns", "signs"} <= set(refused("Resume_2"))


def test_the_rehearsal_tries_the_lines_of_all_files_in_each_format(tmp_path, monkeypatch):
    drawn, real = [], engine.draw
    monkeypatch.setattr(engine, "draw", lambda bank, look, plan: drawn.append((look.model, tuple(plan.line_ids))) or real(bank, look, plan))
    _files(tmp_path, dict(size=10.6), dict(size=10.6, jobs=[_job(0, lines=[
        "Baked 80 loaves of bread before six each morning", "Kept the books of the bakery without one mistake"]), *JOBS[1:]]))
    assert not any(_formats(tmp_path).values())
    bank = engine.open_storage(tmp_path)[0]
    for r in bank.resumes:
        pages = [ids for like, ids in drawn if like == r.key]
        assert len(pages) == len(set(pages)) >= 3                              # (no page twice)
        assert all(r.key in bank.line(i).sources for i in pages[0])            # first its own lines
        assert any(r.key not in bank.line(i).sources for ids in pages[1:] for i in ids)


# ---- one job, two ways to write it ---------------------------------------------------------------------------------
@pytest.mark.parametrize("employer, role", [("Juniper Bakery Group", "Marketing Assistant"), ("Google", "Software Engineer")])
def test_a_job_in_two_rows_here_and_in_one_there_is_one_job(employer, role, tmp_path):
    jobs = [_job(0, where=employer, role=role), *JOBS[1:]]
    _files(tmp_path, dict(jobs=jobs), dict(jobs=jobs, rows="one"))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        bank, pages = _pages(tmp_path, like, 3)
        assert len([e for e in bank.entries if e.kind == "work"]) == len(JOBS)
        assert all(sum(employer in p.row.text for p in page.parts if p.kind in proof.HEAD) <= 1 for _, page in pages)


def test_a_heading_stands_in_the_rows_of_the_file_that_is_followed(tmp_path):
    """Though most files write it otherwise."""
    _files(tmp_path, dict(), dict(size=10.5), dict(rows="one"))
    for like in ("Resume_1", "Resume_3"):
        bank, pages = _pages(tmp_path, like, 2)
        theirs = {b.head[0].row.text for b in proof.read("it", next(r.data for r in bank.resumes if r.key == like)).blocks if b.head}
        for _, page in pages:
            assert {b.head[0].row.text for b in page.blocks if b.head} <= theirs


def test_a_row_under_the_name_stays_away_where_the_followed_file_has_none(tmp_path):
    _files(tmp_path, dict(tagline="Student of Business"), dict())
    assert _formats(tmp_path)["Resume_2"] == ""
    assert not any("Student of Business" in p.row.text for _, page in _pages(tmp_path, "Resume_2", 2)[1] for p in page.parts)


def test_what_letters_reach_above_and_below_their_row_is_known_before_a_page_is_drawn(tmp_path):
    """Else lines are chosen that fill a page only by the measure of other names and other last rows."""
    _files(tmp_path, dict(), dict(rows="one", skills="labels"))
    for like in ("Resume_1", "Resume_2"):
        bank, style = engine.open_storage(tmp_path)
        plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}, like), Want(like=like))
        pdf, specs = engine.draw(bank, look, plan)
        _, top, _, bottom = white_space(pdf)
        assert abs(specs[0].y - ink(specs[0].left)[0] - top) < 0.2
        assert abs(look.page[1] - specs[-1].y - ink(specs[-1].left)[1] - bottom) < 0.2


def _names(page) -> set[str]:
    return {b.head[0].left.text for b in page.blocks if b.head}


def test_a_shorter_name_with_the_same_dates_is_another_job_only_where_one_file_shows_both(tmp_path):
    short = _job(0, where="Juniper Bakery", role="Guide at the Window", lines=["Baked 80 loaves of bread before six each morning"])
    both = {"Juniper Bakery", "Juniper Bakery Group"}
    _files(tmp_path / "two", dict(), dict(jobs=[short, *JOBS[1:]]))
    assert not any(both <= _names(page) for like in ("Resume_1", "Resume_2") for _, page in _pages(tmp_path / "two", like)[1])
    bank, style = engine.open_storage(tmp_path / "two")
    plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}))
    jobs = [Picked(e, e.headers[0], e.lines) for e in bank.entries if e.name in both]
    seen = run_checks(engine.draw(bank, look, plan)[0], [], Plan([("EXPERIENCE", jobs)], 0, set()), bank, look, {})
    assert "may be one thing written in two ways" in next(c.detail for c in seen if c.id == "twice")
    _files(tmp_path / "one", dict(jobs=[JOBS[0], short, JOBS[1]]))
    assert not any(_formats(tmp_path / "one").values()) and both <= _names(_pages(tmp_path / "one", "Resume_1", 1)[1][0][1])


def test_two_roles_at_one_employer_are_two_entries_where_a_file_shows_them_so(tmp_path):
    second = _job(0, role="Junior Baker", dates="Jan 2025 – May 2025", lines=["Baked 80 loaves of bread before six each morning"])
    own_school = _job(1, where="Sagebrush State University")
    _files(tmp_path / "one", dict(jobs=[JOBS[0], second, own_school]))
    assert not any(_formats(tmp_path / "one").values())
    page = _pages(tmp_path / "one", "Resume_1", 1)[1][0][1]
    assert sum(b.head[0].left.text == "Juniper Bakery Group" for b in page.blocks if b.head) == 2
    assert sum(b.head[0].left.text == "Sagebrush State University" for b in page.blocks if b.head) == 2
    _files(tmp_path / "two", dict(), dict(jobs=[second, *JOBS[1:]]))           # (never shown together: never both)
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path / "two", like, 3)[1]:
            assert sum(b.head[0].left.text == "Juniper Bakery Group" for b in page.blocks if b.head) <= 1


@pytest.mark.parametrize("habits, said", [
    (dict(jobs=[JOBS[0], JOBS[1], JOBS[0]]), "“Juniper Bakery Group”"),
    (dict(jobs=[_job(0, lines=["Baked 80 loaves of bread each morning", "Baked 80 loaves of bread each morning."]), *JOBS[1:]]),
     "“Baked 80 loaves of bread each morning.”")], ids=["a job", "a line"])
def test_what_one_file_shows_twice_is_said_and_no_page_shows_it_twice(habits, said, tmp_path):
    _files(tmp_path, dict(), habits)
    assert _formats(tmp_path) == {"Resume_1": "", "Resume_2": f"{NO}{said} stands on it twice; leave it there once."}
    for _, page in _pages(tmp_path, "Resume_1", 4)[1]:
        assert sum("Juniper Bakery Group" in p.row.text for p in page.parts) == 1
        assert sum("80 loaves" in p.row.text for p in page.parts) <= 1


# (how one file tells it, how the other one does, and may both stand on one page?)
AUG, FALL, ONE, OTHER = "Jun 2025 – Aug 2025", "Sep 2024 – Dec 2024", ["Baked 80 loaves of bread before six each morning"], [
    "Kept the books of the shop without a mistake"]
TWO_ENTRIES = {
    "one employer in two spellings": (("Wal-Mart", "Clerk", AUG, ONE), ("Walmart", "Clerk", AUG, OTHER), False),
    "one in words and in letters": (("U.S. Forest Service", "Guide", AUG, ONE), ("US Forest Service", "Guide", AUG, OTHER), False),
    "one by its first letters": (("NDSU Bookstore", "Clerk", AUG, ONE), ("North Dakota State University Books", "Clerk", AUG, OTHER), False),
    "one name inside the other": (("Red River Zoo", "Clerk", AUG, ONE), ("Red River Zoological Society", "Clerk", AUG, OTHER), False),
    "with & Co.": (("JPMorgan Chase", "Teller", AUG, ONE), ("JP Morgan Chase & Co.", "Teller", AUG, OTHER), False),
    "one that went on": (("Lake Camp", "Guide", "Jun 2025 – Present", ONE), ("Agassiz Lake Summer Camp", "Guide", AUG, OTHER), False),
    "one with a season, one with months": (("Lake Camp", "Guide", "Summer 2025", ONE), ("Camp at the Lake", "Cook", AUG, OTHER), False),
    "two roles in the same months": (("Lake Camp", "Guide", AUG, ONE), ("Lake Camp", "Cook", AUG, OTHER), False),
    "one without dates": (("Lake Camp", "Guide", "", ONE), ("Camp at the Lake", "Guide", AUG, OTHER), False),
    "both without dates, a word in common": (("Seed Counter", "", "", ONE), ("Counting Seeds in Pictures", "", "", OTHER), False),
    "no word in common, but the same line": (("Red Door Shop", "Clerk", AUG, ONE), ("Hill Bakery", "Baker", AUG, [
        "Baked 80 loaves of bread before six on every morning"]), False),
    "a word in common, one during the other": (("Lake Camp", "Guide", "Jan 2025 – Dec 2025", ONE), ("Lake Bakery", "Baker", AUG, OTHER), False),
    "two at one's own school": (("Chess Club of Sagebrush State University", "Treasurer", "Sep 2024 – May 2025", ONE), (
        "Sagebrush State University Library", "Clerk", "Jan 2025 – Dec 2025", OTHER), True),
    "one at one's own school": (("Chess Club, Sagebrush State University", "Treasurer", "Sep 2024 – May 2025", ONE), (
        "Sagebrush State Chess Players", "Member", "Jan 2025 – Dec 2025", OTHER), False),
    "two jobs at one's own school, no dates": (("Chess Club of Sagebrush State University", "Treasurer", "", ONE), (
        "Sagebrush State University Library", "Clerk", "", OTHER), False),
    "one root": (("Campus Library", "Desk Clerk", AUG, ONE), ("NDSU Libraries", "Student Worker", "Jul 2025 – Dec 2025", OTHER), False),
    "one root and other months": (("Campus Library", "Desk Clerk", AUG, ONE), ("NDSU Libraries", "Student Worker", FALL, OTHER), True),
    "other names, other lines, the very same months": (("City of Fargo", "Lifeguard", AUG, ONE), (
        "Lakeside Pool", "Swim Instructor", AUG, OTHER), False),
    "other names, other lines": (("Red Door Shop", "Clerk", AUG, ONE), ("Hill Bakery", "Baker", "Jun 2025 – Dec 2025", OTHER), True),
    "other names, no dates": (("Red Door Shop", "Clerk", "", ONE), ("Hill Bakery", "Baker", "", OTHER), True),
    "one role, two employers, other months": (("Red Door Shop", "Clerk", AUG, ONE), ("Hill Bakery", "Clerk", FALL, OTHER), True),
    "a word in common, other months": (("Lake Camp", "Guide", AUG, ONE), ("Lake Bakery", "Baker", FALL, OTHER), True),
}


@pytest.mark.parametrize("case", TWO_ENTRIES)
def test_two_entries_that_no_file_shows_together_are_two_only_where_that_is_plain(case, tmp_path):
    """The maker and the proof say so each in its own words; and what the maker allows, the proof never refuses."""
    a, b, two = TWO_ENTRIES[case]
    _files(tmp_path, *(dict(jobs=[(where, "Boise, ID", role or "Class Project", *more), _job(2)]) for where, role, *more in (a, b)))
    bank = engine.open_storage(tmp_path)[0]
    x, y = (next(e for e in bank.entries if any(plain(h.header.left) == n for h in e.headers)) for n in (a[0], b[0]))
    if x is not y:                                           # (one entry with two headings: a page shows one of them)
        assert (frozenset((x.id, y.id)) not in bank.rivals) == two
    papers = [proof.read(r.path.name, r.data, picture=False) for r in bank.resumes]
    ways = [next(b for b in p.blocks if b.head and b.head[0].left.text == n) for p, n in zip(papers, (a[0], b[0]))]
    assert (not proof._one_thing(ways[:1], ways[1:], proof._schools_called(papers))) == two


# (the school, how one file tells it and how the other one does, with what; and may both stand on one page? A person's own school in a
# name says nothing — the whole name, its first letters, not a single word of it)
UNDATED = ("Boise, ID", "Class Project", "")
AT_SCHOOL = {
    "two clubs": ("Sagebrush State University", ("Chess Club of Sagebrush State University", *UNDATED), (
        "Sagebrush State University Garden", *UNDATED), True),
    "one club": ("Sagebrush State University", ("Chess Club, Sagebrush State University", *UNDATED), (
        "Sagebrush State Chess Players", *UNDATED), False),
    "by its first letters": ("Sagebrush State University", ("Plant Study, Sagebrush State University", *UNDATED[:2], AUG), (
        "Speaker, SSU Consulting Club", "", "", ""), True),
    "with a small word between them": ("University of Central Florida", ("UCF Robotics Team", *UNDATED), (
        "UCF Chess Society", *UNDATED[:2], AUG), True),
    "by a short name in brackets": ("North Dakota State University (NoDak)", ("NoDak Robotics Team", *UNDATED), (
        "NoDak Chess Society", *UNDATED[:2], AUG), True),
    "a map of its state": ("Ohio State University", ("Ohio Crash Map", "Boise, ID", "", ""), (
        "Dangerous Roads of Ohio", "Boise, ID", "", ""), False),
    "what it teaches": ("Berklee College of Music", ("Music Recommender", "Boise, ID", "", ""), (
        "App for Finding New Music", "Boise, ID", "", ""), False)}


@pytest.mark.parametrize("case", AT_SCHOOL)
def test_the_name_of_your_school_makes_no_two_things_one(case, tmp_path):
    school, a, b, two = AT_SCHOOL[case]
    _files(tmp_path, *(dict(school=school, projects=[(*x, lines), MORE_PROJECTS[2]]) for x, lines in ((a, ONE), (b, OTHER))))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        bank, pages = _pages(tmp_path, like, 3, (*ONE, *OTHER))
        assert any({a[0], b[0]} <= _names(page) for _, page in pages) == two


def test_a_job_at_your_school_is_one_job_with_and_without_its_dates(tmp_path):
    a = ("SSU Library", "Boise, ID", "Desk Clerk", "", JOBS[1][4])
    b = ("Sagebrush State University", "Boise, ID", "Circulation Assistant", "Sep 2024 – May 2025", ["Helped 280 readers a week to find a title"])
    _files(tmp_path, *(dict(jobs=[JOBS[0], x, JOBS[2]]) for x in (a, b)))
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 3, (*a[4], *b[4]))[1]:
            assert not any("Desk Clerk" in p.row.text for p in page.parts) or not any("Circulation" in p.row.text for p in page.parts)


def test_of_two_that_may_be_one_a_page_shows_the_better_one_and_you_are_told(tmp_path):
    a = ("JPMorgan Chase", "Fargo, ND", "Bank Teller", "Sep 2024 – May 2025", ["Counted the cash of 40 customers a day without a difference"])
    b = ("JP Morgan Chase & Co.", "Fargo, ND", "Bank Teller", "Sep 2024 – May 2025", ["Opened 210 accounts for new customers in one winter"])
    _files(tmp_path, dict(jobs=[JOBS[0], a]), dict(jobs=[JOBS[0], b]))
    state = engine.storage_state(tmp_path)
    assert not any(f["said"] for f in state["formats"]) and state["conflicts"] == [
        "“JPMorgan Chase | Fargo, ND / Bank Teller | Sep 2024 – May 2025” (Resume_1) and “JP Morgan Chase & Co. | Fargo, ND / Bank Teller | Sep "
        "2024 – May 2025” (Resume_2) may be one thing told in two ways: a page shows one of them. If it is one, write it the same way in all "
        "files; if not, show both on one of them"]
    pages = [_names(page) for like in ("Resume_1", "Resume_2") for _, page in _pages(tmp_path, like)[1]]
    assert not any({a[0], b[0]} <= names for names in pages) and all(any(n in names for names in pages) for n in (a[0], b[0]))


def test_two_projects_in_the_same_months_may_stand_together_and_you_are_told(tmp_path):
    """(two courses of one term, each in one file; two jobs with the very same months stay apart)"""
    of = ("Boise, ID", "Class Project", "Jan 2025 – Apr 2025")
    a, b = ("Bridge Model", *of, ["Built it of 400 matches"]), ("Price of Bread", *of, ["Asked nine bakers for their costs"])
    _files(tmp_path, dict(projects=[a, PROJECTS[1]]), dict(projects=[b, PROJECTS[1]]))
    state = engine.storage_state(tmp_path)
    assert not any(f["said"] for f in state["formats"]) and state["conflicts"] == [
        "“Bridge Model | Boise, ID / Class Project | Jan 2025 – Apr 2025” (Resume_1) and “Price of Bread | Boise, ID / Class Project | Jan "
        "2025 – Apr 2025” (Resume_2) have the same dates, and a page may show both: if they are one thing, write it the same way in all "
        "files"]
    assert any({a[0], b[0]} <= _names(page) for like in ("Resume_1", "Resume_2") for _, page in _pages(tmp_path, like)[1])


@pytest.mark.parametrize("one, other", [
    [("Sagebrush State University", f"{x} Assistant", "Sep 2024 – May 2025") for x in ("Research", "Teaching")],
    [(f"Chess Program in {x}", "Class Project", "") for x in ("C++", "C#")]], ids=["two roles", "C++ and C#"])
def test_the_lines_of_two_that_differ_in_one_word_are_never_mixed(one, other, tmp_path):
    a, b = ((where, "Boise, ID", role, dates, lines) for (where, role, dates), lines in zip((one, other), (
        ["Grew 340 seedlings under four kinds of light", "Weighed each plant on Mondays"], ["Graded 120 reports of first-year students",
                                                                                           "Led two sections of 24 students"])))
    _files(tmp_path, dict(jobs=[JOBS[0], a]), dict(jobs=[JOBS[0], b]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 4)[1]:
            mine = [(b.head[0].row.text + b.head[1].left.text, it.text) for b in page.blocks if len(b.head) > 1 for it in b.items]
            for (where, place, role, _, own), (*_, theirs) in ((a, b), (b, a)):
                here = [text for head, text in mine if head == f"{where} | {place}{role}"]
                assert not set(here) & set(theirs) and set(here) <= set(own)


def test_a_name_without_a_role_does_not_tie_two_roles_together(tmp_path):
    name, place, dates = "Canal Path Survey", "Boise, ID", "Feb 2024 – Apr 2024"
    lead, count = ["Trained 14 students to walk the path in pairs", "Wrote the report the city printed"], [
        "Cleaned 2,300 rows of counts with Excel", "Drew six maps of the broken lamps"]
    _files(tmp_path, dict(rows="one", projects=[PROJECTS[0], (name, place, "", dates, ["Asked 90 walkers what they would mend first"])]),
           dict(projects=[PROJECTS[0], (name, place, "Field Lead", dates, lead)]),
           dict(projects=[PROJECTS[0], (name, place, "Data Analyst", dates, count)]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2", "Resume_3"):
        for _, page in _pages(tmp_path, like, 4)[1]:
            for b in page.blocks:
                here = {it.text for it in b.items}
                assert not (here & set(lead) and here & set(count))
                assert not here & set(count if any(p.left.text == "Field Lead" for p in b.head) else
                                      lead if any(p.left.text == "Data Analyst" for p in b.head) else ())


def test_a_school_of_which_two_files_say_more_each_in_another_way_stops_no_page(tmp_path):
    """("…, School of Business" says one thing more, "…, GPA 3.7" another, in one row or in two)"""
    above, below = ({"degree": degree, "studies": lines} for degree, lines in STUDIES[:2])
    more = dict(school=f"{SCHOOL[0]}, School of Business", **below)
    for name, files in (("three", (dict(end="Expected May 2027", **below), above, more)),
                        ("two", (above, dict(more, end="Expected May 2027", slanted=False)))):
        (tmp_path / name).mkdir()
        _files(tmp_path / name, *files)
        assert not any(_formats(tmp_path / name).values())


def test_a_line_that_stands_under_two_jobs_stands_on_a_page_once_and_you_are_told(tmp_path):
    line = "Counted the parts each Friday and found 1,900 of them in the wrong box"
    _files(tmp_path, dict(jobs=[_job(0, lines=[*JOBS[0][4], line]), JOBS[2]]),
           dict(jobs=[JOBS[0], _job(2, lines=[*JOBS[2][4], f"{line} again"])]))
    state = engine.storage_state(tmp_path)
    assert not any(f["said"] for f in state["formats"]) and state["conflicts"] == [
        "“Counted the parts each Friday and found 1,900 of them in the” stands under Juniper Bakery Group (Resume_1) and under Tamarack Coffee "
        "(Resume_2): a page shows it once"]
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 4)[1]:
            assert sum("1,900" in it.text for b in page.blocks for it in b.items) <= 1


def test_a_gpa_stands_on_the_page_once(tmp_path):
    degree = "Bachelor of Science in Biology"
    lines = ["Led the biology club of 40 students for a year", "GPA: 3.8 of 4.0; Dean's List in three terms"]
    _files(tmp_path, *[dict(degree=f"{degree}, GPA 3.6")] * 2, dict(degree=degree, studies=lines))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_3"):
        for _, page in _pages(tmp_path, like, 4)[1]:
            assert [p.left.text for p in page.parts if "GPA" in p.row.text] == [f"{degree}, GPA 3.6"]
    # where that line is all there is under the school, each page is as the file it follows, whatever the letters of the others
    for habits in ({}, dict(slanted=False)):
        _files(tmp_path, *[dict(degree=f"{degree}, GPA 3.6", studies=[])] * 2, dict(**habits, degree=degree, studies=lines[1:]))
        state = engine.storage_state(tmp_path)
        assert not any(f["said"] for f in state["formats"]) and state["conflicts"] == [
            f"Resume_1, Resume_2 says “Sagebrush State University | Boise, ID / {degree}, GPA 3.6 | May 2027”, Resume_3 “{lines[1]}” in a line "
            "under it: a page never states both"]
        for like, said in (("Resume_1", [f"{degree}, GPA 3.6"]), ("Resume_3", lines[1:])):
            for _, page in _pages(tmp_path, like, 3)[1]:
                assert [p.left.text for p in page.parts if "GPA" in p.row.text] == said


def test_the_heading_on_the_page_is_the_one_the_note_names(tmp_path):
    jobs = lambda role: [JOBS[0], _job(1, role=role)]                                                             # noqa: E731
    _files(tmp_path, dict(jobs=jobs("Clerk")), dict(jobs=jobs("Senior Clerk")), dict(jobs=jobs("Senior Clerk")))
    bank, pages = _pages(tmp_path, "Resume_1", 3)
    assert bank.conflicts == ["Resume_1 says “Clerk” under Sagebrush State University Library; tailored résumés say “Senior Clerk”"]
    assert {p.left.text for _, page in pages for p in page.parts if "Clerk" in p.left.text and p.kind in proof.HEAD} == {"Senior Clerk"}
    _files(tmp_path / "rows", dict(rows="one", jobs=jobs("Clerk")), dict(jobs=jobs("Senior Clerk")))
    bank, pages = _pages(tmp_path / "rows", "Resume_1", 3)               # (in one row there is only its own)
    assert bank.conflicts == [
        "Resume_1 says “Clerk, Sagebrush State University Library | Sep 2024 – May 2025”, Resume_2 “Sagebrush State University Library | Boise, "
        "ID / Senior Clerk | Sep 2024 – May 2025”: a tailored résumé says it as the one it is made like"]
    assert {p.left.text for _, page in pages for p in page.parts if "Clerk" in p.left.text and p.kind in proof.HEAD} == {
        "Clerk, Sagebrush State University Library"}


@pytest.mark.parametrize("habit", [dict(loud=True), *(dict(dating=x) for x in DATINGS)], ids=["capitals", *DATINGS])
def test_a_note_about_two_headings_says_what_the_pages_print(habit, tmp_path):
    """Where they differ only in capitals or in the form of their dates there is none: each page prints its file's own."""
    _files(tmp_path / "one", habit, dict())
    assert engine.open_storage(tmp_path / "one")[0].conflicts == [] and not any(_formats(tmp_path / "one").values())
    _files(tmp_path / "two", {**habit, "jobs": [JOBS[0], _job(1, role="Clerk")]}, dict(jobs=[JOBS[0], _job(1, role="Senior Clerk")]))
    note, = engine.open_storage(tmp_path / "two")[0].conflicts
    assert note.endswith("Senior Clerk | Sep 2024 – May 2025”: a tailored résumé says it as the one it is made like")
    for like, role in (("Resume_1", "Clerk"), ("Resume_2", "Senior Clerk")):
        for _, page in _pages(tmp_path / "two", like, 3)[1]:
            assert {p.left.text for b in page.blocks for p in b.head if "Clerk" in p.left.text} <= {role}


def test_the_same_lines_in_another_order_stand_as_in_the_file_that_is_followed(tmp_path):
    lines = JOBS[0][4]
    _files(tmp_path, dict(jobs=[JOBS[0], JOBS[1]]), dict(jobs=[_job(0, lines=[lines[2], lines[0], lines[1]]), JOBS[1]]))
    assert not any(_formats(tmp_path).values())
    for like, first in (("Resume_1", lines[0]), ("Resume_2", lines[2])):
        for _, page in _pages(tmp_path, like, 3)[1]:
            assert next(b for b in page.blocks if b.head and b.head[0].left.text == JOBS[0][0]).items[0].text == first


def test_a_line_all_files_have_stays_though_they_write_the_school_in_two_ways(tmp_path):
    club = "Led the biology club of 40 students for a year"
    _files(tmp_path, dict(studies=[club, *SCHOOL[4]]), dict(school="Sagebrush State Univ.", studies=SCHOOL[4]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 3)[1]:
            assert sum(it.text == SCHOOL[4][0] for b in page.blocks for it in b.items) == 1


def test_a_degree_in_letters_and_in_words_is_one(tmp_path):
    """Each page names it as the file does that it follows, where the other one's words stand in other letters."""
    _files(tmp_path, dict(degree="Bachelor of Business Administration in Marketing, GPA 3.7", slanted=False),
           dict(degree="B.B.A. in Marketing, GPA: 3.70/4.00"))
    assert not any(_formats(tmp_path).values())
    assert {p.left.text for _, page in _pages(tmp_path, "Resume_2", 3)[1] for p in page.parts if "Marketing," in p.left.text} == {
        "B.B.A. in Marketing, GPA: 3.70/4.00"}


def test_a_short_file_with_its_gpa_in_a_line_stays_full(tmp_path):
    """The heading of the other file states the GPA too; with it the line would go, and there is none to take its place."""
    above, below = ({"degree": degree, "studies": lines} for degree, lines in STUDIES[:2])
    in_the_middle(tmp_path, "Resume_1.pdf", jobs=JOBS[:2], projects=PROJECTS[:1], **below)
    in_the_middle(tmp_path, "Resume_2.pdf", jobs=JOBS[:2], projects=PROJECTS[:1], size=11, **above)
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 3)[1]:
            assert sum(p.row.text.count("GPA") for p in page.parts) == 1


def test_a_role_turned_round_is_the_same_role(tmp_path):
    """Each page names it as the file does that it follows; the other one's words stand in other letters there."""
    _files(tmp_path, dict(jobs=[JOBS[0], _job(1, role="Clerk, Tickets")]), dict(jobs=[JOBS[0], _job(1, role="Ticket Clerk")], slanted=False))
    assert not any(_formats(tmp_path).values())
    for like, role in (("Resume_1", "Clerk, Tickets"), ("Resume_2", "Ticket Clerk")):
        said = {p.left.text for _, page in _pages(tmp_path, like, 3)[1] for b in page.blocks for p in b.head}
        assert {x for x in said if "Clerk" in x} == {role}


def test_a_school_that_no_page_like_it_could_name_truly_is_said(tmp_path):
    _files(tmp_path, dict(degree="Bachelor of Science, GPA 3.6", slanted=False), dict(degree="Bachelor of Science, GPA 3.8"))
    fine, said = sorted(_formats(tmp_path).values())
    assert not fine and said.endswith("; write it the same way in both.") and said.startswith(
        f"{NO}no page is possible: “Sagebrush State University | Boise, ID / Bachelor of Science, GPA 3.")


# ---- the file that is followed is the model ----------------------------------------------------------------------------
def test_the_page_has_the_sections_titles_and_order_of_the_file_it_follows(tmp_path):
    names = {"Projects": "Research and Projects", "Skills": "Technical Skills"}
    _files(tmp_path, dict(), dict(called_so=names, order=("Education", "Skills", "Experience", "Projects"), summary=SUMMARY))
    want = {"Resume_1": ["EDUCATION", "EXPERIENCE", "PROJECTS", "SKILLS"],
            "Resume_2": ["EDUCATION", "TECHNICAL SKILLS", "EXPERIENCE", "RESEARCH AND PROJECTS"]}
    bank, style = engine.open_storage(tmp_path)
    for like, titles in want.items():
        for closest in want:                                 # (closest to the job: its lines, not its looks)
            plan, look = engine.choose(bank, style, Scores(dict.fromkeys(bank.line_ids, 50), {}, {}, closest), Want(like=like))
            pdf = engine.draw(bank, look, plan)[0]
            assert proof.read("the page", pdf).titles == titles
            assert [c.id for c in proof.prove(pdf, [(r.path.name, r.data) for r in bank.resumes], like, ("picture",))[0] if not c.ok] == []


def test_headings_of_one_row_and_of_two_never_stand_on_one_page(tmp_path):
    _files(tmp_path, dict(jobs=JOBS[:2]), dict(rows="one", jobs=[JOBS[0], JOBS[2]]))
    for like, rows in (("Resume_1", 2), ("Resume_2", 1)):
        for _, page in _pages(tmp_path, like, 4)[1]:
            assert {len(b.head) for b in page.blocks if b.head and b.title == "EXPERIENCE"} == {rows}


LINKED = dict(contact=("Boise, ID", "(555) 014-2276", f"‹{MAIL}›"))


def test_projects_with_less_in_their_heading_and_lines_with_a_link_stand_on_the_pages_of_the_others(tmp_path):
    """Three files of one hand: projects with a role and dates in one, with their name alone in another, with name and place in the third;
    and one links a word in a line. Whatever fits a job best can be taken, whichever file the page follows."""
    names = [("Bus Stop Shade Study (‹Slides›)", "", "", "", ["Repeated the work of ‹Ruiz› at 44 bus stops and named the nine that need a roof"]),
             ("Price of Bread (‹Slides›)", "", "", "", ["Asked nine bakers for their costs and drew a map of 60 prices"])]
    places = [("Speaker, Debate Evenings of the City", "Boise, ID", "", "", ["Led 14 evenings with 40 guests each and found every speaker"]),
              ("Treasurer, Student Theatre", "Nampa, ID", "", "", ["Kept the books of three plays without a difference"])]
    _files(tmp_path, dict(**LINKED), dict(**LINKED, projects=names), dict(**LINKED, projects=places))
    state = engine.storage_state(tmp_path)
    assert not any(f["said"] or "never shows" in " ".join(f["notes"]) for f in state["formats"])
    bank, style = engine.open_storage(tmp_path)
    stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
    for like in ("Resume_1", "Resume_2", "Resume_3"):
        for project in (PROJECTS[1], *names, *places):       # (each of them the best for some job)
            best = {i for i in bank.line_ids if bank.line(i).text in [re.sub("[‹›]", "", t) for t in project[4]]}
            plan, look = engine.choose(bank, style, Scores({i: 95 if i in best else 30 for i in bank.line_ids}, {}, {}, like), Want(like=like))
            pdf = engine.draw(bank, look, plan)[0]
            assert [c.id for c in proof.prove(pdf, stored, like, ("picture",))[0] if not c.ok] == [] and best <= set(plan.line_ids)


def test_a_line_in_a_colour_that_the_followed_file_has_not_stays_away_and_stops_nothing(tmp_path):
    job = _job(1, lines=["Answered 60 questions a day with the guide of ‹Ruiz› and trained four new clerks"])
    _files(tmp_path, dict(), dict(jobs=[JOBS[0], job, JOBS[2]]))
    formats = engine.storage_state(tmp_path)["formats"]
    assert not any(f["said"] for f in formats) and [(f["file"], n) for f in formats for n in f["notes"] if "never shows" in n] == [
        ("Resume_1.pdf", "A page made like it never shows “Answered 60 questions a day with the guide of Ruiz”: in your other files they are written in another "
        "way (rows, bold, colour, capitals or the form of the dates), or stand under a title that is not true for them here.")]
    assert not any("Ruiz" in it.text for _, page in _pages(tmp_path, "Resume_1", 4)[1] for b in page.blocks for it in b.items)


def test_the_colour_of_a_link_is_for_links_only(tmp_path, monkeypatch):
    job = _job(0, lines=[*JOBS[0][4][:2], "Repeated the work of ‹Ruiz› with 40 customers in the shop"])
    _files(tmp_path, dict(**LINKED), dict(**LINKED, jobs=[job, *JOBS[1:]]))
    bank, style = engine.open_storage(tmp_path)
    line = next(i for i in bank.line_ids if "Ruiz" in bank.line(i).text)
    plan, look = engine.choose(bank, style, Scores({i: 90 if i == line else 40 for i in bank.line_ids}, {}, {}, "Resume_1"), Want(like="Resume_1"))
    stored = [(r.path.name, r.data) for r in bank.resumes]
    assert proof.prove(engine.draw(bank, look, plan)[0], stored, "Resume_1", ("picture",))[0][0].ok and line in plan.line_ids
    page = proof.read("the page", engine.draw(bank, look, plan)[0])
    page.links = [x for x in page.links if "example.org/here" not in x[4]]
    files = [proof.read(*x) for x in stored]
    assert any("Ruiz" in p.row.text for p in page.parts) and any("is written in" in x for x in proof._unlike(page, files[0], files)["look"])


# ---- colours and links, by the place they stand in ---------------------------------------------------------------------
GREY, BLUE = (0.4, 0.4, 0.4), (0.02, 0.39, 0.76)
RUIZ = _job(1, lines=["Answered 60 questions a day with the guide of ‹Ruiz› and trained four new clerks", JOBS[1][4][1]])
OTHERS = [JOBS[0], *MORE_JOBS[3:5]]
SHORT = [("Street Trees of the Old Town", "", "", "", ["Counted 900 trees with six neighbours and gave the list to the mayor"]),
         ("Price of Bread", "", "", "", ["Asked nine bakers for their costs and drew a map of 60 prices"])]
_blue = dict(links=BLUE, **LINKED)
_dates = [("Campus Food Waste Survey | 01/2025 – 04/2025", "", "", "", PROJECTS[0][4]), PROJECTS[1]]
_season = [("Campus Food Waste Survey (Spring 2025)", "", "", "", PROJECTS[0][4]), PROJECTS[1]]
_year = [("HackMIT 2024", "Boise, ID", "Class Project", "Sep 2024 – Oct 2024", PROJECTS[0][4]), PROJECTS[1]]
# (two files; a text of the second one that suits the job; which of the two show it on their pages)
MIXED = {
    "titles in the colour of the links": (dict(**_blue, colour=BLUE), dict(**_blue, colour=BLUE, jobs=[JOBS[0], RUIZ, JOBS[2]]), "Ruiz", (1, 2)),
    "an address in that colour that leads nowhere": (dict(links=BLUE, contact=("Boise, ID", "‹!example.org/priya›", f"‹{MAIL}›")), dict(
        links=BLUE, contact=("Boise, ID", "‹example.org/priya›", f"‹{MAIL}›"), jobs=[JOBS[0], RUIZ, JOBS[2]]), "Ruiz", (1, 2)),
    "the e-mail address is a link in one of them": (dict(jobs=[JOBS[0], _job(1), JOBS[2]], links=BLUE, contact=("Boise, ID", MAIL)), dict(
        links=BLUE, contact=("Boise, ID", f"‹{MAIL}›"), jobs=OTHERS), "Led 14 volunteers", (1, 2)),
    "links that are underlined nowhere": (dict(), dict(family="Tinos", links=(0.0, 0.0, 0.0), jobs=[JOBS[0], RUIZ, JOBS[2]]), "Ruiz", (1, 2)),
    "a role in grey, like the dates": (dict(tints={"dates": GREY}), dict(tints={"dates": GREY, "role": GREY}, jobs=OTHERS), "Led 14 volunteers", (2,)),
    "a name in grey, like the places": (dict(tints={"place": GREY}), dict(tints={"place": GREY, "name": GREY}, jobs=OTHERS), "Led 14 volunteers", (2,)),
    "dates in grey": (dict(tints={"dates": GREY}), dict(jobs=OTHERS), "Led 14 volunteers", (2,)),
    "lines in the grey of a summary": (dict(summary=SUMMARY, tints={"summary": GREY}), dict(jobs=OTHERS, tints={"lines": GREY}), "Led 14 volunteers", (2,)),
    "lines in the grey of the skills": (dict(tints={"skills": GREY}), dict(jobs=OTHERS, tints={"lines": GREY, "skills": GREY}), "Led 14 volunteers", (2,)),
    "a line in the colour of the links that is none": (dict(**_blue, jobs=[JOBS[0], RUIZ, JOBS[2]]), dict(**_blue, jobs=[JOBS[0], (
        *MORE_JOBS[3][:4], [f"‹!{MORE_JOBS[3][4][0]}›"]), MORE_JOBS[4]]), "Led 14 volunteers", (2,)),
    "a name in the colour of the links that is none": (dict(**_blue, projects=[(f"{PROJECTS[0][0]} (‹Slides›)", *PROJECTS[0][1:]), PROJECTS[1]]), dict(
        **_blue, projects=[(f"‹!{MORE_PROJECTS[2][0]}›", *MORE_PROJECTS[2][1:]), PROJECTS[1]]), "Measured the shade", (2,)),
    "dates behind the name": (dict(projects=[MORE_PROJECTS[2], PROJECTS[1]]), dict(projects=_dates), "38 percent", (2,)),
    "a season in brackets behind the name": (dict(projects=[MORE_PROJECTS[2], PROJECTS[1]]), dict(projects=_season), "38 percent", (2,)),
    "a year that is part of the name": (dict(projects=[MORE_PROJECTS[2], PROJECTS[1]]), dict(projects=_year), "38 percent", (1, 2)),
    "projects with a name only, below headings with space": (dict(below=5.0), dict(below=5.0, projects=SHORT), "900 trees", (1, 2)),
    "one row here, two there, the address a link": (dict(rows="one", **LINKED), dict(**LINKED, projects=[(
        SHORT[0][0], "Boise, ID", *SHORT[0][2:]), PROJECTS[1]]), "900 trees", (2,)),       # (a place where the others have dates)
    "a role in bold there": (dict(**LINKED), dict(**LINKED, rows="bold", projects=[(SHORT[0][0], "Boise, ID", "Class Project", "", SHORT[0][4]),
                                                                                  PROJECTS[1]]), "900 trees", (2,)),
    "a project in capitals, alone in its row": (dict(rule="", colour=BLUE), dict(rule="", colour=BLUE, loud=True, projects=SHORT), "900 trees", (2,))}


@pytest.mark.parametrize("case", MIXED)
def test_what_is_written_in_another_way_stays_away_and_stops_no_format(case, tmp_path):
    """A page looks like the file it follows, letter by letter — and what suits the job best is on it wherever that allows it."""
    one, other, best, shown = MIXED[case]
    _files(tmp_path, one, other)
    formats = engine.storage_state(tmp_path)["formats"]
    assert [f["said"] for f in formats] == ["", ""]
    for n in (1, 2):
        _, pages = _pages(tmp_path, f"Resume_{n}", 3, (best,))
        assert {any(best in it.text for b in page.blocks for it in b.items) for _, page in pages} == {n in shown}
        assert n in shown or any("never shows" in x for x in formats[n - 1]["notes"])


def test_a_summary_and_a_contact_line_are_written_as_in_the_file_that_is_followed(tmp_path):
    """The same summary is grey here and black there; and the address of a profile stands in one of the two only."""
    _files(tmp_path, dict(summary=SUMMARY, tints={"summary": GREY}), dict(summary=SUMMARY, links=BLUE, **LINKED))
    assert not any(_formats(tmp_path).values())
    for like, grey, profile in (("Resume_1", True, True), ("Resume_2", False, False)):
        for _, page in _pages(tmp_path, like, 2)[1]:
            text = next(b for b in page.blocks if "SUMMARY" in b.title.upper()).items[0].parts
            assert {max(g.color) > 0 for p in text for g in p.left.glyphs if g.ch.strip()} == {grey}
            assert any("linkedin" in p.row.text for p in page.parts if p.kind == "contact") == profile


def test_words_that_two_files_write_in_two_colours_suit_the_pages_of_both_ways(tmp_path):
    """(the coursework is black in the first file and grey in the second; the third, with its lines in grey, calls the degree otherwise)"""
    _files(tmp_path, dict(jobs=[JOBS[0], *MORE_JOBS[3:4]]), dict(tints={"lines": GREY}), dict(
        tints={"lines": GREY}, degree=f"{SCHOOL[2]}, magna cum laude", jobs=OTHERS))
    assert not any(_formats(tmp_path).values())
    for like, grey in (("Resume_1", False), ("Resume_2", True), ("Resume_3", True)):
        bank, pages = _pages(tmp_path, like, 4, ("Led 14 volunteers",))
        for _, page in pages:
            lines = [it for b in page.blocks for it in b.items if "Tools" not in it.text and "Languages" not in it.text]
            assert {max(g.color) > 0 for it in lines for p in it.parts for g in p.left.glyphs if g.ch.strip()} == {grey}
            assert any("Coursework" in it.text for it in lines) and any("Led 14 volunteers" in it.text for it in lines)


def test_what_the_proof_finds_unlike_in_a_rehearsal_stays_away_and_stops_nothing(tmp_path, monkeypatch):
    """The maker's own rule for letters is switched off here: the proof alone finds what does not suit, and names it."""
    monkeypatch.setattr(storage, "in_colours_of", lambda *a, **k: True)
    monkeypatch.setattr(planner, "in_colours_of", lambda *a, **k: True)
    _files(tmp_path, dict(), dict(jobs=[JOBS[0], RUIZ, JOBS[2]]))
    state = engine.storage_state(tmp_path, tmp_path / "out")
    assert [f["said"] for f in state["formats"]] == ["", ""]
    assert ["Ruiz" in " ".join(f["notes"]) for f in state["formats"]] == [True, False]
    for again in range(2):                                   # (another day it stands in the folder)
        if again:
            monkeypatch.setattr(engine, "_rehearsed", {})
            monkeypatch.setattr(engine, "draw", None)
        bank, style = engine.open_storage(tmp_path)
        engine.rehearsed(bank, style, tmp_path / "out")
        assert {k: [bank.line(i).text[:20] for i in v] for k, v in bank.kept_off.items()} == {"Resume_1": ["Answered 60 question"]}


def test_the_name_is_written_as_in_the_file_that_is_followed(tmp_path):
    _files(tmp_path, dict(name="PRIYA N. CASTELLANO"), dict())
    assert not any(_formats(tmp_path).values())
    for like, name in (("Resume_1", "PRIYA N. CASTELLANO"), ("Resume_2", "Priya N. Castellano")):
        assert {page.parts[0].left.text for _, page in _pages(tmp_path, like, 2)[1]} == {name}


def test_a_line_that_is_a_bullet_here_and_a_row_there_stands_on_a_page_once(tmp_path):
    _files(tmp_path, dict(), dict(skills="labels"))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 3)[1]:
            assert sum("Languages:" in p.row.text for p in page.parts) == 1


def _in_capitals(page) -> set[bool]:
    return {b.head[0].left.text.isupper() for b in page.blocks if b.head and len(b.head[0].left.text) > 4}


@pytest.mark.parametrize("rows", ["two", "one"])
def test_names_in_capitals_and_dates_in_figures_never_stand_among_others(rows, tmp_path):
    """The headings of one page are written in one way, in that of the file it follows. "IBM" tells nothing: it is always so."""
    short = ("IBM", "Boise, ID", "Class Project", "Jan 2024 – Apr 2024", ["Cleaned 2,300 rows of counts with Excel"])
    _files(tmp_path, dict(rows=rows, jobs=JOBS[:2]), dict(rows=rows, jobs=[JOBS[0], JOBS[2]], loud=True, projects=PROJECTS[:1]),
           dict(rows=rows, jobs=[JOBS[0], *MORE_JOBS[3:4]], dating="06/2025 – 08/2025"), dict(rows=rows, jobs=JOBS[:2], projects=[short, PROJECTS[1]]))
    assert not any(_formats(tmp_path).values())
    for like in ("Resume_1", "Resume_2", "Resume_3"):
        bank, pages = _pages(tmp_path, like, 5)
        for _, page in pages:
            said = " ".join(p.row.text for b in page.blocks for p in b.head)
            assert bool(re.search(r"\d\d/20", said)) == (like == "Resume_3") != bool(re.search(r"[A-Z][a-z]{2} 20", said))
            names = [n for n in (JOBS[0][0], JOBS[1][0], JOBS[2][0], SCHOOL[0], PROJECTS[0][0]) if n.lower() in said.lower()]
            assert names and all((n.upper() if like == "Resume_2" else n) in said for n in names)
        away = [x for x in planner.notes_of(bank, engine.open_storage(tmp_path)[1], like) if x.startswith("A page made like it never shows")]
        assert away and ("IBM" in away[0]) == (like == "Resume_3")       # (its dates are in words)


@pytest.mark.parametrize("form", DATINGS)
def test_dates_are_written_in_one_way_on_a_page(form, tmp_path):
    """In that of the file it follows — also in a section where that one has only years."""
    years = [(*PROJECTS[0][:3], "2025", PROJECTS[0][4])]
    _files(tmp_path, dict(jobs=JOBS[:2], projects=years, dating=form), dict(jobs=[JOBS[0], *MORE_JOBS[3:5]], projects=MORE_PROJECTS[1:]))
    assert not any(_formats(tmp_path).values())
    written = {like: {p.right.text for b in page.blocks for p in b.head if p.right and "20" in p.right.text}
               for like in ("Resume_1", "Resume_2") for _, page in _pages(tmp_path, like, 5)[1]}
    assert form.partition("2025")[0] + "2025" in " ".join(written["Resume_1"]) and DATINGS[form]("Jun 2025 – Aug 2025") in written["Resume_1"]
    assert written["Resume_1"] <= {DATINGS[form](x) for x in ("Jun 2025 – Aug 2025", "Sep 2024 – May 2025", "May 2027")} | {"2025"}
    assert "Jun 2025 – Aug 2025" in written["Resume_2"]
    assert all(re.fullmatch(r"[A-Z][a-z]{2} \d{4}( – [A-Z][a-z]{2} \d{4})?|2025", x) for x in written["Resume_2"])


def test_long_dates_end_at_the_right_edge_as_the_short_ones_do(tmp_path):
    """"September 2022 – December 2022" ends 0.14 pt early in Chrome's reader, and no page could be made in that format."""
    long = _job(1, dates="Sep 2022 – Dec 2022")
    for i, more in enumerate((dict(size=11), dict(size=11, slanted=False), dict(size=12, jobs=[JOBS[0], long]), dict(family="Tinos"))):
        _files(tmp_path / str(i), {**dict(jobs=[JOBS[0], long, JOBS[2]], dating="June 2025 – August 2025"), **more})
        assert not any(_formats(tmp_path / str(i)).values()), more
        edges = [p.right.x1 for _, page in _pages(tmp_path / str(i), "Resume_1", 2)[1] for p in page.parts if p.right]
        assert max(edges) - min(edges) < 0.15


# ---- one thing under two titles -----------------------------------------------------------------------------------------
CLUB = ("Student Investment Club", "Boise, ID", "Treasurer", "Sep 2024 – May 2025", [
    "Kept the books of a fund of $12,000 without a mistake", "Asked six managers of banks to speak in the evening"])
YEAR = ("Lake Superior College Abroad", "Oslo, Norway", "Exchange Student", "Aug 2024 – Dec 2024", ["Took four courses in Norwegian"])
SURVEY, PRIZE = PROJECTS[0], "Won the first prize of 40 teams at the regional chess cup"
# (one file, the other one, and words of the thing in each: a page may show one of them)
TWO_TITLES = {
    "an office: a job here, a line there": (
        dict(jobs=[*JOBS[:2], CLUB]), dict(more={"Leadership and Activities": ["Treasurer of the Student Investment Club for two terms"]}),
        "Student Investment Club | ", "Treasurer of the Student"),
    "an office: a job here, an activity there": (
        dict(jobs=[*JOBS[:2], CLUB]), dict(more={"Leadership and Activities": [("Student Investment Club", "Fargo, ND", "Member of the Board",
                                                                                "2024 – 2025", ["Led the talks of 14 students on Mondays"])]}),
        "Student Investment Club | Boise", "Student Investment Club | Fargo"),
    "a project and a prize for it": (
        dict(), dict(projects=PROJECTS[1:], more={"Honors and Awards": ["First prize for the Campus Food Waste Survey, 40 teams"]}),
        "Campus Food Waste Survey | ", "First prize for the"),
    "a project of many words and a prize for it": (
        dict(projects=[(*SURVEY[:2], "Research with Prof. Adair of the Nampa Lab", *SURVEY[3:]), PROJECTS[1]]), dict(
            projects=PROJECTS[1:], more={"Honors and Awards": ["Award of the city for the Campus Food Waste Survey"]}),
        "Campus Food Waste Survey | ", "Award of the city"),
    "a project with a short name and a prize for it": (
        dict(projects=[("Tutor Connect", *SURVEY[1:2], "Research with Prof. Adair", *SURVEY[3:]), PROJECTS[1]]), dict(
            projects=PROJECTS[1:], more={"Honors and Awards": ["Award of the city for Tutor Connect, 2025"]}),
        "Tutor Connect | ", "Award of the city"),
    "a job and a line among the honors": (
        dict(), dict(jobs=JOBS[:2], more={"Volunteering": ["Barista at Tamarack Coffee for its evenings for refugees"]}),
        "Tamarack Coffee | ", "Barista at Tamarack"),
    "a semester abroad: an activity here, a line under the school there": (
        dict(more={"Leadership and Activities": [YEAR]}), dict(studies=["Exchange semester at Lake Superior College Abroad, Oslo", *SCHOOL[4]]),
        "Lake Superior College Abroad | ", "Exchange semester at"),
    "a prize, in two lines": (
        dict(more={"Honors and Awards": [PRIZE]}), dict(studies=["First prize at the regional chess cup, 40 teams", *SCHOOL[4]]),
        PRIZE, "First prize at the regional"),
    "a minor in the row of the degree and in a line": (
        dict(degree=f"{SCHOOL[2]}, Minor in Statistics"), dict(studies=["Minor in Statistics; two scholarships of the state", *SCHOOL[4]]),
        "3.7, Minor in Statistics", "Minor in Statistics; two"),
    "honours in the row of the degree and in a line": (
        dict(degree="B.B.A. in Marketing, summa cum laude"), dict(degree="B.B.A. in Marketing", studies=[
            "Graduated summa cum laude, with a thesis on bakeries", *SCHOOL[4]]), "Marketing, summa cum laude", "Graduated summa"),
    "a minor in the row of the degree and in a line of another section": (
        dict(degree=f"{SCHOOL[2]}, Minor in Statistics"), dict(more={"Honors and Awards": ["Minor in Statistics, with a scholarship"]}),
        "3.7, Minor in Statistics", "Minor in Statistics, with"),
}


@pytest.mark.parametrize("case", TWO_TITLES)
def test_one_thing_under_two_titles_stands_on_a_page_once_and_you_are_told(case, tmp_path):
    one, other, *words = TWO_TITLES[case]
    _files(tmp_path / "two", one, other)
    state, seen = engine.storage_state(tmp_path / "two"), set()
    assert not any(f["said"] for f in state["formats"]), state["formats"]
    assert any("a page shows one of them" in x or "a page never states both" in x for x in state["conflicts"]), state["conflicts"]
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path / "two", like, 5)[1]:
            here = [w for w in words if any(w in p.row.text for p in page.parts)]
            assert len(here) <= 1, here
            seen |= set(here)
    assert seen == set(words) or "the degree" in case and seen
    # where one of your files shows both, they are two to you, and a page may show both
    both = {**one, **{k: v for k, v in other.items() if k not in ("jobs", "projects")}, "degree": one.get("degree", SCHOOL[2])}
    here, there = one.get("more", {}), other.get("more", {})
    both["more"] = {k: [*here.get(k, []), *there.get(k, [])] for k in {**here, **there}}
    _files(tmp_path / "one", both, one)
    assert not any(_formats(tmp_path / "one").values())
    assert any(all(any(w in p.row.text for p in page.parts) for w in words) for _, page in _pages(tmp_path / "one", "Resume_1", 5)[1])


# ---- nothing is torn apart -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("habits, rows", [
    (dict(rows="bold"), ["Juniper Bakery Group", "Marketing Assistant"]),
    (dict(jobs=[_job(0, where="Juniper Bakery Group and Cooking School\nof the Treasure Valley"), *JOBS[1:]]),
     ["Juniper Bakery Group and Cooking School", "of the Treasure Valley", "Marketing Assistant"])], ids=["the role in bold", "a long name"])
def test_a_second_bold_row_belongs_to_the_heading_above_it(habits, rows, tmp_path):
    _files(tmp_path, habits)
    head = read_resume(tmp_path / "Resume_1.pdf").sections[1].entries[0].header
    assert [("".join(r.text for r in left)) for _, left, _ in head.rows] == rows and head.rows[1][0] == "second"
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 4)[1]:
        assert [p.left.text for p in next(b for b in page.blocks if b.head and b.head[0].left.text == rows[0]).head] == rows


def test_two_jobs_of_one_row_each_stay_two(tmp_path):
    _files(tmp_path, dict(rows="one", jobs=[_job(0, lines=[]), _job(1, lines=[]), JOBS[2]]))
    assert len(read_resume(tmp_path / "Resume_1.pdf").sections[1].entries) == 3 and not any(_formats(tmp_path).values())


def test_a_compound_at_the_end_of_a_row_stays_whole(tmp_path):
    write(tmp_path, last=f"{LONG}paid part-\ntime students of the university and of the evening school")
    assert not any(_formats(tmp_path).values())
    bank = engine.open_storage(tmp_path)[0]
    assert any("paid part-time students" in bank.line(i).text for i in bank.line_ids)


# ---- what is said ------------------------------------------------------------------------------------------------------
NASA = ("NASA", "", "Test Helper", "Jun 2025 – Aug 2025", JOBS[0][4])
ALONE = ("“NASA” stands alone in its row in capitals and reads like a section title, with “Test Helper” under it: if it is the employer or the "
         "school, write its place beside it; if it is a title, use a usual one, like Experience or Projects")
SAID = {
    "a second role without its employer": (
        dict(rows="bold", jobs=[JOBS[0], ("", "", "Counter Clerk", "Jan 2025 – May 2025", ["Sold bread to 90 guests a day"]), JOBS[2]]),
        "the line “Counter Clerk | Jan 2025 – May 2025” has no heading above it: write the name of the school or employer in bold on the line "
        "above"),
    "a word a program broke": (
        dict(last=f"{LONG}well in-\nformed about the bread, the cakes and the opening hours"), "“in-formed” goes on in the next row after "
        "its hyphen, and nobody can tell whether the hyphen belongs to it or only broke the word there: let it stand whole on one row"),
    "three bold rows": (
        dict(projects=[("Map of the Shops\nBridge Model\nModel of a River", "", "", "", PROJECTS[0][4])], rows="one"),
        "“Map of the Shops” and “Bridge Model” stand in bold right under each other, and nobody can tell whether they are one heading or "
        "two: write the second line in italics if it belongs to the first, or give each of them its dates at the right edge"),
    "name left, contact right": (
        dict(sides=True, contact=("Boise, ID", MAIL)), f"“Priya N. Castellano” and “Boise, ID | {MAIL}” stand side by side at the top: "
        "write your name on a line of its own, and under it your contact details as one text, like “Boise, ID | (555) 010-0142 | "
        "name@example.org”"),
    "a dash as bullet": (dict(bullet=("–", "", 10.5, 0.0)), "its lines begin with “–”: use the round bullet “•”"),
    "a title programs do not know": (
        dict(titles="words", skills_title="Clubs and Sports"), "“Clubs and Sports” looks like a section title, but not one that programs "
        "which read applications know: name the section Experience, Education, Projects or Skills"),
    "one title in words": (
        dict(skills_title="Key Skills"), "“Key Skills” looks like a section title, but is not written like the others: write it in "
        "capitals like the others"),
    "an employer in capitals alone in its row": (dict(rule="", bigger=0, jobs=[NASA, *JOBS[1:]]), ALONE),
    "a title in capitals like nothing else there": (
        dict(rule="", more={"Community Life": [("Owyhee Theatre", "Boise, ID", *JOBS[2][2:])]}, other=("Community Life",)),
        ALONE.replace("NASA", "COMMUNITY LIFE").replace("Test Helper", "Owyhee Theatre")),
    "… its role in bold": (dict(rule="", bigger=0, rows="bold", jobs=[JOBS[2], NASA]), ALONE.replace("Helper”", "Helper | Jun 2025 – Aug 2025”")),
    "a title without the line the others have": (
        dict(skills="labels", more={"Honors and Awards": [PRIZE]}, bare=("Honors and Awards",)), "“HONORS AND AWARDS” looks like a section "
        "title, but is not written like the others: draw the line under it too"),
    "letters set apart": (dict(spaced=1.2), "the letters of “Priya N. Castellano” are set apart: take the extra space between them out"),
}


@pytest.mark.parametrize("case", SAID)
def test_a_file_that_cannot_be_read_surely_is_left_out_with_the_reason(case, tmp_path):
    habits, said = SAID[case]
    _files(tmp_path, habits)
    with pytest.raises(BadStorage) as e:
        engine.open_storage(tmp_path)
    assert str(e.value) == f"No usable résumé in the storage — Resume_1.pdf: {said}"


def test_two_names_are_said_as_they_are_written(tmp_path):
    for i, name in enumerate(("Mara J. Ellison", "Priya N. Castellano")):
        (tmp_path / f"Resume_{i}.pdf").write_bytes(draw(Habits(name=name)))
    with pytest.raises(BadStorage) as e:
        engine.open_storage(tmp_path)
    assert str(e.value) == ("Keep the résumés of one person only: the storage holds those of different people: Mara J. Ellison and Priya "
                            "N. Castellano. If they are one person, write the name the same way on all files")


@pytest.mark.parametrize("habits", [dict(rule="", jobs=[("NASA", "Moffett Field, CA", *NASA[2:]), *JOBS[1:]]), dict(jobs=[NASA, *JOBS[1:]]),
                                    dict(rule="", jobs=[NASA, *JOBS[1:]]), dict(rows="bold", jobs=[NASA, *JOBS[1:]])],
                         ids=["with its place", "where titles have a line under them", "where titles are larger",
                              "with its role in bold under it"])
def test_an_employer_in_capitals_is_an_employer(habits, tmp_path):
    """(the step that is named helps)"""
    _files(tmp_path, habits)
    assert _formats(tmp_path) == {"Resume_1": ""}
    assert [plain(e.header.left) for e in read_resume(tmp_path / "Resume_1.pdf").sections[1].entries] == ["NASA", *(j[0] for j in JOBS[1:])]


def test_a_section_with_nothing_under_it_is_named(tmp_path):
    _files(tmp_path, dict(more={"Volunteering": []}))
    assert _formats(tmp_path) == {"Resume_1": f"{NO}no page is possible: nothing stands under “VOLUNTEERING”; take that title out, or "
                                              "write under it what belongs there."}


# ---- what two reviewers found who looked for wrong pages that pass, and for good files that are refused ---------------------------
ROW = ("Boise, ID", "(555) 014-2276", f"‹{MAIL}›")
FREE = ["Built a map of free parking near the campus in 24 hours", "Won the second prize of 31 teams for it"]
BOT = ["Wrote a bot that reads menus aloud for blind guests", "Showed it to 200 visitors on the open day"]
_plain = [(p[0], "", "", "", p[4]) for p in PROJECTS[:1]]


def _notes(folder: Path) -> list[str]:
    return engine.storage_state(folder)["conflicts"]


def _said(page) -> list[tuple[str, list[str]]]:
    return [(" / ".join(p.row.text for p in b.head), [it.text for it in b.items]) for b in page.blocks]


@pytest.mark.parametrize("name, one, other, more", [
    ("a season", "Campus Hackathon (Spring 2024)", "Campus Hackathon (Spring 2025)", ("", "", "")),
    ("a subject", "Class Project (Statistics)", "Class Project (Public Speaking)", ("", "", "")),
    ("a subject, one time", "Independent Study (Economics)", "Independent Study (Biology)", ("Boise, ID", "Student", "Jan 2025 – Apr 2025")),
    ("a summer", "Lakeside Summer Camp (Summer 2023)", "Lakeside Summer Camp (Summer 2024)", ("Boise, ID", "Counselor", "")),
    ("months behind a line", "Campus Hackathon | 03/2024 – 04/2024", "Campus Hackathon | 02/2025 – 03/2025", ("", "", ""))])
def test_what_stands_in_brackets_behind_a_name_tells_two_things_apart(name, one, other, more, tmp_path):
    """One heading never stands above the lines of the other."""
    camp = more[1] == "Counselor"
    here, there = (one, *more, FREE), (other, *more, BOT)
    _files(tmp_path, dict(jobs=[*[here] * camp, *JOBS[:2]], projects=[*[here] * (not camp), *_plain]),
           dict(jobs=[*[there] * camp, *JOBS[1:]], projects=[*[there] * (not camp), *_plain]))
    assert not any(_formats(tmp_path).values())
    assert "|" in one or any(one in x and other in x for x in _notes(tmp_path))      # (two times that far apart are two things)
    for like in ("Resume_1", "Resume_2"):
        seen = [(head, lines) for _, page in _pages(tmp_path, like, 4, (FREE[0], BOT[0], BOT[1]))[1] for head, lines in _said(page) if one in head or other in head]
        assert seen and all(set(lines) <= set(FREE if one in head else BOT) for head, lines in seen)


@pytest.mark.parametrize("old, new", [("priyacastellano@example.org", "priya-castellano@example.org"),
                                      ("priya.castellano@example.org", "priyacastellano@example.org"),
                                      ("linkedin.com/in/priyacastellano", "linkedin.com/in/priya-castellano")])
def test_every_sign_of_an_address_counts(old, new, tmp_path):
    def row(at):
        return (*ROW[:2], f"‹{at}›") if "@" in at else (*ROW, at)
    _files(tmp_path, dict(contact=row(old)), dict(contact=row(new), jobs=JOBS[1:]), dict(contact=row(new), jobs=JOBS[:2]))
    assert any(old in x and new in x for x in _notes(tmp_path))
    for like in ("Resume_1", "Resume_3"):
        for _, page in _pages(tmp_path, like, 1)[1]:
            assert any(new in p.row.text for p in page.parts)
            assert not any(old in p.row.text or old in str(page.links) for p in page.parts)


def test_a_link_leads_where_most_of_your_files_lead_and_you_are_told(tmp_path):
    """The words are the same, only the address behind them has changed: nobody sees that on the page."""
    def one(year, n):
        at = f"https://example.org/{year}"
        return dict(links=BLUE, contact=(*ROW, f"‹LinkedIn=>{at}/me›"), projects=[(f"{PROJECTS[0][0]} (‹Slides=>{at}/slides›)", *PROJECTS[0][1:]), PROJECTS[1]],
                    jobs=[*JOBS[:n], (*JOBS[1][:4], [f"Answered 60 questions a day with the ‹guide=>{at}/guide› for new clerks", JOBS[1][4][1]])])
    _files(tmp_path, one("2024", 1), one("2025", 0), one("2025", 1))
    assert sum("leads to example.org/2024" in x for x in _notes(tmp_path)) == 3
    for like in ("Resume_1", "Resume_2"):
        for _, page in _pages(tmp_path, like, 2, ("guide", "Survey"))[1]:
            to = {x[4] for x in page.links if "mailto" not in x[4]}
            assert to and all("/2025/" in x for x in to)


_there = dict(jobs=OTHERS[1:], projects=MORE_PROJECTS[1:])
BY_SECTION = {                                               # (the first file's colours; the second one's; what stays away from the first)
    "the school": ({"Education name": BLUE}, {"name": BLUE}, "Foothills Food Bank"),
    "the lines of the studies": ({"Education lines": GREY}, {"lines": GREY}, "Led 14 volunteers"),
    "the lines of the projects": ({"Projects lines": GREY}, {"lines": GREY}, "Led 14 volunteers"),
    "the names of the projects": ({"Projects name": GREY}, {"name": GREY}, "Foothills Food Bank"),
}


@pytest.mark.parametrize("what", BY_SECTION)
def test_a_colour_belongs_to_its_section(what, tmp_path):
    """Blue is only the school there, so no job may be blue."""
    first, second, words = BY_SECTION[what]
    _files(tmp_path, dict(tints=first), dict(tints=second, **_there))
    assert not any(_formats(tmp_path).values())
    for like, there in (("Resume_1", False), ("Resume_2", True)):
        seen = [any(words in p.row.text for p in page.parts) for _, page in _pages(tmp_path, like, 3, ("Led 14 volunteers",))[1]]
        assert any(seen) == there


def test_one_coloured_word_is_no_colour_for_whole_lines(tmp_path):
    job = _job(0, lines=[JOBS[0][4][0].replace("24 posts", "‹!24 posts›"), *JOBS[0][4][1:]])
    _files(tmp_path, dict(links=GREY, jobs=[job, JOBS[1]]), dict(links=GREY, tints={"lines": GREY}, **_there))
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 3, ("Led 14 volunteers",))[1]:
        assert not any("Led 14 volunteers" in p.row.text for p in page.parts)


@pytest.mark.parametrize("family", ["Carlito", "Tinos"])
def test_links_are_underlined_where_those_of_the_followed_file_are(family, tmp_path):
    _files(tmp_path, dict(links=BLUE, contact=ROW), dict(links=BLUE, contact=ROW, lined=True, family=family, jobs=[RUIZ, JOBS[2]]))
    assert not any(_formats(tmp_path).values())
    for like, lined in (("Resume_1", False), ("Resume_2", True)):
        for _, page in _pages(tmp_path, like, 2, ("Ruiz",))[1]:
            assert len(page.links) == 2 and (len(page.signs["underline"]), len(page.signs["no underline"])) == ((2, 0) if lined else (0, 2))


@pytest.mark.parametrize("tints", [{"skills": BLUE}, {"lines": BLUE}, {"dots": BLUE}])
def test_a_bullet_has_the_colour_it_has_there(tints, tmp_path):
    """That of its line, or one for all of them."""
    _files(tmp_path, dict(tints=tints))
    assert _formats(tmp_path) == {"Resume_1": ""}
    (_, page), = _pages(tmp_path, "Resume_1", 1)[1]
    assert {color == first for _, color, first in proof._dots(page)} == {"dots" not in tints}
    assert {max(color) > 0 for _, color, _ in proof._dots(page)} == ({True} if "dots" in tints else {True, False})


CONTACTS = {                                                 # (the newer files' row, the older one's; what is said of the older one)
    "a number with dashes": (ROW, ("Boise, ID", "555-014-2276", MAIL), ""),
    "a number with +1": (ROW, ("Boise, ID", "+1 555.014.2276", MAIL), ""),
    "words before the details": (ROW, ("Boise, ID", "Phone: (555) 014-2276", f"Email: {MAIL}"), ""),
    "https before an address": ((*ROW, "linkedin.com/in/priya"), (*ROW[:2], MAIL, "https://www.linkedin.com/in/priya"), ""),
    "another town": (ROW, ("Reno, NV", ROW[1], MAIL), "“Reno, NV” here, “Boise, ID” there"),
    "another address": (ROW, (*ROW[:2], "pnc27@sagebrush.example.edu"), "“pnc27@sagebrush.example.edu” here"),
}


@pytest.mark.parametrize("what", CONTACTS)
def test_the_same_details_in_another_dress_are_the_same_details(what, tmp_path):
    """… and stand on a page as the file it follows writes them. Other details in another dress: that is said, no page is refused later."""
    new, old, said = CONTACTS[what]
    _files(tmp_path, dict(links=BLUE, contact=old), dict(links=BLUE, contact=new, jobs=JOBS[1:]), dict(links=BLUE, contact=new, jobs=JOBS[:2]))
    state = _formats(tmp_path)
    assert state["Resume_2"] == state["Resume_3"] == "" and (said in state["Resume_1"] and state["Resume_1"].startswith(NO) if said else not state["Resume_1"])
    if said:
        assert any(old[0 if "town" in what else 2] in x for x in _notes(tmp_path))
        return
    for like, row in (("Resume_1", old), ("Resume_2", new)):
        for _, page in _pages(tmp_path, like, 1)[1]:
            assert [p.row.text for p in page.parts if p.kind == "contact"] == [" | ".join(row).replace("‹", "").replace("›", "")]


def test_a_detail_that_is_no_longer_true_is_named(tmp_path):
    _files(tmp_path, *(dict(contact=c, jobs=j) for c, j in ((("Open to work until June 2024", *ROW), JOBS), (ROW, JOBS[1:]), (ROW, JOBS[:2]), (
        (*ROW, "github.com/priyac"), [JOBS[0], JOBS[2]]))))
    said = " ".join(_notes(tmp_path))
    assert "Resume_1.pdf says “Open to work until June 2024”" in said and "github.com/priyac" in said


def test_the_same_files_are_the_same_storage_in_any_order(tmp_path):
    """The names of the lines ("E2.1") follow the files: they must not follow the order in which a program lists them."""
    _files(tmp_path, dict(), dict(jobs=JOBS[1:], projects=MORE_PROJECTS[:2]))
    (tmp_path / "Resume_1.pdf").rename(tmp_path / "resume_a.pdf")
    files = sorted(tmp_path.glob("*.pdf"))
    banks = [engine.open_storage(x)[0] for x in (tmp_path, files, files[::-1])]
    assert len({tuple((i, b.line(i).text) for i in b.line_ids) for b in banks}) == 1 and len({b.state for b in banks}) == 1


def test_a_file_saved_again_is_looked_at_again(tmp_path):
    """Two files say two grades: the one saved last is believed. Which one that is changes what each format can say truly."""
    folder = _files(tmp_path / "in", dict(rows="bold", degree="B.S. in Finance, GPA 3.6"), dict(degree="B.S. in Finance, GPA 3.7", jobs=JOBS[1:]))
    out, seen = tmp_path / "out", []
    for newest in ("Resume_2", "Resume_1", "Resume_2"):
        os.utime(folder / f"{newest}.pdf", (1_750_000_500 + 60 * len(seen),) * 2)
        seen.append((engine.storage_state(folder, out)["conflicts"], [f["said"] for f in engine.storage_state(folder, out)["formats"]]))
    assert seen[0] == seen[2] != seen[1]


@pytest.mark.parametrize("name", ["Fall-Detection Wristband", "Spring Boot Inventory", "May-Day Alert App"])
def test_a_month_or_a_season_in_a_name_is_no_date(name, tmp_path):
    _files(tmp_path, dict(), dict(jobs=JOBS[1:], projects=[(name, "Boise, ID", "Class Project", "Sep 2024 – Oct 2024", FREE), PROJECTS[1]]))
    assert not any(_formats(tmp_path).values())
    for _, page in _pages(tmp_path, "Resume_1", 2, tuple(FREE))[1]:
        assert any(name in p.row.text for p in page.parts)


@pytest.mark.parametrize("title", ["Leadership", "Volunteering", "Honors and Awards"])
def test_a_section_the_followed_file_lacks_comes_from_the_closest_one_under_its_own_title(title, tmp_path):
    lines = ["Treasurer of the Hiking Club, kept a budget of $4,000", "Mentor of six new students in their first term"]
    _files(tmp_path, dict(), dict(jobs=[JOBS[0], JOBS[2]], projects=MORE_PROJECTS[1:], more={title: lines}))
    bank, style = engine.open_storage(tmp_path)
    for closest, there in (("Resume_1", False), ("Resume_2", True)):
        scores = Scores({i: 99 if bank.line(i).text in lines else 30 for i in bank.line_ids}, {}, {}, closest)
        plan, look = engine.choose(bank, style, scores, Want(like="Resume_1"))
        pdf, _ = engine.draw(bank, look, plan)
        assert not [c for c in proof.prove(pdf, [(r.path.name, r.data) for r in bank.resumes], "Resume_1")[0] if not c.ok]
        assert [set(items) <= set(lines) for b, (_, items) in zip(proof.read("p", pdf).blocks, _said(proof.read("p", pdf))) if b.title == title.upper()] == [True] * there


def test_what_a_page_never_shows_is_what_it_never_shows(tmp_path):
    """No line the file has itself, and no job of the name of its own school."""
    hall = (SCHOOL[0], "Boise, ID", "Teaching Assistant", "Sep 2024 – Dec 2024", ["Held the weekly hour for 30 students"])
    _files(tmp_path, dict(jobs=[hall, *JOBS[:2]]), dict(rows="one", jobs=JOBS[:2]))
    bank, style = engine.open_storage(tmp_path)
    engine.rehearsed(bank, style, None)
    for r in bank.resumes:
        own = " ".join(p.row.text for p in proof.read("p", r.data).parts)
        assert not any(x in own for x in planner.never_shown(bank, style, r.key))
    assert any("Teaching" in x or "Held the weekly" in x for x in planner.never_shown(bank, style, "Resume_2"))


@pytest.mark.parametrize("change", [dict(formats={"Resume_1": ""}), dict(formats={"Resume_1": None, "Resume_2": ""}), dict(kept_off={"Resume_1": None}),
                                    dict(kept_off={"Resume_1": [1]}), dict(kept_off=[]), dict(version="1")])
def test_a_kept_rehearsal_that_is_not_whole_is_made_again(change, tmp_path, monkeypatch):
    import json
    folder, out = _files(tmp_path / "in", dict(), dict(jobs=JOBS[1:])), tmp_path / "out"
    first = engine.storage_state(folder, out)["formats"]
    kept = json.loads((out / "formats.json").read_text(encoding="utf-8"))
    (out / "formats.json").write_text(json.dumps({k: {**v, **change} for k, v in kept.items()}), encoding="utf-8")
    monkeypatch.setattr(engine, "_rehearsed", {})
    assert engine.storage_state(folder, out)["formats"] == first
    assert json.loads((out / "formats.json").read_text(encoding="utf-8")).keys() == kept.keys()
    assert audit.rehearsal(out, engine.open_storage(folder)[0].state, engine.VERSION)[0] == {"Resume_1": "", "Resume_2": ""}
