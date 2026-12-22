"""The gate: a good page passes every check, and every page damaged on purpose (damage.py) is refused by the checks that are
meant to see it."""
import pytest
from damage import DAMAGE, everything, good, refused

from resume_tailor import register
from resume_tailor.register import Check


@pytest.fixture(scope="module")
def results():
    return everything()


def test_a_good_page_passes_every_check():
    assert refused(good().pdf) == {}


@pytest.mark.parametrize("name", DAMAGE)
def test_a_damaged_page_is_refused_by_the_right_checks(results, name):
    got, needed = results[name], DAMAGE[name][1]
    assert "error" not in got and needed <= set(got), got


def test_every_check_has_a_page_it_refuses(results):
    """A check that never refuses anything checks nothing. (sources and twice: the files and the plan, not the page — below
    and in test_reading.py)"""
    seen = {c for got in results.values() for c in got}
    assert set(register.PROOF) | set(register.CHECKS) == seen


def test_no_page_at_all():
    for junk in (b"", b"%PDF-1.4 nothing", b"<html>", good().pdf[:2000]):
        assert set(refused(junk)) == set(register.PROOF) | set(register.CHECKS)


def test_what_is_missing_is_a_refusal():
    """No result, a result twice, an unknown one, a check that looked at nothing or stopped: never an approval."""
    fine = [Check(k, True, "", 5) for k in register.ALL]
    assert register.problem(fine, register.ALL) == ""
    for bad in (fine[1:], fine + fine[:1], [*fine[1:], Check(fine[0].id, True, "", 0)], [*fine[1:], Check(fine[0].id, None, "", 5)]):
        assert register.problem(bad, register.ALL)
    assert not register.run("rows", lambda: 1 / 0).ok and not register.run("rows", lambda: ([], "fine", 0)).ok


def test_one_achievement_in_two_wordings_and_a_line_of_another_job():
    from resume_tailor import checks, engine
    from resume_tailor.planner import Picked, Plan
    g = good()
    harbor = next(e for e in g.bank.entries if e.name.startswith("Harbor"))
    other = next(e for e in g.bank.entries if e.kind == "work" and e.id != harbor.id)

    def shown(lines):
        return Plan([(t, [Picked(p.entry, p.header, lines) if p.entry.id == harbor.id else p for p in ps])
                     for t, ps in g.plan.sections], 0, set())
    both = {c.id for c in checks.run_checks(g.pdf, g.specs, shown(harbor.lines), g.bank, g.style) if not c.ok}
    assert "twice" in both
    assert any("another entry's line" in x for x in checks._together(shown([other.lines[0]]), g.bank))
    assert engine.VERSION
