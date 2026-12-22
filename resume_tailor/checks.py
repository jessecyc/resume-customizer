"""The maker's own checks: the finished PDF is opened again from its bytes and compared with the plan, the bank and the
measured house format. The proof (proof.py) then shows the same from the files alone, without any of these."""
from __future__ import annotations

import collections
import io
import itertools
import re
import statistics
import tempfile
import unicodedata
from pathlib import Path

from .errors import BadStorage
from .pdfium import opened
from .planner import Plan
from .reader import Resume, Run, pdfium_text, plain, read_resume, squeeze, words
from .register import CHECKS, Check, run
from .render import Spec, spec_text
from .storage import Bank
from .style import Style, gap_name, gaps_of, white_space

CENTRED = 0.5            # points the white space above and below may differ
SAME_GAP = 0.06          # points two distances of one kind may differ


def _marks(runs: list[Run]) -> list[tuple]:
    """Text with its bold / italic / link, merged — for comparing two readings of one line."""
    out: list[list] = []
    for r in runs:
        for ch in r.text:
            if ch.isspace():
                continue
            mark = (r.bold, r.italic, r.uri)
            if out and out[-1][1] == mark:
                out[-1][0] += ch
            else:
                out.append([ch, mark])
    return [tuple(x) for x in out]


def run_checks(pdf: bytes, specs: list[Spec], plan: Plan, bank: Bank, style: Style, readings: dict[str, str] | None = None
               ) -> list[Check]:
    """Every check of register.CHECKS. readings: how the picture of a stored file was proven to show its text, for the files
    the program cannot draw again (engine.certified)."""
    try:
        with tempfile.TemporaryDirectory(prefix="tailor-") as tmp:
            path = Path(tmp) / "page.pdf"
            path.write_bytes(pdf)
            page = read_resume(path)
    except BadStorage as e:
        return [Check(k, False, f"the page could not be read back ({e})", 0, [str(e)]) for k in CHECKS]
    n, entries = len(plan.line_ids), sum(len(ps) for _, ps in plan.sections)
    jobs = {
        "sources": lambda: _sources(bank, readings or {}),
        "copied": lambda: (_copied(page, plan, bank), f"{n} lines, every heading, place and date: identical to the stored "
                           "text, with the same bold, italics and links", n),
        "added": lambda: (_nothing_else(page, bank), "every word on the page is a word of your stored résumés", len(page.lines)),
        "twice": lambda: _twice(page, plan, bank),
        "together": lambda: (_together(plan, bank), "each heading has only its own lines; schools and the lines all your "
                             "résumés carry are there; jobs run newest first", entries),
        "fonts": lambda: (_fonts(page, style), "every part has the font size, bold and italics measured on your résumés",
                          len(page.lines)),
        "edges": lambda: (_edges(page, style), f"text starts at {style.left:.1f} / {style.text_x:.1f} pt and ends at "
                          f"{style.right:.1f} pt, as on your résumés", len(page.lines)),
        "rules": lambda: (_rules(page, style), f"{len(page.rules)} lines for {len(plan.sections)} titles, all at the same "
                          "distance", len(plan.sections)),
        "spacing": lambda: (_spacing(page, style), f"each kind of distance has one single value, that of {style.model} "
                            "stretched to fill the page", len(page.lines) - 1),
        "centred": lambda: _centred(pdf, style),
        "order": lambda: (_order(pdf, specs, style), "three PDF readers give the same text, line by line from top to bottom, no "
                          "word torn apart", len(specs)),
        "embedded": lambda: _embedded(pdf),
        "findable": lambda: (_findable(pdf, bank), "name, e-mail, phone and the usual section titles are plain text at the "
                             "top level", 6),
        "page": lambda: ([] if len({ln.page for ln in page.lines}) == 1 and page.page_size == style.page and _pages(pdf) == 1
                         else ["it has more than one page or another paper size"],
                         f"{style.page[0]:.0f} × {style.page[1]:.0f} pt, {len(pdf) // 1024} KB", 1),
    }
    return [run(k, jobs[k]) for k in CHECKS]


def _sources(bank: Bank, readings: dict[str, str]):
    bad = [f"the picture of {k} was not compared with its text" for k in bank.unproven if not readings.get(k)]
    rows = sum(len(r.lines) for r in bank.resumes)
    how = f"; {', '.join(bank.unproven)} typed off its picture by the proofreader" if bank.unproven else ""
    drawn = len(bank.resumes) - len(bank.unproven)
    return bad, (f"{rows} rows in {len(bank.resumes)} files: two programs that share no code read the same"
                 + (f"; {drawn} drawn again and equal to the picture" if drawn else "") + how), rows


SAME_RUN = 8                         # words in a row that two lines of one page may not share


def _twice(page: Resume, plan: Plan, bank: Bank):
    """No achievement twice: neither the known pairs of wordings, nor two lines anywhere on the page that share much of their
    content — unless one stored résumé shows both."""
    bad = [f"{a} and {b} tell the same achievement" for a, b in itertools.combinations(plan.line_ids, 2)
           if frozenset((a, b)) in bank.overlaps]
    beside = [{b.text for s in r.sections for e in s.entries for b in e.bullets} for r in bank.resumes]
    lines = [b.text for s in page.sections for e in s.entries for b in e.bullets]
    pairs = 0
    for a, b in itertools.combinations(lines, 2):
        pairs += 1
        if any(a in d and b in d for d in beside):
            continue
        wa, wb = _tokens(a.lower()), _tokens(b.lower())
        runs = {tuple(wa[i:i + SAME_RUN]) for i in range(len(wa) - SAME_RUN + 1)}
        if a == b or any(tuple(wb[i:i + SAME_RUN]) in runs for i in range(len(wb) - SAME_RUN + 1)):
            bad.append(f"“{a[:45]}” and “{b[:45]}” say the same")
    return bad, f"{pairs} pairs of lines compared: no achievement appears in two wordings", max(pairs, 1)


def _centred(pdf: bytes, style: Style):
    left, top, right, bottom = white_space(pdf)
    bad = []
    if abs(top - bottom) > CENTRED:
        bad.append(f"{top:.2f} pt above but {bottom:.2f} pt below")
    if abs(left - right) > CENTRED:
        bad.append(f"{left:.2f} pt left but {right:.2f} pt right")
    if not style.white[0] - 1 <= (top + bottom) / 2 <= style.white[1] + 1:
        bad.append(f"{top:.1f} pt of white space is not what your résumés have")
    return bad, f"{top:.2f} pt of white space above, {bottom:.2f} pt below; {left:.2f} pt left, {right:.2f} pt right", 4


def _copied(page: Resume, plan: Plan, bank: Bank) -> list[str]:
    bad = []
    stored = {(id(r), s.title) for r in bank.resumes for s in r.sections}
    titles = {t for _, t in stored}
    if [s.title for s in page.sections] != [t for t, _ in plan.sections]:
        return ["the section titles differ from the plan"]
    if _marks(page.name) != _marks(bank.person.name):
        bad.append("the name differs")
    if [_marks(c) for c in page.contact] != [_marks(c) for c in bank.person.contact]:
        bad.append("the contact line differs")
    for sec, (title, picks) in zip(page.sections, plan.sections):
        if title not in titles:
            bad.append(f"“{title}” is no title of your résumés")
        if len(sec.entries) != len(picks):
            bad.append(f"{title}: {len(sec.entries)} entries instead of {len(picks)}")
            continue
        for e, p in zip(sec.entries, picks):
            name = p.entry.name or title
            if (e.header is None) != (p.header is None):
                bad.append(f"{name}: heading missing")
            elif e.header:
                want = [(p.header.header.left, p.header.header.right), *p.header.header.details]
                got = [(e.header.left, e.header.right), *e.header.details]
                if [(_marks(a), _marks(b)) for a, b in got] != [(_marks(a), _marks(b)) for a, b in want]:
                    bad.append(f"{name}: the heading, place or dates differ")
            if [_marks(b.runs) for b in e.bullets] != [_marks(ln.runs) for ln in p.lines] or \
                    [b.text for b in e.bullets] != [ln.text for ln in p.lines]:
                bad.append(f"{name}: a line differs from the stored text")
    # and against the stored FILES themselves, through the other PDF engine — not through the bank
    raw = {r.key: squeeze(pdfium_text(r.data)) for r in bank.resumes}
    for _, picks in plan.sections:
        for p in picks:
            for ln in p.lines:
                rows = [b.breaks for r in bank.resumes if r.key in ln.sources for s in r.sections for e in s.entries
                        for b in e.bullets if b.text == ln.text]
                if not any(all(squeeze(x) in raw[k] for x in br) for k in ln.sources for br in rows):
                    bad.append(f"{ln.id} is not found in {', '.join(ln.sources)}")
    return bad


def _nothing_else(page: Resume, bank: Bank) -> list[str]:
    have = collections.Counter()
    for r in bank.resumes:
        for ln in r.lines:
            have |= words(f"{ln.text} {ln.right_text}")
        for s in r.sections:
            for e in s.entries:
                for b in e.bullets:
                    have |= words(b.text)
    extra = [w for w in words(" ".join(f"{ln.text} {ln.right_text}" for ln in page.lines)) if w not in have]
    return [f"unknown words: {', '.join(extra[:8])}"] if extra else []


def _together(plan: Plan, bank: Bank) -> list[str]:
    bad, seen, total = [], set(), len(bank.resumes)
    for title, picks in plan.sections:
        for p in picks:
            if p.entry.id in seen:
                bad.append(f"{p.entry.name} appears twice")
            seen.add(p.entry.id)
            if any(ln.entry != p.entry.id for ln in p.lines) or (p.header and p.header not in p.entry.headers):
                bad.append(f"{p.entry.name} holds another entry's line")
        dated = [p.entry.dates for p in picks if p.entry.kind == "work" and p.entry.dates]
        if dated != sorted(dated, key=lambda d: (d[1], d[0]), reverse=True):
            bad.append(f"{title}: not newest first")
    shown = set(plan.line_ids)
    for e in bank.entries:
        if e.kind == "education" and len(e.seen_in) == total and e.id not in seen:
            bad.append(f"{e.name} is missing")
        if e.kind not in ("work", "project"):
            bad += [f"“{ln.text[:40]}” is missing" for ln in e.lines if len(ln.sources) == total and ln.id not in shown]
    return bad


def _fonts(page: Resume, style: Style) -> list[str]:
    bad = []
    for ln in page.lines:
        part = "bullet" if ln.kind == "cont" else ln.kind
        for r in ln.left + ln.right:
            want = style.sizes.get((part, r.bold, r.italic)) or style.sizes.get((part, False, False))
            if want is None or abs(r.size - want) > 0.05 or r.serif != style.serif.get(part, False):
                bad.append(f"“{r.text[:30]}” is {r.size:.2f} pt instead of {want}")
    return bad


def _edges(page: Resume, style: Style) -> list[str]:
    bad = []
    want = {"section": style.left, "heading": style.left, "detail": style.detail_x, "bullet": style.text_x,
            "cont": style.text_x}
    for ln in page.lines:
        if ln.kind in want and abs(ln.x0 - want[ln.kind]) > 0.15:
            bad.append(f"“{ln.text[:30]}” starts at {ln.x0:.2f} pt")
        if ln.kind in ("name", "contact") and abs((ln.x0 + ln.x1) / 2 - style.page[0] / 2) > 0.3:
            bad.append(f"“{ln.text[:30]}” is not centred")
        if ln.x1 > style.right + 0.3 or (ln.right and abs(ln.right_x1 - style.right) > 0.15):
            bad.append(f"“{ln.text[-30:]}” does not end at the right edge")
        if ln.right and ln.right_x0 - ln.x1 < 6:
            bad.append(f"“{ln.text[:30]}” runs into its place / date")
    return bad


def _spacing(page: Resume, style: Style) -> list[str]:
    bad, stretch = [], []
    for name, vals in gaps_of(page.lines).items():
        lo, hi = style.gap_range(name)
        if max(vals) - min(vals) > SAME_GAP:
            bad.append(f"{name}: from {min(vals):.2f} to {max(vals):.2f} pt")
        mid = statistics.median(vals)
        if not lo - SAME_GAP <= mid <= hi + SAME_GAP:
            bad.append(f"{name}: {mid:.2f} pt, on your résumés {lo:.2f}–{hi:.2f}")
        if hi - lo > 0.3:
            stretch.append((mid - lo) / (hi - lo))
    if stretch and max(stretch) - min(stretch) > 0.25:
        bad.append("some distances are stretched more than others")
    for a, b in zip(page.lines, page.lines[1:]):
        if b.y - a.y < 9:
            bad.append(f"“{b.text[:30]}” overlaps the line above ({gap_name(a.kind, b.kind)})")
    return bad


def _rules(page: Resume, style: Style) -> list[str]:
    titles = [ln for ln in page.lines if ln.kind == "section"]
    if not style.rule:
        return []
    downs = [next((top - ln.y for x0, x1, top, h in page.rules if 0 < top - ln.y < 12), None) for ln in titles]
    if None in downs or len(page.rules) != len(titles):
        return [f"{len(page.rules)} rules for {len(titles)} titles"]
    return ["the rules' distances differ"] if max(downs) - min(downs) > SAME_GAP else []


def _order(pdf: bytes, specs: list[Spec], style: Style) -> list[str]:
    """What three readers (pypdf's plain reading — the stored order an ATS gets —, Chrome's engine, pdfminer) make of it."""
    from pdfminer.high_level import extract_text
    from pypdf import PdfReader
    dot = [] if style.marker[0] == "rect" else ["•"]
    want = [w for s in specs for w in (dot if s.kind == "bullet" else []) + _tokens(spec_text(s))]
    texts = {"pypdf": "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages),
             "Chrome's engine": pdfium_text(pdf)}
    bad = []
    for name, text in texts.items():
        got = _tokens(text)
        if got != want:
            at = next((i for i, (a, b) in enumerate(itertools.zip_longest(got, want)) if a != b), 0)
            bad.append(f"{name} reads “{' '.join(got[at:at + 6])}” instead of “{' '.join(want[at:at + 6])}”")
    if words(extract_text(io.BytesIO(pdf))) != collections.Counter(w for s in specs for w in words(spec_text(s)).elements()):
        bad.append("pdfminer reads other words")
    return bad


def _tokens(text: str) -> list[str]:
    return unicodedata.normalize("NFKC", text).split()


def _embedded(pdf: bytes):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf))
    bad, fonts = ["it is encrypted"] if reader.is_encrypted else [], 0
    for page in reader.pages:
        res = page["/Resources"]
        if any(o.get_object().get("/Subtype") == "/Image" for o in (res.get("/XObject") or {}).values()):
            bad.append("it holds a picture")
        for f in (res.get("/Font") or {}).values():
            f, fonts = f.get_object(), fonts + 1
            name, desc = str(f.get("/BaseFont", "?")), f.get("/FontDescriptor")
            if desc is None or not any(k in desc.get_object() for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                bad.append(f"{name} is not embedded")
            elif "/ToUnicode" not in f:
                bad.append(f"{name} has no character map")
    return bad, f"no pictures of text; all {fonts} fonts are embedded and map to plain characters", fonts


def _findable(pdf: bytes, bank: Bank) -> list[str]:
    text = pdfium_text(pdf)
    head = "\n".join(text.splitlines()[:4])
    bad = []
    if plain(bank.person.name) not in head:
        bad.append("the name is not in the first lines")
    if not re.search(r"[\w.+-]+@[\w-]+\.\w+", head):
        bad.append("no e-mail address in the first lines")
    if not re.search(r"\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}|\+\d[\d ()-]{7,}", head):
        bad.append("no phone number in the first lines")
    for w in ("EDUCATION", "SKILLS", "EXPERIENCE"):
        if any(w in s.title.upper() for r in bank.resumes for s in r.sections) and w not in text:
            bad.append(f"no {w} section")
    return bad


def _pages(pdf: bytes) -> int:
    with opened(pdf) as d:
        return len(d)
