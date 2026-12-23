"""Storages nobody thought of: files with habits, jobs and lines by chance (ordinary.by_chance), that tell the same job, project or
school in two ways or under two titles, and pages for them with relevances by chance. Where the program said that a page can be made
in a format, every such page must pass; nothing is told on it twice, nothing under another heading, and no row looks other than in
the file that is followed. The last three are looked at here by means of their own, not by the program's proof: the storages are
written here, so it is known which entries are one thing and which lines one achievement, however they are told.

    python tests/test_by_chance.py 0 150      the same for more of them, with the numbers"""
import collections
import io
import logging
import os
import random
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [p for p in (str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)) if p not in sys.path]
from ordinary import ADDED, MORE_JOBS, MORE_PROJECTS, NAMES, PRIZES, WORDS, _bare, by_chance  # noqa: E402

from resume_tailor import engine, proof, storage  # noqa: E402
from resume_tailor.checks import run_checks  # noqa: E402
from resume_tailor.errors import BadStorage  # noqa: E402
from resume_tailor.feedback import Want  # noqa: E402
from resume_tailor.planner import Scores  # noqa: E402
from resume_tailor.reader import Header, Run  # noqa: E402

# (chosen for what went wrong in them once: letters of another file, other white space, sections that do not fill a page, a ring in
# one file of two that are alike, a page that was full only by the measure of another name …)
SEEDS = (1, 6, 11, 20, 22, 29, 116, 122, 124, 138)
# (the same, of storages that tell one thing in two ways: a school with two degrees' names, lines in another order, a page that was too
# short by the first guess only …)
RETOLD = (240, 242, 244, 312, 315, 321, 355, 413, 667)
# (the same, of storages that tell a thing under two titles, or write their headings in capitals or their dates in figures)
ELSEWHERE = (3, 14, 18, 26, 27, 48, 69, 81, 83)
# (the same, of storages with links, colours and projects that have little in their heading)
COLOURED = (2, 6, 10, 19, 23, 30, 33, 37, 41, 54, 55, 58, 59)
TITLES = ("summary", "education", "experience", "projects", "skills", "volunteering", "honorsandawards")


def _rows(data: bytes) -> list[tuple]:
    """The rows from the top down: the text, where it begins and ends, and its letters with their sizes and colours, as pdfplumber
    sees them."""
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        rows = collections.defaultdict(list)
        for c in pdf.pages[0].chars:
            if c["text"].strip():
                rows[round(c["matrix"][5], 1)].append(c)
    for _, row in sorted(rows.items(), reverse=True):
        row.sort(key=lambda c: c["x0"])
        out.append(("".join(c["text"] for c in row), row[0]["x0"], row[-1]["x1"],
                    [(round(c["size"], 1), c["fontname"].split("-")[-1], _ink(c["non_stroking_color"])) for c in row if c["text"] != "•"]))
    return out


def _ink(colour) -> tuple:
    of = tuple(colour) if isinstance(colour, (tuple, list)) else (colour or 0,)
    return tuple(round(v, 2) for v in (of * 3 if len(of) == 1 else of))


def _unlike(mine: list, theirs: list) -> list[str]:
    """A row that the file followed has too stands there in the same place and letters; and its titles in the same order."""
    out = [f"{a[0][:50]}: {a[1:3]} instead of {there[0][1:3]}" for a in mine if (there := [b for b in theirs if a[0] == b[0]])
           and not any(abs(a[1] - b[1]) <= 1.6 and abs(a[2] - b[2]) <= 3 and a[3] == b[3] for b in there)]
    titles = [[r[0] for r in rows if r[0].lower() in TITLES] for rows in (mine, theirs)]
    return out + [f"titles {titles[0]} instead of {titles[1]}"] * ([t for t in titles[0] if t in titles[1]] != titles[1])


def _found(text: str, words: list[str]) -> list[tuple[int, str]]:
    """Where each of these stands in the text, the longest first: what is a part of a longer one is not found once more."""
    out = []
    for w in sorted(set(words), key=len, reverse=True):
        while (at := text.find(w)) >= 0:
            out.append((at, w))
            text = text[:at] + "\n" * len(w) + text[at + len(w):]
    return sorted(out)


def _twice(rows: list, files: dict) -> list[str]:
    """What is told on the page twice, and what stands under the heading of something else."""
    text = "".join(r[0].lstrip("•◦") for r in rows)
    told = [e for _, entries in files.values() for e in entries]
    lines, rest = _found(text, [x for e in told for x in e.lines]), text
    for at, x in lines:                                      # (the prize for a project names it, and is no heading)
        rest = rest[:at] + "\n" * len(x) + rest[at + len(x):]
    heads = _found(rest, [e.head for e in told])
    things = collections.Counter(next(e.thing for e in told if e.head == h) for _, h in heads)
    known = {x: _achievement(x) for _, x in lines}
    out = [f"{thing}: twice" for thing, n in things.items() if n > 1]
    out += [f"“{x[:40]}”: twice" for x, n in collections.Counter(known.values()).items() if n > 1]
    out += ["two GPAs"] * (text.count("GPA") > 1)
    out += [f"{x}: twice" for x in ADDED if text.lower().count(_bare(x).lower()) > 1]
    for _, x in lines:                                       # (a prize for a project, and that project: only where a file has both)
        thing = next((PRIZES[p] for p in PRIZES if _bare(p) == x), "")
        if thing in things and not any({thing, x} <= {v for e in entries for v in (e.thing, *e.lines)} for _, entries in files.values()):
            out.append(f"“{x[:40]}” and {thing}")
    for at, x in lines:
        above = max((h for h in heads if h[0] < at), default=None)
        if above and "Coursework" not in x:
            mine = [e for e in told if e.head == above[1]]
            if not any((a.thing, a.role) == (e.thing, e.role) for a in mine for e in told if x in e.lines):
                out.append(f"“{x[:40]}” stands under {above[1][:40]}")
    return out


def _written(rows: list, key: str, files: dict) -> list[str]:
    """The names in capitals among those that are not, or the other way round, and dates in another form."""
    def dating(head: str) -> set:                            # (without spaces: "Jun2025–Aug2025"; "May" is short and in full)
        month = r"(?<![a-z])(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
        return {name for name, form in (("figures", r"\d\d/\d{4}"), ("words", r"[A-Z][a-z]+\.?\d{4}"), ("short", rf"{month}\d{{4}}"), (
            "a dot", rf"{month}\.\d{{4}}"), ("in full", rf"{month}[a-z]+\d{{4}}")) if re.search(form, head)} | {
            m[1] for m in re.finditer(r"\d{4}(–|-|to)(?=[A-Z\d])", head)}
    def loud(head: str) -> bool:
        return any(_bare(n.upper()) in head for x, some in NAMES.items() for n in (x, *some))
    text, told = "".join(r[0].lstrip("•◦") for r in rows), [e for _, entries in files.values() for e in entries]
    for x in {x for e in told for x in e.lines}:             # (a prize names a project, in the words of the prize)
        text = text.replace(x, "\n")
    heads = {h for _, h in _found(text, [e.head for e in told])} - {e.head for e in told if e.thing not in NAMES}
    own = [e.head for e in files[f"{key}.pdf"][1] if e.thing in NAMES]
    out = [f"{h[:40]}: in capitals or not" for h in heads if loud(h) != loud(own[0])]
    known = set().union(*map(dating, own))                   # (only what that file shows some of can be unlike it)
    kinds = [k for k in ({"figures", "words"}, {"short", "a dot", "in full"}, {"–", "-", "to"}) if k & known]
    return out + [f"{h[:40]}: another form of dates" for h in heads if any(dating(h) & k - known for k in kinds)]


def _achievement(line: str) -> str:
    return next((_bare(a) for a, b in WORDS.items() if line == _bare(b)), line)


def _in_conflict(said: str) -> bool:
    """Is the reason that two files really say two things of one entry (another month of graduation, say), in two forms?"""
    def bare(text: str) -> str:
        for i, month in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1):
            text = re.sub(rf"\b{month}[a-z]*\.? (?=\d{{4}})", f"{i:02}", text.lower())
        return re.sub(r"[\W_]", "", text)
    found = re.search("“(.+?)” says something else than “(.+?)” in .*; write it the same way in both", said)
    return bool(found) and bare(found[1]) != bare(found[2])


def pages(seed: int, each: int, retold: int = 3) -> tuple[int, collections.Counter, list[str], list[str]]:
    """each: how many pages for every format that is followed. -> (seed, how many files, formats, pages; what is wrong; what the
    program said of the files it does not follow)"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        return seed, *_pages(Path(tmp), seed, each, retold)


def _pages(folder: Path, seed: int, each: int, retold: int) -> tuple[collections.Counter, list[str], list[str]]:
    logging.disable(logging.WARNING)
    files = by_chance(folder, seed, retold)
    n, wrong, of = collections.Counter(storages=1), [], random.Random(f"relevances of {seed}")
    try:
        state = engine.storage_state(folder)
    except BadStorage as e:
        said = [str(e)]
        n["storages without a page"] += 1
    else:
        said = [f["said"] for f in state["formats"] if not f["ok"]] + [w for _, w in state["skipped"]]
        n["storages without a page"] += not state["ready"]
        n["formats"] += len(state["formats"])
        n["usual files that are not followed"] += sum(not f["ok"] and not files[f["file"]][0] and not _in_conflict(f["said"])
                                                      for f in state["formats"])
        bank, style = engine.open_storage(folder)
        stored = [proof.read(r.path.name, r.data) for r in bank.resumes]
        for key in [Path(f["file"]).stem for f in state["formats"] if f["ok"]]:
            n["formats followed"] += 1
            theirs = _rows(next(r.data for r in bank.resumes if r.key == key))
            for _ in range(each):
                n["pages"] += 1
                scores = Scores({i: of.randint(0, 95) for i in bank.line_ids}, {}, {}, of.choice(bank.resumes).key)
                try:
                    plan, look = engine.choose(bank, style, scores, Want(like=key))
                    pdf, specs = engine.draw(bank, look, plan)
                    bad = [f"{c.id}: {c.detail}" for c in run_checks(pdf, specs, plan, bank, look, {}) + proof.prove(
                        pdf, stored, key)[0] if not c.ok]
                except Exception as e:                       # (no page after a yes is as bad as a wrong one)
                    n["pages crashed"] += 1
                    wrong.append(f"{seed} {key}: {type(e).__name__}: {e}")
                    continue
                rows = _rows(pdf)
                n["pages refused"] += bool(bad)
                n["pages that tell a thing twice"] += bool(_twice(rows, files))
                other = _unlike(rows, theirs) + _written(rows, key, files)
                n["pages with a row unlike the stored one"] += bool(other)
                wrong += [f"{seed} {key}: {x}" for x in bad + _twice(rows, files) + other]
    n["files not followed"] += len(said)
    return n, wrong, said


def everything(seeds, each: int, workers: int, retold: int = 3):
    with ProcessPoolExecutor(max_workers=min(workers, os.cpu_count() or 1)) as pool:
        yield from pool.map(partial(pages, each=each, retold=retold), seeds)


@pytest.mark.parametrize("seeds, retold", [(SEEDS, 0), (RETOLD, 1), (ELSEWHERE, 2), (COLOURED, 3)], ids=[
    "other habits", "one thing told in two ways", "one thing under two titles", "links and colours"])
def test_a_yes_holds(seeds, retold):
    found = list(everything(seeds, 1, 4, retold))
    assert [x for _, _, wrong, _ in found for x in wrong] == []
    n = sum((n for _, n, _, _ in found), collections.Counter())
    assert n["pages"] >= 15 and not n["usual files that are not followed"], [x for *_, said in found for x in said]


# ---- the maker and the proof, each in words of its own, of one opinion ----------------------------------------------------------
SPELLED = ("JP Morgan Chase & Co.", "JPMorgan Chase", "NDSU Bookstore", "North Dakota State University Bookstore", "Wal-Mart",
           "Walmart Stores", "St. Luke's Clinic", "St Lukes Clinic", "U.S. Bank", "US Bank", "Café Zoë", "Cafe Zoe", "C++ Compiler",
           "C# Compiler", "3M", "A. O. Smith", "Class Project", "Lab", "Data Lab | Tools: Python", "Data Lab West | Tools: R",
           "Groundwater Model", "Clean Water Abroad", "R&D Center", *(x for some in NAMES.items() for x in (some[0], *some[1])))
ROLES = ("", "", "Software Engineer", "Data Engineer", "Barista", "Class Project", "Assistant", "IT Assistant", "Intern | Tools: C++, SQL",
         "BSc Biology", "B.S. in Biology, GPA 3.6", "Bachelor of Science in Biology", "B.A. in Biology")
WHEN = ("", "2024", "Jun 2025 – Aug 2025", "Jun – Aug 2025", "Summer 2025", "06/2025 – 08/2025", "Jan. 2024 – Present", "May 2027",
        "Expected May 2027", "Fall 2023 – Spring 2024", "2023 – 2024", "Sept. 2024 to May 2025")


def _heading(of: random.Random, title: str, where: str = "") -> tuple[Header, proof.Block]:
    """One heading by chance, in one row or in two, as the maker holds it and as the proof does."""
    where, role, when = where or of.choice(SPELLED), of.choice(ROLES), of.choice(WHEN)
    first, _, tools = role.partition(" | ")
    rows = [(where, when)] if not role else of.choice([
        [(where, "Boise, ID"), (role, when)], [(where, when), (role, "")], [(f"{first}, {where}{' | ' * bool(tools)}{tools}", when)]])
    (left, right), *more = [([Run(a)], [Run(b)] * bool(b)) for a, b in rows]
    return Header(left, right, more), proof.Block(title, [
        SimpleNamespace(left=SimpleNamespace(text=a), right=SimpleNamespace(text=b) if b else None) for a, b in rows])


OWN = ("University of Central Florida", "Georgia Institute of Technology", "The Ohio State University", "Texas A&M University",
       "North Dakota State University (NDSU)", "New York University – Stern School of Business", "St. Olaf College", "Lake-Sumter State College",
       "UC San Diego, Jacobs School of Engineering", "Université de Montréal", "Saint Mary's College of California", "William & Mary")
AT_SCHOOL = ("UCF", "GIT", "OSU", "TAMU", "NDSU", "NYU", "Ohio", "Texas", "Lake", "Mary's", "Jacobs", "Business", "", "")
CLUBS = ("Robotics Team", "Chess Society", "Library", "Writing Center", "Lab", "Crash Map", "Tutor", "")


def test_the_proof_sees_one_thing_where_the_maker_does_and_nowhere_else():
    """Were it stricter, whole formats would be refused; were it milder, it would be no proof."""
    of, seen = random.Random(3), collections.Counter()
    for n in range(24000):
        own, kind, title = of.choice(OWN), *of.choice((("work", "EXPERIENCE"), ("project", "PROJECTS")))
        names = [" ".join(x for x in (of.choice(("", "", of.choice(AT_SCHOOL), own)), of.choice(CLUBS)) if x) or "Lab" for _ in "ab"]
        (h, b), (h2, b2) = [_heading(of, title, name if n % 2 else "") for name in names]
        maker, theirs = [], set()
        if n % 3:                                            # (n % 3 == 0: files without a school)
            there = Header([Run(own)], [Run("Boise, ID")], [])
            maker = [SimpleNamespace(kind="education", headers=[SimpleNamespace(header=there)])]
            theirs = proof._schools_called([SimpleNamespace(blocks=[proof.Block("EDUCATION", [
                SimpleNamespace(left=SimpleNamespace(text=own), right=SimpleNamespace(text="Boise, ID"))])])])
        may_be_one = storage._one_name(h, h2) or not storage._plainly_two(*(
            SimpleNamespace(kind=kind, headers=[SimpleNamespace(header=x)], lines=[]) for x in (h, h2)), storage._school_names(maker))
        assert may_be_one == bool(proof._one_thing([b], [b2], theirs)), f"{h.text} || {h2.text} ({own})"
        assert storage.same_entry(h, h2) == proof._same_entry(b, b2), f"{h.text} || {h2.text}"
        seen[may_be_one] += 1
    assert min(seen.values()) > 1000


def test_lines_that_the_proof_finds_alike_the_maker_does_too():
    of, stored = random.Random(4), [x for e in (*MORE_JOBS, *MORE_PROJECTS) for x in e[4]]
    pool = [w for x in stored for w in x.split()] + (
        "the of to for with from which that 5 12 1,450 3.7 $9,400 40% C++ à naïve U.S. is led".split())
    alike = 0
    for _ in range(12000):
        a = of.choice(stored) if of.random() < 0.5 else " ".join(of.choices(pool, k=of.randint(3, 16)))
        words = a.split()
        i, j = sorted(of.sample(range(len(words) + 1), 2))
        b = " ".join(of.choices(pool, k=of.randint(0, 6)) + words[i:j] + of.choices(pool, k=of.randint(1, 6)))
        for much, least in ((0.4, storage.UNSURE), (proof.SURELY, storage.SURE)):
            if proof._alike(a, b, much):
                alike += 1
                assert storage.likeness(a, b) >= least or storage.same_run(a, b), f"{a} || {b}"
    assert alike > 2000


def test_a_line_that_names_an_entry_for_the_proof_does_for_the_maker_too():
    of, named = random.Random(6), collections.Counter()
    pool = ("Treasurer of the Student Investment Club 2024 First prize for Libraries Library Bakeries University at Coffee "
            "studied study").split()
    for _ in range(12000):
        h, b = _heading(of, "EXPERIENCE")
        words, school = h.text.replace("|", " ").split(), of.choice(("", "sagebrush state university")).split()
        line = " ".join(of.sample(words, of.randint(1, min(6, len(words)))) + of.choices(pool, k=of.randint(0, 5)))
        if of.random() < 0.3:
            line = f"First prize for {b.head[0].left.text}"
        for least, name in ((2, None), (2, 2), (2, 3), (3, 3)):
            if proof._speaks_of(line, b, set(school), least, name):
                named[name] += 1
                assert storage._called(h, line, frozenset(school), least, name or 99), f"{h.text} || {line}"
    assert min(named.values()) > 1000


def test_what_a_line_says_again_of_a_degree_for_the_proof_it_does_for_the_maker():
    of, again = random.Random(7), collections.Counter()
    added = ("", "Minor in Statistics", "Honors", "magna cum laude", "with Distinction", "Second Major in Computer Science",
             "(Minor: Data Science)")
    degrees = ("Bachelor of Arts in Economics", "B.A. in Economics", "BSc Biology", "Economics", "Master of Science in Data Analytics")

    def school() -> tuple[Header, proof.Block]:
        rows = [("Lake Superior State College", "Duluth, MN"), (f"{of.choice(degrees)}, {of.choice(added)}".rstrip(", "), "May 2027")]
        return Header([Run(rows[0][0])], [Run(rows[0][1])], [([Run(rows[1][0])], [Run(rows[1][1])])]), proof.Block("EDUCATION", [
            SimpleNamespace(left=SimpleNamespace(text=a), right=SimpleNamespace(text=b)) for a, b in rows])
    for _ in range(12000):
        (h, b), (h2, b2) = school(), school()
        way = of.choice(("{}; {}", "Graduated {}", "Coursework: {}, Game Theory", "{} for a thesis on rents", "Tutor of students in {}"))
        line = way.format(of.choice(added), of.choice(added))
        one = SimpleNamespace(headers=[SimpleNamespace(header=h, sources=["A"]), SimpleNamespace(header=h2, sources=["B"])])
        maker = storage.told_again(one.headers[0], SimpleNamespace(text=line, sources=["B"]), [one])
        seen = proof._says_again(line, b, [[b2]])
        again[maker] += 1
        assert maker or not seen, f"{h.text} || {h2.text} || {line}"
    assert min(again.values()) > 1000


def test_a_heading_written_unlike_the_others_for_the_proof_is_so_for_the_maker():
    """In capitals or not, its dates in figures or in words, short or in full …; of "IBM" and "2025" nobody can tell."""
    of, seen = random.Random(8), collections.Counter()
    names = ("IBM", "NASA", "City of Fargo", "Harbor Coffee", "NDSU Library", "AT&T", "Lake Superior State College", "iD Tech",
             "McDonald's", "3M", "SQL Dashboard", "PricewaterhouseCoopers", "Café Noir", "B.S. in Biology", "Unilever")
    places, roles, letter = ("Boise, ID", "MN", "Remote", "New York, NY", "Rome", ""), ("Clerk", "Teller Intern", "RA"), SimpleNamespace(
        bold=True, italic=False)

    points = "Jan Jan. January March Mar Apr. April May Jun June Jul. July Aug Aug. August Sep Sept. September Dec December Fall".split()

    def case(x: str) -> str:
        return x.upper() if of.random() < 0.35 else x

    def one() -> tuple[Header, list]:
        name = case(of.choice(names)) + of.choice(("", ", " + case("Honors College"), " | Python", " – Class Project"))
        a, b = (of.choice(points) + of.choice((" 2024", " 2025")) for _ in "ab")
        when = of.choice((*WHEN, *[f"{a[:-5] if of.random() < 0.2 else a}{of.choice((' – ', ' - ', '–', ' to '))}{b}"] * 24, a))
        rows = [(name, case(of.choice(places))), (case(of.choice(roles)), when)]
        (left, right), *more = [([Run(a, bold=True)], [Run(b)] * bool(b)) for a, b in rows]
        return Header(left, right, more), [
            SimpleNamespace(left=SimpleNamespace(text=a, glyphs=[letter] * len(a.replace(" ", ""))),
                            right=SimpleNamespace(text=b) if b else None) for a, b in rows]
    for _ in range(12000):
        (h, rows), file = one(), [one() for _ in range(of.randint(1, 5))]
        section = file[:of.randint(1, 3)]
        like = [other for x, other in section if storage.same_rows(h, x)]
        refused = bool(like and proof._another_way(rows, like, [other for _, other in file]))
        seen[refused] += 1
        assert not (refused and storage.in_rows_of(([x for x, _ in section], [x for x, _ in file], set()), h)), \
            f"{h.text} || {[x.text for x, _ in file]}"
    assert min(seen.values()) > 1000


def test_the_figures_a_line_states_are_the_same_for_both():
    of, words = random.Random(5), (
        "GPA GPA: gpa Major SAT: SAT TOEFL Fall May Sept. Spring 2023/24 2024 with top the and of 3.7 3.70/4.00 3.7/4.0, 3,8 1450 5% "
        "12/20 Dean's List, three (GPA 3.7) = / 1,200 students IELTS CS 101 Rank 3/120 über").split()
    said = [" ".join(of.choices(words, k=of.randint(1, 7))) for _ in range(20000)]
    assert [x for x in said if {n.upper() for n in storage.figures(x)} != proof._figures(x)] == []
    assert storage.figures("Graduated with 3.8 of 4.0") == storage.figures("Ranked with 5% in May 3/120") == set()
    assert storage.figures("BS 3.8 GPA, SAT 1450") == {"bs", "gpa", "sat"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    total = collections.Counter()
    for seed_, n_, wrong_, said_ in everything(range(*map(int, sys.argv[1:3])), 3, 2):
        total.update(n_)
        for x_ in [f"WRONG {x}" for x in wrong_] + [
                f"  no{' (a usual one)' * n_['usual files that are not followed']}: {seed_} {x}" for x in said_]:
            print(x_, flush=True)
    print(", ".join(f"{k}: {v}" for k, v in total.items()))
