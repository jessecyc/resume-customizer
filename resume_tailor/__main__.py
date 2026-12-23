"""Résumé Tailor on its own.

  python -m resume_tailor                                   opens its page in your browser
  python -m resume_tailor make --job posting.txt            one résumé, from a text file ("-": typed / piped in)
        [--storage FOLDER] [--company NAME] [--title ROLE] [--out FOLDER]
  python -m resume_tailor change Resume_Acme_4f2a1b.pdf "leave out the brokerage job"
        [--always] [--storage FOLDER] [--out FOLDER]        what you want changed on it: a new version, audited like the first
  python -m resume_tailor check Resume_Acme_4f2a1b.pdf      proves a kept résumé once more (free, nothing is sent)
  python -m resume_tailor storage [--storage FOLDER]        what it reads in your résumé folder (free, nothing is sent)"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import settings
from .engine import FULL, Job, approved, open_storage, revise, storage_state, tailor
from .errors import TailorError


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="resume_tailor", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do")
    page = sub.add_parser("page", help="open the page (the default)")
    page.add_argument("--port", type=int, default=8770)
    page.add_argument("--no-browser", action="store_true")
    make = sub.add_parser("make", help="make one résumé")
    make.add_argument("--job", required=True, help="a text file with the job description, or - to read it from the input")
    make.add_argument("--company", default="")
    make.add_argument("--title", default="")
    make.add_argument("--out", type=Path, default=settings.out_folder())
    make.add_argument("--model", default="")
    change = sub.add_parser("change", help="a new version of a kept résumé, the way you say")
    change.add_argument("file", help="the name of the kept résumé")
    change.add_argument("said", help="what should change")
    change.add_argument("--always", action="store_true", help="keep it in mind for every later résumé")
    check = sub.add_parser("check", help="prove a kept résumé once more")
    check.add_argument("file", help="the name of the kept résumé")
    for p in (change, check):
        p.add_argument("--out", type=Path, default=settings.out_folder())
    change.add_argument("--model", default="")
    show = sub.add_parser("storage", help="show what is read from the résumé folder")
    for p in (make, change, show):
        p.add_argument("--storage", type=Path, default=settings.storage())
    a = ap.parse_args(argv)
    try:
        if a.do == "make":
            text = sys.stdin.read() if a.job == "-" else Path(a.job).read_text(encoding="utf-8", errors="replace")
            r = tailor(Job(text, a.company, a.title), a.storage, a.out, api_key=settings.api_key(),
                       model=a.model or settings.model(), say=lambda m: print(f"  · {m}"))
            cost = f" · ${r.dollars:.2f}" if r.dollars is not None else ""
            print(f"\n✔ {r.pdf}\n  report: {r.folder / 'report.html'}{cost}")
            for x in r.record.get("conflicts", []):
                print(f"  ! {x}")
            if r.record.get("full", 100) < FULL:
                print(f"  ! The page is {r.record['full']} % full: more lines in your stored résumés would fill it")
            return 0
        if a.do == "change":
            v = revise(a.file, a.said, a.storage, a.out, api_key=settings.api_key(), model=a.model or settings.model(),
                       say=lambda m: print(f"  · {m}"), always=a.always)
            for x in v.answers:
                print(f"{'✔' if x['done'] else '–'} {x['asked']}: {x['answer']}")
            print(f"\n✔ {v.result.pdf}" if v.changed else "\nNothing changed: the version before stays")
            return 0
        if a.do == "check":
            r = approved(a.out, a.file)
            print(f"✔ {r.path}\n  unchanged since its approval, every row still proven from your stored files\n  SHA-256 {r.sha256}")
            return 0
        if a.do == "storage":
            state = storage_state(a.storage, settings.out_folder(), say=lambda m: print(f"  · {m}"))
            bank, style = open_storage(a.storage, settings.out_folder())
            for f in state["formats"]:
                print(f"{'✔' if f['ok'] else '!'} {f['file']}" + "".join(f"\n    {x}" for x in [f["said"], *f["notes"]] if x))
            for n, why in bank.skipped:
                print(f"– {n}: {why}")
            for x in bank.conflicts:
                print(f"! {x}")
            for e in bank.entries:
                print(f"\n{e.id} {e.name or 'Skills'}  [{', '.join(e.seen_in)}]")
                for ln in e.lines:
                    print(f"   {ln.id}  {ln.text}")
            for r in bank.resumes:
                s = style.like(r.key)
                place = f"begins {s.top:.1f} pt from the top" if s.top is not None else \
                    f"white space above and below {s.white[0]:.1f}–{s.white[1]:.1f} pt"
                print(f"\nFormat of {r.path.name}: text from {s.left:.1f} to {s.right:.1f} pt, {place}, page {s.page[0]:.0f} × "
                      f"{s.page[1]:.0f} pt", end="")
            print()
            return 0
        from .app import serve
        return serve(getattr(a, "port", 8770), not getattr(a, "no_browser", False))
    except TailorError as e:
        print(f"✖ {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"✖ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
