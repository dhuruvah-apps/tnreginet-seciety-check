from __future__ import annotations

import re
from html.parser import HTMLParser


class _TableParser(HTMLParser):
    """Strictly typed HTML table cell extractor."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] = []
        self._cell: list[str] = []
        self._in_cell: bool = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            text: str = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append(text)
            self._in_cell = False
        elif tag == "tr" and any(self._row):
            self.rows.append(self._row)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell.append(data)


def parse_society_reply(raw_html: str) -> str:
    """Parse matched society table rows from searchSocDetails HTML."""
    parser = _TableParser()
    parser.feed(raw_html)
    if not parser.rows:
        plain: str = re.sub(r"<[^>]+>", " ", raw_html)
        return re.sub(r"\s+", " ", plain).strip()[:500]

    formatted_rows: list[str] = [" | ".join(cell for cell in row if cell) for row in parser.rows]
    return " ; ".join(formatted_rows)
