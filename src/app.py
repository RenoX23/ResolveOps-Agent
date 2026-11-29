"""Vercel entrypoint for the public ResolveOps console."""

import os
from pathlib import Path

from resolveops.api import create_app

os.environ.setdefault(
    "RESOLVEOPS_WEB_ROOT", str(Path(__file__).resolve().parents[1] / "web" / "dist")
)

app = create_app(public_demo=True)
