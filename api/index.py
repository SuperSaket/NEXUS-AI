"""Vercel serverless ASGI entry point for the NEXUS AI FastAPI backend.

Adds `backend/` to `sys.path` and re-exports the existing FastAPI `app`
from `backend/app/main.py` without duplicating any application logic.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"

backend_str = str(BACKEND_DIR)
if backend_str not in sys.path:
    sys.path.insert(0, backend_str)

from app.main import app  # noqa: E402,F401
