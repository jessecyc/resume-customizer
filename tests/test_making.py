"""One job in, one approved résumé out: what is asked, what is kept, what happens when the AI fails or an auditor objects."""
import datetime as dt
import itertools
import json
import os
import re
import shutil
import threading
from dataclasses import replace
from pathlib import Path

import made_up
import pytest
from made_up import FakeAI, POSTING, analysis, fake, review, write_resumes
from pypdf import PdfReader

from resume_tailor import Job, audit, auditors, disk, engine, proof, register, tailor
from resume_tailor.errors import ModelUnavailable, NoKey, NotApproved, TailorError, Unreadable
from resume_tailor.reader import read_resume
from resume_tailor.style import gaps_of, white_space

JOB = Job(POSTING, "Northwind Hydraulics, Inc.", "Water Resources Intern", key="job_1")


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    return write_resumes(tmp_path_factory.mktemp("stored"))


@pytest.fixture(scope="module")
def bank(stored):
    return engine.open_storage(stored)[0]


@pytest.fixture(scope="module")
def made(stored, bank, tmp_path_factory):
    """One tailoring through the real SDK. -> (result, the stand-in, the output folder)"""
    out, ai = tmp_path_factory.mktemp("made"), fake(bank)
    return tailor(JOB, stored, out, claude=ai.claude()), ai, out


@pytest.mark.parametrize("which", ["round bullets", "one résumé"])
def test_other_storages_are_as_good(tmp_path, monkeypatch, which):
    """A typed "•" instead of a drawn square (what most word processors write), and a storage of a single résumé."""
    if which == "round bullets":
        monkeypatch.setattr(made_up, "STYLE", replace(made_up.STYLE, marker=("char", 49.92, 10.08, 0.0, False)))
    folder = write_resumes(tmp_path / "in", names=("Resume_Water",) if which == "one résumé" else tuple(made_up.RESUMES))
    bank = engine.open_storage(folder)[0]
    ai = FakeAI(analysis=analysis(bank, closest="Resume_Water"), review=review())
    r = tailor(JOB, folder, tmp_path / "out", claude=ai.claude())
    assert r.record["approved"] and len(r.record["checks"]) == len(register.ALL)
    assert ("•" in PdfReader(r.pdf).pages[0].extract_text()) == (which == "round bullets")


def _ids(record):
    return [x["id"] for s in record["shown"] for e in s["entries"] for x in e["lines"]]


def test_the_result_passed_everything_and_every_line_is_a_stored_line(made, bank):
    r = made[0]
    assert r.record["approved"] and {c["id"] for c in r.record["checks"]} == set(register.ALL)
    assert all(c["ok"] and c["looked_at"] for c in r.record["checks"])
    page = read_resume(r.pdf)
    shown = [x.text for s in page.sections for e in s.entries for x in e.bullets]
    assert set(shown) <= {ln.text for e in bank.entries for ln in e.lines} and len(shown) == len(set(shown))
    assert "sediment" in r.text and "MODFLOW" in r.text                             # what this job asks for
    left, top, right, bottom = white_space(r.pdf.read_bytes())
    assert abs(top - bottom) <= 0.5 and abs(left - right) <= 0.5
    assert all(max(v) - min(v) < 0.06 for v in gaps_of(page.lines).values())
    assert re.fullmatch(r"Resume_Northwind_[0-9a-f]{6}\.pdf", r.pdf.name)
    assert engine.sha(r.pdf.read_bytes()) == r.record["seal"]["sha256"] and r.record["seal"]["sha256"].startswith(r.pdf.stem[-6:])
    assert {p.name for p in r.folder.iterdir()} == {r.pdf.name, "report.html", "posting.txt", "tailor.json"}


def test_what_the_ai_is_asked(made, bank):
    """Only ids and numbers can come back; the auditors get none of what the résumé was made with."""
    ai = made[1]
    assert sorted(ai.asked) == sorted(["analysis", "review", "proofreader", "format inspector", "content auditor"])
    by = dict(zip(ai.asked, (x["body"] for x in ai.seen)))
    first, second = by["analysis"], by["review"]
    assert first["model"] == "claude-opus-5-6" and first["fallbacks"] == "default"
    schema = first["output_config"]["format"]["schema"]
    assert schema["properties"]["lines"]["items"]["properties"]["id"]["enum"] == bank.line_ids
    assert first["system"] == second["system"] and first["system"][1]["cache_control"] == {"type": "ephemeral"}
    assert "Northwind" not in json.dumps(first["system"]) and "<job_posting>" in first["messages"][0]["content"][0]["text"]
    assert second["messages"][0]["content"][0]["type"] == "image"
    for name in ("proofreader", "format inspector"):
        texts = json.dumps([by[name]["system"], [p for p in by[name]["messages"][0]["content"] if p["type"] == "text"]])
        assert "Ellison" not in texts and "SWMM" not in texts and "Northwind" not in texts         # (it is not told what to see)
    assert made[0].record["dollars"] == pytest.approx(5 * (1000 * 4 + 500 * 20 + 2000 * 5) / 1e6)


def test_the_audit_sheet_shows_every_row_beside_its_source(made):
    html = (made[0].folder / "report.html").read_text(encoding="utf-8")
    n = len(made[0].record["found"])
    assert f"{n} of {n} found" in html and "Nuclear plant licensing" in html and "not in any stored résumé" in html
    for name in (*register.REQUIREMENTS.values(), "What nobody checked", "Proofreader", "Format inspector", "Content auditor"):
        assert name in html
    assert len(list((made[2] / "sources").glob("*.pdf"))) == 3                      # the stored files as they were


# ---- a kept résumé -------------------------------------------------------------------------------------------------
def test_the_same_job_again_costs_nothing(made, stored):
    r, _, out = made
    again = tailor(JOB, stored, out, claude=object())
    assert again.reused and again.pdf == r.pdf
    sha = r.record["bank"]
    assert engine.find_kept(out, JOB, sha) and not engine.find_kept(out, JOB, "other files")
    assert not engine.find_kept(out, Job(POSTING, JOB.company, JOB.title), sha)               # (a job without an id)
    assert not engine.find_kept(out, Job(POSTING + " Remote.", JOB.company, JOB.title, "job_1"), sha)       # another posting
    assert engine.find_kept(out, Job(POSTING.replace(" ", "\n"), JOB.company, JOB.title, "job_1"), sha)     # the same, read again


def test_a_file_changed_after_its_approval_is_never_handed_over(stored, bank, tmp_path):
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    assert engine.approved(tmp_path, r.pdf.name).data == r.pdf.read_bytes()
    whole = r.pdf.read_bytes()
    r.pdf.write_bytes(whole + b"\n% one byte more")
    with pytest.raises(NotApproved, match="changed afterwards"):
        engine.approved(tmp_path, r.pdf.name)
    r.pdf.write_bytes(b"")
    with pytest.raises(NotApproved):
        engine.approved(tmp_path, r.pdf.name)
    r.pdf.write_bytes(whole)
    # somebody writes "approved" for other bytes: they are proven anew, from the stored files
    rec = json.loads((r.folder / "tailor.json").read_text(encoding="utf-8"))
    import damage
    bad = damage.good().words("38%", "83%")
    rec["seal"]["sha256"], rec["file"] = engine.sha(bad), f"Resume_Northwind_{engine.sha(bad)[:6]}.pdf"
    (r.folder / rec["file"]).write_bytes(bad)
    (r.folder / "tailor.json").write_text(json.dumps(rec), encoding="utf-8")
    with pytest.raises(NotApproved):
        engine.approved(tmp_path, rec["file"])
    with pytest.raises(NotApproved, match="not among"):
        engine.approved(tmp_path, "Resume_Else_abcdef.pdf")


def test_a_kept_file_that_was_damaged_is_made_anew(stored, bank, tmp_path):
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    r.pdf.write_bytes(b"%PDF-1.4 broken")
    again = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    assert not again.reused and again.pdf.read_bytes().startswith(b"%PDF") and engine.approved(tmp_path, again.pdf.name)
    assert not audit.record(tmp_path, r.folder.name)["approved"]


# ---- the look at the page ------------------------------------------------------------------------------------------
def test_a_swap_is_looked_at_again_and_the_last_look_is_final(stored, bank, tmp_path):
    first = tailor(JOB, stored, tmp_path / "a", claude=fake(bank).claude())
    used = _ids(first.record)
    goes = next(i for i in used if i.startswith(tuple(f"{e.id}." for e in bank.entries if e.kind == "project")))
    comes = next(e for e in bank.entries if e.name.startswith("Clean Water")).lines[0].id
    ai = fake(bank, review((goes, comes)), review())
    r = tailor(JOB, stored, tmp_path / "b", claude=ai.claude())
    assert comes in _ids(r.record) and goes not in _ids(r.record) and ai.asked.count("review") == 2
    assert r.record["review_steps"][0] == f"{comes} instead of {goes}: a better proof"
    # a model that wants a swap at every look: the page it saw last is the page
    ai = fake(bank, review((goes, comes)), review((comes, goes)), review((comes, goes)))
    r = tailor(JOB, stored, tmp_path / "c", claude=ai.claude())
    last = [x["body"] for x, who in zip(ai.seen, ai.asked) if who == "review"][-1]["messages"][0]["content"]
    assert all(i in last[1]["text"].split("Stored lines left out")[0] for i in _ids(r.record))


def test_a_fault_seen_on_the_page_is_not_handed_over(stored, bank, tmp_path):
    bad = review(page_looks_right=False, visual_fault="a line is cut off")
    with pytest.raises(NotApproved, match="cut off") as e:
        tailor(JOB, stored, tmp_path, claude=fake(bank, bad).claude())
    assert next(e.value.folder.glob("*.pdf")).name.startswith("NOT-APPROVED_")
    assert engine.find_kept(tmp_path, JOB, bank.sha) is None


# ---- the auditors --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how, who, words", [
    (dict(misread={"38%": "88%"}), "proofreader", "88%"),
    (dict(misread={"Mara": "Mary"}), "proofreader", "Mary"),
    (dict(faults={"bullets": "one square is larger"}), "format inspector", "larger"),
    (dict(content=lambda text: {"contradictions": [{"a": "P1", "b": "P2", "why": "both schools at the same time"}]}),
     "content auditor", "contradict"),
    (dict(content=lambda text: {"unfinished": [{"id": "P4.1", "why": "it breaks off"}]}), "content auditor", "breaks off"),
])
def test_one_auditor_objects_and_there_is_no_resume(stored, bank, tmp_path, how, who, words):
    with pytest.raises(NotApproved, match=words) as e:
        tailor(JOB, stored, tmp_path, claude=fake(bank, **how).claude())
    rec = audit.record(tmp_path, e.value.folder.name)
    assert [c["id"] for c in rec["checks"] if not c["ok"]] == [who]
    with pytest.raises(NotApproved):
        engine.approved(tmp_path, rec["file"])


@pytest.mark.parametrize("who", ["an auditor of Claude's", "an auditor of the program that uses this package"])
def test_a_page_an_auditor_refused_is_known_again(stored, bank, tmp_path, who):
    """The same lines for another job, after a restart: refused at once, with the reason, before anybody looks at it."""
    bad = {"where": "P1 and P2", "what": "they contradict each other: two schools at one time"}
    if who == "an auditor of Claude's":
        with pytest.raises(NotApproved) as e:
            tailor(JOB, stored, tmp_path, claude=fake(bank, content=lambda text: {"contradictions": [
                {"a": "P1", "b": "P2", "why": "two schools at one time"}]}).claude())
        folder = e.value.folder
    else:
        folder = tailor(JOB, stored, tmp_path, claude=fake(bank).claude()).folder
        audit.second_opinion(folder, [auditors.Opinion("Résumé Auditor", False, "", 9, [bad])], False, "someone")
        audit.withdraw(folder, "refused")
    audit._read.clear()
    ai = fake(bank)
    with pytest.raises(NotApproved, match="exactly this page was refused before: .*two schools at one time") as e:
        tailor(replace(JOB, company="Another Employer", key="job_2"), stored, tmp_path, claude=ai.claude())
    assert ai.asked == ["analysis"] and e.value.folder == folder and len(audit.records(tmp_path)) == 1
    fewer = [p for p in stored.glob("*.pdf") if "Site" not in p.name]                    # (other stored files: another matter)
    assert tailor(JOB, fewer, tmp_path, claude=fake(bank, analysis=analysis(engine.open_storage(fewer)[0])).claude()).record["approved"]


def test_an_auditor_that_could_not_look_refused_nothing():
    broken = auditors.Opinion("Résumé Auditor", False, "it broke down", 0, [{"where": "", "what": "no answer"}]).as_dict()
    assert audit.objection({"auditors": [broken], "second_opinion": {"ok": None, "opinions": [broken]}}) == ""


def test_a_doubt_a_fresh_look_does_not_share_is_noted_not_final(stored, bank, tmp_path):
    ai = fake(bank, faults={"spacing": "uneven"}, confirms=False)
    r = tailor(JOB, stored, tmp_path, claude=ai.claude())
    seen = next(o for o in r.record["auditors"] if o["auditor"] == "Format inspector")
    assert r.record["approved"] and seen["settled"][0]["what"] == "uneven" and "second opinion" in ai.asked


def test_an_auditor_that_leaves_something_out_is_no_approval(stored, bank, tmp_path):
    with pytest.raises(ModelUnavailable, match="complete answer"):
        tailor(JOB, stored, tmp_path, claude=fake(bank, content=lambda text: {"entries": [
            {"id": "P1", "belongs": True, "problem": ""}]}).claude())
    assert not any(r["approved"] for r in audit.records(tmp_path))


def _pair(bank, record, together: bool) -> list[str]:
    """Two lines of jobs and projects on this page that one stored résumé shows together, or none does."""
    free = [i for i in _ids(record) if any(i == ln.id for e in bank.entries if e.kind in ("work", "project") for ln in e.lines)]
    return next([a, b] for a, b in itertools.combinations(free, 2) if bank.together(a, b) == together)


def _twice(bank, pair):
    """A content auditor that calls these two lines the same achievement, wherever it sees both."""
    def said(text):
        page = text.split("<new_page>")[1]
        ids = [re.search(r"(P\d+\.\d+): .{0,6}" + re.escape(bank.line(i).text[:40]), page) for i in pair]
        return {"told_twice": [{"a": ids[0][1], "b": ids[1][1], "why": "the same work"}]} if all(ids) else {}
    return said


def test_an_achievement_the_auditor_finds_twice_is_shown_once(made, stored, bank, tmp_path):
    """The two lines are never put on one page again, now and later."""
    pair = _pair(bank, made[0].record, together=False)
    ai = fake(bank, content=_twice(bank, pair))
    r = tailor(JOB, stored, tmp_path / "b", claude=ai.claude())
    assert r.record["approved"] and not set(pair) <= set(_ids(r.record)) and ai.asked.count("content auditor") >= 2
    again = tailor(Job(POSTING, "Another Employer", "Intern", key="job_2"), stored, tmp_path / "b", claude=fake(bank).claude())
    assert not set(pair) <= set(_ids(again.record))


def test_a_heading_and_a_line_the_auditor_calls_one_thing_stop_the_page(made, stored, bank, tmp_path):
    """Like two lines — unless one of your files shows that heading and that line."""
    yours = [proof.read(p.name, p.read_bytes(), picture=False) for p in sorted(stored.glob("*.pdf"))]
    texts = proof.as_text(proof.read("the page", made[0].pdf.read_bytes(), picture=False), yours)
    pairs = {bool(texts[4][e] & texts[4][i]): (e, i) for e in texts[2] for i in texts[3] if i.partition(".")[0] != e}

    def told(together: bool) -> dict:
        entry, line = pairs[together]
        return {"told_twice": [{"a": entry, "b": line, "why": "the line says again what that heading says"}]}
    for together in (True, False):
        answer = {"entries": [{"id": i, "belongs": True, "problem": ""} for i in texts[2]], "contradictions": [], "unfinished": []}
        seen = auditors.audit_content(lambda *_a, **_k: {**answer, **told(together)}, *texts)
        assert seen.ok == together and bool(seen.settled) == together and not seen.twice
    with pytest.raises(NotApproved, match="says again what that heading says"):
        tailor(JOB, stored, tmp_path, claude=fake(bank, content=told(False)).claude())
    assert not any(r["approved"] for r in audit.records(tmp_path))


def test_two_lines_your_own_resume_shows_together_are_two_achievements(made, stored, bank, tmp_path):
    """No auditor's word against it: neither an objection nor a note, and a note that is there already does not count."""
    pair = _pair(bank, made[0].record, together=True)
    ai = fake(bank, content=_twice(bank, pair))
    r = tailor(JOB, stored, tmp_path, claude=ai.claude())
    said = next(o for o in r.record["auditors"] if o["auditor"] == "Content auditor")
    assert r.record["approved"] and set(pair) <= set(_ids(r.record)) and ai.asked.count("content auditor") == 1
    assert said["ok"] and re.fullmatch(r"your own résumé Resume_\w+ shows both", said["settled"][0]["answer"])
    audit.note_pairs(tmp_path, bank, {frozenset(pair): True}, "an auditor")
    assert not audit.judged(tmp_path, bank)
    marks = "+".join(sorted(audit._text_mark(bank.line(i).text) for i in pair))
    (tmp_path / "pairs.json").write_text(json.dumps({marks: {"same": True}}), encoding="utf-8")          # (an old note)
    assert not audit.judged(tmp_path, bank)


def test_one_line_printed_twice_is_no_line_of_yours(made, stored):
    """(settled is only what stands on your résumé as two lines)"""
    yours = [proof.read(p.name, p.read_bytes(), picture=False) for p in sorted(stored.glob("*.pdf"))]
    page = proof.read("the page", made[0].pdf.read_bytes(), picture=False)
    items = page.blocks[-1].items
    for ok in (True, False):
        items += [] if ok else [items[0]]
        texts = proof.as_text(page, yours)
        a, b = texts[3][-len(items)], texts[3][-1]

        def ask(*_a, **_k):
            return {"entries": [{"id": i, "belongs": True, "problem": ""} for i in texts[2]], "contradictions": [],
                    "unfinished": [],
                    "told_twice": [{"a": a, "b": b, "why": "the same"}]}
        seen = auditors.audit_content(ask, *texts)
        assert seen.ok == ok and bool(seen.twice) != ok and bool(seen.settled) == ok


# ---- when the AI cannot answer -------------------------------------------------------------------------------------
@pytest.mark.parametrize("reply, error, words", [
    ((401, "authentication_error", "invalid x-api-key"), NoKey, "key"),
    ((429, "rate_limit_error", "slow down"), ModelUnavailable, "rate limit"),
    ((400, "invalid_request_error", "Your credit balance is too low"), ModelUnavailable, "no credits"),
    ((529, "overloaded_error", "Overloaded"), ModelUnavailable, "529"),
    ({"stop": "refusal"}, ModelUnavailable, "declined"), ({"stop": "max_tokens"}, ModelUnavailable, "cut off")])
def test_the_ai_cannot_answer(stored, tmp_path, reply, error, words):
    with pytest.raises(error, match=words):
        tailor(JOB, stored, tmp_path, claude=FakeAI(analysis=reply).claude())
    assert not audit.records(tmp_path)


def test_lines_it_left_out_are_asked_for_again(stored, bank, tmp_path):
    whole = analysis(bank)
    part = {**whole, "lines": whole["lines"][3:]}
    assert tailor(JOB, stored, tmp_path / "a", claude=fake(bank, analysis=[part, whole]).claude()).record["approved"]
    with pytest.raises(ModelUnavailable, match="every stored line"):
        tailor(JOB, stored, tmp_path / "b", claude=fake(bank, analysis=part).claude())
    assert audit.spent_on(tmp_path / "b", dt.date.today()) > 0                     # it did cost something: counted


@pytest.mark.parametrize("broken", [{"stop": "schema_enforcement_failed", "company": "half an ans"}, {"company": "other fields"}])
def test_an_answer_that_does_not_fit_the_form_is_asked_for_once_more(stored, bank, tmp_path, broken):
    ai = fake(bank, analysis=[broken, analysis(bank)])
    assert tailor(JOB, stored, tmp_path / "a", claude=ai.claude()).record["approved"] and ai.asked.count("analysis") == 2
    with pytest.raises(ModelUnavailable, match="could not be read"):
        tailor(JOB, stored, tmp_path / "b", claude=FakeAI(analysis=broken).claude())


def test_no_job_no_resume(stored, bank, tmp_path):
    with pytest.raises(TailorError, match="too short"):
        tailor(Job("hi"), stored, tmp_path, claude=object())
    with pytest.raises(TailorError, match="does not describe a job"):
        tailor(Job("A recipe for a cake with three eggs, flour and a little sugar."), stored, tmp_path,
               claude=fake(bank, analysis=analysis(bank, enough_information=False)).claude())


def test_two_at_the_same_time(stored, bank, tmp_path):
    """(the PDF engine is not made for two threads: without a lock the whole program died)"""
    got = {}

    def one(n):
        got[n] = tailor(Job(POSTING, f"Employer {n}", "Intern", key=f"k{n}"), stored, tmp_path, claude=fake(bank).claude())
    threads = [threading.Thread(target=one, args=(n,)) for n in range(3)]
    [t.start() for t in threads]
    [t.join(100) for t in threads]
    assert sorted(got) == [0, 1, 2] and all(r.record["approved"] for r in got.values()) and len(audit.records(tmp_path)) == 3


# ---- names and folders ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("company, name", [
    ("Stripe", "Resume_Stripe_4f2a1b.pdf"), ("JPMorgan Chase & Co.", "Resume_JPMorgan_4f2a1b.pdf"),
    ("台積電", "Resume_4f2a1b.pdf"), ("", "Resume_4f2a1b.pdf"), ("PricewaterhouseCoopers", "Resume_4f2a1b.pdf"),
    ("The Hartford", "Resume_Hartford_4f2a1b.pdf")])
def test_the_file_name_is_short_plain_and_never_a_cut_word(company, name):
    assert audit.pdf_name(company, "4f2a1b") == name and audit.NAME.fullmatch(name) and len(name) <= 28


def test_a_folder_name_works_on_every_computer(tmp_path):
    names = {audit.folder_name(t, 60) for t in ('A/B: "C" <D>', "Intern | Data?" + "x" * 200, "..", "CON. ")}
    assert all(not re.search(r'[\\/:*?"<>|]', n) and len(n) <= 60 and not n.endswith((".", " ")) for n in names)


def test_pages_that_did_not_pass_are_counted_for_this_very_job(stored, bank, tmp_path):
    """So that a program can stop paying for a job whose page fails again and again."""
    ai = fake(bank, review(page_looks_right=False, visual_fault="a line is cut off"))
    for n in (1, 2):
        with pytest.raises(NotApproved):
            tailor(JOB, stored, tmp_path, claude=ai.claude())
        assert engine.failed(tmp_path, JOB, bank.sha) == n
    assert engine.failed(tmp_path, Job(POSTING + " Now in Boston.", JOB.company, JOB.title, key="job_1"), bank.sha) == 0


# ---- what else can happen on a computer -----------------------------------------------------------------------------
def test_a_line_torn_by_a_power_failure_hides_nothing(tmp_path):
    """Cut off in the middle of a letter ("—" is three bytes): the lines before and after it count."""
    for name, row in (("index.jsonl", {"file": "a.pdf", "company": "Kestrel — Labs"}),
                      ("costs.jsonl", {"day": dt.date.today().isoformat(), "dollars": 1.5, "for": "Kestrel — Labs"})):
        audit._append(tmp_path / name, row)
        whole = (tmp_path / name).read_bytes()
        with open(tmp_path / name, "ab") as fh:
            fh.write(whole[:whole.index("—".encode()) + 1])
        audit._append(tmp_path / name, {**row, "file": "b.pdf"})
    assert [r["file"] for r in audit.index(tmp_path)] == ["a.pdf", "b.pdf"]
    assert audit.spent_on(tmp_path, dt.date.today()) == 3.0


@pytest.mark.parametrize("held", ["the résumé", "a stored résumé"])
def test_a_file_another_program_holds_says_nothing_about_the_page(stored, bank, tmp_path, monkeypatch, held):
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    engine._proven.clear()
    real, busy = Path.read_bytes, [True]

    def read(path):
        if busy[0] and (path == r.pdf if held == "the résumé" else path.parent.name == "sources"):
            raise PermissionError(13, "used by another process")
        return real(path)
    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    with pytest.raises(Unreadable):
        engine.approved(tmp_path, r.pdf.name)
    with pytest.raises(Unreadable):
        tailor(JOB, stored, tmp_path, claude=object())
    busy[0] = False
    assert engine.approved(tmp_path, r.pdf.name).data == real(r.pdf) and len(audit.index(tmp_path)) == 1
    r.pdf.unlink()                                                                # (gone is gone: that page is over)
    with pytest.raises(NotApproved, match="no longer there") as e:
        engine.approved(tmp_path, r.pdf.name)
    assert not isinstance(e.value, Unreadable)


def _held(monkeypatch, which, times=1):
    """A program that holds the files for which(path) is true, for so many tries to read them. -> how often it still will"""
    real, left = Path.read_bytes, [times]

    def read(path):
        if left[0] and which(path):
            left[0] -= 1
            raise PermissionError(13, "used by another process")
        return real(path)
    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(disk.time, "sleep", lambda s: None)
    return left


def test_a_stored_resume_that_is_held_is_waited_for_and_never_left_out(stored, bank, tmp_path, monkeypatch):
    """(a page made from two of your three résumés is another page, and all that was kept seemed to be of another storage)"""
    engine._cache.clear()
    left = _held(monkeypatch, lambda p: p.name == "Resume_Site.pdf", 2)
    assert engine.open_storage(stored)[0].sha == bank.sha and left == [0]
    engine._cache.clear()
    left[0] = 99
    ai = fake(bank)
    for _ in range(2):                                                               # (nor is what was read kept for later)
        with pytest.raises(Unreadable, match=r"Resume_Site.pdf cannot be opened just now"):
            tailor(JOB, stored, tmp_path, claude=ai.claude())
    left[0] = 0
    assert not ai.asked and engine.open_storage(stored)[0].sha == bank.sha


def test_what_was_paid_for_is_kept_though_a_program_holds_it_for_a_moment(stored, bank, tmp_path, monkeypatch):
    real, left, waits = os.replace, [2], []

    def held(a, b):
        if left[0] and Path(a).is_dir():
            left[0] -= 1
            raise PermissionError(13, "used by another process")
        real(a, b)
    _held(monkeypatch, lambda p: p.name.startswith("Resume_Northwind"), 2)
    monkeypatch.setattr(disk.os, "replace", held)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    assert r.record["approved"] and waits[:2] == [0.1, 0.3] and len(waits) == 4
    left[0] = 99                                                                     # held for good: nothing half-written stays
    with pytest.raises(PermissionError):
        tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=fake(bank).claude())
    assert not list(tmp_path.glob(".part-*")) and engine.failed(tmp_path, replace(JOB, key="job_2"), bank.sha) == 1


def test_a_page_that_cannot_be_read_back_just_now_stays(stored, bank, tmp_path, monkeypatch):
    left = _held(monkeypatch, lambda p: p.name.startswith("Resume_Northwind"), 99)
    with pytest.raises(Unreadable, match="cannot be opened just now"):
        tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    left[0] = 0
    assert tailor(JOB, stored, tmp_path, claude=object()).record["approved"]


def test_a_file_is_hashed_once_for_each_state_of_it(tmp_path, monkeypatch):
    f, read, real = tmp_path / "a.pdf", [], Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: read.append(p) or real(p))
    for text in (b"one", b"another"):
        f.write_bytes(text)
        assert disk.sha(f) == disk.sha(f) == engine.sha(text)
    assert read == [f, f]


def test_a_folder_that_was_never_finished_is_cleared_away(tmp_path):
    old, new, mine = (tmp_path / n for n in (f".part-{'a' * 32}", f".part-{'b' * 32}", ".part-of my papers"))
    for p in (old, new, mine):
        p.mkdir()
        (p / "x.pdf").write_bytes(b"x")
    for p in (old, mine):
        os.utime(p, (1, 1))
    audit.can_write(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {new.name, mine.name}             # (new: another page is being made)


@pytest.mark.parametrize("error", [OSError(28, "No space left on device"), PermissionError(13, "Permission denied")])
def test_nothing_is_paid_for_where_nothing_can_be_saved(stored, bank, tmp_path, monkeypatch, error):
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    real, ai = audit._put, fake(bank)

    def full(path, data):
        if len(data) >= audit.NEEDED:
            raise error
        real(path, data)
    monkeypatch.setattr(audit, "_put", full)
    for do in (lambda: tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=ai.claude()),
               lambda: engine.revise(r.pdf.name, "shorter", stored, tmp_path, claude=ai.claude())):
        with pytest.raises(TailorError, match=f"Nothing can be saved in the folder .*{error.strerror}"):
            do()
    assert not ai.asked and not list(tmp_path.glob(".part-*"))


@pytest.mark.parametrize("name", ["index.jsonl", "costs.jsonl"])
def test_nothing_is_paid_for_where_the_lists_cannot_be_written(stored, bank, tmp_path, name):
    """(a page they do not name is never found again: every job paid for one more)"""
    tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    ai = fake(bank)
    (tmp_path / name).chmod(0o444)
    try:
        with pytest.raises(TailorError, match="Nothing can be saved in the folder .* a file in it protected"):
            tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=ai.claude())
    finally:
        (tmp_path / name).chmod(0o666)
    assert not ai.asked and tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=ai.claude()).record["approved"]


def test_a_record_that_is_held_for_a_moment_is_changed_all_the_same(stored, bank, tmp_path, monkeypatch):
    r, real, left = tailor(JOB, stored, tmp_path, claude=fake(bank).claude()), os.replace, [2]

    def held(a, b):
        if left[0] and Path(b).name == "tailor.json":
            left[0] -= 1
            raise PermissionError(13, "used by another process")
        real(a, b)
    monkeypatch.setattr(disk.os, "replace", held)
    monkeypatch.setattr(disk.time, "sleep", lambda s: None)
    audit.withdraw(r.folder, "the dates are wrong")
    assert left == [0] and "the dates are wrong" in audit.record(tmp_path, r.folder.name)["problem"]
    assert not list(r.folder.glob(".tailor.json.*"))


def test_a_cost_that_cannot_be_written_down_counts_all_the_same(tmp_path, monkeypatch):
    today = dt.date.today()
    audit.note_cost(tmp_path, 1.5, "one")
    monkeypatch.setattr(audit, "_append", lambda *_a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    audit.note_cost(tmp_path, 2.0, "two")
    assert audit.spent_on(tmp_path, today) == 3.5
    (tmp_path / "costs.jsonl").unlink()
    assert audit.spent_on(tmp_path, today) == 3.5 and audit.spent_on(tmp_path, today - dt.timedelta(1)) == 0


def test_a_proof_that_breaks_down_says_nothing_about_the_page(made, stored, monkeypatch):
    r, _, out = made
    engine._proven.clear()
    real, left = proof.witness.mismatch, [1]

    def short_of_memory(sheet, *a, **k):
        if left[0]:
            left[0] -= 1
            raise MemoryError
        return real(sheet, *a, **k)
    monkeypatch.setattr(proof.witness, "mismatch", short_of_memory)
    assert engine.approved(out, r.pdf.name).data and left == [0]                     # (looked at once more)
    engine._proven.clear()
    left[0] = 99
    with pytest.raises(Unreadable, match="could not be proven just now"):
        engine.approved(out, r.pdf.name)
    with pytest.raises(Unreadable):
        tailor(JOB, stored, out, claude=object())
    left[0] = 0
    assert not engine._proven and engine.approved(out, r.pdf.name).data and audit.index(out)[-1]["approved"]


def test_every_try_that_was_paid_for_in_vain_is_counted(stored, bank, tmp_path):
    """Also where no page came of it: an auditor that never answers cannot be paid for again and again."""
    for n in (1, 2):
        with pytest.raises(ModelUnavailable):
            tailor(JOB, stored, tmp_path, claude=fake(bank, content=lambda text: {"entries": []}).claude())
        assert engine.failed(tmp_path, JOB, bank.sha) == n and not audit.records(tmp_path)
    assert engine.failed(tmp_path, replace(JOB, key="job_2"), bank.sha) == 0
    with pytest.raises(NoKey):                                                       # (nothing was asked: nothing was paid)
        tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=FakeAI(analysis=(401, "authentication_error", "no")).claude())
    tailor(replace(JOB, key="job_2"), stored, tmp_path, claude=fake(bank).claude())
    assert engine.failed(tmp_path, replace(JOB, key="job_2"), bank.sha) == 0


def test_a_page_whose_folder_is_gone_is_withdrawn_all_the_same(stored, bank, tmp_path):
    r = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    shutil.rmtree(r.folder)
    audit.withdraw(r.folder, "it is gone")
    audit.withdraw(tmp_path / "never there", "no such page")
    assert engine.find_kept(tmp_path, JOB, bank.sha) is None and engine.failed(tmp_path, JOB, bank.sha) == 1


def test_where_a_reader_ends_a_line_is_no_difference(made, bank):
    """One printed line typed as two; and words that are not there at all, which nobody sees a second time."""
    r, ai, _ = made
    claude, asked = ai.claude(), []

    def reader(change, times=9):
        def ask(name, system, parts, schema):
            got = claude.look(name, system, parts, schema)
            asked.append(name)
            if "strips" in got and len(asked) <= times:
                change(got["strips"])
            return got
        asked.clear()
        return ask

    def in_two(strips):
        for s in strips:
            s["lines"] = [y for x in s["lines"] for y in (
                [{"left": x["left"], "right": ""}, {"left": x["right"], "right": ""}] if x["right"] else [x])]
    seen = auditors.proofread(reader(in_two), r.pdf.read_bytes())
    assert seen.ok and not seen.settled and len(asked) == 1

    def more(strips):
        strips[-1]["lines"].insert(1, {"left": "Confidential draft", "right": ""})
    seen = auditors.proofread(reader(more, times=1), r.pdf.read_bytes())
    assert seen.ok and len(asked) == 2 and seen.settled[0]["where"] == "Confidential draft"
    seen = auditors.proofread(reader(more), r.pdf.read_bytes())
    assert not seen.ok and "Confidential draft" in str(seen.objections)

    def slip(strips):
        for s in strips:
            for x in s["lines"]:
                x["left"], x["right"] = (x[k].replace("38%", "88%").replace("Feb. 2026", "Feb 2026") for k in ("left", "right"))
    seen = auditors.proofread(reader(lambda s: (slip(s), in_two(s)), times=1), r.pdf.read_bytes())
    assert seen.ok and asked == ["proofreader"] * 2 and len(seen.settled) >= 2       # (a slip beside such a line is one doubt)
    assert all("88%" in x["what"] or "Feb 2026" in x["what"] for x in seen.settled)

    def beside(strips):
        slip(strips)
        next(s for s in strips if "88%" in str(s))["lines"].append({"left": "Page 1", "right": ""})
    seen = auditors.proofread(reader(beside, times=1), r.pdf.read_bytes())           # (every doubt that was settled is named)
    said = {x["answer"]: x["what"] for x in seen.settled if "88%" in x["what"] or x["where"] == "Page 1"}
    assert seen.ok and "88%" in said["typed exactly as the text on a second reading"] and "not there on a second reading" in said


@pytest.mark.parametrize("how, objects", [
    (lambda rows: rows, False), (lambda rows: [" ".join(rows)], False), (lambda rows: " ".join(rows).split(), False),
    (lambda rows: [rows[1], rows[0], *rows[2:]], True), (lambda rows: [rows[0], rows[0], *rows[1:]], True),
    (lambda rows: [*rows, "Page 1"], True), (lambda rows: [rows[0] + " draft", *rows[1:]], True),
    (lambda rows: ["draft", rows[0].replace("a", "e"), *rows[1:]], True),
    (lambda rows: [rows[0], "a line of its own that slips", rows[1].replace("e", "a"), *rows[2:]], True)])
def test_what_a_reader_types_beyond_the_text_is_never_overlooked(made, how, objects):
    """However it cuts the lines. (Something it types too much is a line that is not in the text; the rest is a doubt.)"""
    rows = proof.witness.look(made[0].pdf.read_bytes(), picture=False).rows[2:7]
    doubts, extra = auditors._compared(rows, how([r.text for r in rows]))
    assert bool(extra) == objects and (doubts == [] or objects)
    for i, r in enumerate(rows):                             # one word of one row read differently: a doubt about this row
        lines = [x.text for x in rows]
        first, *rest = lines[i].split()
        lines[i] = " ".join([first + "x", *rest])
        doubts, extra = auditors._compared(rows, how(lines))
        assert (r, auditors.spelled(lines[i])) in doubts if not objects else any(x is r for x, _ in doubts) or extra


def test_words_that_repeat_what_stands_beside_them_are_seen(made):
    """The end of a row printed once more below it, the beginning above it: it was put down as a slip in the good row, and
    a closer look at that row cleared it. And a lost word that the row above ends with is a doubt about both rows."""
    rows = proof.witness.look(made[0].pdf.read_bytes(), picture=False).rows
    lines = [r.text for r in rows]
    for i, x in enumerate(lines):
        for n in (1, 2, 3):
            if len(x.split()) > n:
                for at, more in ((i + 1, x.split()[-n:]), (i, x.split()[:n])):
                    assert auditors._compared(rows, [*lines[:at], " ".join(more), *lines[at:]])[1], (x, more)
        assert auditors._compared(rows, [*lines[:i], x, *lines[i:]])[1]
    two = [replace(rows[0], cells=[replace(rows[0].cells[0], text=x)])
           for x in ("Weekly numbers for the team in Python", "Python pipelines tested by hand", "by three people")]
    doubts, extra = auditors._compared(two, [two[0].text, "pipelines tested by hand", two[2].text])
    assert [r for r, _ in doubts] == two[:2] and not extra


def test_what_another_programs_auditor_finds_twice_is_shown_once_too(stored, bank, tmp_path):
    first = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    page = engine.approved(tmp_path, first.pdf.name)
    new = engine.audit_texts(first.folder)[1]
    ids, lines = _ids(first.record), re.findall(r"(P\d+\.\d+): ", new)
    assert len(ids) == len(lines)
    pair, yours = _pair(bank, first.record, together=False), _pair(bank, first.record, together=True)
    told = lambda *of: engine.told_twice(tmp_path, page, stored, [[lines[ids.index(i)] for i in of]], "someone")       # noqa: E731
    assert engine.told_twice(tmp_path, page, stored, [["P0.0", lines[3]]], "someone") == 0
    assert told(*yours) == 0 and told(*pair) == 1
    audit.withdraw(first.folder, "told twice")
    again = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    assert not set(pair) <= set(_ids(again.record))


def test_a_made_page_among_your_resumes_is_no_stored_resume(made, stored, bank, tmp_path):
    for p in stored.iterdir():
        (tmp_path / p.name).write_bytes(p.read_bytes())
    page = made[0].pdf
    for name in (page.name, page.stem + " (1).pdf", page.stem + " - Copy.pdf", "Copy of " + page.name.upper(), page.name.lower()):
        (tmp_path / name).write_bytes(page.read_bytes())
        got = engine.open_storage(tmp_path)[0]
        assert got.sha == bank.sha and [n for n, _ in got.skipped] == [name]
        (tmp_path / name).unlink()
    (tmp_path / "Mara for Northwind.pdf").write_bytes(page.read_bytes())             # (known by its content, where it was kept)
    assert len(engine.open_storage(tmp_path)[0].resumes) == 4
    assert engine.open_storage(tmp_path, made[2])[0].sha == bank.sha == engine.open_storage(tmp_path, made[2])[0].sha
    assert tailor(JOB, tmp_path, made[2], claude=object()).pdf == page
    (tmp_path / "Mara for Northwind.pdf").unlink()
    mine = tmp_path / "Resume_Water_123abc.pdf"                                   # (your own file with such a name is yours)
    mine.write_bytes(next(stored.glob("*Water*.pdf")).read_bytes())
    assert "Resume_Water_123abc" in [r.key for r in engine.open_storage(tmp_path)[0].resumes]
