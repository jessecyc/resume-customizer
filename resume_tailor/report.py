"""The audit sheet of one résumé — made so that a person can check the program, not only read its verdict: every requirement
with what was measured for it, every printed row beside a cut-out of the stored file it was copied from, the auditors' own
words, and a list of what nobody checked. One HTML file; the pictures of the stored files lie beside it in sources/.

?theme=dark | light sets the colours, ?embed=1 leaves out the heading (for a page that shows it inside its own)."""
from __future__ import annotations

import base64
import html
import io
import re

from .pdfium import opened
from .register import AUDITORS, REQUIREMENTS

DPI = 144
UNCHECKED = [
    "Whether what your stored résumés say is true. A tailored résumé is a copy: a wrong date there is a wrong date here.",
    "Slips of the pen inside your stored résumés. They are copied as they stand.",
    "Whether the pages your links lead to still exist. Only that each link is the one in your files.",
    "The employer's own system. The text was read by common PDF readers and sorted by a small ATS made for this check.",
]

CSS = """:root{color-scheme:dark;--bg:#101314;--card:#171b1d;--line:#2a3135;--text:#e6e9ea;--dim:#8a9499;--ok:#63b88a;--bad:#dd7f78;--mark:#63b5a2;--paper:invert(.93) hue-rotate(180deg)}
:root[data-theme=light]{color-scheme:light;--bg:#f4f5f3;--card:#fff;--line:#dce1dc;--text:#1b2220;--dim:#5f6a65;--ok:#2f7b51;--bad:#b5483f;--mark:#2c7767;--paper:none}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,"Segoe UI",sans-serif}
main{max-width:1000px;margin:0 auto;padding:28px 20px 64px}h1{font-size:22px;margin:0 0 4px;line-height:1.3}
h2{font-size:15px;margin:36px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}h3{font-size:14px;margin:18px 0 6px}
.dim{color:var(--dim)}.ok{color:var(--ok)}.bad{color:var(--bad)}a{color:var(--mark)}p{margin:8px 0}
.state{font-size:17px;font-weight:600;margin:10px 0 2px}.print{font:12.5px/1.5 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.say{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:14px 0}
table{border-collapse:collapse;width:100%}td,th{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--dim);font-size:13px}td.n{white-space:nowrap;font-variant-numeric:tabular-nums}td.m{width:26px}
details>summary{cursor:pointer}details.req{border-bottom:1px solid var(--line);padding:9px 0}
details.req summary b{font-weight:600}details.req table{margin:8px 0 4px}details.req td{font-size:14px;border:0;padding:3px 8px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:4px 18px;padding:7px 0;border-bottom:1px solid var(--line)}
.pair svg{display:block;width:100%;height:auto;filter:var(--paper);background:#fff}.pair span{font-size:12.5px;color:var(--dim)}
.pair.t{border-bottom-color:var(--mark)}.whole{display:block;width:min(100%,620px);border:1px solid var(--line);filter:var(--paper);background:#fff}
body.embed h1{display:none}body.embed main{max-width:none;padding:4px 0 24px}
@media(max-width:640px){td,th{padding:6px 4px;font-size:14px}.pair{grid-template-columns:1fr}}"""

SCRIPT = """const q=new URLSearchParams(location.search),t=q.get('theme')||(matchMedia('(prefers-color-scheme:light)').matches?'light':'dark');
document.documentElement.dataset.theme=t==='light'?'light':'dark';if(q.get('embed'))document.addEventListener('DOMContentLoaded',()=>document.body.classList.add('embed'))"""


def picture(pdf: bytes) -> tuple[bytes, float, float]:
    """Page 1 as a small PNG in 16 greys, and its size in points."""
    with opened(pdf) as doc:
        im, size = doc[0].render(scale=DPI / 72, grayscale=True).to_pil().convert("L"), doc[0].get_size()
    out = io.BytesIO()
    im.quantize(16).save(out, "PNG", optimize=True)
    return out.getvalue(), *size


def _table(rows: list[list[str]], head: str = "") -> str:
    return f"<table>{head}" + "".join(f"<tr>{''.join(r)}</tr>" for r in rows) + "</table>"


def _groups(found: list[dict]) -> list[list[dict]]:
    """The printed rows, those of one bullet together."""
    out: list[list[dict]] = []
    for r in sorted(found, key=lambda r: r["y"]):
        if r["kind"] == "more" and out:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def _cut(image: str, width: float, first: float, last: float, size: float) -> str:
    top, bottom = first - 0.95 * size, last + 0.38 * size
    return (f'<svg viewBox="0 {top:.1f} {width:.0f} {bottom - top:.1f}" aria-hidden=true><use href="#{image}"/></svg>')


def _beside(r: dict, pdf: bytes, sources: dict[str, bytes]) -> str:
    """Every row of the page beside the place it was copied from."""
    e = html.escape
    if not pdf or not r.get("found"):
        return ""
    own, w, h = picture(pdf)
    names = {f"{k}.pdf": v for k, v in r["seal"]["sources"].items()}
    ids = {n: f"s{i}" for i, n in enumerate(names)}
    images = [f'<image id=p0 width="{w:.0f}" height="{h:.0f}" href="data:image/png;base64,{base64.b64encode(own).decode()}"/>']
    images += [f'<image id={ids[n]} width="{w:.0f}" height="{h:.0f}" href="../sources/{v}.png"/>' for n, v in names.items()]
    out = [f'<svg width=0 height=0 style="position:absolute" aria-hidden=true><defs>{"".join(images)}</defs></svg>']
    for g in _groups(r["found"]):
        a, src = g[0], (g[0]["from"] or [None])[0]
        if src and src["file"] in ids:
            right = _cut(ids[src["file"]], w, src["y"], src.get("last", src["y"]), src["size"])
            more = len({s["file"] for s in a["from"]}) - 1
            where = f"{e(src['file'])}{f' and {more} more' if more else ''}"
        else:
            right, where = "", "<b class=bad>in none of your files</b>"
        out.append(f"<div class='pair{' t' if a['kind'] == 'title' else ''}'><div>{_cut('p0', w, a['y'], g[-1]['y'], a['size'])}</div>"
                   f"<div>{right}<span>{where}</span></div></div>")
    return "".join(out)


def _auditors(rows: list[dict]) -> str:
    e, out = html.escape, []
    for o in rows:
        body = "".join(f"<br><span class=bad>{e(x['where'])}: {e(x['what'])}</span>" for x in o["objections"])
        body += "".join(f"<br><span class=dim>Doubt settled — {e(x['where'])}: {e(x['what'])}. {e(x.get('answer', ''))}</span>"
                        for x in o["settled"])
        out.append([f"<td class='m {'ok' if o['ok'] else 'bad'}'>{'✔' if o['ok'] else '✖'}</td>",
                    f"<td><b>{e(o['auditor'])}</b><br>{e(o['said'][:1].upper() + o['said'][1:])}{body}</td>",
                    f"<td class='n dim'>{e(o.get('model') or '')}</td>"])
    return _table(out)


def _said(r: dict) -> str:
    """Your own wishes and what became of them."""
    if not r.get("answers"):
        return ""
    e = html.escape
    return "<h2>What you said about it</h2>" + _table([[
        f"<td class='m {'ok' if a['done'] else 'dim'}'>{'✔' if a['done'] else '–'}</td>",
        f"<td>{e(a['asked'])}<br><span class=dim>{e(a['answer'])}</span></td>"] for a in r["answers"]])


def report(r: dict, pdf: bytes = b"", sources: dict[str, bytes] | None = None) -> str:
    e = html.escape
    checks, ok = r["checks"], bool(r["approved"])
    passed = sum(c["ok"] is True for c in checks)
    reqs = []
    for key, name in REQUIREMENTS.items():
        mine = [c for c in checks if c.get("requirement") == key]
        good = bool(mine) and all(c["ok"] is True for c in mine)
        asked = [i for i, (k, _) in AUDITORS.items() if k == key and i not in {c.get("id") for c in mine}]
        rows = [[f"<td class='m {'ok' if c['ok'] else 'bad'}'>{'✔' if c['ok'] else '✖'}</td>",
                 f"<td>{e(c['name'])}<br><span class=dim>{e(c['detail'])}</span></td>"] for c in mine]
        rows += [["<td class='m dim'>–</td>", f"<td>{e(AUDITORS[i][1])}<br><span class=dim>not asked: a check had failed before</span></td>"]
                 for i in asked]
        reqs.append(f"<details class=req{'' if good else ' open'}><summary><span class={'ok' if good else 'bad'}>{'✔' if good else '✖'}</span> "
                    f"<b>{e(name)}</b> <span class=dim>· {len(mine)} check{'s' * (len(mine) != 1)}</span></summary>{_table(rows)}</details>")
    place = {x["id"]: re.split(r" \(|, |: ", en["name"])[0] or s["section"].capitalize()
             for s in r["shown"] for en in s["entries"] for x in en["lines"]}
    asks = _table([[f"<td>{e(q['text'])}</td>", f"<td class=n>{'●' * q['importance']}</td>",
                    f"<td>{e(' · '.join(dict.fromkeys(place[i] for i in q['shown_by'])))}</td>" if q["shown_by"] else
                    ("<td class=dim>in your résumés, but no room for it</td>" if q["in_storage"] else
                     "<td class=bad>not in any stored résumé</td>")] for q in r["requirements"]],
                  "<tr><th>Requirement<th>Weight<th>Shown by</tr>")
    left = _table([[f"<td><b>{e(x['entry'])}</b>{' — ' if x['entry'] else ''}{e(x['text'])}<br><span class=dim>{e(x['why'])}</span></td>",
                    f"<td class=n>{x['relevance']}</td>"] for x in r["left_out"]], "<tr><th>Line<th>Relevance</tr>")
    cost = f"${r['dollars']:.2f}" if r.get("dollars") is not None else "cost unknown"
    second = r.get("second_opinion") or {}
    also = (f"<h3>Second opinion, by another model <span class={'ok' if second['ok'] else 'bad'}>"
            f"{'· agrees' if second['ok'] else '· objects'}</span></h3>{_auditors(second['opinions'])}") if second else ""
    steps = "".join(f"<br>{e(x)}" for x in r.get("review_steps", []))
    notes = "".join(f"<div class=say><b>Your stored résumés disagree:</b> {e(x)}.</div>" for x in r.get("conflicts", []))
    notes += "".join(f"<div class=say><b>Not used:</b> {e(n)} — {e(w)}</div>" for n, w in r.get("skipped", []))
    notes += "".join(f"<div class=say><b>{e(r['spacing_of'])}:</b> {e(x)}</div>" for x in r.get("notes", []))
    if r.get("full", 100) < 90:
        notes += f"<div class=say><b>This page is {r['full']} % full.</b> More lines in your stored résumés would fill it.</div>"
    seal = r.get("seal") or {}
    state = (f"<div class='state ok'>Approved · {passed} of {len(checks)} checks passed</div>" if ok else
             f"<div class='state bad'>Not approved</div><p class=bad>{e(r['problem'])}</p>")
    found = r.get("found") or []
    rows_of = sum(bool(x["from"]) for x in found)
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>{e(r['company'])} — {e(r['title'])}</title><script>{SCRIPT}</script><style>{CSS}</style></head><body><main>
<h1>{e(r['company'] or 'Employer')} — {e(r['title'] or 'Role')}</h1>
{state}<div class=dim>{e(r['made_at'][:16].replace('T', ' '))} · <a href="{e(r['file'])}">{e(r['file'])}</a></div>
<div class="print dim">SHA-256 {e(seal.get('sha256', ''))}</div>{notes}
<h2>What you asked for</h2>{"".join(reqs)}
{_said(r)}<h2>The auditors</h2>{_auditors(r['auditors']) if r.get('auditors') else '<p class=dim>Not asked: a check had failed before.</p>'}{also}
<h2>Every row beside its source · {rows_of} of {len(found)} found</h2>{_beside(r, pdf, sources or {})}
<h2>What the job asks for</h2><p>{e(r['role_summary'])}<br>{e(r['verdict'])}</p>{asks}
<h2>What nobody checked</h2><ul>{"".join(f"<li>{e(x)}</li>" for x in UNCHECKED)}</ul>
<h2>How it was made</h2><p>{e(r.get('who') or 'The AI')} scored your stored lines and looked at the page. It wrote no word of it: the program copied
the lines, chose the best set for one page, and drew it with the distances of {e(r.get('spacing_of') or r['closest_resume'])}.{steps}</p>
<p class=dim>Closest stored résumé: {e(r['closest_resume'])} · read from {e(', '.join(r['resumes']))} · {e(r['model'])} · {cost} · {r['seconds']:.0f} s</p>
<details><summary>Lines left out · {len(r['left_out'])}</summary>{left}</details></main></body></html>"""
