"""
Event store for real-time MCP interaction logging + elicitation bridge.

Provides:
- In-memory event queue and SSE endpoint for the message flow panel
- Elicitation bridge: MCP server elicit requests are forwarded to the frontend,
  and user responses are collected via a REST endpoint
"""

import asyncio
import json
import threading
import time
import uuid
from collections import deque
from typing import Optional

from fastapi import Request
from fastapi.responses import StreamingResponse, JSONResponse

# ---------------------------------------------------------------------------
# Event store + SSE
# ---------------------------------------------------------------------------

_events: deque = deque(maxlen=200)
_subscribers: list[asyncio.Queue] = []


def emit_event(
    event_type: str,
    source: str,
    target: str,
    label: str,
    tool: str = "",
    data: Optional[dict] = None,
    feature: str = "direct",
):
    """Emit an MCP interaction event to all SSE subscribers."""
    event = {
        "id": str(uuid.uuid4())[:8],
        "ts": time.time(),
        "type": event_type,
        "source": source,
        "target": target,
        "label": label,
        "tool": tool,
        "data": data or {},
        "feature": feature,
    }
    _events.append(event)

    for q in list(_subscribers):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


async def sse_event_stream(request: Request):
    """SSE endpoint — streams events to connected frontends."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    _subscribers.append(queue)

    async def generate():
        try:
            for event in list(_events):
                yield f"data: {json.dumps(event)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            _subscribers.remove(queue)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
        },
    )


# ---------------------------------------------------------------------------
# Elicitation bridge: MCP server <-> frontend user input
# ---------------------------------------------------------------------------

_elicit_pending: dict[str, threading.Event] = {}
_elicit_data: dict[str, dict] = {}


def wait_for_elicit_response(request_id: str, timeout: float = 120) -> Optional[dict]:
    """
    Block until the frontend submits a response for the given elicitation request.
    Called from the async elicitation handler via asyncio.to_thread().
    """
    event = threading.Event()
    _elicit_pending[request_id] = event
    if event.wait(timeout):
        data = _elicit_data.pop(request_id, None)
        _elicit_pending.pop(request_id, None)
        return data
    _elicit_pending.pop(request_id, None)
    return None


def submit_elicit_response(request_id: str, data: dict):
    """Called from the REST endpoint when the user submits a response."""
    _elicit_data[request_id] = data
    event = _elicit_pending.get(request_id)
    if event:
        event.set()


async def elicit_response_endpoint(request: Request):
    """POST /elicit-response — frontend submits user's answer to an elicitation."""
    body = await request.json()
    request_id = body.get("request_id", "")
    data = body.get("data", {})
    submit_elicit_response(request_id, data)
    return JSONResponse({"ok": True})
