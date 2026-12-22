# Résumé Customizer

**One résumé for each job, made out of the résumés you already have, and audited before you get it.**

You keep a few good résumés, each with its own version of your story. For every job you want the right lines from all of
them on one page, in the same layout, without a single slip. This program does that on your own computer:

1. It reads your stored résumés (PDF) and measures their format.
2. An AI (Claude) reads the job and scores your lines. **It never writes a word.** The program copies the best lines and fills
   exactly one page.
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
5. **Settings → Résumé folder:** choose the folder with your résumés.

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

### Which résumés it can read

- PDF with real text (not a scan), one page, one column, exported from Word, Google Docs or similar
- your name on top, one line of contact details, section titles, bold headings with the place or date on the right, bullet
  points
- set in Calibri or Times New Roman (or their free twins Carlito, Tinos, Liberation Serif)
- all of the same person and in the same layout. One is enough to start; the more versions you store, the more it can choose
  from. Have more to tell than fits on a page? Put it into a second one-page résumé

A file it cannot read completely is left out, and the page says which one and why. The layout is redrawn in Carlito or Tinos,
free fonts with the exact widths of Calibri and Times New Roman; other fonts are not supported yet.

### How it chooses

- Every wording is a candidate of its own: the same job in three résumés with different bullet points gives all of them.
- Two wordings of the *same* achievement are never on one page. Lines that tell something different are never treated as one.
- Always exactly one page, never a shrunken or half-empty one.
- What stands on every one of your résumés (schools, for example) always stays.

## The audit

![Every printed row beside the stored row it was copied from](docs/rows.png)

The program that made the page does not get to approve it. Three groups look at the finished PDF:

| Who | What they see | What they do |
|---|---|---|
| **The proof** (12 checks) | only the PDF and your stored files | finds every printed row in a stored file, compares every letter as drawn with the text behind it, measures every distance, looks for anything hidden |
| **The maker's checks** (14) | the page and the plan | nothing added, nothing told twice, one page, centred, readable by three PDF readers |
| **Three auditors** (AI) | only what they need | the *proofreader* types the page from its picture, and the program compares it letter by letter; the *format inspector* compares it with your résumés; the *content auditor* checks that every line belongs where it stands |

One failed check, or one auditor's objection, and there is no résumé, only a file called `NOT-APPROVED_…` and the reason. Every
approved file is sealed with its SHA-256; `python -m resume_tailor check <file>` proves it again at any time.

**What nobody can check:** whether your stored résumés tell the truth or contain a typo (they are copied as they stand),
whether your links still work, and how one employer's own system treats the file. The audit sheet says so too.

## What it costs

The program is free. Claude is paid per use with your own key: about **$0.40** per résumé with the default model and all
auditors, about $0.25 for a change (estimates from the length of the texts; the real cost is shown with every résumé). Making a
résumé for the same job again costs nothing. Settings has cheaper models.

## Your data

- Everything stays in this folder: the key and settings in `config/`, the results in `tailored_resumes/`. Git ignores both.
- The text of your résumés, the job description and pictures of the page are sent to Anthropic's API, nowhere else.
- The page can be opened only from your own computer.

## For programmers

```python
from resume_tailor import Job, approved, revise, tailor

r = tailor(Job(posting, "Employer", "Role", key="job-1"), "my résumés", "tailored", api_key=key)   # r.pdf, r.record
revise(r.pdf.name, "leave out the site job", "my résumés", "tailored", api_key=key)                # a new version
approved("tailored", r.pdf.name)                                                                     # proven again, before use
```

```
python -m resume_tailor make --job posting.txt --storage FOLDER --company NAME --title ROLE
python -m resume_tailor change Resume_Acme_4f2a1b.pdf "leave out the site job"
python -m resume_tailor check  Resume_Acme_4f2a1b.pdf
python -m resume_tailor storage --storage FOLDER          what it reads in your folder (free)
```

Inside another FastAPI app: `app.mount("/tailor", make_app(...))` (`resume_tailor/app.py`). How it is built:
[resume_tailor/README.md](resume_tailor/README.md). What changed: [CHANGELOG.md](CHANGELOG.md).

```
pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest                          a made-up person and a stand-in for the AI: no key needed
```

The fonts in `resume_tailor/fonts` are under the SIL Open Font License (their texts lie beside them).
