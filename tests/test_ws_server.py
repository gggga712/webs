import base64
import json

from fastapi.testclient import TestClient

import ws_server


client = TestClient(ws_server.app)


def test_websocket_ping_pong():
    with client.websocket_connect("/connect") as socket:
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_websocket_malformed_json_keeps_connection_open():
    with client.websocket_connect("/connect") as socket:
        socket.send_text("{")
        assert json.loads(socket.receive_text()) == {"error": "Malformed JSON"}
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_websocket_decompile_envelope(monkeypatch):
    monkeypatch.setattr(ws_server, "decompile", lambda data, options=None: "-- test output")
    encoded = base64.b64encode(b"sample bytecode").decode("ascii")
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 42, "script": encoded, "options": {"renamingType": "INFER"}})
        response = socket.receive_json()
        assert response["id"] == 42
        assert response["data"] == "-- test output"
        assert response["queuePosition"] == 0
        assert "error" not in response


def test_websocket_rejects_invalid_base64_without_closing():
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 7, "script": "not base64!"})
        assert socket.receive_json() == {"error": "Invalid Base64 script"}
        socket.send_text("ping")
        assert socket.receive_text() == "pong"
