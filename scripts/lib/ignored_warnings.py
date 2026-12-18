"""Mechanism to ignore specific validator warnings."""

import json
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
    except (ValueError, OSError) as exc:
        raise ValueError(f"Failed to load ignored_warnings.json: {exc}")


def load_ignored_ids(root: Path) -> set:
    """Return the set of ignored warning IDs from docs/ignored_warnings.json.

    A malformed file means nothing is ignored.
    """
    try:
        return {w["id"] for w in load_ignored_warnings(root)["warnings"]}
    except ValueError:
        return set()


def warning_key(warning_type: str, message: str) -> str:
    """Compute a stable key for a warning to use as an ID.

    Args:
        warning_type: The warning's category (e.g., 'name', 'colors', 'gtin')
        message: The full warning message text

    Returns:
        Key string for the warning
    """
    return f"{warning_type}:{message}"


def add_ignored_warning(root: Path, warning_type: str, message: str, reason: str) -> str:
    """Add a warning to the ignore list.

    Args:
        root: Path to the catalog root
        warning_type: Type of warning being ignored
        message: The warning message to ignore
        reason: Explanation for why this warning is ignored

    Returns:
        The warning key that was added
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    key = warning_key(warning_type, message)
    ignored["warnings"].append({"id": key, "message": message, "reason": reason})

    # Write back with proper formatting
    path.write_text(
        json.dumps(ignored, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return key


def remove_ignored_warning(root: Path, warning_key: str) -> bool:
    """Remove a warning from the ignore list.

    Args:
        root: Path to the catalog root
        warning_key: The key of the warning to remove

    Returns:
        True if the warning was removed, False if it wasn't in the list
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    for i, w in enumerate(ignored["warnings"]):
        if w.get("id") == warning_key:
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
    return {w["id"]: w for w in ignored["warnings"]}
