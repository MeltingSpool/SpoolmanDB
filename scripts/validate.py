"""Validate the SpoolmanDB catalog.

The validator walks the source files one at a time. For each file it runs every
check that applies to that file — JSON schema, source-name, multi-color, color,
numeric and per-filament semantic checks — and reports the findings grouped
under the file before moving on to the next one. Checks that need more than one
file (duplicate GTIN, the duplicate-candidate review
guard) run once the files have been walked.

Pass one or more source file names (``1233d.json`` or ``filaments/1233d.json``) to
validate only those files. In that mode ``materials.json`` is read for its material
list but not checked, and the cross-file checks run against the selected files
alone.

Output is rendered with colors, symbols and indentation, and a summary with the
total warning/error counts broken down by check type is printed at the end.

Structural constraints that the JSON schema already enforces (required fields,
types, the ``country_of_origin`` enum, …) are not re-checked here; the schema is
the single source of truth for those.

The compiled catalog (filaments.json) is generated from the source files, so
its schema check lives in tests/test_compile.py instead: a compiled file can
only disagree with the compiled schema when the compile script is wrong.
"""

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import colorama
import jsonschema
from colorama import Fore, Style
from unidecode import unidecode

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lib.data_semantics import (  # noqa: E402
    check_filament_name,
    check_multicolor_name,
    check_colors,
    check_numbers,
    check_duplicate_gtins,
    check_filament_semantics,
    check_materials_fillers,
    known_materials,
)
from scripts.lib.duplicate_guard import check_duplicate_candidates  # noqa: E402
from scripts.lib.ignored_warnings import is_warning_ignored, load_ignored_warnings  # noqa: E402
from scripts.lib.schema_messages import plural, schema_error_parts  # noqa: E402

FORMAT_CHECKER = jsonschema.FormatChecker()


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

STYLES = {
    "error": Fore.RED,
    "warn": Fore.YELLOW,
    "ok": Fore.GREEN,
    "header": Fore.CYAN,
    "bold": Style.BRIGHT,
    "dim": Style.DIM,
}


def paint(text: str, *styles: str) -> str:
    """Wrap ``text`` in the given styles."""
    return "".join(STYLES[style] for style in styles) + text + Style.RESET_ALL


# ---------------------------------------------------------------------------
# Format checkers
# ---------------------------------------------------------------------------


@FORMAT_CHECKER.checks("uri")
def _check_uri(val):
    if not isinstance(val, str):
        return True
    try:
        parsed = urlparse(val)
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc and parsed.hostname)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Findings and reporting
# ---------------------------------------------------------------------------


@dataclass
class Finding:
    severity: str  # "error" | "warning"
    category: str  # "schema", "semantics", "name", "multicolor", "colors", "density",
    # "temp", "entries", "material", "gtin", "duplicates"
    file: str
    message: str
    location: str = ""  # e.g. "filaments[2]" or a JSON path; "" for file-level
    hint: str | None = None


class Report:
    """Collects findings, filters ignored warnings, and provides counts."""

    def __init__(self, ignored_warnings: list | None = None):
        self.ignored_warnings_list = ignored_warnings or []
        self.findings: list[Finding] = []
        self.ignored_count = 0

    def add_many(self, findings: list[Finding]) -> list[Finding]:
        """Record pre-built findings; returns the ones that were not ignored."""
        kept: list[Finding] = []
        for f in findings:
            if self._is_ignored(f):
                self.ignored_count += 1
            else:
                self.findings.append(f)
                kept.append(f)
        return kept

    def _is_ignored(self, f: Finding) -> bool:
        if f.severity != "warning":
            return False
        return is_warning_ignored(f.category, f.message, f.file, f.location, self.ignored_warnings_list)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    def counts_by_type(self) -> tuple[Counter, Counter]:
        return (
            Counter(f.category for f in self.errors),
            Counter(f.category for f in self.warnings),
        )


def _json_path(path) -> str:
    """Render a jsonschema ``absolute_path`` deque as a short JSON pointer."""
    if not path:
        return ""
    out = "$"
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def _schema_findings(validator: jsonschema.Draft202012Validator, data, file_display: str) -> list[Finding]:
    """Schema errors for one document, sorted by JSON path."""
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    # A bad URL trips both the pattern and the uri format check; the pattern
    # message says what is wrong, so the format one is dropped in that case.
    patterned = {tuple(e.absolute_path) for e in errors if e.validator == "pattern"}
    findings = []
    for error in errors:
        if error.validator == "format" and tuple(error.absolute_path) in patterned:
            continue
        message, hint = schema_error_parts(error)
        findings.append(Finding("error", "schema", file_display, message, _json_path(error.absolute_path), hint))
    return findings


def _render_finding(f: Finding) -> None:
    symbol, style = ("✗", "error") if f.severity == "error" else ("⚠", "warn")
    seg = [paint(f.category, style)]
    if f.location:
        seg.append(paint(f.location, "dim"))
    seg.append(f.message)
    print("    " + paint(symbol, style) + "  " + " · ".join(seg))
    if f.hint:
        print(paint(f"        ↳ {f.hint}", "dim"))


def _print_file_section(file: str, findings: list[Finding]) -> None:
    if not findings:
        print(paint("  ✓", "ok") + f" {file}")
        return
    has_error = any(f.severity == "error" for f in findings)
    mark = paint("✗", "error") if has_error else paint("⚠", "warn")
    n_err = sum(1 for f in findings if f.severity == "error")
    n_warn = len(findings) - n_err
    detail = f" ({plural(n_err, 'error')}, {plural(n_warn, 'warning')})"
    print("  " + mark + " " + paint(file, "header") + paint(detail, "dim"))
    for f in findings:
        _render_finding(f)


def _print_summary(report: Report) -> None:
    errors = report.errors
    warnings = report.warnings
    e_counts, w_counts = report.counts_by_type()

    print(paint("─" * 64, "dim"))
    summary = f"Result: {plural(len(errors), 'error')}, {plural(len(warnings), 'warning')}"
    if report.ignored_count:
        summary += f" ({plural(report.ignored_count, 'warning')} ignored)"
    if errors:
        print(paint(summary, "error", "bold"))
    elif warnings:
        print(paint(summary, "warn", "bold"))
    else:
        print(paint(summary, "ok", "bold"))

    if e_counts or w_counts:
        print(f"  Category     {paint("Errors", "error")}   {paint("Warnings", "warn")}")
        for cat in sorted(e_counts.keys() | w_counts.keys()):
            print(f"  {cat:<12} {paint(f"{e_counts[cat]:<8}", "error")} {paint(str(w_counts[cat]), "warn")}")


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _load_json_or_report(path: Path, file_display: str, report: Report) -> dict | None:
    """Load a JSON file; on failure record and print the parse error, returning None."""
    try:
        return load_json(path)
    except Exception as e:
        _print_file_section(
            file_display,
            report.add_many([Finding("error", "schema", file_display, f"failed to parse JSON: {e}")]),
        )
        return None


def _make_validator(schema: dict) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(schema, format_checker=FORMAT_CHECKER)


# ---------------------------------------------------------------------------
# Per-file processing
# ---------------------------------------------------------------------------


def _file_findings(
    fname: str,
    data: dict,
    file_display: str,
    validator: jsonschema.Draft202012Validator,
    valid_materials: set[str],
) -> list[Finding]:
    """Run every per-file check against one source file and return its findings."""
    # 1. JSON schema (structure). If the structure is invalid the deeper
    #    field-level checks are unreliable, so stop here.
    schema_findings = _schema_findings(validator, data, file_display)
    if schema_findings:
        return schema_findings

    findings: list[Finding] = []
    manufacturer = data["manufacturer"]

    # 2. Filename should match the manufacturer (transliterated stem).
    expected_stem = re.sub(r"[^a-z0-9]", "", unidecode((manufacturer or "").lower()))
    if expected_stem and fname.removesuffix(".json").lower() != expected_stem:
        findings.append(
            Finding(
                "warning",
                "name",
                file_display,
                f"filename does not match manufacturer {manufacturer!r}",
                "filename",
                f"consider {expected_stem}.json",
            )
        )

    # 3. Per-filament checks.
    for index, filament in enumerate(data["filaments"]):
        loc = f"filaments[{index}]"

        for results in [
            check_filament_name(filament["name"], filament["material"], manufacturer, len(filament["colors"])),
            check_multicolor_name(filament),
            check_colors(filament),
            check_numbers(filament),
            check_filament_semantics(manufacturer, filament, valid_materials),
        ]:
            for category, message, hint in results[0]:
                # Errors
                findings.append(Finding("error", category, file_display, message, loc, hint))
            for category, message, hint in results[1]:
                # Warnings
                findings.append(Finding("warning", category, file_display, message, loc, hint))

    return findings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate the SpoolmanDB catalog, or a single filament source file.")
    parser.add_argument(
        "files",
        nargs="*",
        metavar="FILE",
        help="filament source file(s) to validate, e.g. 1233d.json or filaments/1233d.json; "
        "default: every file in filaments/",
    )
    return parser.parse_args(argv)


def resolve_fpaths(names: list[str], filaments_dir: Path) -> list[Path]:
    """Resolve CLI file names to existing paths under ``filaments_dir``.

    A bare name (``1233d.json``) and a path pointing into the directory
    (``filaments/1233d.json``) both work. Exits with an error if a name does not
    match an existing file.
    """
    fpaths: list[Path] = []
    seen: set[Path] = set()
    missing: list[str] = []
    for name in names:
        path = filaments_dir / Path(name).name
        if not path.is_file():
            missing.append(name)
            continue
        if path not in seen:
            seen.add(path)
            fpaths.append(path)
    if missing:
        print(
            paint(f"error: no such filament file(s) in {filaments_dir.name}/: {', '.join(missing)}", "error", "bold"),
            file=sys.stderr,
        )
        raise SystemExit(1)
    return fpaths


def main():
    # Enable ANSI handling on legacy Windows consoles; a no-op elsewhere.
    colorama.just_fix_windows_console()

    args = parse_args()

    materials_schema_path = ROOT / "materials.schema.json"
    materials_data_path = ROOT / "materials.json"
    filaments_schema_path = ROOT / "filaments.schema.json"
    filaments_dir = ROOT / "filaments"

    report = Report(load_ignored_warnings(ROOT)["warnings"])
    selected = resolve_fpaths(args.files, filaments_dir) if args.files else None

    print(paint("Validating SpoolmanDB catalog", "bold"))
    print()

    # ---- materials.json -------------------------------------------------
    # In selected-file mode materials.json is only read to supply the known
    # material list; it is not validated itself.
    materials = _load_json_or_report(materials_data_path, "materials.json", report)
    if materials is None:
        _print_summary(report)
        sys.exit(1)

    if selected is None:
        materials_validator = _make_validator(load_json(materials_schema_path))
        materials_findings = _schema_findings(materials_validator, materials, "materials.json")
        materials_findings += [
            Finding("error", "semantics", "materials.json", err)
            for err in check_materials_fillers(materials, materials_data_path)
        ]
        _print_file_section("materials.json", report.add_many(materials_findings))
        print()

    # ---- filament source files ------------------------------------------
    fpaths = selected if selected is not None else sorted(filaments_dir.glob("*.json"))
    validator = _make_validator(load_json(filaments_schema_path))
    valid_materials = known_materials(materials)

    print(paint(f"Filaments ({plural(len(fpaths), 'file')})", "bold"))
    if selected is not None:
        print(paint("  selected files only; cross-file checks are scoped to them", "dim"))
    loaded: dict[str, dict] = {}
    for fpath in fpaths:
        file_display = f"filaments/{fpath.name}"
        data = _load_json_or_report(fpath, file_display, report)
        if data is None:
            continue
        findings = _file_findings(fpath.name, data, file_display, validator, valid_materials)
        _print_file_section(file_display, report.add_many(findings))
        # Cross-file checks only see files whose structure validated; a
        # structurally broken file already reported its schema errors.
        if not any(f.category == "schema" for f in findings):
            loaded[fpath.name] = data
    print()

    # ---- cross-file checks ---------------------------------------------
    cross_warnings = check_duplicate_gtins(list(loaded.items()))
    dup_errors = check_duplicate_candidates(ROOT, source_data=loaded)

    cross_file = "cross-file checks"
    cross_findings = [Finding("warning", "gtin", cross_file, warn) for warn in cross_warnings]
    cross_findings += [Finding("error", "duplicates", cross_file, err) for err in dup_errors]
    kept = report.add_many(cross_findings)
    if kept:
        _print_file_section(cross_file, kept)
        print()

    # ---- summary --------------------------------------------------------
    _print_summary(report)

    if report.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
