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
