import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel

from a2a_client import TRACE_CTX, discover_agent_card, send_a2a_task
from safety import check_input_safety, check_output_safety

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [vcucue-coordinator] %(levelname)s %(message)s",
)
logger = logging.getLogger("vcucue-coordinator")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
PORT = int(os.getenv("PORT", "8080"))

EVENTS_AGENT_URL = os.getenv("EVENTS_AGENT_URL", "http://127.0.0.1:8101")
SCHEDULE_AGENT_URL = os.getenv("SCHEDULE_AGENT_URL", "http://127.0.0.1:8102")
NAV_AGENT_URL = os.getenv("NAV_AGENT_URL", "http://127.0.0.1:8103")


async def ask_events_agent(request_text: str) -> dict[str, Any]:
    """Delegate a VCU campus events search, event details lookup, RSVP submission, or RSVP list check to the VCU Events A2A helper agent."""
    return await send_a2a_task("vcu_events_agent", EVENTS_AGENT_URL, request_text)


async def ask_schedule_agent(request_text: str) -> dict[str, Any]:
    """Delegate a Fall 2026 academic calendar deadline lookup or synthetic student class schedule check to the VCU Schedule A2A helper agent."""
    return await send_a2a_task("vcu_schedule_agent", SCHEDULE_AGENT_URL, request_text)


async def ask_nav_agent(request_text: str) -> dict[str, Any]:
    """Delegate an on-campus VCU Monroe Park walking-time or building-list query to the VCU Campus Walking Navigation A2A helper agent."""
    return await send_a2a_task("vcu_nav_agent", NAV_AGENT_URL, request_text)


coordinator_agent = LlmAgent(
    name="vcucue_coordinator",
    model=MODEL,
    description="VCUCUE Coordinator agent that splits student campus questions across specialist A2A helper agents and combines their answers.",
    instruction="""You are VCUCUE ("When & Where for VC-YOU"), the Coordinator agent for VCU's multi-agent campus events assistant.

You have three remote specialist helper agents reachable over A2A:
1. `ask_events_agent`: searches Fall 2026 VCU-sponsored events, checks event details, submits RSVPs for FREE RSVP-enabled events, and lists RSVPs.
2. `ask_schedule_agent`: checks published Fall 2026 VCU academic deadlines and cross-references synthetic current-semester class schedules (default alias: `demo_grad_01`; also supports `demo_undergrad_01`).
3. `ask_nav_agent`: estimates ON-CAMPUS WALKING times and distances between VCU Monroe Park buildings and dorms.

Operating rules:
- Always delegate factual lookups and actions to the appropriate A2A helper agent(s); never make up VCU events, schedules, confirmation codes, or walking times.
- For multi-part questions (e.g., "Can I make it to Thursday events after class and RSVP?"), call all relevant helper agents—first find the events and class schedule, then check the walking time between the class building and event building, and submit the RSVP if requested and free.
- If a helper agent times out or is unavailable (`ok: false`), DO NOT fail silently: clearly note which specialist service was unavailable and still provide the best partial answer from the helper agents that succeeded.
- Scope boundaries: current semester (Fall 2026) only; on-campus walking only; no real student records; NEVER process payments/RamBucks, grades, health data, or class add/drop.
- Format your final response clearly and concisely with key times, locations, walk durations, and any RSVP confirmation IDs.""",
    tools=[ask_events_agent, ask_schedule_agent, ask_nav_agent],
)

session_service = InMemorySessionService()
runner = Runner(
    agent=coordinator_agent,
    app_name="vcucue",
    session_service=session_service,
)

app = FastAPI(title="VCUCUE — Multi-Agent Campus Support Coordinator")


class ChatRequest(BaseModel):
    message: str
    student_alias: str = "demo_grad_01"
    session_id: str | None = None
    timeout_s: float | None = None


def _log_structured_telemetry(record: dict[str, Any]) -> None:
    # Structured single-line JSON is automatically parsed by Google Cloud Logging
    print(json.dumps({"severity": "INFO", "component": "vcucue-coordinator", **record}), flush=True)


async def _run_orchestration(
    req: ChatRequest,
    queue: asyncio.Queue | None = None,
    trace_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    request_id = f"req-{uuid.uuid4().hex[:8]}"
    t0 = time.perf_counter()
    hops: list[dict[str, Any]] = []

    def emit(event_type: str, data: dict[str, Any]) -> None:
        if queue is not None:
            queue.put_nowait({"event": event_type, "data": data})

    # 1. Input Safety Guardrail
    emit("status", {"stage": "safety_in", "message": "Running input safety & PII check..."})
    safety_in = check_input_safety(req.message)
    if not safety_in.allowed:
        total_ms = round((time.perf_counter() - t0) * 1000, 2)
        result = {
            "request_id": request_id,
            "blocked": True,
            "rule_triggered": safety_in.rule_triggered,
            "reply": safety_in.blocked_reason,
            "redactions": [],
            "metrics": {
                "total_latency_ms": total_ms,
                "hop_count": 0,
                "total_request_bytes": 0,
                "total_response_bytes": 0,
                "hops": [],
            },
        }
        _log_structured_telemetry({"event": "chat_blocked", **result})
        emit("final", result)
        return result

    if safety_in.redactions:
        emit(
            "warning",
            {
                "agent": "safety_checker",
                "message": f"Redacted sensitive PII from input before delegation: {', '.join(safety_in.redactions)}",
            },
        )

    # 2. Run ADK Coordinator with per-request trace context
    emit("status", {"stage": "coordinating", "message": "Coordinator planning A2A delegation..."})
    ctx_payload = {
        "request_id": request_id,
        "hops": hops,
        "queue": queue,
        "timeout_s": req.timeout_s,
        "trace_headers": trace_headers or {},
    }
    token = TRACE_CTX.set(ctx_payload)
    try:
        sid = req.session_id or f"sess-{uuid.uuid4().hex[:8]}"
        user_id = req.student_alias or "demo_grad_01"
        existing = await session_service.get_session(app_name="vcucue", user_id=user_id, session_id=sid)
        if existing is None:
            await session_service.create_session(app_name="vcucue", user_id=user_id, session_id=sid)

        prompt_with_alias = f"[Synthetic student_alias: {user_id}]\n{safety_in.sanitized_text}"
        content = types.Content(role="user", parts=[types.Part.from_text(text=prompt_with_alias)])

        final_parts: list[str] = []
        async for event in runner.run_async(user_id=user_id, session_id=sid, new_message=content):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if getattr(part, "text", None):
                        final_parts.append(part.text)

        raw_reply = "\n".join(final_parts).strip() or "I could not complete your request right now."
    except Exception as exc:
        logger.exception("Coordinator execution error for %s", request_id)
        raw_reply = f"Coordinator encountered an unexpected error while orchestrating helpers: {exc}"
    finally:
        TRACE_CTX.reset(token)

    # 3. Output Safety Guardrail
    emit("status", {"stage": "safety_out", "message": "Verifying output against data-leak policies..."})
    safety_out = check_output_safety(raw_reply)
    all_redactions = sorted(set(safety_in.redactions + safety_out.redactions))

    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    metrics = {
        "total_latency_ms": total_ms,
        "hop_count": len(hops),
        "failed_hops": sum(1 for h in hops if not h.get("ok")),
        "total_request_bytes": sum(h.get("request_bytes", 0) for h in hops),
        "total_response_bytes": sum(h.get("response_bytes", 0) for h in hops),
        "hops": hops,
    }
    result = {
        "request_id": request_id,
        "blocked": False,
        "rule_triggered": None,
        "reply": safety_out.sanitized_text,
        "redactions": all_redactions,
        "metrics": metrics,
    }
    _log_structured_telemetry(
        {
            "event": "chat_completed",
            "request_id": request_id,
            "student_alias": req.student_alias,
            "redactions": all_redactions,
            "metrics": metrics,
        }
    )
    emit("final", result)
    return result


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> HTMLResponse:
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "vcucue-coordinator",
            "model": MODEL,
            "helpers": {
                "vcu_events_agent": EVENTS_AGENT_URL,
                "vcu_schedule_agent": SCHEDULE_AGENT_URL,
                "vcu_nav_agent": NAV_AGENT_URL,
            },
        }
    )


@app.get("/api/agents")
async def list_agent_cards() -> JSONResponse:
    """Live A2A discovery probe across all 3 helper agents."""
    targets = [
        ("vcu_events_agent", EVENTS_AGENT_URL),
        ("vcu_schedule_agent", SCHEDULE_AGENT_URL),
        ("vcu_nav_agent", NAV_AGENT_URL),
    ]
    cards = {}
    for name, url in targets:
        try:
            card = await discover_agent_card(name, url, force_refresh=True)
            cards[name] = {
                "status": "online",
                "name": card.get("name"),
                "description": card.get("description"),
                "skills": [s.get("name") for s in card.get("skills", [])],
            }
        except Exception as exc:
            cards[name] = {"status": "unreachable", "error": str(exc)}
    return JSONResponse({"agents": cards})


@app.post("/api/chat")
async def chat_json(req: ChatRequest, request: Request) -> JSONResponse:
    """Non-streaming JSON chat endpoint returning reply + full A2A hop metrics (used for benchmarking)."""
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="Field 'message' must be a non-empty string.")
    trace_hdrs = {
        k: request.headers[k]
        for k in ("x-cloud-trace-context", "traceparent")
        if k in request.headers
    }
    result = await _run_orchestration(req, queue=None, trace_headers=trace_hdrs)
    return JSONResponse(result)


@app.post("/chat")
async def chat_sse(req: ChatRequest, request: Request) -> StreamingResponse:
    """SSE streaming chat endpoint that pushes real-time A2A & safety status updates."""
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="Field 'message' must be a non-empty string.")

    trace_hdrs = {
        k: request.headers[k]
        for k in ("x-cloud-trace-context", "traceparent")
        if k in request.headers
    }
    queue: asyncio.Queue = asyncio.Queue()

    async def worker():
        try:
            await _run_orchestration(req, queue=queue, trace_headers=trace_hdrs)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(worker())

    async def event_stream():
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    logger.info("Starting VCUCUE Coordinator on 0.0.0.0:%d", PORT)
    uvicorn.run(app, host="0.0.0.0", port=PORT)
