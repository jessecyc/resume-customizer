"""One job in, one approved résumé out: what is asked, what is kept, what happens when the AI fails or an auditor objects."""
import datetime as dt
import json
import re
import threading
from dataclasses import replace
from pathlib import Path

import made_up
import pytest
from made_up import FakeAI, POSTING, analysis, fake, review, write_resumes
from pypdf import PdfReader

from resume_tailor import Job, audit, auditors, engine, register, tailor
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
        monkeypatch.setattr(made_up, "STYLE", replace(made_up.STYLE, marker=("char", 49.92, 10.08)))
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


def test_an_achievement_the_auditor_finds_twice_is_shown_once(stored, bank, tmp_path):
    """The two lines are never put on one page again, now and later."""
    first = tailor(JOB, stored, tmp_path / "a", claude=fake(bank).claude())
    e = next(e for s in first.record["shown"] for e in s["entries"] if len(e["lines"]) > 1 and s["section"].startswith("PROF"))
    pair = {x["id"] for x in e["lines"][:2]}
    n = sum(len(s["entries"]) for s in first.record["shown"][:2]) + 1

    def twice(text):
        page = text.split("<new_page>")[1]
        ids = [re.search(r"(P\d+\.\d+): .{0,6}" + re.escape(x["text"][:40]), page) for x in e["lines"][:2]]
        return {"told_twice": [{"a": ids[0][1], "b": ids[1][1], "why": "the same work"}]} if all(ids) else {}
    ai = fake(bank, content=twice)
    r = tailor(JOB, stored, tmp_path / "b", claude=ai.claude())
    assert n and r.record["approved"] and not pair <= set(_ids(r.record)) and ai.asked.count("content auditor") >= 2
    again = tailor(Job(POSTING, "Another Employer", "Intern", key="job_2"), stored, tmp_path / "b", claude=fake(bank).claude())
    assert not pair <= set(_ids(again.record))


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


def test_what_another_programs_auditor_finds_twice_is_shown_once_too(stored, bank, tmp_path):
    first = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    page = engine.approved(tmp_path, first.pdf.name)
    new = engine.audit_texts(first.folder)[1]
    ids, lines = _ids(first.record), re.findall(r"(P\d+\.\d+): ", new)
    assert len(ids) == len(lines)
    at = next(i for i, x in enumerate(ids) if ids[i + 1:] and ids[i + 1].split(".")[0] == x.split(".")[0]
              and next(e for e in bank.entries if e.id == x.split(".")[0]).kind == "work")
    assert engine.told_twice(tmp_path, page, stored, [["P0.0", lines[at]]], "someone") == 0
    assert engine.told_twice(tmp_path, page, stored, [[lines[at], lines[at + 1]]], "someone") == 1
    audit.withdraw(first.folder, "told twice")
    again = tailor(JOB, stored, tmp_path, claude=fake(bank).claude())
    assert not {ids[at], ids[at + 1]} <= set(_ids(again.record))


def test_a_made_page_among_your_resumes_is_no_stored_resume(made, stored, bank, tmp_path):
    for p in stored.iterdir():
        (tmp_path / p.name).write_bytes(p.read_bytes())
    (tmp_path / made[0].pdf.name).write_bytes(made[0].pdf.read_bytes())
    got = engine.open_storage(tmp_path)[0]
    assert got.sha == bank.sha and [n for n, _ in got.skipped] == [made[0].pdf.name]
    mine = tmp_path / "Resume_Water_123abc.pdf"                                   # (your own file with such a name is yours)
    mine.write_bytes(next(stored.glob("*Water*.pdf")).read_bytes())
    assert "Resume_Water_123abc" in [r.key for r in engine.open_storage(tmp_path)[0].resumes]
