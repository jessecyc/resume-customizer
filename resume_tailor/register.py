"""Everything a résumé must pass before it is handed over, in one list. A result that is missing from the list, that is
not on it, or that looked at nothing is a refusal — never a gap nobody sees (Verdict.problem)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# what you asked for -> how the report calls it
REQUIREMENTS = {
    "words": "Your experiences, copied correctly",
    "whole": "Complete, nothing mixed up, nothing told twice",
    "contact": "Your right contact details",
    "format": "Exactly the format of your stored résumés",
    "place": "Placed on the page like your résumé, with even spacing",
    "ats": "Readable for applicant tracking systems",
    "file": "One clean page, nothing hidden in it",
}

# id -> (requirement, name). P: proven from the files alone (proof.py) · C: compared with the plan and the measured house
# format (checks.py) · A: seen by an auditor who had no part in making it (auditors.py)
PROOF = {
    "rows": ("words", "Every printed row stands in one of your stored PDF files"),
    "picture": ("words", "The picture shows exactly the text, sign by sign"),
    "belongs": ("whole", "Every line stands under the heading it has in your files"),
    "complete": ("whole", "Schools, sections and order as in your files"),
    "contact": ("contact", "Name, phone, e-mail and links are the ones of your files"),
    "look": ("format", "Fonts, sizes, bold, italics and colours of every sign"),
    "columns": ("format", "Edges, line breaks and letter spacing"),
    "signs": ("format", "Bullets, lines under the titles, underlined links"),
    "distances": ("place", "Distances between the rows"),
    "middle": ("place", "White space around the text, as on your files"),
    "fields": ("ats", "An ATS finds every field"),
    "hidden": ("file", "Nothing hidden, covered, active or extra"),
}
CHECKS = {
    "sources": ("words", "Your stored files were read twice, with the same result"),
    "copied": ("words", "Copied word for word from your résumés"),
    "added": ("words", "Nothing added"),
    "twice": ("whole", "Nothing told twice"),
    "together": ("whole", "Every entry holds only its own lines"),
    "fonts": ("format", "House fonts and sizes"),
    "edges": ("format", "House edges"),
    "rules": ("format", "One line under every section title"),
    "spacing": ("place", "One value for each kind of distance"),
    "centred": ("place", "The place of the text on the page"),
    "order": ("ats", "Read in the right order by three readers"),
    "embedded": ("ats", "Real text, embedded fonts"),
    "findable": ("ats", "Contact details and section titles are plain text at the top"),
    "page": ("file", "One page of the right size"),
}
AUDITORS = {
    "proofreader": ("words", "Proofreader"),
    "content auditor": ("whole", "Content auditor"),
    "format inspector": ("format", "Format inspector"),
}
ALL = {**PROOF, **CHECKS, **AUDITORS}


@dataclass
class Check:
    id: str
    ok: bool
    detail: str                              # what was measured, in one sentence
    looked_at: int                           # how many things it measured: none is a refusal
    problems: list[str] = field(default_factory=list)
    stopped: bool = False                    # it broke down: no word about the page, and never a yes

    @property
    def name(self) -> str:
        return ALL[self.id][1]

    @property
    def requirement(self) -> str:
        return ALL[self.id][0]

    def as_dict(self) -> dict:
        return {**asdict(self), "name": self.name, "requirement": self.requirement}


def result(cid: str, problems: list[str], good: str, looked_at: int) -> Check:
    if not problems and looked_at <= 0:
        problems = ["there was nothing to look at"]
    return Check(cid, not problems, "; ".join(problems[:4]) + (f" (and {len(problems) - 4} more)" if len(problems) > 4 else "")
                 if problems else good, looked_at, problems[:40])


def run(cid: str, job, *args) -> Check:
    """job(*args) -> (problems, what was measured, how many). A check that breaks down is a failed check."""
    try:
        return result(cid, *job(*args))
    except Exception as e:
        return Check(cid, False, f"the check itself stopped ({type(e).__name__}: {str(e)[:120]})", 0, [str(e)[:200]], True)


def problem(checks: list[Check], needed: dict) -> str:
    """Why these results are no approval ("" = every needed check is there once and passed)."""
    ids = [c.id for c in checks]
    bad = [f"{c.name}: {c.detail}" for c in checks if c.ok is not True or c.looked_at <= 0]
    bad += [f"{needed[i][1]}: not checked" for i in needed if i not in ids]
    bad += [f"{i}: checked twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    bad += [f"{i}: unknown" for i in ids if i not in ALL]
    return "; ".join(bad)
