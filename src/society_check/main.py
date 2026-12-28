"""Check society names across all Zones/Districts on tnreginet.gov.in.

Fully automated including CAPTCHA solving via SimpleCaptchaHelper
and automatic HTML table extraction for matched records.
"""

from __future__ import annotations

import csv
import logging
import multiprocessing
import re
from pathlib import Path
from typing import Final, NamedTuple

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Response, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from society_check.browser import open_browser
from society_check.captcha_helper import SimpleCaptchaHelper
from society_check.cli import parse_args as parse_cli_args
from society_check.html_parser import parse_society_reply
from society_check.report import get_search_summary, write_search_report

HOME: Final[str] = (
    "https://tnreginet.gov.in/portal"
    "/webHP?requestType=ApplicationRH"
    "&actionVal=homePage&screenId=114&UserLocaleID=en"
)
SEARCH_ACTION: Final[str] = (
    "webHP?requestType=ApplicationRH"
    "&actionVal=searchSociety&screenId=1130010&auditUSFlag=true&UserLocaleID=en"
)

NAMES: Final[list[str]] = [
    "ஏழட்டி மக்கள் முன்னேற்ற சங்கம்",
]

OUT: Final[Path] = Path.cwd()
SHOTS: Final[Path] = OUT / "shots"
RESULTS_CSV: Final[Path] = OUT / "tnreginet_results.csv"
SEARCH_REPORT: Final[Path] = OUT / "tnreginet_search_report.md"
MAX_CAPTCHA_ATTEMPTS: Final[int] = 3
NO_REPLY: Final[str] = "NO REPLY - search again"
MAX_BROWSER_RESTARTS: Final[int] = 2


class Option(NamedTuple):
    value: str
    label: str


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
    page.wait_for_function("() => typeof menuAct === 'function'")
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


def run(page: Page, helper: SimpleCaptchaHelper, names: list[str]) -> None:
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
                for idx, name in enumerate(names):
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


def parse_args(argv: list[str] | None = None) -> str:
    return parse_cli_args(argv, NAMES[0])


def main(argv: list[str] | None = None) -> None:
    name: str = parse_args(argv)
    names: list[str] = [name]

    try:
        SHOTS.mkdir(exist_ok=True)

        try:
            helper = SimpleCaptchaHelper()
        except OSError as err:
            print(f"Configuration error: {err}")
            return

        with sync_playwright() as p:
            restart_count: int = 0
            while True:
                try:
                    browser, page = open_browser(p)
                except OSError as err:
                    print(f"Browser configuration error: {err}")
                    return
                try:
                    run(page, helper, names)
                    print("\nRun completed. Closing browser.")
                    for summary in get_search_summary(names, NO_REPLY, RESULTS_CSV):
                        print(f"Search result: {summary}")
                    report_path: Path = write_search_report(
                        RESULTS_CSV,
                        SEARCH_REPORT,
                        names,
                        NO_REPLY,
                    )
                    print(f"Search report: {report_path}")
                    return
                except PlaywrightError as e:
                    if "closed" not in str(e).lower():
                        raise
                    reason: str = " ".join(str(e).split())
                    if restart_count >= MAX_BROWSER_RESTARTS:
                        print(f"\nBrowser closed unexpectedly: {reason}")
                        return
                    restart_count += 1
                    print(f"\nBrowser closed unexpectedly: {reason}")
                    print(f"Relaunching browser ({restart_count}/{MAX_BROWSER_RESTARTS})...")
                finally:
                    try:
                        browser.close()
                    except PlaywrightError:
                        pass
    except KeyboardInterrupt:
        print("\nStopped by user. Run again to resume from where you left off.")
        logging.getLogger("asyncio").setLevel(logging.CRITICAL)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
