from __future__ import annotations

import csv
from pathlib import Path


def get_search_summary(
    names: list[str],
    no_reply_status: str,
    csv_path: Path,
) -> list[str]:
    """Return a registration conclusion for each configured society name."""
    if not csv_path.is_file():
        return [f"No search results available for '{name}'." for name in names]

    statuses: dict[str, list[str]] = {name: [] for name in names}
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name: str | None = row.get("name")
            status: str | None = row.get("status")
            if name in statuses and status:
                statuses[name].append(status)

    summaries: list[str] = []
    for name in names:
        name_statuses: list[str] = statuses[name]
        match_count: int = name_statuses.count("MATCH FOUND")
        no_reply_count: int = name_statuses.count(no_reply_status)
        no_records_count: int = name_statuses.count("NO RECORDS FOUND")

        if match_count:
            summaries.append(
                f"'{name}' was found in {match_count} search"
                f"{'es' if match_count != 1 else ''}."
            )
        elif no_reply_count:
            summaries.append(
                f"Could not determine whether '{name}' is available: "
                f"{no_reply_count} search{'es' if no_reply_count != 1 else ''} "
                f"returned {no_reply_status}."
            )
        elif no_records_count:
            summaries.append(
                f"'{name}' was not found in any completed search and can be used for registration."
            )
        else:
            summaries.append(f"No completed search results available for '{name}'.")

    return summaries


def _markdown_cell(value: str) -> str:
    """Escape a CSV field for a Markdown table cell."""
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def write_search_report(
    csv_path: Path,
    report_path: Path,
    names: list[str],
    no_reply_status: str,
) -> Path:
    """Write every CSV search result to a Markdown report."""
    lines: list[str] = [
        "# TNREGINET Society Search Report",
        "",
        "## Search results",
        "",
    ]

    if not csv_path.is_file():
        lines.append("No search results are available.")
    else:
        with csv_path.open(newline="", encoding="utf-8-sig") as f:
            rows: list[dict[str, str | None]] = list(csv.DictReader(f))

        if not rows:
            lines.append("No search results are available.")
        else:
            lines.extend(
                [
                    "| Zone | District | Name | Status | Details | Evidence |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for row in rows:
                zone: str = row.get("zone") or ""
                district: str = row.get("district") or ""
                name: str = row.get("name") or ""
                status: str = row.get("status") or ""
                details: str = row.get("details") or ""
                evidence: str = row.get("evidence_file") or ""
                evidence_links: str = (
                    f"[HTML](shots/{evidence}.html) / [PNG](shots/{evidence}.png)"
                    if evidence
                    else ""
                )
                lines.append(
                    "| "
                    + " | ".join(
                        [
                            _markdown_cell(zone),
                            _markdown_cell(district),
                            _markdown_cell(name),
                            _markdown_cell(status),
                            _markdown_cell(details),
                            evidence_links,
                        ]
                    )
                    + " |"
                )

    lines.extend(["", "## Registration conclusion", ""])
    lines.extend(
        f"- {summary}"
        for summary in get_search_summary(names, no_reply_status, csv_path)
    )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path
