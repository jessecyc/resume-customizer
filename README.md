# Résumé Customizer

**One résumé for each job, made out of the résumés you already have, and audited before you get it.**

You keep a few good résumés, each with its own version of your story. For every job you want the right lines from all of
them on one page, in the same layout, without a single slip. This program does that on your own computer:

1. It reads your stored résumés (PDF), measures their format, and tries that format by itself: whether a page can be made in it
   is said for each file, before anything costs money.
2. An AI (Claude) reads the job and scores your lines. **It never writes a word.** The program copies the best lines and fills
   one page.
3. 29 checks try to refuse the page. Only a page that passes all of them becomes your résumé.
4. You look at it, say what should change, and get a new version, audited like the first.

![The page: a finished résumé with its audit, its versions and the box "What should change?"](docs/page.png)

*Everyone in these pictures is made up.*

## Install

You need [Python](https://www.python.org/downloads/) 3.11 or newer and a
[Claude API key](https://platform.claude.com/keys/api-keys) (paid per use, see [What it costs](#what-it-costs)).

1. On this page: **Code → Download ZIP**, then unpack it. (Or `git clone`.)
2. Start it:
   - **Windows:** double-click `tailor.bat`.
   - **Mac:** double-click `tailor.command`. If the Mac refuses the first time: *System Settings → Privacy & Security → Open
     Anyway*.
   - **Linux:** `bash tailor.command`
3. The first start installs its packages (a minute or two), then opens http://127.0.0.1:8770.
4. **Settings → Claude API key:** paste your key. It is checked for free and stays on your computer.
5. **Settings → Résumé folder:** choose the folder with your résumés. Under it stands, for each file, whether a page can be made in
   its format; if not, why, and what to do. (A folder you type instead: press *Save*.)

Close the window to stop it. To update: replace the files (or `git pull`); your key, settings and results stay.

## Use

| Page | What you do there |
|---|---|
| **Make** | Paste the job description, press *Make the résumé*. It takes one to two minutes |
| **Made before** | Every résumé with its audit. *What should change?* makes a new version; switch between versions, download the PDF |
| **Settings** | Key, model, résumé folder, and what to keep in mind for every résumé |

You can say things like *leave out the site job*, *lead with the groundwater project*, *more about teamwork*, *use the
other wording of the drainage line*. Whether a wish came true is read off the new page by the program, not claimed by the AI. A
wish for words that stand in none of your résumés is answered with a no: add them to a stored résumé first.

### Which résumés work

| | Works | Does not work yet |
|---|---|---|
| **File** | a PDF with real text, one page, Letter or A4, exported from Word, Google Docs or similar | a scan, a password, two pages |
| **Layout** | one column; a row has one text, or two: one at the left edge and one at the right edge | two columns, three texts side by side, rows stretched to the full width, dates at a tab stop that do not end at one edge; text on a coloured area or on a picture |
| **Font** | Calibri or Times New Roman (or their free twins Carlito, Tinos, Liberation Serif) | every other font, for example Arial |
| **Script** | Latin letters | Chinese, Cyrillic, Arabic … also a single name in it |
| **Top** | your name first, larger or bold; contact lines under it, in the middle or at the left, all in one size; a phone number of any country, or none | name left and contact details right; letters with extra space between them; letters of two sizes in one row (small capitals, a name in two sizes) |
| **Section titles** | bold, on lines of their own: in CAPITALS, or the usual names in normal letters (*Education*, *Work Experience*, *Skills*); at the left or in the middle; with or without a line under them, all alike; in any dark colour | titles that are not bold; unusual names in normal letters; two lines under a title, or lines above the titles |
| **Entries** | a bold heading of one row or more (a long name, the role in bold too): its rows always stay together; two roles at one employer, each with a heading of its own; dates that end their line, beside the employer or on the line below: *Jun 2025 – Aug 2025*, *Jun – Aug 2025*, *06/2025 – 08/2025*, *Summer 2025*, *Expected May 2027* | dates in the middle of a line; an employer in CAPITALS alone in its row, like NASA, where the titles have no line under them (write its place beside it); bold rows under each other without dates, where nobody can tell which belong together; a second role without the employer's name above it |
| **Lines** | bullet points of one level, typed or drawn, with the round bullet “•” in one size at one indent; under a title also a paragraph (a summary, a plain list of skills): it stands as it is on every page made like that résumé | a résumé without any bullet point; rings, squares, dashes or arrows as bullets; bullets that all end far before the right edge; a word that a program broke at the end of a row (*in-* / *formed*); letters joined to one sign, like “ti” in Calibri (turn ligatures off) |
| **Space** | one space between the entries, one between the bullets, one above the titles | another space in several places, for example in one section than in the next (one place alone is evened out, and that is said) |

- **A photo or a drawing** is left out, and that is said: a page made here holds text only.
- **A short résumé** stays short: a page made like it begins as far from the top as yours does, and the program says how full it is.
- All files are of the same person, with the name written the same way. One is enough to start; the more versions you store, the more
  it can choose from. They may have different layouts: each page follows one of them. Have more to tell than fits on a page? Put it into
  a second one-page résumé.

A page looks like the résumé it follows: the same sections with the same titles in the same order, headings in one row or in two,
names in capitals or not and dates in one form as there, and row by row as many texts, the same letters, edges, bullets and lines. (A
heading without dates, a project's name alone, fits any of them.) Whether a page can be made so is tried first: several pages for each file, of its own lines and of the lines of all files; meanwhile the page says which file it is trying. A file in whose
format one of them would not pass the audit is not followed, but its lines are used all the same. A file that cannot be read
completely is left out. For both, the page says which file, why, and what to do. The layout is redrawn in Carlito or
Tinos, free fonts with the exact widths of Calibri and Times New Roman.

### How it chooses

- Every wording is a candidate of its own: the same job in three résumés with different bullet points gives all of them.
- A job is known again when another résumé writes it in another way: the same dates, and the name and the role of the one in the other
  (*Google* over *Software Engineer*, or *Software Engineer, Google*).
- Two jobs, projects or schools are on one page only if one of your résumés shows both, or if they are plainly two: at other times and
  with other names, or without a word or a line in common; two jobs in the very same months are not. *Walmart* and *Wal-Mart Stores*, or
  one project under two titles, may be one thing told in two ways: the page shows the better one for the job. Are they two? Show both on
  one of your résumés.
- The same goes for what is a heading here and a line there, under any title: *Student Investment Club / Treasurer* and *Treasurer of the
  Student Investment Club*, a project and the prize for it.
- One fact has one value: a GPA, a minor or an honor stands on a page once, beside the degree or in a line. Where your résumés disagree
  (a role, an end date, a line under two jobs), the page says so and which one is used.
- Two wordings of the *same* achievement are never on one page. Lines that tell something different are never treated as one: two
  lines that stand together on one of your résumés are always two.
- Always exactly one page, never a shrunken one, and as full as the stored résumé it is made like, if your lines allow it.
- What stands on every one of your résumés (schools, for example) always stays.

## The audit

![Every printed row beside the stored row it was copied from](docs/rows.png)

The program that made the page does not get to approve it. Three groups look at the finished PDF:

| Who | What they see | What they do |
|---|---|---|
| **The proof** (12 checks) | only the PDF and your stored files | finds every printed row in a stored file, lays the page beside the résumé it follows, row by row, compares every letter as drawn with the text behind it, measures every distance, looks for anything hidden |
| **The maker's checks** (14) | the page and the plan | nothing added, nothing told twice, one page, placed on the paper as yours is, readable by three PDF readers |
| **Three auditors** (AI) | only what they need | the *proofreader* types the page from its picture, and the program compares it letter by letter; the *format inspector* compares it with your résumés; the *content auditor* checks that every line belongs where it stands |

One failed check, or one auditor's objection, and there is no résumé, only a file called `NOT-APPROVED_…` and the reason. Every
approved file is sealed with its SHA-256; `.venv\Scripts\python -m resume_tailor check <file>` (Mac, Linux: `.venv/bin/python …`)
proves it again at any time.

**What nobody can check:** whether your stored résumés tell the truth or contain a typo (they are copied as they stand),
whether your links still work, and how one employer's own system treats the file. The audit sheet says so too.

## What it costs

The program is free. Claude is paid per use with your own key: about **$0.40** per résumé with the default model and all
auditors, about $0.25 for a change (estimates from the length of the texts; the real cost is shown with every résumé). Making a
résumé for the same job again costs nothing. A page an auditor refused is not paid for twice: when another job comes to exactly the
same lines, it is refused after the job was read. Nothing is asked where the result could not be saved, or where no page can be made
in any of your formats: that is tried first, without the AI. Settings has cheaper models.

## Your data

- Everything stays in this folder: the key and settings in `config/`, the results in `tailored_resumes/`. Git ignores both.
- The text of your résumés, the job description and pictures of the page are sent to Anthropic's API, nowhere else.
- The page can be opened only from your own computer.

## For programmers

```python
from resume_tailor import Job, approved, revise, tailor
from resume_tailor.engine import storage_state

r = tailor(Job(posting, "Employer", "Role", key="job-1"), "my résumés", "tailored", api_key=key)   # r.pdf, r.record
revise(r.pdf.name, "leave out the site job", "my résumés", "tailored", api_key=key)                # a new version
approved("tailored", r.pdf.name)                                                                     # proven again, before use
storage_state("my résumés", "tailored", say=print)   # free: for each file, can a page be made in its format, or why not
```

`tailor`, `revise` and `storage_state` take `say`: it is called with one sentence before each step, for instance
*Trying the format of Resume_DS.pdf (no AI)*. A program that has other things to do meanwhile does them there.

The same from a terminal in this folder, with the Python that the first start put there: write `.venv\Scripts\python` (Mac, Linux:
`.venv/bin/python`) for `python`.

```
python -m resume_tailor make --job posting.txt --storage FOLDER --company NAME --title ROLE
python -m resume_tailor change Resume_Acme_4f2a1b.pdf "leave out the site job"
python -m resume_tailor check  Resume_Acme_4f2a1b.pdf
python -m resume_tailor storage --storage FOLDER          what it reads in your folder, and what can be made of it (free)
```

Inside another FastAPI app: `app.mount("/tailor", make_app(...))` (`resume_tailor/app.py`). How it is built:
[resume_tailor/README.md](resume_tailor/README.md). What changed: [CHANGELOG.md](CHANGELOG.md).

```
pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest                          made-up people and a stand-in for the AI: no key needed
```

The fonts in `resume_tailor/fonts` are under the SIL Open Font License (their texts lie beside them).
