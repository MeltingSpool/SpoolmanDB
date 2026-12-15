"""Tool to manage ignored validator warnings."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lib.ignored_warnings import (
    add_ignored_warning,
    list_ignored_warnings,
    load_ignored_warnings,
    remove_ignored_warning,
)


def main():
    parser = argparse.ArgumentParser(description="Manage ignored validator warnings")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # List command
    list_parser = subparsers.add_parser("list", help="List all ignored warnings")
    list_parser.add_argument("--root", type=Path, default=ROOT, help="Path to catalog root")

    # Add command
    add_parser = subparsers.add_parser("add", help="Add a warning to ignore list")
    add_parser.add_argument("--root", type=Path, default=ROOT, help="Path to catalog root")
    add_parser.add_argument(
        "--type",
        required=True,
        choices=["semantics", "name", "multicolor", "colors", "numbers"],
        help="Warning type",
    )
    add_parser.add_argument(
        "--message",
        required=True,
        help="Warning message to ignore (exact match)",
    )
    add_parser.add_argument(
        "--reason",
        required=True,
        help="Reason for ignoring this warning",
    )
    add_parser.add_argument(
        "--source",
        required=True,
        help="Source reference (URL or commit SHA) documenting the decision",
    )

    # Remove command
    remove_parser = subparsers.add_parser("remove", help="Remove a warning from ignore list")
    remove_parser.add_argument("--root", type=Path, default=ROOT, help="Path to catalog root")
    remove_parser.add_argument(
        "--hash",
        required=True,
        help="Warning hash to remove",
    )

    args = parser.parse_args()

    if args.command == "list":
        root = args.root
        try:
            ignored = load_ignored_warnings(root)
        except ValueError as e:
            print(f"Error loading ignored warnings: {e}", file=sys.stderr)
            sys.exit(1)

        warnings = ignored.get("warnings", [])
        if not warnings:
            print("No ignored warnings.")
        else:
            print(f"Ignored warnings ({len(warnings)} total):")
            print()
            for warning in sorted(warnings, key=lambda w: w.get("id", "")):
                wh = warning.get("id", "")
                print(f"  {wh}")
                print(f"    Message: {warning['message']}")
                print(f"    Reason: {warning['reason']}")
                print(f"    Source: {warning['source']}")
                print()

    elif args.command == "add":
        root = args.root
        try:
            wh = add_ignored_warning(root, args.type, args.message, args.reason, args.source)
            print(f"Added ignored warning: {wh}")
        except ValueError as e:
            print(f"Error adding ignored warning: {e}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "remove":
        root = args.root
        try:
            ignored = load_ignored_warnings(root)
        except ValueError as e:
            print(f"Error loading ignored warnings: {e}", file=sys.stderr)
            sys.exit(1)

        if remove_ignored_warning(root, args.hash):
            print(f"Removed ignored warning: {args.hash}")
        else:
            print(f"Warning hash not found: {args.hash}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
