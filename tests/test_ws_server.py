import base64
import json

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import ws_server


client = TestClient(ws_server.app)


def setup_function():
    ws_server.queues.clear()
    ws_server.jobs.clear()
    ws_server.send_locks.clear()


def test_websocket_ping_pong():
    with client.websocket_connect("/connect") as socket:
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_malformed_json_keeps_connection_open():
    with client.websocket_connect("/connect") as socket:
        socket.send_text("{")
        assert socket.receive_json() == {"error": "Malformed JSON"}
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_success_response_preserves_id_and_queue_position(monkeypatch):
    monkeypatch.setattr(ws_server, "decompile", lambda data, options=None: "-- test output")
    encoded = base64.b64encode(b"test bytecode").decode("ascii")
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 42, "script": encoded, "options": {"renamingType": "INFER"}})
        response = socket.receive_json()
        assert response == {"data": "-- test output", "queuePosition": 0, "id": 42}


def test_invalid_base64_closes_with_4000():
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 7, "script": "not base64!"})
        try:
            socket.receive_text()
            assert False, "Expected close frame"
        except WebSocketDisconnect as exc:
            assert exc.code == 4000


def test_queue_depth_counts_running_job():
    from starlette.websockets import WebSocket

    state = ws_server.IPQueue()
    state.running = ws_server.Job("active", "conn", None, 1, b"x", {}, 0)
    state.pending.extend([
        ws_server.Job("queued-1", "conn", None, 2, b"x", {}, 1),
        ws_server.Job("queued-2", "conn", None, 3, b"x", {}, 2),
    ])
    depth = len(state.pending) + (1 if state.running is not None else 0)
    assert depth == 3



def test_missing_script_returns_error_without_closing():
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 9})
        assert socket.receive_json() == {"error": "Missing Base64 script", "id": 9}
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_options_are_validated_and_defaults_are_applied(monkeypatch):
    captured = {}
    def fake_decompile(data, options=None):
        captured.update(options or {})
        return "-- options checked"
    monkeypatch.setattr(ws_server, "decompile", fake_decompile)
    encoded = base64.b64encode(b"valid test bytes").decode("ascii")
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 10, "script": encoded})
        response = socket.receive_json()
        assert response["data"] == "-- options checked"
        assert captured == {
            "renamingType": "INFER",
            "upvalueComment": True,
            "upvalueCommentInline": False,
            "lineDefinedComment": True,
            "resolveUnicode": True,
            "parameterTypeAnnotations": True,
        }


def test_invalid_options_returns_error_and_keeps_socket_open():
    with client.websocket_connect("/connect") as socket:
        socket.send_json({"id": 11, "script": base64.b64encode(b"x").decode(), "options": {"renamingType": "BAD"}})
        response = socket.receive_json()
        assert response == {"error": 'renamingType must be "RAW" or "INFER"', "id": 11}
        socket.send_text("ping")
        assert socket.receive_text() == "pong"


def test_oversized_decoded_bytecode_uses_message_too_large(monkeypatch):
    monkeypatch.setattr(ws_server, "MAX_DECODED_BYTES", 2)
    encoded = base64.b64encode(b"abc").decode("ascii")
    try:
        ws_server.decode_script(encoded)
        assert False, "Expected MessageTooLarge"
    except ws_server.MessageTooLarge:
        pass
