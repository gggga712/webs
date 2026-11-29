"""Compatibility entrypoint for Vercel, Railway, and existing ASGI commands.

The actual FastAPI application lives in backend.app. Keeping this module at
the repository root preserves the configured Vercel entrypoint (main:app),
Railway command (uvicorn main:app), and imports used by existing clients.
"""
from backend.app import app

__all__ = ["app"]
