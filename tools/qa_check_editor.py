"""Helpers for the disposable headless Edge test."""
import base64
import json
import os
import time
from pathlib import Path

import websocket

EDGE = next((path for key in ('ProgramFiles(x86)', 'ProgramFiles')
             if (root := os.getenv(key)) and (path := Path(root) / 'Microsoft/Edge/Application/msedge.exe').is_file()), None)


def cdp(ws, method: str, params: dict | None = None):
    ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
    end = time.time() + 20
    while time.time() < end:
        raw = json.loads(ws.recv())
        if raw.get("id") == 1:
            if "error" in raw:
                raise RuntimeError(f"{method}: {raw['error']}")
            return raw.get("result", {})
    raise TimeoutError(method)


def js(ws, expr: str):
    res = cdp(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    if "exceptionDetails" in res:
        return {"__error__": (res["exceptionDetails"].get("exception") or {}).get("description")}
    return res.get("result", {}).get("value")


def shot(ws, path: Path):
    res = cdp(ws, "Page.captureScreenshot", {"format": "png"})
    data = res.get("data")
    if data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data))
