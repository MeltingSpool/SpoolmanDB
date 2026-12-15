"""Validate the SpoolmanDB catalog.

The validator walks the source files one at a time. For each file it runs every
check that applies to that file — JSON schema, source-name, multi-color, color,
numeric and per-filament semantic checks — and reports the findings grouped
under the file before moving on to the next one. Checks that need more than one
file (duplicate GTIN, the duplicate-candidate review
guard) run once the files have been walked.

Output is rendered with colors, symbols and indentation, and a summary with the
total warning/error counts broken down by check type is printed at the end.

Structural constraints that the JSON schema already enforces (required fields,
types, the ``country_of_origin`` enum, …) are not re-checked here; the schema is
the single source of truth for those.
"""

import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import jsonschema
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
from scripts.lib.ignored_warnings import compute_warning_hash, load_ignored_ids  # noqa: E402

FORMAT_CHECKER = jsonschema.FormatChecker()


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

STYLE = {
    "error": "31",  # red
    "warn": "33",  # yellow
    "ok": "32",  # green
    "header": "36",  # cyan
    "bold": "1",
    "dim": "2",
}


def _colors_enabled() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


_COLORS = _colors_enabled()


def paint(text: str, *styles: str) -> str:
    """Wrap ``text`` in ANSI styles; a no-op when color is disabled."""
    if not _COLORS or not styles:
        return text
    codes = ";".join(STYLE[s] for s in styles)
    return f"\033[{codes}m{text}\033[0m"


# ---------------------------------------------------------------------------
# The low-level checks (unchanged behaviour; unit-tested directly)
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

    def __init__(self, ignored_ids: set | None = None):
        self.ignored_ids = set(ignored_ids or ())
        self.findings: list[Finding] = []
        self.ignored_count = 0

    def add(self, severity: str, category: str, file: str, message: str, location: str = "", hint: str | None = None):
        """Record a single finding built from its parts."""
        self.add_many([Finding(severity, category, file, message, location, hint)])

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
        if f.severity != "warning" or not self.ignored_ids:
            return False
        return compute_warning_hash(f.category, f.message) in self.ignored_ids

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
    return [
        Finding("error", "schema", file_display, error.message, _json_path(error.absolute_path)) for error in errors
    ]


def _render_finding(f: Finding) -> None:
    symbol, style = ("✗", "error") if f.severity == "error" else ("⚠", "warn")
    seg = [paint(f.category, style)]
    if f.location:
        seg.append(paint(f.location, "dim"))
    seg.append(f.message)
    print("    " + paint(symbol, style) + "  " + " · ".join(seg))
    if f.hint:
        print(paint(f"        ↳ {f.hint}", "dim"))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def _print_file_section(file: str, findings: list[Finding]) -> None:
    if not findings:
        print(paint("  ✓", "ok") + f" {file}")
        return
    has_error = any(f.severity == "error" for f in findings)
    mark = paint("✗", "error") if has_error else paint("⚠", "warn")
    n_err = sum(1 for f in findings if f.severity == "error")
    n_warn = len(findings) - n_err
    detail = f" ({_plural(n_err, 'error')}, {_plural(n_warn, 'warning')})"
    print("  " + mark + " " + paint(file, "header") + paint(detail, "dim"))
    for f in findings:
        _render_finding(f)


def _print_summary(report: Report) -> None:
    errors = report.errors
    warnings = report.warnings
    e_counts, w_counts = report.counts_by_type()

    print(paint("─" * 64, "dim"))
    summary = f"Result: {_plural(len(errors), 'error')}, {_plural(len(warnings), 'warning')}"
    if report.ignored_count:
        summary += f" ({_plural(report.ignored_count, 'warning')} ignored)"
    if errors:
        print(paint(summary, "error", "bold"))
    elif warnings:
        print(paint(summary, "warn", "bold"))
    else:
        print(paint(summary, "ok", "bold"))

    if e_counts or w_counts:
        print(f"  Category     {paint("Errors", "error")}   {paint("Warnings", "warn")}")
        for cat in sorted(e_counts.keys() | w_counts.keys()):
            print(f"  {cat:<12} {paint(f"{e_counts[cat]:<8}", "error")} {paint(w_counts[cat], "warn")}")


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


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
    valid_materials: set,
    valid_materials_lower: set,
) -> list[Finding]:
    """Run every per-file check against one source file and return its findings."""
    # 1. JSON schema (structure). If the structure is invalid the deeper
    #    field-level checks are unreliable, so stop here.
    schema_findings = _schema_findings(validator, data, file_display)
    if schema_findings:
        return schema_findings

    findings: list[Finding] = []
    manufacturer = data.get("manufacturer", "")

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
    for index, filament in enumerate(data.get("filaments", [])):
        loc = f"filaments[{index}]"

        for results in [
            check_filament_name(filament["name"], filament["material"], manufacturer, len(filament["colors"])),
            check_multicolor_name(filament),
            check_colors(filament),
            check_numbers(filament),
            check_filament_semantics(manufacturer, filament, valid_materials, valid_materials_lower),
        ]:
            for category, message, hint in results[0]:
                # Errors
                findings.append(Finding("error", category, file_display, message, loc, hint))
            for category, message, hint in results[1]:
                # Warnings
                findings.append(Finding("warning", category, file_display, message, loc, hint))

    return findings


def main():
    materials_schema_path = ROOT / "materials.schema.json"
    materials_data_path = ROOT / "materials.json"
    filaments_schema_path = ROOT / "filaments.schema.json"
    filaments_dir = ROOT / "filaments"

    report = Report(load_ignored_ids(ROOT))

    print(paint("Validating SpoolmanDB catalog", "bold"))
    print()

    # ---- materials.json -------------------------------------------------
    try:
        materials = load_json(materials_data_path)
    except Exception as e:
        kept = report.add_many([Finding("error", "schema", "materials.json", f"failed to parse JSON: {e}")])
        _print_file_section("materials.json", kept)
        _print_summary(report)
        sys.exit(1)

    materials_validator = _make_validator(load_json(materials_schema_path))
    materials_findings = _schema_findings(materials_validator, materials, "materials.json")
    materials_findings += [
        Finding("error", "semantics", "materials.json", err)
        for err in check_materials_fillers(materials, materials_data_path)
    ]
    _print_file_section("materials.json", report.add_many(materials_findings))
    print()

    # ---- filament source files ------------------------------------------
    fpaths = sorted(filaments_dir.glob("*.json"))
    validator = _make_validator(load_json(filaments_schema_path))
    valid_materials, valid_materials_lower = known_materials(materials)

    print(paint(f"Filaments ({len(fpaths)} files)", "bold"))
    loaded: dict[str, dict] = {}
    for fpath in fpaths:
        file_display = f"filaments/{fpath.name}"
        try:
            data = load_json(fpath)
        except Exception as e:
            kept = report.add_many([Finding("error", "schema", file_display, f"failed to parse JSON: {e}")])
            _print_file_section(file_display, kept)
            continue
        loaded[fpath.name] = data
        findings = _file_findings(fpath.name, data, file_display, validator, valid_materials, valid_materials_lower)
        _print_file_section(file_display, report.add_many(findings))
    print()

    # ---- cross-file checks ---------------------------------------------
    cross_warnings = check_duplicate_gtins(list(loaded.items()))
    dup_errors, dup_warnings = check_duplicate_candidates(ROOT, source_data=loaded)

    cross_file = "cross-file checks"
    cross_findings = [Finding("warning", "gtin", cross_file, warn) for warn in cross_warnings]
    cross_findings += [Finding("error", "duplicates", cross_file, err) for err in dup_errors]
    cross_findings += [Finding("warning", "duplicates", cross_file, warn) for warn in dup_warnings]
    kept = report.add_many(cross_findings)
    if kept:
        _print_file_section(cross_file, kept)
        print()

    # ---- compiled filaments.json ---------------------------------------
    compiled_data = ROOT / "filaments.json"
    compiled_schema = ROOT / "filaments.compiled.schema.json"
    if compiled_data.exists():
        compiled_display = "filaments.json (compiled)"
        try:
            compiled = load_json(compiled_data)
        except Exception as e:
            kept = report.add_many([Finding("error", "schema", compiled_display, f"failed to parse JSON: {e}")])
        else:
            compiled_validator = _make_validator(load_json(compiled_schema))
            kept = report.add_many(_schema_findings(compiled_validator, compiled, compiled_display))
        _print_file_section(compiled_display, kept)
        print()

    # ---- summary --------------------------------------------------------
    _print_summary(report)

    if report.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
