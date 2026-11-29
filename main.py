"""Compatibility module alias for the extracted backend application.

Keeping the module alias (rather than only re-exporting app) preserves
legacy imports and monkeypatch-based tests that target main attributes.
Existing Vercel and Railway commands can continue to use main:app.
"""
import importlib
import sys

_implementation = importlib.import_module("backend.app")
sys.modules[__name__] = _implementation
