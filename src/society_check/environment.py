from __future__ import annotations

import os
from pathlib import Path


def find_project_env(start: Path | None = None) -> Path:
    """Locate `.env` beside `pyproject.toml`, walking upward from the given start."""
    roots: tuple[Path, ...] = (
        (start.resolve(),) if start is not None else (Path.cwd().resolve(), Path(__file__).resolve())
    )
    for origin in roots:
        search_dirs: tuple[Path, ...] = (origin, *origin.parents) if origin.is_dir() else tuple(origin.parents)
        for directory in search_dirs:
            if (directory / "pyproject.toml").is_file() or (directory / ".env").is_file():
                return directory / ".env"

    return Path.cwd().resolve() / ".env"


def load_project_env(env_path: Path | None = None) -> Path:
    """Load project `.env` values without overwriting existing environment variables."""
    resolved_path: Path = env_path or find_project_env()
    try:
        from dotenv import load_dotenv  # type: ignore[import-not-found]

        load_dotenv(dotenv_path=resolved_path, override=False)
        return resolved_path
    except ImportError:
        pass

    if not resolved_path.is_file():
        return resolved_path

    for raw_line in resolved_path.read_text(encoding="utf-8-sig").splitlines():
        line: str = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value

    return resolved_path
