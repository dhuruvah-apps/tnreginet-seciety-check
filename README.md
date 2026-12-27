# tnreginet-society-check

Semi-automated check that society names are not already registered on
[tnreginet.gov.in](https://tnreginet.gov.in), across all Zones and Districts.
Everything is automated except the CAPTCHA, which you type in the browser.

## Setup
Requires [uv](https://docs.astral.sh/uv/). Python 3.13.1 is pinned in `.python-version` (pyenv).
```
uv sync
uv run playwright install chromium
```

## Run
Edit `NAMES` in `src/society_check/main.py`, then:
```
uv run society-check
```
Type each CAPTCHA in the browser; Search starts after the 5th character. A wrong
code is asked again. Names cannot contain apostrophes, because the portal erases
them.

`tnreginet_results.csv` shows `NO RECORDS FOUND`, `CHECK EVIDENCE` or
`NO REPLY` for each search; the portal's reply (`.html`) and a screenshot
(`.png`) go to `shots/`. Each run overwrites the CSV.

## Type check
```
uv run mypy
```
