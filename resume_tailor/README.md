# How it is built

One job + a folder of stored résumés → one résumé, proven from its files. **No text from a model ever reaches a résumé.**

| File | What it does |
|---|---|
| `engine.py` | One résumé from start to end (`tailor`), its changed versions (`revise`), the proof right before use (`approved`) |
| `intake.py` | Which files of the folder can be trusted: read twice, by two programs, with the same result |
| `reader.py` | PDF → name, contact, sections, entries, bullets, by position on the page. Refuses a page it cannot read whole |
| `storage.py` | All résumés as one bank: every wording of every line, and which wordings tell the same achievement |
| `style.py` | The format, measured: sizes, edges, distances, white space |
| `analyst.py` | The questions to the AI. Answers are ids and numbers in a fixed form; another company's model needs only its own `_send` |
| `planner.py` | The best set of lines that fills one page, by the rules the stored résumés set |
| `feedback.py` | What you said, as changes the program can make and check |
| `render.py` | Draws the page (ReportLab) |
| `checks.py` | The maker's own checks |
| `proof.py`, `witness.py`, `ats.py` | The proof: the finished PDF against the stored PDFs, with nothing of how it was made |
| `auditors.py` | Proofreader, format inspector (with a second opinion), content auditor |
| `register.py` | The list of everything that must pass. A missing result is a refusal |
| `audit.py`, `report.py` | The folder kept for each résumé, its seal, versions, costs; the audit sheet |
| `settings.py`, `app.py`, `web/`, `__main__.py` | The web app and the command line |
| `pdfium.py` | The only door to the PDF engine (it is not made for two threads) |

Settings: `config/resume_tailor.json` beside this folder. Other places: `RESUME_TAILOR_SETTINGS`, `RESUME_TAILOR_STORAGE`,
`RESUME_TAILOR_OUT`, `RESUME_TAILOR_SECRETS`, `RESUME_TAILOR_API_KEY`.

## Rules to keep

- New words need a new stored résumé. No feature may let a model write.
- A check is never loosened to let a page through. Every check has a damaged page in `tests/damage.py` that it must refuse.
- The proof imports nothing of the maker: not the bank, the plan, the measured style.
- Every use of the PDF engine goes through `pdfium.opened`.
- The exact package versions of `requirements.txt` are part of the audit: PDF readers differ between versions.

Fonts: Carlito and Tinos, SIL Open Font License, unchanged, from `@expo-google-fonts/carlito` 0.4.1 and
`@expo-google-fonts/tinos` 0.4.2.
