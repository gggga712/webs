"""Standalone WebSocket API for Xynx Decompiler.

Deploy this ASGI app on a WebSocket-capable host (Railway, Render, etc.).
The canonical HTTP API remains on Vercel at /api/decompile.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import re
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from parser import decompile

MAX_MESSAGE_BYTES = int(os.getenv("WS_MAX_MESSAGE_BYTES", str(8 * 1024 * 1024)))
MAX_DECODED_BYTES = int(os.getenv("WS_MAX_BYTECODE_BYTES", str(6 * 1024 * 1024)))
MAX_PENDING_PER_IP = int(os.getenv("WS_QUEUE_PER_IP", "5"))
IDLE_TIMEOUT_SECONDS = int(os.getenv("WS_IDLE_TIMEOUT_SECONDS", "35"))
B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")

app = FastAPI(title="Xynx Decompiler WebSocket API", version="1.0.0")


@dataclass
class Job:
    key: str
    connection_id: str
    websocket: WebSocket
    request_id: int | None
    bytecode: bytes
    options: dict[str, Any]
    queue_position: int
    cancelled: bool = False


@dataclass
class IPQueue:
    pending: deque[Job] = field(default_factory=deque)
    worker: asyncio.Task | None = None
    running: Job | None = None


queues: dict[str, IPQueue] = {}
jobs: dict[str, Job] = {}
send_locks: dict[str, asyncio.Lock] = {}


async def send_json(job: Job, payload: dict[str, Any]) -> None:
    if job.websocket.client_state.name != "CONNECTED":
        return
    lock = send_locks.setdefault(job.connection_id, asyncio.Lock())
    async with lock:
        try:
            await job.websocket.send_text(json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass


def decode_script(value: Any) -> bytes:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing Base64 script")
    compact = re.sub(r"\\s+", "", value).replace("-", "+").replace("_", "/")
    if not B64_RE.fullmatch(compact):
        raise ValueError("Invalid Base64 script")
    compact += "=" * ((4 - len(compact) % 4) % 4)
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Invalid Base64 script")
    if not raw:
        raise ValueError("Empty bytecode")
    if len(raw) > MAX_DECODED_BYTES:
        raise ValueError("Bytecode too large")
    return raw


async def process_queue(ip: str, state: IPQueue) -> None:
    while state.pending:
        job = state.pending.popleft()
        state.running = job
        if job.cancelled:
            jobs.pop(job.key, None)
            state.running = None
            continue
        try:
            source = await asyncio.to_thread(decompile, job.bytecode, options=job.options)
            if not job.cancelled:
                response = {"data": source, "queuePosition": job.queue_position}
                if job.request_id is not None:
                    response["id"] = job.request_id
                await send_json(job, response)
        except asyncio.CancelledError:
            if not job.cancelled:
                job.cancelled = True
                response = {"error": "CANCELLED"}
                if job.request_id is not None:
                    response["id"] = job.request_id
                await send_json(job, response)
            raise
        except Exception as exc:
            response = {"error": "Invalid bytecode"}
            if job.request_id is not None:
                response["id"] = job.request_id
            await send_json(job, response)
        finally:
            jobs.pop(job.key, None)
            state.running = None

    if queues.get(ip) is state:
        queues.pop(ip, None)


def get_client_ip(websocket: WebSocket) -> str:
    # Only trust forwarded headers when set by the hosting platform's proxy.
    forwarded = websocket.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    return forwarded or (websocket.client.host if websocket.client else "unknown")


async def cancel_job(websocket: WebSocket, connection_id: str, request_id: Any) -> None:
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        await websocket.send_text(json.dumps({"error": "Cancel id must be an integer"}))
        return
    key = f"{connection_id}:{request_id}"
    job = jobs.get(key)
    if job is None:
        return
    job.cancelled = True
    state = next((q for q in queues.values() if q.running is job or job in q.pending), None)
    if state is None:
        return
    try:
        state.pending.remove(job)
    except ValueError:
        # A running to_thread call cannot be forcibly stopped; suppress its result.
        pass
    response = {"error": "CANCELLED", "id": request_id}
    await websocket.send_text(json.dumps(response))


@app.get("/health")
async def health():
    return {"ok": True, "service": "xynx-websocket", "maxMessageBytes": MAX_MESSAGE_BYTES,
            "maxPendingPerIp": MAX_PENDING_PER_IP, "idleTimeoutSeconds": IDLE_TIMEOUT_SECONDS}


@app.websocket("/connect")
async def websocket_api(websocket: WebSocket):
    await websocket.accept()
    connection_id = uuid.uuid4().hex
    ip = get_client_ip(websocket)
    send_locks[connection_id] = asyncio.Lock()
    try:
        while True:
            try:
                frame = await asyncio.wait_for(websocket.receive(), timeout=IDLE_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                await websocket.close(code=1000, reason="Idle timeout")
                break

            if frame.get("type") == "websocket.disconnect":
                break
            if frame.get("bytes") is not None:
                await websocket.close(code=1003, reason="Binary frames are not supported")
                break

            raw = frame.get("text") or ""
            if len(raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
                await websocket.close(code=1009, reason="Message too large")
                break
            if raw == "ping":
                await websocket.send_text("pong")
                continue

            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps({"error": "Malformed JSON"}))
                continue
            if not isinstance(payload, dict):
                await websocket.send_text(json.dumps({"error": "Envelope must be a JSON object"}))
                continue

            if payload.get("cancel") is True:
                await cancel_job(websocket, connection_id, payload.get("id"))
                continue

            request_id = payload.get("id")
            if request_id is not None and (isinstance(request_id, bool) or not isinstance(request_id, int)):
                await websocket.send_text(json.dumps({"error": "id must be an integer"}))
                continue
            encoded = payload.get("script") or payload.get("data") or payload.get("bytecode")
            try:
                bytecode = decode_script(encoded)
            except ValueError as exc:
                await websocket.send_text(json.dumps({"error": str(exc)}))
                continue
            options = payload.get("options", {})
            if not isinstance(options, dict):
                await websocket.send_text(json.dumps({"error": "options must be an object"}))
                continue

            state = queues.setdefault(ip, IPQueue())
            if len(state.pending) >= MAX_PENDING_PER_IP:
                response = {"error": "QUEUE_FULL"}
                if request_id is not None:
                    response["id"] = request_id
                await websocket.send_text(json.dumps(response))
                continue

            key = f"{connection_id}:{request_id if request_id is not None else uuid.uuid4().hex}"
            if key in jobs:
                await websocket.send_text(json.dumps({"error": "Duplicate id", "id": request_id}))
                continue
            job = Job(key, connection_id, websocket, request_id, bytecode, options, len(state.pending))
            state.pending.append(job)
            jobs[key] = job
            if state.worker is None or state.worker.done():
                state.worker = asyncio.create_task(process_queue(ip, state))
    except WebSocketDisconnect:
        pass
    finally:
        # Remove this connection's queued jobs and suppress any in-flight result.
        for state in list(queues.values()):
            for job in list(state.pending):
                if job.connection_id == connection_id:
                    job.cancelled = True
                    state.pending.remove(job)
                    jobs.pop(job.key, None)
            if state.running and state.running.connection_id == connection_id:
                state.running.cancelled = True
        send_locks.pop(connection_id, None)
