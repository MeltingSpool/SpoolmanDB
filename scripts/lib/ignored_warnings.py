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


def load_ignored_warnings_list(root: Path) -> list:
    """Return the list of ignored warnings from docs/ignored_warnings.json.

    A malformed file means nothing is ignored.
    """
    try:
        return load_ignored_warnings(root)["warnings"]
    except ValueError:
        return []


def add_ignored_warning(
    root: Path, warning_type: str, message: str, file: str, reason: str, location: str = ""
) -> None:
    """Add a warning to the ignore list.

    Args:
        root: Path to the catalog root
        warning_type: Type of warning being ignored
        message: The warning message to ignore
        file: The file path where the warning occurred
        reason: Explanation for why this warning is ignored
        location: The location within the file; "" for file-level
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    # Check if this warning is already ignored (match by message, file, location)
    for w in ignored["warnings"]:
        if w.get("message") == message and w.get("file") == file and w.get("location") == location:
            return  # Already ignored

    ignored["warnings"].append({"message": message, "reason": reason, "file": file, "location": location})

    # Write back with proper formatting
    path.write_text(
        json.dumps(ignored, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def remove_ignored_warning(root: Path, message: str, file: str, location: str = "") -> bool:
    """Remove a warning from the ignore list.

    Args:
        root: Path to the catalog root
        message: The warning message
        file: The file path where the warning occurred
        location: The location within the file; "" for file-level

    Returns:
        True if the warning was removed, False if it wasn't in the list
    """
    path = root / "docs" / "ignored_warnings.json"
    ignored = load_ignored_warnings(root)

    for i, w in enumerate(ignored["warnings"]):
        if w.get("message") == message and w.get("file") == file and w.get("location") == location:
            del ignored["warnings"][i]
            path.write_text(
                json.dumps(ignored, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            return True
    return False


def list_ignored_warnings(root: Path) -> dict:
    """List all ignored warnings keyed by their location info."""
    ignored = load_ignored_warnings(root)
    result = {}
    for w in ignored["warnings"]:
        msg = w.get("message")
        file_path = w.get("file")
        location = w.get("location")
        if location:
            key = f"{msg} @ {file_path}[{location}]"
        else:
            key = f"{msg} @ {file_path}"
        result[key] = w
    return result


def is_warning_ignored(
    warning_type: str, message: str, file: str, location: str = "", ignored_warnings: list | None = None
) -> bool:
    """Check if a warning is in the ignore list.

    Args:
        warning_type: The warning's category
        message: The warning message
        file: The file path where the warning occurred
        location: The location within the file; "" for file-level
        ignored_warnings: Optional pre-loaded list of ignored warnings

    Returns:
        True if the warning would be ignored
    """
    if ignored_warnings is None:
        ignored_warnings = load_ignored_warnings_list(Path.cwd())

    for w in ignored_warnings:
        if w.get("message") == message and w.get("file") == file and w.get("location") == location:
            return True
    return False
