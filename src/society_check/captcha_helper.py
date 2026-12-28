from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Final

from google import genai
from google.genai import types
from google.genai.errors import APIError
from playwright.sync_api import Page
from pydantic import BaseModel, Field


def _find_project_env(start: Path | None = None) -> Path:
    """Walks upward from CWD and __file__ to locate `.env` beside `pyproject.toml`."""
    roots: tuple[Path, ...] = (
        (start.resolve(),) if start is not None else (Path.cwd().resolve(), Path(__file__).resolve())
    )
    for origin in roots:
        search_dirs: tuple[Path, ...] = (origin, *origin.parents) if origin.is_dir() else tuple(origin.parents)
        for directory in search_dirs:
            if (directory / "pyproject.toml").is_file() or (directory / ".env").is_file():
                return directory / ".env"

    return Path.cwd().resolve() / ".env"


def _load_dotenv(env_path: Path) -> None:
    """Loads KEY=VALUE pairs from a .env file into os.environ without overwriting existing vars."""
    try:
        from dotenv import load_dotenv  # type: ignore[import-not-found]

        load_dotenv(dotenv_path=env_path, override=False)
        return
    except ImportError:
        pass

    if not env_path.is_file():
        return

    # utf-8-sig also handles Windows Notepad/PowerShell UTF-8 BOM files cleanly
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line: str = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


class _CaptchaSchema(BaseModel):
    code: str = Field(description="Exact 5-character alphanumeric CAPTCHA code.")
    is_readable: bool = Field(description="False if the characters cannot be read clearly.")


class SimpleCaptchaHelper:
    """Strictly typed sync helper for solving TNREGINET SimpleCaptcha images via Gemini Vision."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-3.1-flash-lite",
        expected_length: int = 5,
        env_file: Path | str | None = None,
    ) -> None:
        resolved_env: Path = Path(env_file) if env_file is not None else _find_project_env()
        _load_dotenv(resolved_env)

        resolved_key: str = (
            api_key.strip() if api_key is not None else os.environ.get("GEMINI_API_KEY", "").strip()
        )
        if not resolved_key:
            raise EnvironmentError(
                f"GEMINI_API_KEY is missing. Checked '{resolved_env.resolve()}'. "
                "Ensure `GEMINI_API_KEY=your_api_key` is saved there or exported in your shell."
            )

        self.client: Final[genai.Client] = genai.Client(api_key=resolved_key)
        self.model: Final[str] = model
        self.expected_length: Final[int] = expected_length

    def _call_gemini_with_backoff(self, image_bytes: bytes, mime_type: str, prompt: str) -> str:
        """Calls Gemini Vision with exponential backoff on 429 / transient server errors."""
        contents: list[types.Content] = [
            types.Content(
                role="user",
                parts=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                    types.Part.from_text(text=prompt),
                ],
            )
        ]
        config = types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=_CaptchaSchema,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        )

        for attempt in range(5):
            try:
                response: types.GenerateContentResponse = self.client.models.generate_content(  # pyright: ignore[reportUnknownMemberType]
                    model=self.model,
                    contents=contents,
                    config=config,
                )
                raw_text = response.text
                if not isinstance(raw_text, str):
                    raise TypeError("Gemini returned an empty response payload.")
                return raw_text
            except APIError as err:
                if err.code in (429, 500, 503) and attempt < 4:
                    wait_sec: int = 2 ** (attempt + 1)
                    print(f"   Gemini API {err.code} (rate limit/busy). Waiting {wait_sec}s...")
                    time.sleep(wait_sec)
                else:
                    raise
        raise RuntimeError("Exceeded Gemini API retry limit.")

    def solve_bytes(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        """Decodes raw CAPTCHA bytes and validates length & alphanumeric rules."""
        prompt: str = (
            f"Read the exact {self.expected_length}-character alphanumeric CAPTCHA code from this SimpleCaptcha image. "
            "Ignore background grid lines, noise dots, or strikethroughs. "
            "Preserve exact uppercase and lowercase sensitivity. "
            f"Output strictly {self.expected_length} characters with no spaces or symbols."
        )

        raw_json: str = self._call_gemini_with_backoff(image_bytes, mime_type, prompt)
        result: _CaptchaSchema = _CaptchaSchema.model_validate_json(raw_json)
        code: str = result.code.strip()

        if not result.is_readable or len(code) != self.expected_length or not code.isalnum():
            raise ValueError(f"Invalid OCR output: '{code}'")

        return code

    def solve_tnreginet_captcha(
        self,
        page: Page,
        max_attempts: int = 3,
        img_selector: str = "#captcha",
        input_selector: str = "#txt_Captcha",
        refresh_selector: str = "#refresh",
    ) -> bool:
        """
        Screenshots #captcha, decodes via Gemini, fills #txt_Captcha, and triggers blur().
        Returns True immediately once accepted, or False after max_attempts.
        """
        captcha_img = page.locator(img_selector)
        captcha_input = page.locator(input_selector)

        for attempt in range(1, max_attempts + 1):
            img_bytes: bytes = captcha_img.screenshot()
            try:
                code: str = self.solve_bytes(img_bytes)
            except ValueError:
                self._refresh_captcha(page, img_selector, refresh_selector)
                continue

            captcha_input.fill("")
            captcha_input.fill(code)
            captcha_input.blur()
            page.wait_for_timeout(250)

            if captcha_input.input_value() == code:
                return True

            if attempt < max_attempts:
                self._refresh_captcha(page, img_selector, refresh_selector)

        return False

    def _refresh_captcha(self, page: Page, img_selector: str, refresh_selector: str) -> None:
        """Clicks #refresh and waits for the #captcha src URL to swap."""
        old_src: str | None = page.locator(img_selector).get_attribute("src")
        page.locator(refresh_selector).click()
        try:
            page.wait_for_function(
                """([sel, prev]) => {
                    const el = document.querySelector(sel);
                    return el && el.getAttribute('src') !== prev && el.complete;
                }""",
                arg=[img_selector, old_src],
                timeout=5000,
            )
        except Exception:
            page.wait_for_timeout(800)
