"""You say what should change: a new version is made and audited like the first, and whether a wish came true is read off the
new page by the program."""
import pytest
from made_up import POSTING, adapted, analysis, fake, write_resumes
from ordinary import in_the_middle

from resume_tailor import Job, audit, engine, feedback, planner, revise, tailor
from resume_tailor.errors import TailorError
from resume_tailor.feedback import wish

JOB = Job(POSTING, "Northwind Hydraulics", "Water Resources Intern", key="job_1")


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    return write_resumes(tmp_path_factory.mktemp("stored"))


@pytest.fixture(scope="module")
def bank(stored):
    return engine.open_storage(stored)[0]


@pytest.fixture
def first(stored, bank, tmp_path):
    return tailor(JOB, stored, tmp_path, claude=fake(bank).claude())


def _entry(bank, start):
    return next(e for e in bank.entries if e.name.startswith(start))


def _shown(record):
    """-> the ids of the entries on the page, and of the lines"""
    lines = [x["id"] for s in record["shown"] for e in s["entries"] for x in e["lines"]]
    return [*dict.fromkeys(i.split(".")[0] for i in lines)], lines


def _say(first, stored, bank, said, *wishes, ai=None, **kw):
    ai = ai or fake(bank, feedback=adapted(*wishes, relevance=kw.pop("relevance", ()), replaced=kw.pop("replaced", ())))
    return revise(first.pdf.name, said, stored, first.folder.parent, claude=ai.claude(), **kw), ai


def test_a_job_goes_and_a_project_leads(first, stored, bank):
    out, dam, team = first.folder.parent, _entry(bank, "Removal"), _entry(bank, "Timber")
    v, ai = _say(first, stored, bank, "leave out the dam, lead with the bridge team",
                 wish("no dam study", leave_out_entry=[dam.id], answer="It is gone."),
                 wish("the bridge team first", show_entry=[team.id], first=[team.id], answer="It leads now."))
    entries, _ = _shown(v.result.record)
    last = v.result.record["shown"][-1]["entries"]
    assert v.changed and [a["done"] for a in v.answers] == [True, True]
    assert dam.id not in entries and last[0]["lines"][0]["id"].startswith(f"{team.id}.")
    assert v.result.record["approved"] and len(v.result.record["checks"]) == 29 and ai.asked.count("review") == 1
    assert "analysis" not in ai.asked                                               # the job is not read again: cheaper
    # both versions are there, the new one counts, the old one can be taken back
    assert v.result.record["after"] == first.pdf.name and v.result.record["family"] == first.record["family"]
    assert first.pdf.is_file() and audit.current(out) == {v.result.folder.name}
    assert tailor(JOB, stored, out, claude=object()).pdf == v.result.pdf
    audit.prefer(out, first.folder.name)
    assert audit.current(out) == {first.folder.name} and tailor(JOB, stored, out, claude=object()).pdf == first.pdf


def test_words_are_never_written(first, stored, bank):
    v, _ = _say(first, stored, bank, "make it say 60% instead of 38%", wish("another figure", possible=False, answer="Only stored words are used."))
    assert not v.changed and v.answers == [{"asked": "another figure", "done": False, "answer": "Only stored words are used."}]
    assert len(audit.records(first.folder.parent)) == 1 and engine.approved(first.folder.parent, first.pdf.name)


def test_two_wordings_of_one_achievement_are_refused_with_the_reason(first, stored, bank):
    harbor = _entry(bank, "Harbor")
    pair = sorted(next(p for p in bank.overlaps if p <= {ln.id for ln in harbor.lines}))
    v, _ = _say(first, stored, bank, "show both", wish("both wordings", show=pair, answer="Both are there."))
    assert not v.answers[0]["done"] and "Both are there" not in v.answers[0]["answer"]
    if v.changed:
        assert not set(pair) <= set(_shown(v.result.record)[1])


def test_the_model_says_done_but_the_page_says_no(first, stored, bank):
    """A school cannot go: every stored résumé carries it. The answer comes from the page, not from the model."""
    v, _ = _say(first, stored, bank, "drop the first school", wish("no first school", leave_out_entry=["E1"], answer="It is gone."))
    assert not v.answers[0]["done"] and "It is gone" not in v.answers[0]["answer"]


def test_too_little_left_without_it_is_the_reason(tmp_path):
    """One résumé, and nothing else is stored: without one of its jobs there is no page. (Not: it does not fit.)"""
    in_the_middle(tmp_path / "in")
    now = engine.open_storage(tmp_path / "in")[0]
    ai = lambda **kw: fake(now, analysis=analysis(now, closest="Resume_One"), **kw).claude()                    # noqa: E731
    r = tailor(JOB, tmp_path / "in", tmp_path / "out", claude=ai())
    cafe = _entry(now, "Tamarack")
    v = revise(r.pdf.name, "leave out the coffee shop job", tmp_path / "in", tmp_path / "out",
               claude=ai(feedback=adapted(wish("no coffee shop", leave_out_entry=[cafe.id], answer="It is gone."))))
    assert not v.changed and v.answers == [{"asked": "no coffee shop", "done": False, "answer": (
        "Not done: without it “EXPERIENCE” has fewer entries than on any of your résumés: store another résumé with other lines that "
        "can take its place.")}]
    row = {**wish("no coffee shop", leave_out_entry=[cafe.id]), "why": planner.TOO_SHORT}
    assert feedback._why_not(row, now) == ("without it too few lines are left to fill a page in your format: store another résumé "
                                           "with other lines that can take its place")


def test_more_of_a_theme(first, stored, bank):
    site = _entry(bank, "Granite")
    before = _shown(first.record)[0]
    v, _ = _say(first, stored, bank, "more site work", wish("more site work", answer="Site work counts for more."),
                relevance=[(ln.id, 100) for ln in site.lines])
    assert site.id in _shown(v.result.record)[0] or site.id in before


def test_the_latest_word_counts(first, stored, bank):
    dam = _entry(bank, "Removal")
    v, _ = _say(first, stored, bank, "leave out the dam", wish("no dam", leave_out_entry=[dam.id], answer="Gone."))
    w, _ = _say(v.result, stored, bank, "bring the dam back", wish("dam back", show_entry=[dam.id], answer="Back."))
    assert dam.id in _shown(w.result.record)[0] and w.answers[0]["done"]             # (although the model did not name the old wish)
    same, _ = _say(w.result, stored, bank, "I want the dam", wish("the dam", show_entry=[dam.id], answer="Back."))
    assert not same.changed and same.answers[0]["answer"] == "The page already is so."


def test_a_wish_for_every_resume(first, stored, bank):
    out, dam = first.folder.parent, _entry(bank, "Removal")
    v, _ = _say(first, stored, bank, "never show the dam", wish("no dam", leave_out_entry=[dam.id], answer="Gone."), always=True)
    assert [w["text"] for w in audit.wishes(out)] == ["never show the dam"]
    ai = fake(bank, feedback=adapted(wish("no dam", leave_out_entry=[dam.id], answer="Gone.")))
    r = tailor(Job(POSTING, "Second Employer", "Intern", key="job_2"), stored, out, claude=ai.claude())
    assert dam.id not in _shown(r.record)[0] and "never show the dam" in str(ai.seen[ai.asked.index("feedback")]["body"])
    audit.set_wishes(out, [])
    assert audit.wishes(out) == []


def test_a_version_an_auditor_refuses_leaves_the_one_before(first, stored, bank):
    dam = _entry(bank, "Removal")
    ai = fake(bank, faults={"head": "the name is not centred"}, feedback=adapted(wish("no dam", leave_out_entry=[dam.id], answer="Gone.")))
    with pytest.raises(TailorError, match="not centred"):
        _say(first, stored, bank, "leave out the dam", ai=ai)
    out = first.folder.parent
    assert audit.current(out) == {first.folder.name} and tailor(JOB, stored, out, claude=object()).pdf == first.pdf


def test_the_stored_files_changed_meanwhile(first, stored, bank, tmp_path):
    """The job is read anew with the files as they are now; everything you said still counts."""
    fewer = write_resumes(tmp_path / "fewer", ["Resume_Water", "Resume_Site"])
    now = engine.open_storage(fewer)[0]
    team = _entry(now, "Timber")
    ai = fake(now, analysis=analysis(now, closest="Resume_Water"), feedback=adapted(wish("the team", show_entry=[team.id], answer="There.")))
    v = revise(first.pdf.name, "show the team", fewer, first.folder.parent, claude=ai.claude())
    assert "analysis" in ai.asked and team.id in _shown(v.result.record)[0]


def test_nothing_said(first, stored):
    with pytest.raises(TailorError, match="what should change"):
        revise(first.pdf.name, " ", stored, first.folder.parent, claude=object())
