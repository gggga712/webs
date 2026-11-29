"""Ensure the historical ASGI import path remains valid after package extraction."""


def test_root_entrypoint_exports_backend_application():
    from backend.app import app as backend_app
    from main import app as root_app

    assert root_app is backend_app
    assert root_app.title == "Xynx Decompiler 7v"
