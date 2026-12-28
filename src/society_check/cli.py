from __future__ import annotations

import argparse


def parse_args(argv: list[str] | None, default_name: str) -> str:
    parser = argparse.ArgumentParser(
        description="Search for a society name across TNREGINET zones and districts."
    )
    parser.add_argument(
        "name",
        nargs="?",
        default=default_name,
        help="Society name to search (default: the configured Tamil name)",
    )
    args = parser.parse_args(argv)
    name: str = args.name
    name = name.strip()
    if not name:
        parser.error("society name cannot be empty")
    return name
