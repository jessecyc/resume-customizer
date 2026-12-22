"""A plain applicant tracking system: it gets nothing but the bare text of the PDF, as two common text readers give it, and
fills in what such a system stores — name, phone, e-mail, sections, schools and jobs with their place and dates. The proof
compares that with the page: what cannot be found here would be lost at an employer too."""
from __future__ import annotations

import io
import re

from .pdfium import opened

SECTION = re.compile(r"EDUCATION|SKILL|EXPERIENCE|EMPLOYMENT|PROJECT|RESEARCH|LEADERSHIP|AWARD|HONOR|PUBLICATION|LANGUAGE|"
                     r"CERTIFICATION|ACTIVIT|SUMMARY|VOLUNTEER|INTEREST")
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
POINT = rf"(?:{MONTH} \d{{4}}|\d{{1,2}}/\d{{4}}|\b(?:19|20)\d\d\b)"
SPAN = re.compile(rf"({POINT})(?:\s*[–—-]\s*({POINT}|Present|Current|Now))?", re.I)
PHONE = re.compile(r"(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}|\+\d[\d ()-]{7,}\d")
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


MARK = re.compile(r"^(?:[•●▪■◦‣∙·]\s*)+")      # a bullet's sign in front of a line: every system skips it
KEEPS_GAPS = "pypdf"              # it writes the spaces of a gap; the others join a line into one


def texts(data: bytes) -> dict[str, str]:
    """The text as pypdf gives it (in the order it is stored) and as Chrome's engine gives it."""
    from pypdf import PdfReader
    with opened(data) as pdf:
        chrome = "\n".join(p.get_textpage().get_text_range() for p in pdf)
    return {"pypdf": "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages), "Chrome's reader": chrome}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def dates(text: str) -> tuple[str, str] | None:
    m = SPAN.search(text)
    return (flat(m.group(1)), flat(m.group(2) or "")) if m else None


def kind(title: str) -> str:
    return next((k for k, rx in (("education", "EDUCATION"), ("skills", "SKILL|LANGUAGE|CERTIFICATION")) if re.search(rx, title)), "work")


def parse(text: str) -> dict:
    raw = [x for x in (MARK.sub("", line.strip()) for line in text.splitlines()) if x]
    lines = [flat(x) for x in raw]
    starts = [i for i, x in enumerate(lines) if len(re.sub(r"[^A-Za-z]", "", x)) >= 4 and x == x.upper() and SECTION.search(x)]
    head = " ".join(lines[:starts[0]] if starts else lines[:4])
    phone, mail = PHONE.search(head), MAIL.search(head)
    out = {"name": lines[0] if lines else "", "phone": phone.group(0) if phone else "",
           "e-mail": mail.group(0) if mail else "", "sections": [lines[i] for i in starts], "schools": [], "jobs": [], "text": {}}
    for i, z in zip(starts, starts[1:] + [len(lines)]):
        body = lines[i + 1:z]
        out["text"].setdefault(lines[i], " ".join(body))
        where = out["schools"] if kind(lines[i]) == "education" else out["jobs"]
        for n, x in enumerate(body):
            m = SPAN.search(x)
            # an entry: a line that ends with its dates ("(Expected)" may follow), and the line above it with name and place
            if m and re.fullmatch(r"\s*(\([^)]{1,20}\))?", x[m.end():]) and x[:m.start()].strip():
                above = body[n - 1] if n else ""
                # (where the gap before the place is kept as spaces, the employer and the city are two fields)
                name, _, city = re.sub(r"\s{3,}", "\t", raw[i + n]).partition("\t") if n else ("", "", "")
                where.append({"heading": above, "name": flat(name) if city else "", "city": flat(city), "role": x[:m.start()].strip(), "from": flat(m.group(1)), "to": flat(m.group(2) or "")})
    return out
