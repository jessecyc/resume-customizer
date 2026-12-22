"""The one door to pdfium (the PDF engine of Chrome). The library must not be used by two threads at the same moment — it
hangs or crashes — and the auditors, the page and a program that uses this package all may: every use waits its turn here."""
from __future__ import annotations

import contextlib
import threading

LOCK = threading.RLock()


@contextlib.contextmanager
def opened(data: bytes):
    import pypdfium2
    with LOCK:
        pdf = pypdfium2.PdfDocument(data)
        try:
            yield pdf
        finally:
            pdf.close()                # (closes its pages and texts too)
