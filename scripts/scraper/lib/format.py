"""Formatting helpers for files the scraper writes.

The catalog is formatted with Prettier, so anything the scraper saves is run
through it here rather than being committed unformatted. ``make format`` does
the same thing for the whole tree; this keeps a scraper's own output readable
when it is run on its own.
"""

import subprocess
from collections.abc import Sequence
from pathlib import Path

PRETTIER = ("npx", "--yes", "prettier@3.10.2")


def run_prettier(paths: str | Path | Sequence[str] | Sequence[Path]) -> None:
    """Format the given files with Prettier.

    Args:
        paths: One file, or several. A path that does not exist is skipped, so
            a caller can pass a list it is not sure was written.
    """
    # A bare str or Path is one file, not a sequence of them: iterating a str
    # would yield its characters, so it is wrapped before anything else runs.
    if isinstance(paths, (str, Path)):
        paths = [paths]

    existing = [str(path) for path in paths if Path(path).exists()]
    if not existing:
        return

    subprocess.run([*PRETTIER, "--write", *existing], check=True, capture_output=True, text=True)
