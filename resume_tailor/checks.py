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
from dataclasses import replace
from pathlib import Path

from . import ats
from .errors import BadStorage
from .pdfium import opened
from .planner import Plan
from .reader import Header, Resume, Run, pdfium_text, plain, read_resume, squeeze, words
from .register import CHECKS, Check, run
from .render import Spec, spec_text
from .storage import Bank, phone_of, same_run
from .style import PLACED, Style, gap_name, gaps_of, white_space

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
        "copied": lambda: (_copied(page, plan, bank, style.model), f"{n} lines, every heading, place and date: identical to the stored "
                           "text, with the same bold, italics and links", n),
        "added": lambda: (_nothing_else(page, bank), "every word on the page is a word of your stored résumés", len(page.lines)),
        "twice": lambda: _twice(page, plan, bank),
        "together": lambda: (_together(plan, bank, style.model), "each heading has only its own lines; schools and the lines all your "
                             "résumés carry are there; jobs run newest first", entries),
        "fonts": lambda: (_fonts(page, style), "every part has the font size, bold and italics measured on your résumés",
                          len(page.lines)),
        "edges": lambda: (_edges(page, style, bank), f"text starts at {style.left:.1f} / {style.text_x:.1f} pt and ends at "
                          f"{style.right:.1f} pt, as on your résumés", len(page.lines)),
        "rules": lambda: (_rules(page, style), f"{len(page.rules)} lines for {len(plan.sections)} titles, all at the same "
                          "distance" if style.rule else "no lines under the titles, as on your résumés", len(plan.sections)),
        "spacing": lambda: (_spacing(page, style), f"each kind of distance has one single value, that of {style.model} "
                            "stretched to fill the page", len(page.lines) - 1),
        "centred": lambda: _centred(pdf, style, page),
        "order": lambda: (_order(pdf, page, specs, style), "three PDF readers give the same text, line by line from top to bottom, no "
                          "word torn apart", len(specs)),
        "embedded": lambda: _embedded(pdf),
        "findable": lambda: (_findable(pdf, bank, style.model), "name, e-mail, phone number (where your résumés have one) and the usual "
                             "section titles are plain text at the top level", 6),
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


def _twice(page: Resume, plan: Plan, bank: Bank):
    """No achievement twice: neither the known pairs of wordings, nor two lines anywhere on the page that share much of their
    content — unless one stored résumé shows both."""
    bad = [f"{a} and {b} tell the same achievement" for a, b in itertools.combinations(plan.line_ids, 2)
           if frozenset((a, b)) in bank.overlaps]
    shown = [*plan.line_ids, *(p.entry.id for _, ps in plan.sections for p in ps)]
    bad += [f"{a} and {b} may be one thing written in two ways" for a, b in itertools.combinations(shown, 2)
            if frozenset((a, b)) in bank.rivals]
    beside = [{b.text for s in r.sections for e in s.entries for b in e.bullets} for r in bank.resumes]
    lines = [b.text for s in page.sections for e in s.entries for b in e.bullets]
    pairs = 0
    for a, b in itertools.combinations(lines, 2):
        pairs += 1
        if any(a in d and b in d for d in beside):
            continue
        if a == b or same_run(a, b):
            bad.append(f"“{a[:45]}” and “{b[:45]}” say the same")
    return bad, f"{pairs} pairs of lines compared: no achievement appears in two wordings", max(pairs, 1)


def _centred(pdf: bytes, style: Style, page: Resume):
    """The page stands where the résumé it follows stands on its paper: in the middle, or as far from the top. (Left and right the
    lines under the titles reach the ends of the text: the same white on both sides where it is so there. What stands where in a
    row is for _edges.)"""
    left, top, right, bottom = white_space(pdf)
    bad = []
    if style.top is None:
        if abs(top - bottom) > CENTRED:
            bad.append(f"{top:.2f} pt above but {bottom:.2f} pt below")
        if not style.white[0] - 1 <= (top + bottom) / 2 <= style.white[1] + 1:
            bad.append(f"{top:.1f} pt of white space is not what your résumés have")
    elif abs(top - style.top) > CENTRED:
        bad.append(f"{top:.2f} pt above, {style.top:.2f} on {style.model}")
    elif bottom < style.low - CENTRED:
        bad.append(f"only {bottom:.2f} pt below")
    if style.rule and page.rules:                            # (their ends, not the ink: a slanted A leans over the left edge)
        a, z = min(r[0] for r in page.rules), style.page[0] - max(r[1] for r in page.rules)
        if abs(style.rule[0] - (style.page[0] - style.rule[1])) <= CENTRED < abs(a - z):
            bad.append(f"{a:.2f} pt left but {z:.2f} pt right")
    return bad, (f"{top:.2f} pt of white space above, {bottom:.2f} pt below"
                 + (f" (it begins at the top, as {style.model} does)" if style.top is not None else "")
                 + f"; {left:.2f} pt left, {right:.2f} pt right"), 4


def _copied(page: Resume, plan: Plan, bank: Bank, like: str) -> list[str]:
    bad, (who, contact) = [], bank.person_in(like)
    stored = {(id(r), s.title) for r in bank.resumes for s in r.sections}
    titles = {t for _, t in stored}
    if [s.title for s in page.sections] != [t for t, _ in plan.sections]:
        return ["the section titles differ from the plan"]
    if _marks(page.name) != _marks(who):
        bad.append("the name differs")
    if [_marks(c) for c in page.contact] != [_marks(c) for c in contact]:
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
                got, want = ([(k, _marks(a), _marks(b)) for k, a, b in h.rows] for h in (e.header, p.header.header))
                if got != want:
                    bad.append(f"{name}: the heading, place or dates differ")
            if [_marks(b.runs) for b in e.bullets] != [_marks(ln.as_in(like)) for ln in p.lines] or \
                    [(b.text, [plain(x) for x in b.rows]) for b in e.bullets] != [
                        (ln.text, [plain(x) for x in ln.rows]) for ln in p.lines]:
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


def same_heading_but_links(a: Header, b: Header) -> bool:
    """The same rows, sign by sign and link by link: only a link may have another colour (storage.linked_as)."""
    def said(h: Header) -> list:
        return [(k, [[replace(x, color=()) if x.uri else x for x in side] for side in two]) for k, *two in h.rows]
    return said(a) == said(b)


def _together(plan: Plan, bank: Bank, like: str = "") -> list[str]:
    bad, seen, total = [], set(), len(bank.resumes)
    for title, picks in plan.sections:
        for p in picks:
            if p.entry.id in seen:
                bad.append(f"{p.entry.name} appears twice")
            seen.add(p.entry.id)
            if any(ln.entry != p.entry.id for ln in p.lines) or p.header and not any(
                    h.id == p.header.id and same_heading_but_links(h.header, p.header.header) for h in p.entry.headers):
                bad.append(f"{p.entry.name} holds another entry's line")
        dated = [p.entry.dates for p in picks if p.entry.kind == "work" and p.entry.dates]
        if dated != sorted(dated, key=lambda d: (d[1], d[0]), reverse=True):
            bad.append(f"{title}: not newest first")
    shown = set(plan.line_ids)
    for e in bank.entries:
        if e.kind == "education" and (len(e.seen_in) == total or like in e.seen_in) and e.id not in seen:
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


def _edges(page: Resume, style: Style, bank: Bank) -> list[str]:
    bad = []
    # (a long contact line in the middle of the page may be wider than the text below it, as wide as it is on your files)
    ends = {k: max(ln.x1 for r in bank.resumes for ln in r.lines if ln.kind == k) for k in ("name", "contact")
            if style.at.get(k) is None and any(ln.kind == k for r in bank.resumes for ln in r.lines)}
    want = {"heading": style.left, "second": style.left, "text": style.left, "detail": style.detail_x, "bullet": style.text_x,
            "cont": style.text_x}
    for ln in page.lines:
        if ln.kind in want and abs(ln.x0 - want[ln.kind]) > 0.15:
            bad.append(f"“{ln.text[:30]}” starts at {ln.x0:.2f} pt")
        if ln.kind in PLACED:
            at = style.at.get(ln.kind, style.left if ln.kind == "section" else None)
            if at is None and abs((ln.x0 + ln.x1) / 2 - style.page[0] / 2) > 0.3:
                bad.append(f"“{ln.text[:30]}” is not centred")
            elif at is not None and abs(ln.x0 - at) > 0.15:
                bad.append(f"“{ln.text[:30]}” starts at {ln.x0:.2f} pt")
        if ln.x1 > max(style.right, ends.get(ln.kind, 0.0)) + 0.3 or ln.right and abs(ln.right_x1 - style.right) > 0.15:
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
        return [f"{len(page.rules)} rules, and your résumés have none"] if page.rules else []
    downs = [next((top - ln.y for x0, x1, top, h in page.rules if 0 < top - ln.y < 12), None) for ln in titles]
    if None in downs or len(page.rules) != len(titles):
        return [f"{len(page.rules)} rules for {len(titles)} titles"]
    return ["the rules' distances differ"] if max(downs) - min(downs) > SAME_GAP else []


def _order(pdf: bytes, page: Resume, specs: list[Spec], style: Style) -> list[str]:
    """What three readers (pypdf's plain reading — the stored order an ATS gets —, Chrome's engine, pdfminer) make of it."""
    dot = [] if style.marker[0] == "rect" else ["•"]
    want = [w for s in specs for w in (dot if s.kind == "bullet" else []) + _tokens(spec_text(s))]
    texts = {"pypdf": ats.texts(pdf)["pypdf"], "Chrome's engine": pdfium_text(pdf)}
    bad = []
    for name, text in texts.items():
        got = _tokens(text)
        if got != want:
            at = next((i for i, (a, b) in enumerate(itertools.zip_longest(got, want)) if a != b), 0)
            bad.append(f"{name} reads “{' '.join(got[at:at + 6])}” instead of “{' '.join(want[at:at + 6])}”")
    if words(page.flowed) != collections.Counter(w for s in specs for w in words(spec_text(s)).elements()):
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


def _findable(pdf: bytes, bank: Bank, like: str) -> list[str]:
    lines, contact = [" ".join(x.split()) for x in pdfium_text(pdf).splitlines()], bank.person_in(like)[1]
    head = "\n".join(lines[:1 + max(3, len(contact))])
    phone = phone_of(contact)                                # (as the résumé it follows writes it)
    bad = []
    if plain(bank.person.name).lower() not in head.lower():  # (in capitals, where the résumé it follows has it so: _copied)
        bad.append("the name is not in the first lines")
    if not re.search(r"[\w.+-]+@[\w-]+\.\w+", head):
        bad.append("no e-mail address in the first lines")
    if phone and squeeze(phone) not in squeeze(head):
        bad.append(f"the phone number {phone} is not in the first lines")
    for w in ("EDUCATION", "SKILLS", "EXPERIENCE"):
        titles = {s.title for r in bank.resumes for s in r.sections if w in s.title.upper()}
        if titles and not titles & set(lines):
            bad.append(f"no {w.lower()} section")
    return bad


def _pages(pdf: bytes) -> int:
    with opened(pdf) as d:
        return len(d)
