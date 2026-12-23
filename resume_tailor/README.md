# How it is built

One job + a folder of stored résumés → one résumé, proven from its files. **No text from a model ever reaches a résumé.**

| File | What it does |
|---|---|
| `engine.py` | One résumé from start to end (`tailor`), its changed versions (`revise`), the proof right before use (`approved`); what a storage is good for, without any AI (`storage_state`, `rehearsed`) |
| `intake.py` | Which files of the folder can be trusted: read twice, by two programs, with the same result; what on them a page will not have |
| `reader.py` | PDF → name, contact, sections, entries, bullets, by position on the page. Refuses a page it cannot read whole |
| `storage.py` | All résumés as one bank: every wording of every line, and which wordings tell the same achievement |
| `style.py` | The format of each stored file, measured: sizes, edges, bullets, lines, colours, distances, place on the paper |
| `analyst.py` | The questions to the AI. Answers are ids and numbers in a fixed form; another company's model needs only its own `_send` |
| `planner.py` | The best set of lines for one page, by the rules the stored résumés set |
| `feedback.py` | What you said, as changes the program can make and check |
| `render.py` | Draws the page (ReportLab) |
| `checks.py` | The maker's own checks |
| `proof.py`, `witness.py`, `ats.py` | The proof: the finished PDF against the stored PDFs, with nothing of how it was made |
| `auditors.py` | Proofreader, format inspector (with a second opinion), content auditor |
| `register.py` | The list of everything that must pass. A missing result is a refusal |
| `audit.py`, `report.py` | The folder kept for each résumé, its seal, versions, costs; the audit sheet |
| `settings.py`, `app.py`, `web/`, `__main__.py` | The web app and the command line |
| `disk.py` | Files another program holds for a moment: tried again before they are given up |
| `pdfium.py` | The only door to the PDF engine (it is not made for two threads) |

Settings: `config/resume_tailor.json` beside this folder. Other places: `RESUME_TAILOR_SETTINGS`, `RESUME_TAILOR_STORAGE`,
`RESUME_TAILOR_OUT`, `RESUME_TAILOR_SECRETS`, `RESUME_TAILOR_API_KEY`.

## Rules to keep

- New words need a new stored résumé. No feature may let a model write.
- A check is never loosened to let a page through: it may only measure more exactly. Every check has a damaged page in
  `tests/damage.py` that it must refuse. A format the program learns to make comes with its row in `FORMATS` there.
- What no page could pass is said before anybody is paid: `engine.rehearsed` makes pages in each stored format without the AI, one of
  the file's own lines and some of the lines of all files. What it finds unlike the file in a line or an entry of another one stays off
  its pages (`Bank.kept_off`); only the file's own rows can make it one that is not followed. A "yes" must hold: `tests/test_by_chance.py` makes storages and pages by
  chance and looks at them by means of its own (`python tests/test_by_chance.py 0 150` for more of them). Its files
  (`tests/ordinary.py`) also tell one job, project or school in two ways or under two titles, and it knows by construction which are one.
- Two entries stand on one page only where a file shows both or they are plainly two (`storage._plainly_two` · `proof._one_thing`,
  each in its own words; the name of the person's own school speaks for neither: `storage._school_names` · `proof._schools_called`).
  Nobody has to know every way to write one thing twice: what is not plainly two stays apart. So with a line that
  names an entry of another section (`storage._called` · `proof._named_again`), and one that says again what the row of a degree says
  (`storage.told_again` · `proof._added_twice`). The proof may not see a rival where the maker sees none: that would refuse whole formats
  (`tests/test_row_by_row.py`, `TWO_ENTRIES` and `TWO_TITLES`, and by chance in `tests/test_by_chance.py`).
- An auditor that calls two things one is answered only by a stored file that shows both, be they lines or headings.
- The stored page is the measure. A page follows one file: its sections, their titles and their order (`proof._in_order`); every row
  that stands there too must look as it does there, a row of another file like the rows of its kind (`proof._unlike`). The maker only
  uses a heading written as the followed file writes its own, in rows, capitals and dates (`storage.in_rows_of` · `proof._manner`; one
  without dates only says less, and stands as the first rows of a longer one), and a line in the letters that file writes it in
  (`storage.LineChoice.as_in`), in colours that file has in that place of that kind of section (`storage.in_colours_of`; a link in the
  colour of the links in such rows there, `storage.link_colours`, with a line under it where such links have one there: `Style.under`; bullets: `Style.dyed`).
  What is drawn and is no bullet, no line of a title and no line of a link is refused (`proof._of_no_use`).
  What no copy can have (two sizes in a row, uneven space) is `proof.no_copy`.
- An address counts sign by sign, also the one behind a word: most of the files decide, then the newest (`storage._leads` ·
  `proof._linked_places`). So with each of the person's own details (`Bank.person` · `proof._contact`). Contact details written in another
  way are the same ones (`storage._signs`), a linked word is the address behind it (`storage._spelled`); each page writes them as its file.
- A school is one school by its words without figures; of what stands in brackets only another degree or subject makes two
  (`storage.same_entry`, `storage._degrees_apart` · `proof._one_study`). Each school of the followed file, and one that every file has,
  stands on the page (`proof.complete`); one of another file is worth more than a line (`planner.SCHOOL`).
- What a rehearsal finds is kept for `Bank.state`, the files and their order in time, not for `Bank.sha`, the files alone.
- A sentence that says why not must be true, and its step must help: each has its test. What a page never shows is asked of the planner
  (`planner.never_shown`).
- Whose job it is, and which rows are one heading, the reader and the proof decide each in its own way (`storage.same_entry`,
  `reader._goes_on` · `proof._same_entry`, `proof._one_heading`). What neither can tell for sure is left out with a sentence.
- The proof imports nothing of the maker: not the bank, the plan, the measured style.
- Every use of the PDF engine goes through `pdfium.opened`.
- What stands together on one stored résumé is never "the same achievement", whoever says it: each stored résumé by itself stays a
  possible page.
- "It cannot be read just now" and "a check broke down" are never a verdict: nothing is approved, and nothing is withdrawn.
- The exact package versions of `requirements.txt` are part of the audit: PDF readers differ between versions.

Fonts: Carlito and Tinos, SIL Open Font License, unchanged, from `@expo-google-fonts/carlito` 0.4.1 and
`@expo-google-fonts/tinos` 0.4.2.
