from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final, NamedTuple

from playwright._impl._driver import compute_driver_executable, get_driver_env
from playwright.sync_api import Browser, Error as PlaywrightError, Page, Playwright

CHROME_CDP_URL: Final[str] = os.environ.get("CHROME_CDP_URL", "http://localhost:9222")
PAGE_TIMEOUT_MS: Final[int] = 120_000
HEADLESS: Final[bool] = os.environ.get("HEADLESS", "").lower() in ("1", "true", "yes")
FIREFOX_EXECUTABLE_PATH: Final[str | None] = os.environ.get("FIREFOX_EXECUTABLE_PATH")
CHROME_EXECUTABLE_PATH: Final[str | None] = os.environ.get("CHROME_EXECUTABLE_PATH")
EDGE_EXECUTABLE_PATH: Final[str | None] = os.environ.get("EDGE_EXECUTABLE_PATH")
CHROMIUM_EXECUTABLE_PATH: Final[str | None] = os.environ.get("CHROMIUM_EXECUTABLE_PATH")
BRAVE_EXECUTABLE_PATH: Final[str | None] = os.environ.get("BRAVE_EXECUTABLE_PATH")


class BrowserExecutable(NamedTuple):
    name: str
    path: Path
    engine: str


def _configured_path(value: str | None) -> Path | None:
    if value is None:
        return None
    path: Path = Path(value)
    if not path.is_file():
        raise OSError(f"Configured browser executable not found: {path}")
    return path


def find_existing_browser(browser_choice: str) -> BrowserExecutable | None:
    local_app_data: Path = Path(os.environ.get("LOCALAPPDATA", ""))
    program_files: Path = Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
    program_files_x86: Path = Path(
        os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")
    )

    browser_candidates: tuple[tuple[str, str, str | None, tuple[Path, ...]], ...] = (
        (
            "chrome",
            "chromium",
            CHROME_EXECUTABLE_PATH,
            (
                program_files / "Google/Chrome/Application/chrome.exe",
                program_files_x86 / "Google/Chrome/Application/chrome.exe",
                local_app_data / "Google/Chrome/Application/chrome.exe",
            ),
        ),
        (
            "edge",
            "chromium",
            EDGE_EXECUTABLE_PATH,
            (
                program_files / "Microsoft/Edge/Application/msedge.exe",
                program_files_x86 / "Microsoft/Edge/Application/msedge.exe",
                local_app_data / "Microsoft/Edge/Application/msedge.exe",
            ),
        ),
        (
            "chromium",
            "chromium",
            CHROMIUM_EXECUTABLE_PATH,
            (
                local_app_data / "Chromium/Application/chrome.exe",
                program_files / "Chromium/Application/chrome.exe",
            ),
        ),
        (
            "brave",
            "chromium",
            BRAVE_EXECUTABLE_PATH,
            (
                program_files / "BraveSoftware/Brave-Browser/Application/brave.exe",
                local_app_data / "BraveSoftware/Brave-Browser/Application/brave.exe",
            ),
        ),
        (
            "firefox",
            "firefox",
            FIREFOX_EXECUTABLE_PATH,
            (
                program_files / "Mozilla Firefox/firefox.exe",
                program_files_x86 / "Mozilla Firefox/firefox.exe",
                local_app_data / "Mozilla Firefox/firefox.exe",
            ),
        ),
    )

    selected: tuple[tuple[str, str, str | None, tuple[Path, ...]], ...] = (
        tuple(candidate for candidate in browser_candidates if candidate[0] == browser_choice)
        if browser_choice != "auto"
        else browser_candidates
    )
    for name, engine, configured, candidates in selected:
        configured_path: Path | None = _configured_path(configured)
        if configured_path is not None:
            return BrowserExecutable(name=name, path=configured_path, engine=engine)

        executable: str | None = shutil.which(name)
        if executable is not None:
            return BrowserExecutable(name=name, path=Path(executable), engine=engine)

        existing_path: Path | None = next(
            (candidate for candidate in candidates if candidate.is_file()),
            None,
        )
        if existing_path is not None:
            return BrowserExecutable(name=name, path=existing_path, engine=engine)

    return None


def install_chromium() -> None:
    print("No existing browser found. Downloading and setting up Chromium...", flush=True)
    try:
        node_path, cli_path = compute_driver_executable()
        subprocess.run(
            [node_path, cli_path, "install", "chromium"],
            check=True,
            env=get_driver_env(),
        )
    except (OSError, PlaywrightError, subprocess.CalledProcessError) as err:
        raise OSError(f"Chromium download/setup failed: {err}") from err
    print("Chromium download and setup complete.", flush=True)


def open_browser(p: Playwright) -> tuple[Browser, Page]:
    """Open an existing browser or download Playwright Chromium as a fallback."""
    browser_choice: str = os.environ.get("BROWSER", "auto").lower()
    if browser_choice not in ("auto", "chrome", "edge", "chromium", "brave", "firefox"):
        raise OSError(f"Unsupported BROWSER value: {browser_choice}")

    if not HEADLESS and browser_choice in ("auto", "chrome"):
        try:
            browser = p.chromium.connect_over_cdp(CHROME_CDP_URL)
        except PlaywrightError:
            pass
        else:
            print(f"Attached to the running Chrome at {CHROME_CDP_URL}.")
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            page.set_default_timeout(PAGE_TIMEOUT_MS)
            return browser, page

    existing_browser: BrowserExecutable | None = find_existing_browser(browser_choice)
    if existing_browser is not None:
        print(
            f"Launching existing {existing_browser.name} at {existing_browser.path}.",
            flush=True,
        )
        try:
            if existing_browser.engine == "firefox":
                browser = p.firefox.launch(
                    executable_path=str(existing_browser.path),
                    headless=HEADLESS,
                )
            else:
                browser = p.chromium.launch(
                    executable_path=str(existing_browser.path),
                    headless=HEADLESS,
                )
            page = browser.new_page()
        except PlaywrightError as err:
            raise OSError(
                f"Failed to launch existing {existing_browser.name}: {err}"
            ) from err
    else:
        install_chromium()
        print("Launching downloaded Chromium.", flush=True)
        try:
            browser = p.chromium.launch(headless=HEADLESS)
            page = browser.new_page()
        except PlaywrightError as err:
            raise OSError(f"Failed to launch downloaded Chromium: {err}") from err

    page.set_default_timeout(PAGE_TIMEOUT_MS)
    return browser, page
