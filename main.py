"""
main.py — Root entrypoint forwarding to backend.main:app.
Allows starting the application with either:
  uvicorn main:app --host 0.0.0.0 --port $PORT
or
  python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT
"""
import sys
from pathlib import Path

_repo_root = str(Path(__file__).resolve().parent)
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from backend.main import app  # noqa: F401
