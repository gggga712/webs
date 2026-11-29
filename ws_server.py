"""Standalone WebSocket API for Xynx Decompiler.

Run on a WebSocket-capable ASGI host. The canonical HTTP API remains on Vercel.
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
from starlette.websockets import WebSocketState

from parser import decompile

MAX_MESSAGE_BYTES = int(os.getenv("WS_MAX_MESSAGE_BYTES", str(8 * 1024 * 1024)))
MAX_DECODED_BYTES = int(os.getenv("WS_MAX_BYTECODE_BYTES", str(6 * 1024 * 1024)))
MAX_PENDING_PER_IP = int(os.getenv("WS_QUEUE_PER_IP", "5"))
IDLE_TIMEOUT_SECONDS = int(os.getenv("WS_IDLE_TIMEOUT_SECONDS", "35"))
B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")

app = FastAPI(title="Xynx Decompiler WebSocket API", version="1.1.0")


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


async def send_text(websocket: WebSocket, connection_id: str, payload: dict[str, Any]) -> None:
    if websocket.client_state != WebSocketState.CONNECTED:
        return
    lock = send_locks.setdefault(connection_id, asyncio.Lock())
    async with lock:
        if websocket.client_state == WebSocketState.CONNECTED:
            try:
                await websocket.send_text(json.dumps(payload, ensure_ascii=False))
            except (RuntimeError, WebSocketDisconnect):
                pass


async def send_job(job: Job, payload: dict[str, Any]) -> None:
    await send_text(job.websocket, job.connection_id, payload)


class MessageTooLarge(ValueError):
    pass


def normalize_options(value: Any) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise TypeError("options must be an object")
    result = {"renamingType": "INFER", "upvalueComment": True, "upvalueCommentInline": False, "lineDefinedComment": True, "resolveUnicode": True, "parameterTypeAnnotations": True}
    result.update(value)
    if result["renamingType"] not in ("RAW", "INFER"):
        raise ValueError('renamingType must be "RAW" or "INFER"')
    for key in ("upvalueComment", "upvalueCommentInline", "lineDefinedComment", "resolveUnicode", "parameterTypeAnnotations"):
        if not isinstance(result[key], bool):
            raise ValueError(f"{key} must be a boolean")
    return result


def decode_script(value: Any) -> bytes:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing Base64 script")
    compact = re.sub(r"\s+", "", value).replace("-", "+").replace("_", "/")
    if not B64_RE.fullmatch(compact) or len(compact) % 4 == 1:
        raise ValueError("Invalid Base64 script")
    compact += "=" * ((4 - len(compact) % 4) % 4)
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Invalid Base64 script")
    if not raw:
        raise ValueError("Empty bytecode")
    if len(raw) > MAX_DECODED_BYTES:
        raise MessageTooLarge("Bytecode too large")
    return raw


def response_error(message: str, request_id: int | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"error": message}
    if request_id is not None:
        result["id"] = request_id
    return result


async def process_queue(ip: str, state: IPQueue) -> None:
    try:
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
                    await send_job(job, response)
            except asyncio.CancelledError:
                raise
            except ValueError:
                if not job.cancelled:
                    await send_job(job, response_error("Invalid bytecode", job.request_id))
                    if job.websocket.client_state == WebSocketState.CONNECTED:
                        try:
                            await job.websocket.close(code=4002, reason="Invalid bytecode")
                        except RuntimeError:
                            pass
            except Exception:
                if not job.cancelled:
                    await send_job(job, response_error("Decompilation process failed", job.request_id))
            finally:
                jobs.pop(job.key, None)
                state.running = None
    finally:
        state.running = None
        if queues.get(ip) is state:
            if state.pending:
                state.worker = asyncio.create_task(process_queue(ip, state))
            else:
                queues.pop(ip, None)


def get_client_ip(websocket: WebSocket) -> str:
    # Forwarded headers are expected to be set by the trusted hosting proxy.
    forwarded = websocket.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    return forwarded or (websocket.client.host if websocket.client else "unknown")


async def cancel_job(websocket: WebSocket, connection_id: str, request_id: Any) -> None:
    if isinstance(request_id, bool) or not isinstance(request_id, int):
        await send_text(websocket, connection_id, {"error": "Cancel id must be an integer"})
        return
    job = jobs.get(f"{connection_id}:{request_id}")
    if job is None:
        return
    job.cancelled = True
    state = next((q for q in queues.values() if q.running is job or job in q.pending), None)
    if state is None:
        return
    try:
        state.pending.remove(job)
        jobs.pop(job.key, None)
    except ValueError:
        # A synchronous worker thread cannot be force-stopped; its result is suppressed.
        pass
    await send_job(job, response_error("CANCELLED", request_id))


@app.get("/health")
async def health():
    return {
        "ok": True,
        "service": "xynx-websocket",
        "maxMessageBytes": MAX_MESSAGE_BYTES,
        "maxPendingPerIp": MAX_PENDING_PER_IP,
        "idleTimeoutSeconds": IDLE_TIMEOUT_SECONDS,
    }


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
                await send_text(websocket, connection_id, {"error": "Malformed JSON"})
                continue
            if not isinstance(payload, dict):
                await send_text(websocket, connection_id, {"error": "Envelope must be a JSON object"})
                continue
            if payload.get("cancel") is True:
                await cancel_job(websocket, connection_id, payload.get("id"))
                continue

            request_id = payload.get("id")
            if request_id is not None and (isinstance(request_id, bool) or not isinstance(request_id, int)):
                await send_text(websocket, connection_id, {"error": "id must be an integer"})
                continue
            encoded = payload.get("script")
            if encoded is None:
                encoded = payload.get("data")
            if encoded is None:
                encoded = payload.get("bytecode")
            if encoded is None:
                await send_text(websocket, connection_id, response_error("Missing Base64 script", request_id))
                continue
            try:
                bytecode = decode_script(encoded)
            except MessageTooLarge as exc:
                await websocket.close(code=1009, reason=str(exc)[:120])
                break
            except ValueError as exc:
                await websocket.close(code=4000, reason=str(exc)[:120])
                break
            try:
                options = normalize_options(payload.get("options"))
            except (TypeError, ValueError) as exc:
                await send_text(websocket, connection_id, response_error(str(exc), request_id))
                continue

            state = queues.setdefault(ip, IPQueue())
            depth = len(state.pending) + (1 if state.running is not None else 0)
            if depth >= MAX_PENDING_PER_IP:
                await send_text(websocket, connection_id, response_error("QUEUE_FULL", request_id))
                await websocket.close(code=4001, reason="Per-IP queue is full")
                break
            key_id = request_id if request_id is not None else uuid.uuid4().hex
            key = f"{connection_id}:{key_id}"
            if key in jobs:
                await send_text(websocket, connection_id, response_error("Duplicate id", request_id))
                continue
            job = Job(key, connection_id, websocket, request_id, bytecode, options, depth)
            state.pending.append(job)
            jobs[key] = job
            if state.worker is None or state.worker.done():
                state.worker = asyncio.create_task(process_queue(ip, state))
    except WebSocketDisconnect:
        pass
    finally:
        for state in list(queues.values()):
            for job in list(state.pending):
                if job.connection_id == connection_id:
                    job.cancelled = True
                    state.pending.remove(job)
                    jobs.pop(job.key, None)
            if state.running and state.running.connection_id == connection_id:
                state.running.cancelled = True
        send_locks.pop(connection_id, None)
