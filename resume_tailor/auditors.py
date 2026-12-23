"""The auditors: agents that look at a finished résumé after the program's own checks, and that had no part in making it.

    Proofreader         types what is PRINTED on the page, line by line, from its picture alone — it is not told what should
                        be there. The program compares its typing with the text of the page.
    Format inspector    sees the page beside your stored résumés and must give a verdict on every point of a fixed list.
    Content auditor     reads the page against your stored résumés: does every entry belong together, is an achievement told
                        twice, does anything contradict or break off? (Two lines that stand together on one of your résumés
                        are two achievements to you: such a claim is settled by the program.)

An auditor can only OBJECT. Nothing it says can approve a résumé: approval needs every check of the program as well
(checks.py), and an auditor that cannot be asked, or that leaves out a part of its answer, counts as an objection.
An objection of the format inspector is put to a second, fresh one before it stands — both statements are kept.

Who answers is the caller's choice: an `ask(name, system, parts, schema) -> dict` (parts: texts and PNG pictures). A program
that uses this package can let a model of another company look at the same page again (audit.second_opinion)."""
from __future__ import annotations

import collections
import difflib
import io
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Callable

from . import witness
from .errors import ModelUnavailable, NoKey
from .pdfium import opened

Ask = Callable[[str, str, list, dict], dict]
ROWS_PER_STRIP = 17
TRIES = 2                          # an incomplete answer is asked for again once


class Incomplete(ValueError):
    """The answer leaves out something it had to cover."""


@dataclass
class Opinion:
    auditor: str
    ok: bool
    said: str                      # one sentence for the report
    looked_at: int                 # how many lines / points / entries it had to cover, all of them covered
    objections: list[dict] = field(default_factory=list)      # {"where", "what"}
    settled: list[dict] = field(default_factory=list)         # doubts a second look cleared: {"where", "what", "answer"}
    twice: list[list[str]] = field(default_factory=list)      # pairs of stored lines that tell the same achievement
    model: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _object(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TEXT, YES = {"type": "string"}, {"type": "boolean"}


def _asked(ask: Ask, name: str, system: str, parts: list, schema: dict, check: Callable[[dict], object]):
    """The answer, checked for completeness by the program; asked once more when it is not complete."""
    why = ""
    for _ in range(TRIES):
        got = ask(name, system, parts + ([f"Your last answer was not complete: {why}. Answer again, in full."] if why else []),
                  schema)
        try:
            return check(got)
        except (Incomplete, KeyError, TypeError, AttributeError, ValueError) as e:
            why = str(e) or type(e).__name__
    raise ModelUnavailable(f"The {name} did not give a complete answer ({why})")


# ---- pictures ------------------------------------------------------------------------------------------------------
def picture(pdf: bytes, dpi: int, top: float = 0.0, bottom: float | None = None, least: int = 0) -> bytes:
    """A stretch of page 1 as PNG (least: at least so many picture points high — white is added)."""
    from PIL import Image
    k = dpi / 72
    with opened(pdf) as doc:
        im = doc[0].render(scale=k).to_pil().convert("RGB")
        im = im.crop((0, max(0, int(top * k)), im.width, min(im.height, int((bottom or doc[0].get_height()) * k))))
    if im.height < least:
        big = Image.new("RGB", (im.width, least), "white")
        big.paste(im, (0, (least - im.height) // 2))
        im = big
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def strips(sheet: witness.Sheet) -> list[tuple[float, float, list[witness.Row]]]:
    """The page cut between its rows: (top, bottom, the rows on it)."""
    rows, out = sheet.rows, []
    n = max(1, -(-len(rows) // ROWS_PER_STRIP))
    size = -(-len(rows) // n)
    for i in range(0, len(rows), size):
        part = rows[i:i + size]
        top = 0.0 if i == 0 else _between(rows[i - 1], rows[i])
        bottom = sheet.height if i + size >= len(rows) else _between(rows[i + size - 1], rows[i + size])
        out.append((top, bottom, part))
    return out


def _between(a: witness.Row, b: witness.Row) -> float:
    """A height that cuts neither the tails of the row above nor the heads of the row below."""
    tail, head = a.y + 0.24 * a.cells[0].glyphs[0].size, b.y - 0.76 * b.cells[0].glyphs[0].size
    return (tail + head) / 2


# ---- 1. the proofreader --------------------------------------------------------------------------------------------
PROOFREADER = """You are a proofreader. You get pictures of a printed page and type what is printed, nothing else.
Type every printed line exactly as it stands, letter by letter: every word, number, sign, capital and punctuation mark, \
also where something looks wrong, misspelled, doubled, torn apart, cut off or unfinished. Never correct, complete, \
translate or guess what was meant: a mistake you repair silently is the one mistake you can make here.
One item for each printed line, from top to bottom, exactly as the line breaks on the page. Text that stands far to the \
right on the same line (a place, a date) goes into "right". Leave out bullet signs and drawn lines. A sign you cannot read \
is typed as ¿."""

LINES = {"type": "array", "items": _object({"left": TEXT, "right": TEXT})}


def spelled(text: str) -> str:
    """What a reader can tell apart in a picture: kinds of dashes and quotes and bullets count as one (their exact form is
    proven by the redrawing, witness.mismatch)."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    text = re.sub(r"[\u2018\u2019\u201a\u2032`´]", "'", re.sub(r"[\u201c\u201d\u201e\u2033]", '"', text))
    text = re.sub(r"^[\s•●▪■◦·*]+", "", text)
    return re.sub(r"\s+", " ", text.replace("|", " ")).strip()


def proofread(ask: Ask, pdf: bytes, sheet: witness.Sheet | None = None, name: str = "proofreader") -> Opinion:
    sheet = sheet or witness.look(pdf, picture=False)
    cut = strips(sheet)
    read = [_compared(rows, lines) for (_, _, rows), lines in zip(cut, _typed(ask, pdf, cut, 200, name))]
    objections, settled = [], []

    def cleared(row: witness.Row, first: str, how: str) -> dict:
        want = spelled(row.text)
        return {"where": want[:70], "what": f"first typed as “{_differs(want, first)}”", "answer": f"typed exactly as the text {how}"}
    odd = [i for i, (_, more) in enumerate(read) if more]
    if odd:                                                # (words the text does not have: those strips once more)
        second = [_compared(cut[i][2], lines) for i, lines in zip(odd, _typed(ask, pdf, [cut[i] for i in odd], 300, name))]
        for i, now in zip(odd, second):
            settled += [{"where": x[:70], "what": "typed beyond the text of the page", "answer": "not there on a second reading"}
                        for x in read[i][1] if x not in now[1]]
            settled += [cleared(row, first, "on a second reading") for row, first in read[i][0]
                        if not any(row is r for r, _ in now[0])]
            read[i] = now
    doubts, extra = [d for ds, _ in read for d in ds], [x for _, more in read for x in more]
    objections += [{"where": x[:70], "what": "the picture shows a line that is not in the text of the page"} for x in extra]
    if len(doubts) > 14:
        objections.append({"where": "the page", "what": f"{len(doubts)} lines read differently from the page's text"})
    elif doubts:
        again = _closer(ask, pdf, [r for r, _ in doubts], name)
        for (row, first), second in zip(doubts, again):
            want = spelled(row.text)
            if second == want:
                settled.append(cleared(row, first, "on a closer look"))
            else:
                objections.append({"where": want[:70], "what": f"the picture reads “{_differs(want, second)}”"})
    n = len(sheet.rows)
    return Opinion("Proofreader", not objections, f"typed all {n} printed lines from the picture alone: "
                   + (f"{n - len(objections)} agree with the text letter by letter" if objections else
                      "every one agrees with the text letter by letter"), n, objections, settled)


def _typed(ask: Ask, pdf: bytes, cut: list, dpi: int, name: str) -> list[list[str]]:
    """What the reader types of each strip."""
    parts: list = []
    for i, (top, bottom, _) in enumerate(cut, 1):
        parts += [f"Strip {i}:", picture(pdf, dpi, top, bottom)]
    parts.append(f"The page is shown in {len(cut)} strips, from top to bottom. Type every printed line of every strip.")
    schema = _object({"strips": {"type": "array", "items": _object({"strip": {"type": "integer"}, "lines": LINES})}})

    def complete(got: dict) -> list[list[str]]:
        by = {int(s["strip"]): [f"{x['left']} {x['right']}" for x in s["lines"]] for s in got["strips"]}
        if sorted(by) != list(range(1, len(cut) + 1)):
            raise Incomplete(f"strips {sorted(by)} instead of 1 to {len(cut)}")
        return [by[i] for i in range(1, len(cut) + 1)]
    return _asked(ask, name, PROOFREADER, parts, schema, complete)


def _compared(rows: list[witness.Row], lines: list[str]) -> tuple[list[tuple[witness.Row, str]], list[str]]:
    """-> (the rows that were typed differently, each with what was typed there; what was typed beyond them). Words are
    compared, not lines: where a reader ends a line is no difference ("University" and "Portland, ME" stand on one), also
    beside a slip. A slip is a doubt about the row it falls in. Words with no row of their own — between two rows, or typed
    as a line of their own that fills no gap — are beyond the text."""
    want = [(w, i) for i, r in enumerate(rows) for w in spelled(r.text).split()]
    got = [(w, i) for i, x in enumerate(lines) for w in spelled(x).split()]
    size = collections.Counter(i for _, i in got)
    typed: list[list[str]] = [[] for _ in rows]
    doubts, extra = set(), []
    for op, a, b, c, d in difflib.SequenceMatcher(None, [w for w, _ in want], [w for w, _ in got], autojunk=False).get_opcodes():
        new, room = got[c:d], (d - c) - (b - a)            # (room: so many words more than the text has here)
        # words that repeat what stands beside them fit in more than one place: every one of them counts (the end of a row
        # printed once more below it is a line of its own, though it could stand inside the row above)
        back, on = 0, 0
        if op in ("insert", "delete"):
            x, i, j = (got, c, d) if op == "insert" else (want, a, b)
            while min(a, c) > back and want[a - back - 1][0] == got[c - back - 1][0] == x[j - back - 1][0]:
                back += 1
            while b + on < len(want) and d + on < len(got) and want[b + on][0] == got[d + on][0] == x[i + on][0]:
                on += 1
        if op == "insert" and any(k in (0, len(want)) or want[k - 1][1] != want[k][1] for k in range(a - back, a + on + 1)):
            extra.append(" ".join(w for w, _ in new))
            continue
        if op == "delete":
            a, b = a - back, b + on
        whole = {}
        for i, n in collections.Counter(i for _, i in new).items() if op != "equal" else ():
            if n == size[i] <= room:
                room -= n
                whole[i] = " ".join(w for w, k in new if k == i)
        extra += whole.values()
        new = [x for x in new if x[1] not in whole]
        for k, (w, _) in enumerate(new):
            typed[want[min(a + k, max(a, b - 1))][1]].append(w)
        if op != "equal" and (a < b or new):
            doubts |= {i for _, i in want[a:b]} or {want[a][1]}
    return [(rows[i], " ".join(typed[i])) for i in sorted(doubts)], extra


def _closer(ask: Ask, pdf: bytes, rows: list[witness.Row], name: str) -> list[str]:
    parts: list = []
    for i, r in enumerate(rows, 1):
        size = r.cells[0].glyphs[0].size
        parts += [f"Picture {i}:", picture(pdf, 300, r.y - 0.80 * size, r.y + 0.27 * size, least=200)]
    parts.append(f"{len(rows)} pictures, each shows ONE printed line. Type each exactly as it is printed.")

    def complete(got: dict) -> list[str]:
        by = {int(x["picture"]): spelled(f"{x['left']} {x['right']}") for x in got["lines"]}
        if sorted(by) != list(range(1, len(rows) + 1)):
            raise Incomplete(f"pictures {sorted(by)} instead of 1 to {len(rows)}")
        return [by[i] for i in range(1, len(rows) + 1)]
    schema = _object({"lines": {"type": "array", "items": _object({"picture": {"type": "integer"}, "left": TEXT, "right": TEXT})}})
    return _asked(ask, name, PROOFREADER, parts, schema, complete)


def _differs(want: str, got: str) -> str:
    """The stretch of `got` that differs, with a word of its surroundings."""
    if not got:
        return "(nothing)"
    m = difflib.SequenceMatcher(None, want, got, autojunk=False)
    ops = [o for o in m.get_opcodes() if o[0] != "equal"]
    if not ops:
        return got[:60]
    return ("…" if ops[0][3] > 12 else "") + got[max(0, ops[0][3] - 12):ops[-1][4] + 12][:90]


# ---- 2. the format inspector ---------------------------------------------------------------------------------------
INSPECTOR = """You are a typesetter who checks proofs. The first pictures show finished résumés of one person: their format is \
the rule. The last picture shows a new résumé of the same person that must have exactly the same format. Its text is \
different on purpose: which jobs and lines it shows, and in which number, is not your question. The format is.
Go through every point of the list, look closely, and give one verdict for each:
"same": true when the new page follows the format of the finished ones on that point; false when you can point at a \
difference or fault a careful reader could see. The finished ones differ slightly among themselves (a point more or less \
between lines): a new page within what they show is the same. Say false only for what you really see in the picture, with \
the place, and never for the choice of the text, the number of lines or the wording."""

ASPECTS = {
    "head": "the name and the contact lines: font, size, place (in the middle or at the left, as there), links",
    "titles": "the section titles: capitals or not, bold, size, place, the drawn line under each (if they have one there) and "
              "its length and distance",
    "headings": "the headings of jobs, schools and projects: bold, size, starting at the same left edge",
    "right_edge": "places and dates: at the right, all ending at one edge, in the same style",
    "details": "the lines under the headings (role, tools): italics, size, indent",
    "bullets": "the bullets: the same small sign, the same indent, the text aligned under itself on the next line",
    "spacing": "the distances between lines, entries and sections: even, none wider or narrower than its like",
    "margins": "the white space around the text: the same left and right, and the same above and below (centred on the page) — "
               "or, where the finished ones begin at the top and end earlier, the same above; how full the page is, is not your "
               "question",
    "whole": "nothing is cut off, overlapping, doubled, torn apart, faint, misplaced or in a colour that the finished ones do not "
             "have there; the page looks finished",
}


def inspect(ask: Ask, pdf: bytes, stored: list[tuple[str, bytes]], name: str = "format inspector") -> Opinion:
    parts: list = []
    for i, (_, data) in enumerate(stored, 1):
        parts += [f"Finished résumé {i}:", picture(data, 150)]
    parts += ["The new résumé:", picture(pdf, 150),
              "The points, each needs one verdict:\n" + "\n".join(f"- {k}: {v}" for k, v in ASPECTS.items())]
    schema = _object({"verdicts": {"type": "array", "items": _object({
        "point": {"type": "string", "enum": list(ASPECTS)}, "same": YES,
        "what": {**TEXT, "description": "what differs, else empty"},
        "where": {**TEXT, "description": "the words at that place, else empty"}})}})

    def complete(got: dict) -> list[dict]:
        seen = [v["point"] for v in got["verdicts"]]
        if set(seen) != set(ASPECTS):
            raise Incomplete(f"no verdict on {', '.join(k for k in ASPECTS if k not in seen)}")
        return got["verdicts"]

    verdicts = _asked(ask, name, INSPECTOR, parts, schema, complete)
    claims = [v for v in verdicts if v["same"] is not True]
    objections, settled = [], []
    if claims:
        answers = _second_opinion(ask, parts[:-1], claims, name)
        for v, (true, why) in zip(claims, answers):
            row = {"where": f"{v['point']}: {v['where']}"[:90], "what": v["what"] or ASPECTS[v["point"]]}
            (objections.append(row) if true else settled.append({**row, "answer": why}))
    return Opinion("Format inspector", not objections, f"compared the page with {len(stored)} of your résumés on "
                   f"{len(ASPECTS)} points: " + ("no difference in format" if not objections else
                                                 f"{len(objections)} difference{'s' * (len(objections) > 1)}"),
                   len(ASPECTS), objections, settled)


SECOND = """You are a typesetter who checks proofs, called for a second opinion. The first pictures show finished résumés: \
their format is the rule. The last picture shows a new one that must have the same format (its text is different on \
purpose). A colleague claims to see the faults listed below on the NEW page. Look for yourself, at that place, and compare \
with the finished ones. "true": the fault is really there and a careful reader could see it — also when you are not \
sure. "false": it is not there, or the finished résumés show the same."""


def _second_opinion(ask: Ask, pictures: list, claims: list[dict], name: str) -> list[tuple[bool, str]]:
    listed = "\n".join(f"{i}. {ASPECTS[c['point']]} — {c['what']} (at: {c['where'] or 'no place named'})"
                       for i, c in enumerate(claims, 1))
    schema = _object({"answers": {"type": "array", "items": _object({"claim": {"type": "integer"}, "true": YES, "why": TEXT})}})

    def complete(got: dict) -> list[tuple[bool, str]]:
        by = {int(a["claim"]): (a["true"] is not False, str(a["why"])) for a in got["answers"]}
        if sorted(by) != list(range(1, len(claims) + 1)):
            raise Incomplete(f"answers for {sorted(by)} instead of 1 to {len(claims)}")
        return [by[i] for i in range(1, len(claims) + 1)]
    return _asked(ask, f"{name} (second opinion)", SECOND, pictures + [f"The claims:\n{listed}"], schema, complete)


# ---- 3. the content auditor ----------------------------------------------------------------------------------------
CONTENT = """You audit a résumé before it is sent. It was put together from lines of the candidate's own stored résumés, which \
are the truth. You get the stored résumés as text, and the new page as it was read back from the finished file, with a \
number for every entry (P…) and line (P….n).
Judge every entry of the new page, one by one:
- "belongs": true when its heading, place, dates and all its lines belong to one and the same job, school or project of the \
stored résumés and stand there in the same words. False when anything is mixed up, changed, missing in the heading, or \
broken off.
Then look at the page as a whole:
- "told_twice": two lines of the new page that tell the same achievement or duty in other words, so that a reader would \
notice the repetition; or a line that says once more what a heading says (a degree's minor, honours, an office), then name the \
entry of that heading. Lines about different work at the same employer, or that only share a tool or a figure, are not.
- "contradictions": two places of the new page that cannot both be true (dates, numbers, titles, degrees).
- "unfinished": lines that break off or miss a word.
Report only what is really there: most pages have none of these. The order of the lines, their choice and their style are \
not your question."""


def audit_content(ask: Ask, stored_text: str, page_text: str, entries: list[str], lines: list[str],
                  shown: dict[str, set[str]], name: str = "content auditor") -> Opinion:
    """(all but `ask`: proof.as_text) entries / lines: the ids of page_text (P1, P1.1 …), every one of which must be judged ·
    shown: for each line, and for the heading of each entry, the stored résumés that show it"""
    pick = {"type": "string", "enum": lines + entries}
    pair = {"type": "array", "items": _object({"a": pick, "b": pick, "why": TEXT})}
    schema = _object({
        "entries": {"type": "array", "items": _object({"id": {"type": "string", "enum": entries}, "belongs": YES, "problem": TEXT})},
        "told_twice": pair, "contradictions": pair,
        "unfinished": {"type": "array", "items": _object({"id": pick, "why": TEXT})}})

    def complete(got: dict) -> dict:
        seen = [e["id"] for e in got["entries"]]
        if set(seen) != set(entries):
            raise Incomplete(f"no judgement of {', '.join(e for e in entries if e not in seen)}")
        for k in ("told_twice", "contradictions", "unfinished"):
            if not isinstance(got[k], list):
                raise Incomplete(k)
        return got
    got = _asked(ask, name, CONTENT, [f"{stored_text}\n\n<new_page>\n{page_text}\n</new_page>\n\nAudit the new page: all "
                                      f"{len(entries)} entries ({', '.join(entries)})."], schema, complete)
    bad = [{"where": e["id"], "what": e["problem"] or "it does not belong together"} for e in got["entries"]
           if e["belongs"] is not True]
    bad += [{"where": f"{x['a']} and {x['b']}", "what": f"they contradict each other: {x['why']}"}
            for x in got["contradictions"] if x["a"] != x["b"]]
    bad += [{"where": x["id"], "what": f"unfinished: {x['why']}"} for x in got["unfinished"]]
    twice, settled = [], []
    for x in got["told_twice"]:
        if x["a"] != x["b"]:
            row = {"where": f"{x['a']} and {x['b']}", "what": f"the same achievement twice: {x['why']}"}
            both = sorted(shown.get(x["a"], set()) & shown.get(x["b"], set()))
            if both:
                settled.append({**row, "answer": f"your own résumé {both[0]} shows both"})
            else:
                bad.append(row)
                twice += [x] * (x["a"] in lines and x["b"] in lines)               # (two lines can be kept apart: engine.py)
    return Opinion("Content auditor", not bad, f"read all {len(entries)} entries and {len(lines)} lines against your stored "
                   "résumés: " + ("each belongs together, nothing is told twice or contradicts" if not bad else
                                  f"{len(bad)} objection{'s' * (len(bad) > 1)}"),
                   len(entries) + len(lines), bad, settled, [[x["a"], x["b"]] for x in twice])


# ---- all of them (where a program has no threads, it puts its own way to do several things at a time here) ---------------------------------------------------------------------------------------------------
def _threads(jobs: list[Callable[[], object]]) -> list:
    with ThreadPoolExecutor(max_workers=max(1, len(jobs)), thread_name_prefix="auditor") as pool:
        return [f.result() for f in [pool.submit(j) for j in jobs]]


at_once: Callable[[list], list] = _threads


def together(jobs: dict[str, Callable[[], Opinion]], model: str = "") -> list[Opinion]:
    """Every auditor at the same time. One that cannot answer is an objection of its own, never a gap — but a missing key
    or a model that cannot be reached stops the audit as a whole (it says nothing about the page)."""
    def one(item) -> Opinion:
        name, job = item
        try:
            return job()
        except (NoKey, ModelUnavailable):
            raise
        except Exception as e:                           # (a fault of the program: the page is not approved by it)
            return Opinion(name, False, f"could not finish its work ({type(e).__name__})", 0,
                           [{"where": "the audit itself", "what": f"{type(e).__name__}: {e}"[:160]}])
    out = at_once([lambda item=item: one(item) for item in jobs.items()])
    for o in out:
        o.model = o.model or model
    return out
