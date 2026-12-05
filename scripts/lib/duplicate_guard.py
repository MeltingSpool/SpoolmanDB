"""Full-catalog duplicate enforcement with exact reviewed exemptions only."""

from pathlib import Path
import subprocess

from scripts.lib.duplicate_catalog import candidate_groups, catalog_records, confirmed_nonduplicates
import json


def duplicate_review_state(root, rows=None, base_ref=None, source_data=None):
    """Validate review contracts and return current exact membership classes."""
    root = Path(root)
    if base_ref:
        subprocess.run(["git", "rev-parse", "--verify", "--end-of-options", f"{base_ref}^{{commit}}"], cwd=root, capture_output=True, check=True)
    current = candidate_groups(catalog_records(root, source_data=source_data) if rows is None else rows)
    path = root / "contracts" / "not_duplicates.json"
    confirmed = confirmed_nonduplicates(json.loads(path.read_text(encoding="utf-8")))
    return current, confirmed


def check_duplicate_candidates(root, base_ref=None, source_data=None):
    errors = []
    try:
        current, confirmed = duplicate_review_state(root, base_ref=base_ref, source_data=source_data)
        for gid, rows in sorted(current.items()):
            if gid not in confirmed:
                ids = sorted(row["record"]["id"] for row in rows)
                errors.append(f"Unresolved duplicate candidate {gid}: {', '.join(ids)}; physical identity requires review")
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        errors.append(f"Duplicate review guard failed closed: {exc}")
    return errors, []
