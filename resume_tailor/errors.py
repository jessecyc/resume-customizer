"""What can stop a tailoring — each with a message a person can act on."""
from __future__ import annotations


class TailorError(RuntimeError):
    """No résumé was produced; str(e) says why in plain words."""


class NoKey(TailorError):
    """No Claude credentials on this computer."""


class ModelUnavailable(TailorError):
    """Claude could not answer now (network, limits, credits, a refusal)."""


class BadStorage(TailorError):
    """The résumé storage has nothing usable, or a résumé in it could not be read with certainty."""


class NotApproved(TailorError):
    """A résumé was built but did not pass every check: it is kept for the audit, never handed over."""

    def __init__(self, message: str, folder=None):
        super().__init__(message)
        self.folder = folder


class Unreadable(NotApproved):
    """A file cannot be opened at this moment (another program holds it), or a check could not be finished: it says nothing
    about the page, which stays as it is, and nothing is made or handed over now."""
