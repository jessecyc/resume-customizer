# Changes

## 1.0.0 · 2026-12-22

**Asked for:** a program of its own that makes a résumé for each job from stored résumés: exactly their format, the most relevant
experiences, copied correctly, readable for applicant tracking systems, on strictly one page; an audit without tolerance; and a way
to say what should change.

**Done:**
- Web app, command line and Python package. The key, the model and the folder are set on the page.
- Every wording in every stored résumé is a candidate. Two wordings of the same achievement are never on one page.
- The audit: 12 checks that prove the finished PDF from the stored files alone, 14 checks of the maker, 3 auditors. `tests/damage.py`
  damages a good page in 62 ways; each is refused by the check meant for it.
- Feedback: a new version for each wish, audited like the first; wishes for every later résumé; versions to switch between.
- Every approved file is sealed and proven again right before it is used.
