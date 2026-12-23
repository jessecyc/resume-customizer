# For Claude Code sessions

- Read `README.md`, `resume_tailor/README.md` (its *Rules to keep* are binding) and the newest entry of `CHANGELOG.md` first.
- **This repository is public.** No real résumé, name, address, phone number, employer, key or private project in any file, test,
  picture or commit message. Tests and pictures use the made-up people of `tests/made_up.py` and `tests/ordinary.py`.
- `tests/ordinary.py` draws ordinary résumés, one habit at a time or by chance. A habit that gave a wrong page, or a no that was not
  true, becomes a habit there, with its row in `test_ordinary.py` or `test_row_by_row.py`.
- After every change: an entry in `CHANGELOG.md` (what was asked, what was done), and every text that describes what changed.
- `python -m pytest` must pass before a push. Independent parts can run at the same time: one test file each.
- A new way to get a faulty page past the audit is a bug: add it to `tests/damage.py`, then fix it for the whole kind.
- Other programs use this package as an exact copy. Keep `tailor`, `revise`, `approved`, `make_app` and the record's fields working.
