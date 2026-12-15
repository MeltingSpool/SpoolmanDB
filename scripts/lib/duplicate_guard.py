"""Full-catalog duplicate enforcement with exact reviewed exemptions only."""

from pathlib import Path

from scripts.lib.duplicate_catalog import (
    candidate_groups,
    catalog_records,
    load_confirmed_nonduplicates,
)


def duplicate_review_state(root, rows=None, source_data=None):
    """Check the confirmed non-duplicates and return current exact membership classes.

    ``rows`` and ``source_data`` let a caller reuse records or parsed source
    files it already loaded instead of expanding the catalog again.
    """
    root = Path(root)
    current = candidate_groups(catalog_records(root, source_data=source_data) if rows is None else rows)
    confirmed = load_confirmed_nonduplicates(root)
    return current, confirmed


def check_duplicate_candidates(root, source_data=None) -> list[str]:
    """Errors for duplicate candidates that were never confirmed as distinct products."""
    errors = []
    try:
        current, confirmed = duplicate_review_state(root, source_data=source_data)
        for gid, rows in sorted(current.items()):
            if gid not in confirmed:
                ids = sorted(row["record"]["id"] for row in rows)
                errors.append(
                    f"Unresolved duplicate candidate {gid}: {', '.join(ids)}; physical identity requires review"
                )
    except (ValueError, OSError, KeyError, TypeError) as exc:
        errors.append(f"Duplicate review guard failed closed: {exc}")
    return errors
