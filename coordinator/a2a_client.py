import asyncio
import contextvars
import json
import logging
import os
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import id_token

logger = logging.getLogger("vcucue-a2a-client")

# Per-request telemetry + SSE queue context
TRACE_CTX: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "vcucue_trace_ctx", default=None
)

# Cache discovered Agent Cards per helper base URL
_CARD_CACHE: dict[str, dict[str, Any]] = {}


def _service_audience(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.port and parsed.port not in (80, 443):
        return f"{parsed.scheme}://{host}:{parsed.port}"
    return f"{parsed.scheme}://{host}"


def _auth_headers(url: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if url.startswith("https://"):
        token = id_token.fetch_id_token(GoogleAuthRequest(), _service_audience(url))
        headers["Authorization"] = f"Bearer {token}"
    ctx = TRACE_CTX.get() or {}
    for k, v in (ctx.get("trace_headers") or {}).items():
        if v:
            headers[k] = v
    return headers


def _emit_sse(event_type: str, payload: dict[str, Any]) -> None:
    ctx = TRACE_CTX.get()
    if ctx and ctx.get("queue") is not None:
        ctx["queue"].put_nowait({"event": event_type, "data": payload})


def _record_hop(hop: dict[str, Any]) -> None:
    ctx = TRACE_CTX.get()
    if ctx is not None:
        ctx["hops"].append(hop)


def _extract_agent_reply(a2a_json: dict[str, Any]) -> str:
    result = a2a_json.get("result", {})
    if not isinstance(result, dict):
        return json.dumps(a2a_json)

    # 1. Prefer final status message if present
    status_msg = (result.get("status") or {}).get("message") or {}
    status_texts = [
        p["text"]
        for p in status_msg.get("parts", [])
        if isinstance(p, dict) and isinstance(p.get("text"), str) and p["text"].strip()
    ]
    if status_texts:
        return "\n".join(status_texts)

    # 2. Next prefer text parts in artifacts
    artifact_texts: list[str] = []
    for art in result.get("artifacts", []) or []:
        for p in art.get("parts", []) or []:
            if isinstance(p, dict) and isinstance(p.get("text"), str) and p["text"].strip():
                artifact_texts.append(p["text"])
    if artifact_texts:
        return "\n".join(artifact_texts)

    # 3. Fallback: walk history for latest agent text
    for msg in reversed(result.get("history", []) or []):
        if msg.get("role") in ("agent", "ROLE_AGENT"):
            texts = [
                p["text"]
                for p in msg.get("parts", [])
                if isinstance(p, dict) and isinstance(p.get("text"), str) and p["text"].strip()
            ]
            if texts:
                return "\n".join(texts)

    return json.dumps(result)[:800]


async def discover_agent_card(agent_name: str, base_url: str, force_refresh: bool = False) -> dict[str, Any]:
    base_url = base_url.rstrip("/")
    if not force_refresh and base_url in _CARD_CACHE:
        return _CARD_CACHE[base_url]

    card_url = f"{base_url}/.well-known/agent-card.json"
    _emit_sse("status", {"stage": "a2a_discovery", "agent": agent_name, "message": f"Discovering Agent Card for {agent_name}..."})

    t0 = time.perf_counter()
    try:
        headers = _auth_headers(card_url)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(card_url, headers=headers)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        resp.raise_for_status()
        card = resp.json()
        _CARD_CACHE[base_url] = card

        _record_hop(
            {
                "hop_type": "A2A_DISCOVERY",
                "target": agent_name,
                "url": card_url,
                "method": "GET /.well-known/agent-card.json",
                "http_status": resp.status_code,
                "ok": True,
                "latency_ms": elapsed_ms,
                "request_bytes": 0,
                "response_bytes": len(resp.content),
            }
        )
        return card
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        _record_hop(
            {
                "hop_type": "A2A_DISCOVERY",
                "target": agent_name,
                "url": card_url,
                "method": "GET /.well-known/agent-card.json",
                "http_status": getattr(getattr(exc, "response", None), "status_code", 0),
                "ok": False,
                "latency_ms": elapsed_ms,
                "request_bytes": 0,
                "response_bytes": 0,
                "error": str(exc),
            }
        )
        raise


async def send_a2a_task(agent_name: str, base_url: str, prompt: str) -> dict[str, Any]:
    """Discover helper Agent Card (if uncached) and send a JSON-RPC 2.0 A2A message/send request."""
    ctx = TRACE_CTX.get() or {}
    timeout_s = float(ctx.get("timeout_s") or os.getenv("A2A_TIMEOUT_SECONDS", "20.0"))
    base_url = base_url.rstrip("/")

    # Step 1: Discover Agent Card
    try:
        card = await discover_agent_card(agent_name, base_url)
        rpc_url = (card.get("url") or base_url).rstrip("/").replace(":443/", "/").removesuffix(":443")
        # Safety check: if a Cloud Run helper still advertises localhost in its card, route to its configured base_url
        if base_url.startswith("https://") and rpc_url.startswith("http://"):
            rpc_url = base_url
    except Exception as exc:
        err_msg = f"Helper agent '{agent_name}' is unreachable during A2A discovery: {exc}"
        logger.error(err_msg)
        _emit_sse("warning", {"agent": agent_name, "message": err_msg})
        return {"ok": False, "agent": agent_name, "error": err_msg}

    # Step 2: Send A2A JSON-RPC 2.0 message/send
    task_req_id = f"vcucue-{uuid.uuid4().hex[:8]}"
    payload = {
        "jsonrpc": "2.0",
        "id": task_req_id,
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": uuid.uuid4().hex,
                "parts": [{"kind": "text", "text": prompt}],
            }
        },
    }
    raw_body = json.dumps(payload).encode("utf-8")
    _emit_sse(
        "status",
        {
            "stage": "a2a_call",
            "agent": agent_name,
            "task_id": task_req_id,
            "message": f"Sending A2A task ({task_req_id}) to {agent_name}...",
        },
    )

    t0 = time.perf_counter()
    try:
        headers = _auth_headers(rpc_url)
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(rpc_url, content=raw_body, headers=headers)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        resp.raise_for_status()
        resp_json = resp.json()

        if "error" in resp_json:
            raise RuntimeError(f"A2A JSON-RPC error: {resp_json['error']}")

        reply_text = _extract_agent_reply(resp_json)
        hop = {
            "hop_type": "A2A_JSONRPC",
            "target": agent_name,
            "url": rpc_url,
            "task_id": task_req_id,
            "method": "message/send",
            "http_status": resp.status_code,
            "ok": True,
            "latency_ms": elapsed_ms,
            "request_bytes": len(raw_body),
            "response_bytes": len(resp.content),
        }
        _record_hop(hop)
        _emit_sse(
            "hop_done",
            {
                "agent": agent_name,
                "ok": True,
                "latency_ms": elapsed_ms,
                "request_bytes": len(raw_body),
                "response_bytes": len(resp.content),
                "message": f"{agent_name} replied in {elapsed_ms} ms ({len(resp.content)} B)",
            },
        )
        return {"ok": True, "agent": agent_name, "latency_ms": elapsed_ms, "reply": reply_text}

    except httpx.TimeoutException:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        err_msg = f"Timeout after {elapsed_ms} ms waiting for {agent_name} (limit={timeout_s}s)."
        logger.warning(err_msg)
        _record_hop(
            {
                "hop_type": "A2A_JSONRPC",
                "target": agent_name,
                "url": rpc_url,
                "task_id": task_req_id,
                "method": "message/send",
                "http_status": 504,
                "ok": False,
                "latency_ms": elapsed_ms,
                "request_bytes": len(raw_body),
                "response_bytes": 0,
                "error": err_msg,
            }
        )
        _emit_sse("warning", {"agent": agent_name, "message": err_msg})
        return {"ok": False, "agent": agent_name, "error": err_msg}

    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        status_code = getattr(getattr(exc, "response", None), "status_code", 502)
        err_msg = f"A2A call to {agent_name} failed ({status_code}): {exc}"
        logger.error(err_msg)
        _record_hop(
            {
                "hop_type": "A2A_JSONRPC",
                "target": agent_name,
                "url": rpc_url,
                "task_id": task_req_id,
                "method": "message/send",
                "http_status": status_code,
                "ok": False,
                "latency_ms": elapsed_ms,
                "request_bytes": len(raw_body),
                "response_bytes": 0,
                "error": err_msg,
            }
        )
        _emit_sse("warning", {"agent": agent_name, "message": err_msg})
        return {"ok": False, "agent": agent_name, "error": err_msg}
