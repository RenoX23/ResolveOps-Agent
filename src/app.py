"""Vercel entrypoint for the public ResolveOps console."""

import os
import sys
from pathlib import Path

# Vercel loads the entrypoint by filename and does not add its directory.
source = Path(__file__).resolve().parent
sys.path.insert(0, str(source))

from resolveops.api import create_app  # noqa: E402

os.environ.setdefault("RESOLVEOPS_WEB_ROOT", str(source.parent / "web" / "dist"))
app = create_app(public_demo=True)
