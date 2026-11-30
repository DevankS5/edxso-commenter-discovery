"""EDXSO LinkedIn commenter discovery: phrase -> 5 posts -> commenters -> ranked school-ecosystem prospects."""

import os
from pathlib import Path

_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():  # local dev convenience; deployed envs set real variables, which win
    for line in _env.read_text(encoding="utf-8").splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip() and not k.lstrip().startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip('"'))
