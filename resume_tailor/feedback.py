"""What you say about a finished résumé, carried out — and checked: whether a wish came true is read off the new page by the
program, never taken from the model's word.

Your words are turned into wishes (analyst.adapt): lines that must stand on the page or must not, jobs and projects in or
out, which project leads, whose spacing to follow, which themes weigh more. The planner then makes the best page that keeps
them, and the page goes through the whole audit like any other. When they cannot all stand on one page, the latest count."""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from .errors import NotApproved
from .planner import TOO_SHORT, Plan, Scores
from .storage import Bank

LISTS = ("show", "leave_out", "show_entry", "leave_out_entry", "first")


@dataclass
class Want:
    """The wishes as the planner needs them."""
    show: set[str] = field(default_factory=set)
    hide: set[str] = field(default_factory=set)
    entries: set[str] = field(default_factory=set)
    first: list[str] = field(default_factory=list)
    like: str = ""

    def swapped(self, out: str, in_: str) -> "Want":
        return Want(self.show | {in_}, self.hide | {out}, self.entries, self.first, self.like)


def wish(asked: str = "", **kw) -> dict:
    return {"asked": asked, "possible": True, **{k: [] for k in LISTS}, "format_of": "", "answer": "", **kw}


def want(rows: list[dict], bank: Bank) -> Want:
    """In the order they were said: a later one undoes what it contradicts."""
    w = Want()
    for r in rows:
        for eid in r["leave_out_entry"]:
            ids = {ln.id for ln in bank.entry(eid).lines}
            w.entries.discard(eid)
            w.show -= ids
            w.hide |= ids
        for eid in r["show_entry"]:
            w.entries.add(eid)
            w.hide -= {ln.id for ln in bank.entry(eid).lines}
        for i in r["leave_out"]:
            w.show.discard(i)
            w.hide.add(i)
        for i in r["show"]:
            w.hide.discard(i)
            w.show = {x for x in w.show if frozenset((x, i)) not in bank.overlaps} | {i}
        if r["first"]:
            w.first = list(r["first"]) + [x for x in w.first if x not in r["first"]]
        w.like = r["format_of"] or w.like
    return w


def add(rows: list[dict], got: dict) -> list[dict]:
    """The wishes in force after a new answer of the model: those it names as replaced are gone."""
    gone = {i - 1 for i in got["replaced"]}
    return [r for i, r in enumerate(rows) if i not in gone] + [dict(w) for w in got["wishes"]]


def undone(old: dict, new: list[dict], bank: Bank) -> bool:
    """Does what you say now contradict what you said before (whether the model noticed or not)?"""
    lines = lambda ids: {ln.id for e in ids for ln in bank.entry(e).lines}                    # noqa: E731
    for n in new:
        if not n["possible"]:
            continue
        gone, back = set(n["leave_out"]) | lines(n["leave_out_entry"]), set(n["show"]) | lines(n["show_entry"])
        if gone & (set(old["show"]) | lines(old["show_entry"])) or back & (set(old["leave_out"]) | lines(old["leave_out_entry"])) \
                or n["format_of"] and old["format_of"]:
            return True
    return False


def weigh(scores: Scores, changes: list[dict]) -> Scores:
    new = {x["id"]: max(0, min(100, int(x["relevance"]))) for x in changes if x["id"] in scores.relevance}
    return Scores({**scores.relevance, **new}, scores.proves, scores.importance, scores.closest, scores.posting)


def fit(make, rows: list[dict], bank: Bank):
    """make(Want) -> (plan, style), or NotApproved when no page can keep it. -> (plan, style, Want): with every wish, or with
    as many as fit, the latest first (one that does not fit keeps the reason: outcome() says it)."""
    rows = [r for r in rows if r["possible"]]
    for r in rows:
        r.pop("why", None)
    try:
        w = want(rows, bank)
        return *make(w), w
    except NotApproved:
        if not rows:
            raise
    keep: list[dict] = []
    best = None
    for r in reversed(rows):
        w = want([r, *keep], bank)
        try:
            best = (*make(w), w)
            keep.insert(0, r)
        except NotApproved as e:
            r["why"] = str(e)
    return best or (*make(Want()), Want())


def _plain_why(text: str) -> str:
    text = text.removeprefix("No page is possible: ").rstrip(".")
    return text[:1].lower() + text[1:]


def _why_not(r: dict, bank: Bank) -> str:
    """Why no page could keep this wish. (Leaving something out fails for another reason than putting something in.)"""
    why, out = r.get("why") or "", set(r["leave_out"]) | {ln.id for e in r["leave_out_entry"] for ln in bank.entry(e).lines}
    if out and not (r["show"] or r["show_entry"]):
        few = re.search("the section (“.+?”) has at least", why)
        if why == TOO_SHORT or few:
            return ("without it too few lines are left to fill a page in your format" if not few else
                    f"without it {few[1]} has fewer entries than on any of your résumés"
                    ) + ": store another résumé with other lines that can take its place"
        return _plain_why(why) or "without it no page is possible in your format"
    return "not every part of it fits on one full page in your format"


def outcome(rows: list[dict], plan: Plan, model: str, bank: Bank) -> list[dict]:
    """What became of each wish, read off the page. -> [{"asked", "done", "answer"}]"""
    used, on, out = set(plan.line_ids), [p.entry.id for _, ps in plan.sections for p in ps], []
    for r in rows:
        if not r["asked"]:                                    # (a swap of the model's own look, kept from the page before)
            continue
        missing = []
        always = {ln.id for e in bank.entries if e.kind not in ("work", "project") for ln in e.lines
                  if len(ln.sources) == len(bank.resumes)}
        if set(r["leave_out"]) & used & always:
            missing.append("a line that stands on every one of your résumés always stays")
        elif set(r["show"]) - used or set(r["leave_out"]) & used or set(r["show_entry"]) - set(on) \
                or set(r["leave_out_entry"]) & set(on):
            missing.append(_why_not(r, bank))
        if any(frozenset(p) in bank.overlaps for p in itertools.combinations(r["show"], 2)):
            missing = ["two of these lines tell the same achievement, so only one of them can be shown"]
        lead = [x for x in r["first"] if x in on]
        if lead and [x for x in on if x in lead] != lead:
            missing.append("jobs stay newest first, only projects can be put in another order")
        if r["format_of"] and r["format_of"] != model:
            missing.append(_plain_why(bank.unfit.get(r["format_of"], ""))
                           or f"no full page is possible in the spacing of {r['format_of']}")
        done = r["possible"] and not missing
        out.append({"asked": r["asked"], "done": done,
                    "answer": r["answer"] if done or not r["possible"] else f"Not done: {'; '.join(missing)}."})
    return out
