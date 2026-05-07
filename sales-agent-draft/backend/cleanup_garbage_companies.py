"""One-shot cleanup: delete SavedCompany rows whose names look like list/directory titles.

Run from repo root:
    python -m backend.cleanup_garbage_companies
"""
from __future__ import annotations

import re
import sys

from backend.database import get_db, SavedCompany

_JUNK_TITLE_RE = re.compile(
    r"^\d+\s+"                            # starts with a number
    r"|·\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"  # date suffix
    r"|powering\s+\w"                     # "Powering Online Banking"
    r"|\bproviders?\b.*\bpowering\b"
    r"|\bin\s+united\s+states\b"
    r"|\bsoftware\s+companies\b"
    r"|\bservice\s+providers?\b",
    re.IGNORECASE,
)

_JUNK_WORDS = {"top", "best", "list", "providers", "powering", "software companies", "service providers"}


def _is_garbage(name: str) -> bool:
    if not name:
        return True
    lower = name.lower()
    if len(name) > 60:
        return True
    if name[0].isdigit():
        return True
    if _JUNK_TITLE_RE.search(name):
        return True
    if any(w in lower for w in _JUNK_WORDS):
        return True
    if len(name.split()) > 6:
        return True
    return False


def cleanup() -> None:
    db = next(get_db())
    try:
        all_companies = db.query(SavedCompany).all()
        to_delete = [c for c in all_companies if _is_garbage(c.company_name)]

        if not to_delete:
            print("No garbage entries found.")
            return

        print(f"Found {len(to_delete)} garbage entries:")
        for c in to_delete:
            print(f"  [{c.id}] {c.company_name!r}")

        confirm = input(f"\nDelete {len(to_delete)} entries? [y/N] ").strip().lower()
        if confirm != "y":
            print("Aborted.")
            return

        for c in to_delete:
            db.delete(c)
        db.commit()
        print(f"Deleted {len(to_delete)} entries.")
    finally:
        db.close()


if __name__ == "__main__":
    cleanup()
