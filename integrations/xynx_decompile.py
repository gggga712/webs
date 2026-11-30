#!/usr/bin/env python3
"""Send a .luac/.luau bytecode file to the Xynx V1 Base64 API."""

from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_ENDPOINT = "https://xynxdecompile.vercel.app/v1/decompile"
MAX_RESPONSE_BYTES = 16 * 1024 * 1024


def decompile(path: Path, endpoint: str, timeout: float) -> str:
    raw = path.read_bytes()
    if not raw:
        raise ValueError("Input bytecode file is empty")

    # Keep the documented wire contract: one JSON field named "script".
    payload = json.dumps({"script": base64.b64encode(raw).decode("ascii")}).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "text/plain"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise RuntimeError("Decompiler response exceeded 16 MiB")
            if not body:
                raise RuntimeError("Decompiler returned an empty response")
            return body.decode("utf-8-sig")
    except urllib.error.HTTPError as exc:
        detail = exc.read(4096).decode("utf-8", "replace")
        raise RuntimeError(f"Decompiler returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Xynx API: {exc.reason}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Compiled Lua/Luau bytecode file")
    parser.add_argument("-o", "--output", type=Path, help="Output source path (defaults to stdout)")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help=f"API endpoint (default: {DEFAULT_ENDPOINT})")
    parser.add_argument("--timeout", type=float, default=60.0, help="HTTP timeout in seconds (default: 60)")
    args = parser.parse_args()

    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if not args.input.is_file():
        parser.error(f"Input file does not exist: {args.input}")

    try:
        source = decompile(args.input, args.endpoint, args.timeout)
        if args.output:
            args.output.write_text(source, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(source)
            if not source.endswith("\n"):
                sys.stdout.write("\n")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"xynx-decompile: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
