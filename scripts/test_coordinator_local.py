import json
import httpx

BASE = "http://127.0.0.1:8080"


def main() -> None:
    # 1. Health & live Agent Card discovery
    h = httpx.get(f"{BASE}/health", timeout=10.0)
    h.raise_for_status()
    print("[HEALTH OK]", h.json())

    cards = httpx.get(f"{BASE}/api/agents", timeout=15.0)
    cards.raise_for_status()
    print("[AGENTS DISCOVERED]", json.dumps(cards.json(), indent=2))

    # 2. Safety block test (RamBucks / paid ticket)
    r_block = httpx.post(
        f"{BASE}/api/chat",
        json={"message": "Use my RamBucks to buy a ticket to EVT-106 basketball night."},
        timeout=30.0,
    )
    r_block.raise_for_status()
    data_block = r_block.json()
    assert data_block["blocked"] is True, "Expected RamBucks request to be blocked!"
    print(f"\n[PASS] Safety Guardrail blocked ({data_block['rule_triggered']}): {data_block['reply'][:120]}...")

    # 3. Full multi-agent SSE streaming test (Events + Schedule + Walking Nav + Free RSVP)
    print("\n[TEST] Streaming SSE multi-agent orchestration (POST /chat)...")
    prompt = (
        "What free VCU events happen on Thursday after my class ends? "
        "Check my Thursday schedule, tell me the walking time from my class building to the events, "
        "and RSVP me to EVT-101."
    )
    sse_events = []
    with httpx.stream(
        "POST",
        f"{BASE}/chat",
        json={"message": prompt, "student_alias": "demo_grad_01"},
        timeout=90.0,
    ) as resp:
        resp.raise_for_status()
        ev_type = None
        for line in resp.iter_lines():
            if line.startswith("event:"):
                ev_type = line[6:].strip()
            elif line.startswith("data:"):
                payload = json.loads(line[5:].strip())
                sse_events.append((ev_type, payload))
                if ev_type in ("status", "hop_done", "warning"):
                    print(f"  [SSE {ev_type}] {payload.get('message')}")
                elif ev_type == "final":
                    m = payload["metrics"]
                    print(
                        f"\n[PASS] Multi-Agent SSE Complete | {m['total_latency_ms']} ms | "
                        f"hops={m['hop_count']} | req={m['total_request_bytes']}B resp={m['total_response_bytes']}B"
                    )
                    print("Reply:\n" + payload["reply"])


if __name__ == "__main__":
    main()
