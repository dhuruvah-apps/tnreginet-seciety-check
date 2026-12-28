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
Type each CAPTCHA in the browser; Search starts after the 5th character. A wrong
code is asked again. Names cannot contain apostrophes, because the portal erases
them.

`tnreginet_results.csv` shows `NO RECORDS FOUND`, `CHECK EVIDENCE` or
`NO REPLY` for each search; the portal's reply (`.html`) and a screenshot
(`.png`) go to `shots/`. Each run overwrites the CSV.

## Type check
```
mypy
```
or `poetry run mypy` without activating the environment.
