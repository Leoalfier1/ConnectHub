"""Deprecated publication helper.

Publication now happens through POST /api/admin/repository/publish on the
Knowledge Base screen. This script no longer changes database rows.
"""

import argparse
import sys
from uuid import UUID


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deprecated ConnectHub publication helper.")
    parser.add_argument("--id", help="Document UUID")
    parser.add_argument("--replace", action="store_true", help="Deprecated and ignored.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.id:
        try:
            UUID(args.id)
        except (ValueError, TypeError, AttributeError):
            print("The document ID must be a valid UUID.", file=sys.stderr)
            return 2
    print(
        "publish_document.py is no longer supported. Use the admin Knowledge Base "
        "screen to review and confirm publication.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
