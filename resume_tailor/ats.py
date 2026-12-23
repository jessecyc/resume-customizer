"""A plain applicant tracking system: it gets nothing but the bare text of the PDF, as two common text readers give it, and
fills in what such a system stores — name, phone, e-mail, sections, schools and jobs with their place and dates. The proof
compares that with the page: what cannot be found here would be lost at an employer too."""
from __future__ import annotations

import functools
import io
import re

from .pdfium import opened
from .reader import names_a_section                         # (names only: which words name a section)

SECTION = re.compile(r"EDUCATION|SKILL|EXPERIENCE|EMPLOYMENT|PROJECT|RESEARCH|LEADERSHIP|AWARD|HONOR|PUBLICATION|LANGUAGE|"
                     r"CERTIFICATION|ACTIVIT|SUMMARY|VOLUNTEER|INTEREST")
MONTH = (r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|"
         r"Nov(?:ember)?|Dec(?:ember)?)\b\.?")
SEASON = r"\b(?:Spring|Summer|Fall|Autumn|Winter)"
POINT = rf"(?:(?:{MONTH}|{SEASON}) \d{{4}}|\b(?:0?[1-9]|1[0-2])/(?:19|20)\d\d\b|\b(?:19|20)\d\d\b)"
TIED = r"(?:\s*[–—-]\s*|\s+to\s+)"          # what stands between two dates
# a line that ends with its dates: "Jun 2025 – Aug 2025", "Jun – Aug 2025", "Summer 2025", "Expected May 2027",
# "May 2028 (Expected)"
DATED = re.compile(rf"(?:\b(?:Expected|Anticipated|Graduating|Graduation|Since)(?: in)?:?\s+)?"
                   rf"({POINT}|(?:{MONTH}|{SEASON})(?={TIED}{POINT}))(?:{TIED}({POINT}|Present|Current|Now))?"
                   rf"\s*(?:\([^)]{{1,20}}\))?$", re.I)
POINTS = re.compile(rf"{POINT}|(?:{MONTH}|{SEASON})(?={TIED}{POINT})", re.I)      # every date in a text
# a phone number: the American form, else the 8 to 15 digits of another country in groups — never part of an address or a word,
# never two years ("2024-2025") or an American postcode ("83702-1234")
PHONES = (re.compile(r"(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)"),
          re.compile(r"(?<![\w/.@-])(?!(?:19|20)\d\d-(?:19|20)\d\d\b|\d{5}-\d{4}\b)\+?\(?\d(?:[ ().-]{0,2}\d){7,14}(?![\w/@-])"))
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


MARK = re.compile(r"^(?:[•●▪■◦‣∙·]\s*)+")      # a bullet's sign in front of a line: every system skips it
KEEPS_GAPS = "pypdf"              # it writes the spaces of a gap; the others join a line into one


@functools.lru_cache(maxsize=16)
def texts(data: bytes) -> dict[str, str]:
    """The text as pypdf gives it (in the order it is stored) and as Chrome's engine gives it."""
    from pypdf import PdfReader
    with opened(data) as pdf:
        chrome = "\n".join(p.get_textpage().get_text_range() for p in pdf)
    return {"pypdf": "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages), "Chrome's reader": chrome}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def phone(text: str) -> str:
    return next((m.group(0) for rx in PHONES if (m := rx.search(text))), "")


def dated(line: str) -> tuple[str, str, str] | None:
    """A line that ends with its dates -> (what stands before them, from, to)"""
    m = DATED.search(line)
    return (line[:m.start()].strip(), flat(m.group(1)), flat(m.group(2) or "")) if m else None


def kind(title: str) -> str:
    title = title.upper()
    return "education" if "EDUCATION" in title else "skills" if re.search("SKILL|LANGUAGE|CERTIFICATION", title) else "work"


def parse(text: str) -> dict:
    raw = [x for x in (MARK.sub("", line.strip()) for line in text.splitlines()) if x]
    lines = [flat(x) for x in raw]
    starts = [i for i, x in enumerate(lines) if len(re.sub(r"[^A-Za-z]", "", x)) >= 4 and x == x.upper() and SECTION.search(x)
              ] or [i for i, x in enumerate(lines) if names_a_section(x) and x[:1].isupper()]
    head = " ".join(lines[:starts[0]] if starts else lines[:4])
    mail = MAIL.search(head)
    out = {"name": lines[0] if lines else "", "phone": phone(head),
           "e-mail": mail.group(0) if mail else "", "sections": [lines[i] for i in starts], "schools": [], "jobs": [], "text": {}}
    for i, z in zip(starts, starts[1:] + [len(lines)]):
        body = lines[i + 1:z]
        out["text"].setdefault(lines[i], " ".join(body))
        where = out["schools"] if kind(lines[i]) == "education" else out["jobs"]
        for n, x in enumerate(body):
            got = dated(x)
            # an entry: a line that ends with its dates, and the line above it with name and place
            if got and got[0]:
                above = body[n - 1] if n else ""
                # (where the gap before the place is kept as spaces, the employer and the city are two fields)
                name, _, city = re.sub(r"\s{3,}", "\t", raw[i + n]).partition("\t") if n else ("", "", "")
                where.append({"heading": above, "name": flat(name) if city else "", "city": flat(city),
                              "role": got[0], "from": got[1], "to": got[2]})
    return out
