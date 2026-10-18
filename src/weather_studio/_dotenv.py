"""Minimal `.env` loader - no new dependency for one small feature.

Reads `<repo root>/.env` (git-ignored, see .gitignore) and fills `os.environ`
for any key not already set there, so real environment variables always win.
Missing file is not an error: modules that need a key (narration.py) just
fall back to their next option when it's absent either way.
"""

from __future__ import annotations

import os
from pathlib import Path

_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"


def load(path: Path = _ENV_PATH) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
