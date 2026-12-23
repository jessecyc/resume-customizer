"""Stored résumés of a made-up person in one format, and a stand-in for the AI: the real SDK sends its real request to a small
server on this computer, which answers with a prepared JSON as a stream."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from resume_tailor import auditors, render, witness
from resume_tailor.analyst import Claude
from resume_tailor.reader import Header, Run
from resume_tailor.style import Style

BLUE, GREY = (0.0, 0.38, 0.75), (0.27, 0.47, 0.53)
NAME = [Run("Mara J. Ellison", bold=True)]
CONTACT = [[Run("Tel: (555) 010-0142 | Email: "), Run("mara@example.org", color=BLUE, uri="mailto:mara@example.org"),
            Run(" | Portfolio: "), Run("https://www.example.org/mara", color=GREY, uri="https://www.example.org/mara")]]
STYLE = Style(
    page=(612.0, 792.0), serif={"name": True, "contact": True}, left=33.0, detail_x=37.5, text_x=69.0, right=579.0,
    sizes={("name", True, False): 16.08, ("contact", False, False): 10.08, ("section", True, False): 12.0,
           ("heading", True, False): 11.04, ("heading", False, True): 10.08, ("heading", False, False): 10.08,
           ("detail", False, True): 10.08, ("bullet", True, False): 10.08, ("bullet", False, False): 10.08},
    marker=("rect", 51.72, 2.88, 3.0, 5.3), rule=(31.0, 581.0, 6.2, 0.72), underline=(1.16, 0.6), white=(29.0, 31.0),
    lined=[("contact", "", True)],
    gaps={"name>contact": (11.2, 12.6), "contact>section": (18.8, 23.5), "section>heading": (15.3, 17.5),
          "section>bullet": (14.7, 16.6), "heading>detail": (12.6, 13.6), "heading>bullet": (12.8, 13.6),
          "detail>bullet": (12.4, 13.2), "line>bullet": (12.4, 13.2), "bullet>cont": (12.2, 12.9),
          "line>heading": (19.0, 21.2), "line>section": (20.8, 25.8)})


def b(text: str) -> list[Run]:
    """"**Lead:** rest" -> runs"""
    if text.startswith("**"):
        lead, rest = text[2:].split("**", 1)
        return [Run(lead, bold=True), Run(rest)]
    return [Run(text)]


def job(name, note, place, role, dates, *lines):
    left = [Run(name, bold=True)] + ([Run(" "), Run(f"({note})", italic=True)] if note else [])
    return Header(left, [Run(place, bold=True)], [([Run(role, italic=True)], [Run(dates, italic=True)])]), lines


def project(name, *lines, link="https://example.org/report"):
    return Header([Run(name, bold=True), Run(" ("), Run("Report", color=GREY, uri=link), Run(")")], [], []), lines


SCHOOLS = [
    job("Lakeshore Technical University", "", "Duluth, MN", "Master of Engineering in Water Resources",
        "Sep. 2026 – Dec. 2027 (Expected)", "**Coursework:** Hydraulic Modelling, Groundwater Flow, River Engineering"),
    job("Fenwick College (FC)", "", "Bangor, ME", "Bachelor of Science in Civil Engineering", "Sep. 2021 – May 2025",
        "**GPA: 3.8/4.0**; Received two Dean's Awards; Ranked top 8% in the department",
        "**Coursework:** Structural Analysis, Soil Mechanics, Surveying, Concrete Design, Hydrology")]
SKILLS = ["**Modelling:** HEC-RAS, SWMM, EPANET, MODFLOW, Civil 3D, AutoCAD, QGIS",
          "**Structures:** SAP2000, RISA, steel and timber codes, load testing, bridge inspection",
          "**Others:** Python, Excel VBA, drone surveying, total station, concrete sampling, Bluebeam"]
FIELD_SKILLS = ["**Site:** Daily reports, safety briefings, quantity take-offs, permits, subcontractor meetings",
                "**Planning:** Primavera P6, Microsoft Project, cost estimates, tender documents",
                "**Languages:** English (Native), Finnish (Professional Working), Spanish (Elementary)"]

HARBOR_A = job(
    "Harbor & Mills", "Regional Engineering Office", "Portland, ME", "Design Intern | Tools: Civil 3D, SWMM",
    "Oct. 2025 – Feb. 2026",
    "Modelled the storm drains of a 40-hectare district in SWMM, sized 12 replacement pipes and two detention "
    "basins, and lowered the computed flood depth at the lowest crossing by 38% for the ten-year storm.",
    "Drew 26 plan and profile sheets in Civil 3D for the drainage package, checked them against the survey "
    "with a senior engineer, and answered 14 questions of the city's reviewers before the permit was issued.")
HARBOR_C = job(
    "Harbor & Mills", "Regional Engineering Office", "Portland, ME", "Design Intern | Tools: Civil 3D, SWMM, Excel",
    "Oct. 2025 – Feb. 2026",
    "Sized 12 replacement pipes and two detention basins for a 40-hectare district after modelling its storm "
    "drains, lowering the computed flood depth at the lowest crossing by 38%, within the client's budget.",
    "Prepared the permit package of the drainage works with 26 drawings, coordinated the answers to 14 "
    "questions of the city's reviewers, and kept the client's schedule from survey to permit.")
BRIDGE = job(
    "Coldwater Bridge Works", "Steel Fabricator", "Superior, WI", "Field Intern | Tools: SAP2000, Excel VBA",
    "Jun. 2025 – Aug. 2025",
    "Inspected 9 county bridges with a certified inspector, recorded section loss at 140 points, and updated "
    "the load rating of three girders in SAP2000, which allowed one closed lane to open again.",
    "Programmed a workbook that turns inspection notes into rating tables and photo sheets, cutting the "
    "reporting time for each bridge from two days to three hours for the crew of five inspectors.")
CITY = job(
    "City of Alder Falls", "Public Works", "Alder Falls, MI", "Project Assistant | Tools: QGIS, Primavera P6",
    "Jun. 2024 – Nov. 2024",
    "Mapped 61 miles of water mains in QGIS from paper records and field checks, ranked every segment by age "
    "and break history, and proposed the first 4 miles of a replacement program the council then funded.",
    "Tracked the schedule and the payments of 6 street projects in Primavera P6, reported weekly to the city "
    "engineer, and found $83K of quantities that had been billed twice by two paving subcontractors.")
SITE = job(
    "Granite Row Builders", "", "Augusta, ME", "Site Intern | Tools: Bluebeam, Excel", "Nov. 2023 – Mar. 2024",
    "Supervised concrete placements for a 4-storey clinic with the site engineer, took 90 cylinder samples, "
    "and stopped one delivery whose slump was outside the limits before it reached the formwork.",
    "Prepared weekly safety briefings for a crew of 35 and followed every open point of the inspections until "
    "it was closed, so that the site finished its spring season without a single lost-time accident.")
LAB = job(
    "River Mechanics Laboratory, Fenwick College", "", "Bangor, ME", "Research Assistant | Supervisor: Dr. Ines Okafor",
    "May 2024 – Jul. 2025",
    "Built a 6-meter flume experiment on scour around bridge piers, automated the depth readings with laser "
    "sensors and Python, and measured 48 runs whose results now serve as the laboratory's reference set.",
    "Calibrated a HEC-RAS model of the Penrose River with three gauged floods to within 9 cm of the observed "
    "levels and presented the flood maps at the college's yearly water symposium to town planners.")
TEAM = job(
    "Timber Bridge Team, Fenwick College", "", "Bangor, ME", "Team Captain", "Sep. 2024 – May 2025",
    "Led 11 students through the design, the fabrication and the load test of a 6-meter timber bridge that "
    "carried 3.2 tons with 7 mm of deflection and placed second among 24 teams at the regional contest.",
    "Raised $9,400 from five local sawmills, planned the purchase of all materials, and kept a weekly work "
    "plan with the college's workshop, so that the bridge was finished two weeks before the contest.")
DAM = project(
    "Removal of a Small Dam: Sediment and Flood Study",
    "Simulated three removal sequences of a 5-meter dam in HEC-RAS with sediment transport and showed that a "
    "staged drawdown keeps two thirds of the stored sediment away from the spawning grounds downstream.",
    "Estimated the peak flows of the ungauged creek with two regional methods and a rainfall-runoff model, "
    "and explained the difference of 22% between them with the storage in the upper wetlands.")
WELLS = project(
    "Groundwater Model of a Coastal Aquifer",
    "Set up a MODFLOW model of a coastal aquifer with 14 observation wells, calibrated it against four years "
    "of monthly levels, and located where pumping draws salt water toward the town's two supply wells.",
    "Compared five pumping schedules for dry summers and recommended moving 30% of the demand inland, which "
    "keeps the salt front 400 meters away from the supply wells through a drought of three years.")
FRAME = project(
    "Seismic Retrofit of a School Gymnasium",
    "Analyzed a 1962 steel frame in SAP2000 under the current seismic code, found six overstressed column "
    "bases, and designed braces and base plates that bring every member back below its allowed stress.",
    "Detailed the connections on 11 drawings and estimated the cost of three alternatives, of which the "
    "cheapest keeps the gymnasium open for lessons during the whole school year of the works.")
VILLAGE = job(
    "Clean Water Abroad, Student Chapter", "", "Bangor, ME", "Site Coordinator", "Feb. 2024 – Jun. 2024",
    "Interviewed 45 households and the village council about their water use, and turned the answers into a "
    "plan for a gravity-fed supply with 9 public taps that the council chose over a deeper well.",
    "Scheduled the work of 16 volunteers over ten days, agreed on deliveries with three local suppliers, and "
    "handed over a maintenance manual with drawings that the village's two caretakers use today.")

RESUMES = {
    "Resume_Water": [
        ("EDUCATION", SCHOOLS), ("SKILLS", SKILLS), ("PROFESSIONAL EXPERIENCE", [HARBOR_A, BRIDGE, CITY, SITE]),
        ("PROJECT & LEADERSHIP EXPERIENCE", [LAB, TEAM])],
    "Resume_Design": [
        ("EDUCATION", SCHOOLS), ("SKILLS", SKILLS), ("PROFESSIONAL EXPERIENCE", [HARBOR_A, CITY]),
        ("RESEARCH & PROJECT EXPERIENCE", [LAB, DAM, WELLS, FRAME])],
    "Resume_Site": [
        ("EDUCATION", SCHOOLS), ("SKILLS", FIELD_SKILLS), ("PROFESSIONAL EXPERIENCE", [HARBOR_C, BRIDGE, CITY, SITE]),
        ("PROJECT & LEADERSHIP EXPERIENCE", [TEAM, VILLAGE])]}


def sections(content):
    out = []
    for title, entries in content:
        if isinstance(entries[0], str):
            out.append((title, [(None, "x", [("x", b(t), 2) for t in entries])]))
        else:
            out.append((title, [(h, "x", [("x", b(t), 2) for t in lines]) for h, lines in entries]))
    return out


def write_resumes(folder: Path, names=tuple(RESUMES), name=None, contact=None, content=None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for key in names:
        specs = render.specs_for(name or NAME, contact or CONTACT, sections((content or RESUMES)[key]), STYLE)
        pdf, _ = render.compose(specs, STYLE, {"title": "Resume", "author": "Mara"})
        (folder / f"{key}.pdf").write_bytes(pdf)
    return folder


def with_line(key: str, employer: str, n: int, text: str) -> dict:
    """The résumés, one line of one job written differently in one of them."""
    def there(entry):
        head, lines = entry
        return (head, tuple(text if i == n else x for i, x in enumerate(lines))) if head.left[0].text == employer else entry
    return {k: [(t, [there(e) if not isinstance(e, str) else e for e in es]) for t, es in v] if k == key else v
            for k, v in RESUMES.items()}


GOOD_KEY = "made-up-key-for-tests-0123-WXYZ"
REQS = [("Hydraulic models of rivers", 5), ("Drainage design and drawings", 4), ("Work with city officials", 3),
        ("Nuclear plant licensing", 4)]
PROOF = ("HEC-RAS|SWMM|MODFLOW|flood", "drain|drawings|pipes", "city|council|client", "Nuclear")
WATER = "HEC-RAS|MODFLOW|flood|sediment|aquifer|river|wells"
POSTING = ("Water Resources Intern at Northwind Hydraulics. You will build HEC-RAS and SWMM models of rivers and storm drains, "
           "draw flood maps, prepare drawings, and present your results to the city. " * 5)


def analysis(bank, wanted: str = WATER, closest: str = "Resume_Design", **over) -> dict:
    """What the AI would answer: lines holding the wanted words are relevant."""
    lines = []
    for e in bank.entries:
        for ln in e.lines:
            lines.append({"id": ln.id, "relevance": min(95, 15 + 25 * len(re.findall(wanted, ln.text, re.I))),
                          "proves": [f"R{i + 1}" for i, rx in enumerate(PROOF) if re.search(rx, ln.text, re.I)]})
    pairs = {"pairs": [{"pair": f"P{i}", "same": True} for i in range(1, len(bank.unsure) + 1)]} if bank.unsure else {}
    return {"company": "Northwind Hydraulics", "title": "Water Resources Intern", "role_summary": "It is about river models.",
            "enough_information": True, "closest_resume": closest, "lines": lines, **pairs,
            "requirements": [{"id": f"R{i + 1}", "text": t, "importance": n} for i, (t, n) in enumerate(REQS)], **over}


def review(*swaps, **over) -> dict:
    return {"page_looks_right": True, "visual_fault": "", "verdict": "It fits the job well.",
            "swaps": [{"take_out": a, "put_in": z, "why": "a better proof"} for a, z in swaps], **over}


def adapted(*wishes, relevance=(), replaced=()) -> dict:
    return {"wishes": list(wishes), "relevance": [{"id": i, "relevance": n} for i, n in relevance], "replaced": list(replaced)}


# ---- what a picture shows --------------------------------------------------------------------------------------------
_shown: dict[str, list[tuple[str, str]]] = {}         # a picture -> the lines printed on it: (left, right)
_picture = auditors.picture


def _remembered(pdf, dpi, top=0.0, bottom=None, least=0):
    """auditors.picture, and what is printed there — so that the stand-in can "read" the picture it gets."""
    png = _picture(pdf, dpi, top, bottom, least)
    rows = [r for r in witness.look(pdf, picture=False).rows if top <= r.y - 1 and (bottom is None or r.y - 1 <= bottom)]
    _shown[hashlib.sha256(png).hexdigest()] = [
        (r.cells[0].text, " ".join(c.text for c in r.cells[1:])) for r in rows]
    return png


auditors.picture = _remembered


class FakeAI:
    """A server that answers like a careful model: the job's analysis, the look at the page and what you said from `replies`
    (each a list, used up one by one; its last one stays), the three auditors by themselves.

    replies: {"analysis" | "review" | "feedback": answer or list of answers} — an answer is a dict (the JSON; with "stop": its
    stop reason) or (status, error type, message). `misread`: {what is printed: what the proofreader types}; `faults`: the
    format inspector's verdicts that are not "same" {point: what}; `confirms`: does the second opinion agree; `content`: fields
    of the content auditor's answer. `seen` holds the requests, `asked` who was asked."""

    def __init__(self, misread=None, faults=None, confirms=True, content=None, **replies):
        self.replies = {k: list(v) if isinstance(v, list) else [v] for k, v in replies.items()}
        self.misread, self.faults, self.confirms, self.content = misread or {}, faults or {}, confirms, content or {}
        self.seen, self.asked, self._lock, outer = [], [], threading.Lock(), self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, status, value):
                data = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                good = GOOD_KEY in (self.headers.get("x-api-key"), (self.headers.get("authorization") or "")[7:])
                self._json(200 if good else 401, {"type": "model", "id": self.path.split("/")[-1].split("?")[0],
                                                  "display_name": "Claude", "created_at": "2026-12-01T00:00:00Z"} if good else
                           {"type": "error", "error": {"type": "authentication_error", "message": "invalid"}})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                with outer._lock:
                    outer.seen.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
                    r = outer._answer(body)
                if isinstance(r, tuple):
                    return self._json(r[0], {"type": "error", "error": {"type": r[1], "message": r[2]}})
                r = dict(r)
                stop = r.pop("stop", "end_turn")
                usage = {"input_tokens": 1000, "output_tokens": 1, "cache_creation_input_tokens": 2000,
                         "cache_read_input_tokens": 0}
                events = [("message_start", {"message": {"id": "msg_1", "type": "message", "role": "assistant",
                                                         "model": body["model"], "content": [], "stop_reason": None,
                                                         "stop_sequence": None, "usage": usage}}),
                          ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
                          ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": json.dumps(r)}}),
                          ("content_block_stop", {"index": 0}),
                          ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None},
                                             "usage": {"output_tokens": 500}}), ("message_stop", {})]
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for name, data in events:
                    self.wfile.write(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def _answer(self, body):
        fields = body["output_config"]["format"]["schema"]["properties"]
        parts = body["messages"][0]["content"]
        role = next(n for k, n in (("strips", "proofreader"), ("verdicts", "format inspector"), ("answers", "second opinion"),
                                   ("told_twice", "content auditor"), ("wishes", "feedback"), ("swaps", "review"),
                                   ("requirements", "analysis"), ("lines", "closer look")) if k in fields)
        self.asked.append(role)
        if role in ("analysis", "review", "feedback"):
            waiting = self.replies[role]
            got = waiting.pop(0) if len(waiting) > 1 else waiting[0]
            # (pairs judged once are not asked about again: the answer has them only where the form does)
            return {k: v for k, v in got.items() if k != "pairs" or k in fields} if isinstance(got, dict) else got
        pictures = [_shown.get(hashlib.sha256(base64.b64decode(p["source"]["data"])).hexdigest(), []) for p in parts
                    if p["type"] == "image"]
        typed = [[{"left": self._read(left), "right": self._read(right)} for left, right in rows] for rows in pictures]
        if role == "proofreader":
            return {"strips": [{"strip": i, "lines": rows} for i, rows in enumerate(typed, 1)]}
        if role == "closer look":
            return {"lines": [{"picture": i, **rows[0]} for i, rows in enumerate(typed, 1)]}
        if role == "format inspector":
            return {"verdicts": [{"point": k, "same": k not in self.faults, "what": self.faults.get(k, ""), "where": ""}
                                 for k in auditors.ASPECTS]}
        if role == "second opinion":
            return {"answers": [{"claim": i, "true": self.confirms, "why": "looked again"} for i in range(1, len(self.faults) + 1)]}
        ids = fields["entries"]["items"]["properties"]["id"]["enum"]
        got = self.content.pop(0) if isinstance(self.content, list) and self.content else self.content or {}
        got = got(parts[0]["text"]) if callable(got) else got
        return {"entries": [{"id": i, "belongs": True, "problem": ""} for i in ids], "told_twice": [], "contradictions": [],
                "unfinished": [], **got}

    def _read(self, text: str) -> str:
        for old, new in self.misread.items():
            text = text.replace(old, new)
        return text

    def claude(self, **kw):
        import anthropic
        return Claude(client=anthropic.Anthropic(api_key="test", base_url=self.url, max_retries=0), **kw)


def fake(bank, *looks, **kw) -> FakeAI:
    """The usual one: the bank's analysis, looks at the page that find nothing (or `looks`)."""
    return FakeAI(**{"analysis": analysis(bank), "review": list(looks) or [review()], **kw})


__all__ = [n for n in dir() if not n.startswith("_")] + ["replace"]
