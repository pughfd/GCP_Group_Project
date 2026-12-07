import json
import time
import httpx

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


def mcp_call(url: str, payload: dict) -> dict:
    raw_req = json.dumps(payload).encode("utf-8")
    t0 = time.perf_counter()
    resp = httpx.post(url, content=raw_req, headers=HEADERS, timeout=15.0)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    resp.raise_for_status()

    # Streamable HTTP may return plain JSON or an SSE "data: {...}" frame
    body_text = resp.text.strip()
    if resp.headers.get("content-type", "").startswith("text/event-stream"):
        data_lines = [line[5:].strip() for line in body_text.splitlines() if line.startswith("data:")]
        parsed = json.loads(data_lines[-1]) if data_lines else {"raw": body_text}
    else:
        parsed = resp.json()

    return {
        "url": url,
        "http_status": resp.status_code,
        "content_type": resp.headers.get("content-type"),
        "latency_ms": elapsed_ms,
        "request_bytes": len(raw_req),
        "response_bytes": len(resp.content),
        "request": payload,
        "response": parsed,
    }


def main() -> None:
    captures = []

    # 1. Health checks
    for name, url in [
        ("mcp-vcu-events", "http://127.0.0.1:8001/health"),
        ("mcp-vcu-campus", "http://127.0.0.1:8002/health"),
    ]:
        r = httpx.get(url, timeout=5.0)
        r.raise_for_status()
        print(f"[HEALTH OK] {name}: {r.json()}")

    # 2. MCP JSON-RPC calls across both servers
    tests = [
        (
            "Events: tools/list",
            "http://127.0.0.1:8001/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        ),
        (
            "Events: search Thursday events",
            "http://127.0.0.1:8001/mcp",
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "search_events", "arguments": {"day_of_week": "Thursday"}},
            },
        ),
        (
            "Events: free RSVP (allowed)",
            "http://127.0.0.1:8001/mcp",
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "rsvp_event", "arguments": {"event_id": "EVT-101", "student_alias": "demo_grad_01"}},
            },
        ),
        (
            "Events: paid RSVP (policy block)",
            "http://127.0.0.1:8001/mcp",
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "rsvp_event", "arguments": {"event_id": "EVT-106", "student_alias": "demo_grad_01"}},
            },
        ),
        (
            "Campus: student schedule (Thursday)",
            "http://127.0.0.1:8002/mcp",
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "get_student_schedule", "arguments": {"student_alias": "demo_grad_01", "day_of_week": "Thursday"}},
            },
        ),
        (
            "Campus: walking time Snead Hall -> Cabell Library",
            "http://127.0.0.1:8002/mcp",
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "estimate_walk_time",
                    "arguments": {"origin_building": "Snead Hall", "destination_building": "Cabell Library"},
                },
            },
        ),
    ]

    for label, url, payload in tests:
        res = mcp_call(url, payload)
        captures.append({"label": label, **res})
        print(
            f"[PASS] {label} | {res['http_status']} | {res['latency_ms']} ms | "
            f"req={res['request_bytes']}B resp={res['response_bytes']}B"
        )

    with open("docs/sample_mcp_messages.json", "w", encoding="utf-8") as f:
        json.dump(captures, f, indent=2)
    print("\nSaved raw MCP JSON-RPC captures to docs/sample_mcp_messages.json")


if __name__ == "__main__":
    main()
