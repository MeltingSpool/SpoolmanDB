"""Mechanism to ignore specific validator warnings."""

import json
import hashlib
from pathlib import Path


def load_ignored_warnings(root: Path) -> dict:
    """Load ignored warnings configuration from docs/ignored_warnings.json.

    The format uses arrays instead of dictionaries for groups and warnings.
    """
    path = root / "docs" / "ignored_warnings.json"
    if not path.exists():
        return {"duplicates": [], "warnings": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("ignored_warnings.json must be a JSON object")
        # Return the full structure: duplicates for confirmed non-duplicates, warnings for ignored warnings
        return {
            "duplicates": data.get("duplicates", []),
            "warnings": data.get("warnings", []),
        }
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise ValueError(f"Failed to load ignored_warnings.json: {exc}")


def get_ignored_warning_ids(ignored_warnings: dict) -> set:
    """Extract set of ignored warning IDs from the configuration."""
    return {w["id"] for w in ignored_warnings.get("warnings", [])}


def load_ignored_ids(root: Path) -> set:
    """Return the set of ignored warning IDs from docs/ignored_warnings.json.

    A malformed file means nothing is ignored.
    """
    try:
        return get_ignored_warning_ids(load_ignored_warnings(root))
    except ValueError:
        return set()


def compute_warning_hash(warning_type: str, message: str) -> str:
    """Compute a stable hash for a warning to use as an ID.

    Args:
        warning_type: Type of warning (e.g., 'semantics', 'name', 'colors', 'numbers')
        message: The full warning message text

    Returns:
        SHA256 hash string for the warning
    """
    content = f"{warning_type}:{message}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def create_ignored_warning_entry(warning_hash: str, message: str, reason: str) -> dict:
    """Create an entry for the ignored warnings array."""
    return {
        "id": warning_hash,
        "message": message,
        "reason": reason,
    }


def check_ignored_warnings(root: Path, warnings: list, warning_type: str = "semantics") -> tuple[list, list]:
    """Filter out warnings that have been explicitly ignored.

    Args:
        root: Path to the catalog root
        warnings: List of warning tuples (message, hint) from validators
        warning_type: Type of warnings being filtered (e.g., 'semantics', 'name', 'colors')

    Returns:
        Tuple of (errors, warnings) where ignored warnings have been removed
    """
    ignored_ids = load_ignored_ids(root)

    # Filter warnings based on their hash
    active_warnings = []
    for warning in warnings:
        if isinstance(warning, tuple) and len(warning) >= 1:
            message = str(warning[0])
            warning_hash = compute_warning_hash(warning_type, message)
            if warning_hash not in ignored_ids:
                active_warnings.append(warning)

    return [], active_warnings


def add_ignored_warning(root: Path, warning_type: str, message: str, reason: str) -> str:
    """Add a warning to the ignore list.

    Args:
        root: Path to the catalog root
        warning_type: Type of warning being ignored
        message: The warning message to ignore
        reason: Explanation for why this warning is ignored

    Returns:
        The warning hash that was added
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    warning_hash = compute_warning_hash(warning_type, message)
    if "warnings" not in ignored:
        ignored["warnings"] = []
    ignored["warnings"].append(create_ignored_warning_entry(warning_hash, message, reason))

    # Write back with proper formatting
    path.write_text(
        json.dumps(ignored, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return warning_hash


def remove_ignored_warning(root: Path, warning_hash: str) -> bool:
    """Remove a warning from the ignore list.

    Args:
        root: Path to the catalog root
        warning_hash: The hash of the warning to remove

    Returns:
        True if the warning was removed, False if it wasn't in the list
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    if "warnings" not in ignored:
        return False

    for i, w in enumerate(ignored["warnings"]):
        if w.get("id") == warning_hash:
            del ignored["warnings"][i]
            path.write_text(
                json.dumps(ignored, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            return True
    return False


def list_ignored_warnings(root: Path) -> dict:
    """List all ignored warnings."""
    ignored = load_ignored_warnings(root)
    return {w["id"]: w for w in ignored.get("warnings", [])}
