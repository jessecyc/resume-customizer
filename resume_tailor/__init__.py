"""Résumé Tailor: one résumé for each job, made out of the résumés you already have.

  * your stored résumés are the only source: the AI decides WHICH of your lines fit the job best, the program copies those
    lines word for word. The AI never writes a word of a résumé;
  * the format (fonts, sizes, margins, spacing, vertical centring) is measured on the same stored résumés;
  * nothing is handed over before every check has passed and no auditor objects, and every result is kept with its audit.

    from resume_tailor import Job, approved, revise, tailor
    r = tailor(Job(posting, "Employer", "Role", key="job-1"), "my résumés", "tailored")     # -> r.pdf, r.record
    revise(r.pdf.name, "leave out the bridge project", "my résumés", "tailored")            # -> a new version
    approved("tailored", r.pdf.name)                                                        # proven again, right before use

On its own: `python -m resume_tailor` (tailor.bat, tailor.command)."""
from .engine import Approved, Job, Result, Revision, approved, revise, tailor
from .errors import NotApproved, TailorError

__all__ = ["Approved", "Job", "NotApproved", "Result", "Revision", "TailorError", "approved", "revise", "tailor"]
