# tnreginet-society-check

Semi-automated check that society names are not already registered on
[tnreginet.gov.in](https://tnreginet.gov.in), across all Zones and Districts.
Everything is automated except the CAPTCHA, which you type in the browser.

## Dev setup
Requires [pyenv](https://github.com/pyenv/pyenv) (on Windows,
[pyenv-win](https://github.com/pyenv-win/pyenv-win)) and
[Poetry](https://python-poetry.org/docs/#installation) 2.x.

1. Install the Python version pinned in `.python-version` (3.13.1). pyenv uses it
   automatically inside this folder:
   ```
   pyenv install 3.13.1
   pyenv local 3.13.1
   ```
2. Tell Poetry to create the virtual environment inside the project (`.venv`) and
   to use that Python:
   ```
   poetry config virtualenvs.in-project true --local
   poetry env use $(pyenv which python)
   ```
   On Windows PowerShell: `poetry env use (pyenv which python)`
3. Install the dependencies (including the dev group) and the Playwright browser:
   ```
   poetry install
   poetry run playwright install chromium
   ```
4. Activate the environment:

   | Shell | Command |
   | --- | --- |
   | PowerShell | `.\.venv\Scripts\Activate.ps1` |
   | cmd | `.venv\Scripts\activate.bat` |
   | Git Bash / Linux / macOS | `source .venv/bin/activate` (`.venv/Scripts/activate` in Git Bash on Windows) |

   Alternatively, `poetry run <command>` runs a command in the environment without
   activating it. Leave the environment with `deactivate`.

If PowerShell blocks the activation script, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

## Run
Edit `NAMES` in `src/society_check/main.py`, then, with the environment activated:
```
society-check
```
or without activating it: `poetry run society-check`.

To search a specific society name:
```
society-check "ஏழட்டி மக்கள் முன்னேற்ற சங்கம்"
```

### Browser
The tool searches for an existing browser and uses the first supported one it
finds. It checks Chrome, Edge, Chromium, Brave, and Firefox, including standard
Windows install locations and `PATH`.

- **Attach to a Chrome you start yourself**. Start Chrome with a
  debugging port and its own profile folder (Chrome refuses the port on its
  default profile), then run the script:
  ```
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\tnreginet-chrome"
  ```
  The script opens a new tab in that window and leaves Chrome running when it
  stops. Set `CHROME_CDP_URL` to use another address (default
  `http://localhost:9222`).
- **Fallback.** If nothing is listening on that address, the script launches the
  an existing browser with a fresh temporary profile.
- **Chromium download.** If no supported browser is installed, the tool displays
  download/setup progress in the console and downloads Playwright Chromium.
- **Browser selection.** Set `BROWSER=chrome`, `edge`, `chromium`, `brave`,
  `firefox`, or `auto`. Set the matching executable environment variable
  (`CHROME_EXECUTABLE_PATH`, `EDGE_EXECUTABLE_PATH`, `CHROMIUM_EXECUTABLE_PATH`,
  `BRAVE_EXECUTABLE_PATH`, or `FIREFOX_EXECUTABLE_PATH`) to use a custom path.
- **Headless mode.** Set `HEADLESS=true` to run without a visible browser
  window. The same searches, CAPTCHA solving, screenshots, CSV, and Markdown
  report are produced.

The portal can take 30 s or more to answer, so page waits are set to 120 s.

Type each CAPTCHA in the browser; Search starts after the 5th character. A wrong
code is asked again. Names cannot contain apostrophes, because the portal erases
them.

`tnreginet_results.csv` shows `NO RECORDS FOUND`, `CHECK EVIDENCE` or
`NO REPLY` for each search; the portal's reply (`.html`) and a screenshot
(`.png`) go to `shots/`. Each run overwrites the CSV.

After a completed run, the console prints whether each configured name was
found in any search, was not found and can be used for registration, or could
not be determined because some searches returned `NO REPLY`.
The same details for every search are written to
`tnreginet_search_report.md` before the browser closes.

### Standalone Windows executable
Build a single-file console executable:
```
poetry run pyinstaller society-check.spec
```
The executable is created at `dist\society-check.exe`. It contains the Python
runtime and dependencies, so it does not require Python or Poetry. It still
uses your existing Chrome/Firefox and requires `GEMINI_API_KEY`.
The build uses the focused PyInstaller spec, which excludes test, async
Playwright, Pydantic v1, and other unused modules.

Run it from PowerShell:
```
.\dist\society-check.exe "ஏழட்டி மக்கள் முன்னேற்ற சங்கம்"
```

## Type check
```
mypy
```
or `poetry run mypy` without activating the environment.
