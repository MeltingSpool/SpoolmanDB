"""Tool to manage ignored validator warnings."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lib.ignored_warnings import add_ignored_warning, list_ignored_warnings, remove_ignored_warning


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
        choices=["colors", "density", "entries", "gtin", "multicolor", "name"],
        help="Warning category, as shown in the validation output",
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
        "--file",
        required=True,
        help="File path where the warning occurs (e.g., filaments/brand.json)",
    )
    add_parser.add_argument(
        "--location",
        default="",
        help="Location within the file (e.g., filaments[0]); default is file-level",
    )

    # Remove command
    remove_parser = subparsers.add_parser("remove", help="Remove a warning from ignore list")
    remove_parser.add_argument("--root", type=Path, default=ROOT, help="Path to catalog root")
    remove_parser.add_argument(
        "--message",
        required=True,
        help="Warning message to remove (exact match)",
    )
    remove_parser.add_argument(
        "--file",
        required=True,
        help="File path where the warning occurs",
    )
    remove_parser.add_argument(
        "--location",
        default="",
        help="Location within the file; default is file-level",
    )

    args = parser.parse_args()

    if args.command == "list":
        root = args.root
        try:
            warnings = list_ignored_warnings(root)
        except ValueError as e:
            print(f"Error loading ignored warnings: {e}", file=sys.stderr)
            sys.exit(1)

        if not warnings:
            print("No ignored warnings.")
        else:
            print(f"Ignored warnings ({len(warnings)} total):")
            print()
            for key, warning in sorted(warnings.items()):
                print(f"  {key}")
                print(f"    Message: {warning['message']}")
                print(f"    File: {warning.get('file', 'unknown')}")
                if warning.get("location"):
                    print(f"    Location: {warning['location']}")
                print(f"    Reason: {warning['reason']}")
                print()

    elif args.command == "add":
        root = args.root
        try:
            add_ignored_warning(root, args.type, args.message, args.file, args.reason, args.location)
            print(f"Added ignored warning: {args.message}")
        except ValueError as e:
            print(f"Error adding ignored warning: {e}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "remove":
        root = args.root
        try:
            removed = remove_ignored_warning(root, args.message, args.file, args.location)
        except ValueError as e:
            print(f"Error loading ignored warnings: {e}", file=sys.stderr)
            sys.exit(1)

        if removed:
            print(f"Removed ignored warning: {args.message}")
        else:
            print(f"Warning not found: {args.message}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
