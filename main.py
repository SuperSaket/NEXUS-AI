"""Vercel FastAPI entry point for NEXUS AI.

Adds `backend/` to `sys.path` so existing `from app...` imports work cleanly,
and re-exports the FastAPI `app` instance from `backend/app/main.py`.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"

backend_str = str(BACKEND_DIR)
if backend_str not in sys.path:
    sys.path.insert(0, backend_str)

from app.main import app  # noqa: E402,F401
