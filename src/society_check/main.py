"""Check society names across all Zones/Districts on tnreginet.gov.in.

Fully automated including CAPTCHA solving via SimpleCaptchaHelper
and automatic HTML table extraction for matched records.
"""

from __future__ import annotations

import csv
import logging
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Final, NamedTuple

from playwright.sync_api import Browser
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Playwright, Response, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from society_check.captcha_helper import SimpleCaptchaHelper

HOME: Final[str] = (
    "https://tnreginet.gov.in/portal"
    "/webHP?requestType=ApplicationRH"
    "&actionVal=homePage&screenId=114&UserLocaleID=en"
)
SEARCH_ACTION: Final[str] = (
    "webHP?requestType=ApplicationRH"
    "&actionVal=searchSociety&screenId=1130010&auditUSFlag=true"
)

NAMES: Final[list[str]] = [
    "ஏழட்டி மக்கள் முன்னேற்ற சங்கம்",
    "YEZHATTI PEOPLES PROGRESSIVE ASSOCIATION",  # the portal rejects apostrophes
]

OUT: Final[Path] = Path.cwd()
SHOTS: Final[Path] = OUT / "shots"
RESULTS_CSV: Final[Path] = OUT / "tnreginet_results.csv"
MAX_CAPTCHA_ATTEMPTS: Final[int] = 3
NO_REPLY: Final[str] = "NO REPLY - search again"
CHROME_CDP_URL: Final[str] = os.environ.get("CHROME_CDP_URL", "http://localhost:9222")
PAGE_TIMEOUT_MS: Final[int] = 120_000


class Option(NamedTuple):
    value: str
    label: str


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
    """Parses matched society table rows from searchSocDetails HTML."""
    parser = _TableParser()
    parser.feed(raw_html)
    if not parser.rows:
        plain: str = re.sub(r"<[^>]+>", " ", raw_html)
        return re.sub(r"\s+", " ", plain).strip()[:500]

    formatted_rows: list[str] = [" | ".join(cell for cell in row if cell) for row in parser.rows]
    return " ; ".join(formatted_rows)


def close_popups(page: Page) -> None:
    """Dismiss the MobileAppModal dialog shown on the home page."""
    page.wait_for_timeout(1500)
    page.keyboard.press("Escape")
    page.evaluate(
        """() => {
            const m = document.getElementById('MobileAppModal');
            if (m) { m.classList.remove('show'); m.style.display = 'none'; }
            document.querySelectorAll('.modal-backdrop').forEach(e => e.remove());
            document.body.classList.remove('modal-open');
        }"""
    )


def open_search_page(page: Page) -> None:
    page.goto(HOME)
    close_popups(page)
    page.evaluate("action => menuAct(action)", SEARCH_ACTION)
    page.wait_for_selector("#zone")
    page.wait_for_load_state("load")


def get_options(page: Page, selector: str) -> list[Option]:
    result: list[Option] = []
    for opt in page.locator(f"{selector} option").all():
        value: str | None = opt.get_attribute("value")
        if value is not None and value != "" and value != "-1":
            result.append(Option(value=value, label=opt.inner_text().strip()))
    return result


def pick_zone(page: Page, zone_value: str) -> None:
    page.evaluate("() => { document.querySelector('#district').length = 1; }")
    page.select_option("#zone", zone_value)
    page.wait_for_function(
        "() => document.querySelectorAll('#district option').length > 1",
        timeout=15000,
    )


def safe(s: str) -> str:
    return re.sub(r"[^\w]+", "_", s)[:40]


def fill_name(page: Page, name: str) -> None:
    page.fill("#nameOfSociety", name)
    page.locator("#txt_Captcha").focus()
    if page.input_value("#nameOfSociety") != name:
        raise ValueError(f"The portal rejected the society name: {name!r}")


def solve_captcha(page: Page, helper: SimpleCaptchaHelper, label: str) -> bool:
    """Automatically solve the CAPTCHA using Gemini Vision."""
    print(f"{label}: solving CAPTCHA...")
    solved: bool = helper.solve_tnreginet_captcha(
        page=page,
        max_attempts=MAX_CAPTCHA_ATTEMPTS,
    )
    if not solved:
        print(f"   {MAX_CAPTCHA_ATTEMPTS} failed CAPTCHA attempts. Reloading the form.")
    return solved


def prepare_form(
    page: Page,
    helper: SimpleCaptchaHelper,
    zone: Option,
    district: Option,
    name: str,
    label: str,
) -> None:
    """Fill the form and get an accepted CAPTCHA, reloading the form if needed."""
    while True:
        pick_zone(page, zone.value)
        page.select_option("#district", district.value)
        fill_name(page, name)
        if solve_captcha(page, helper, label):
            return
        open_search_page(page)


def load_done() -> set[tuple[str, str, str]]:
    """Return (zone, district, name) rows from an earlier run that got a real answer."""
    if not RESULTS_CSV.exists():
        return set()
    with RESULTS_CSV.open(newline="", encoding="utf-8-sig") as f:
        done: set[tuple[str, str, str]] = set()
        for row in csv.DictReader(f):
            zone: str | None = row.get("zone")
            district: str | None = row.get("district")
            name: str | None = row.get("name")
            status: str | None = row.get("status")
            if zone and district and name and status != NO_REPLY:
                done.add((zone, district, name))
        return done


def _is_search_response(response: Response) -> bool:
    return "searchSocDetails" in response.url


def search(page: Page, reply_file: Path) -> tuple[str, str]:
    """Click Search, save the raw reply, and return (status, parsed_details)."""
    try:
        with page.expect_response(_is_search_response, timeout=60000) as reply:
            page.click("#btnSearch")
        raw_html: str = reply.value.text()
        reply_file.write_text(raw_html, encoding="utf-8")
    except PlaywrightTimeoutError:
        return NO_REPLY, ""

    page.wait_for_timeout(3000)
    body_text: str = page.locator("body").inner_text()
    if re.search(r"no\s+records?\s+found", body_text, re.I):
        return "NO RECORDS FOUND", ""

    details: str = parse_society_reply(raw_html)
    return "MATCH FOUND", details


def run(page: Page, helper: SimpleCaptchaHelper) -> None:
    open_search_page(page)

    done: set[tuple[str, str, str]] = load_done()
    new_file: bool = not RESULTS_CSV.exists() or RESULTS_CSV.stat().st_size == 0
    if done:
        print(f"Resuming: {len(done)} combinations already in {RESULTS_CSV.name}.")

    with RESULTS_CSV.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["zone", "district", "name", "status", "details", "evidence_file"])

        for zone in get_options(page, "#zone"):
            pick_zone(page, zone.value)
            for district in get_options(page, "#district"):
                for idx, name in enumerate(NAMES):
                    if (zone.label, district.label, name) in done:
                        continue
                    prepare_form(
                        page=page,
                        helper=helper,
                        zone=zone,
                        district=district,
                        name=name,
                        label=f"[{zone.label} / {district.label}] '{name}'",
                    )
                    stem: str = f"{safe(zone.label)}_{safe(district.label)}_{idx}"
                    status, details = search(page, SHOTS / f"{stem}.html")
                    writer.writerow([zone.label, district.label, name, status, details, stem])
                    f.flush()
                    page.screenshot(path=str(SHOTS / f"{stem}.png"), full_page=True)
                    print("   ->", status, f"({details})" if details else "")
                    open_search_page(page)


def open_browser(p: Playwright) -> tuple[Browser, Page]:
    """Attach to an already running Chrome, or fall back to launching the installed Chrome."""
    try:
        browser = p.chromium.connect_over_cdp(CHROME_CDP_URL)
    except PlaywrightError:
        print(f"No Chrome listening on {CHROME_CDP_URL}. Launching the installed Chrome instead.")
        browser = p.chromium.launch(channel="chrome", headless=False)
        page = browser.new_page()
    else:
        print(f"Attached to the running Chrome at {CHROME_CDP_URL}.")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
    # The portal's pages and menu requests sometimes take over 30 s to respond.
    page.set_default_timeout(PAGE_TIMEOUT_MS)
    return browser, page


def main() -> None:
    SHOTS.mkdir(exist_ok=True)

    try:
        helper = SimpleCaptchaHelper()
    except OSError as err:
        print(f"Configuration error: {err}")
        return

    with sync_playwright() as p:
        browser, page = open_browser(p)
        try:
            run(page, helper)
        except KeyboardInterrupt:
            print("\nStopped by user. Run again to resume from where you left off.")
            logging.getLogger("asyncio").setLevel(logging.CRITICAL)
        except PlaywrightError as e:
            if "closed" not in str(e).lower():
                raise
            print("\nBrowser was closed. Run again to resume from where you left off.")
        finally:
            try:
                browser.close()
            except (PlaywrightError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    main()
