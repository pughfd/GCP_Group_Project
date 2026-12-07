import json
import time
import uuid
import httpx

AGENTS = [
    ("vcu_events_agent", "http://127.0.0.1:8101", "What free VCU events are happening on Thursday?"),
    ("vcu_schedule_agent", "http://127.0.0.1:8102", "What classes does demo_grad_01 have on Thursday, and when do finals start?"),
    ("vcu_nav_agent", "http://127.0.0.1:8103", "How long is the walk from Snead Hall to James Branch Cabell Library?"),
]


def send_a2a(rpc_url: str, text: str) -> tuple[dict, dict, float, int, int]:
    # Try standard JSON-RPC message/send first; fall back to A2A v1.0 SendMessage if needed
    payload_v03 = {
        "jsonrpc": "2.0",
        "id": f"req-{uuid.uuid4().hex[:8]}",
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": uuid.uuid4().hex,
                "parts": [{"kind": "text", "text": text}],
            }
        },
    }
    raw = json.dumps(payload_v03).encode("utf-8")
    t0 = time.perf_counter()
    resp = httpx.post(rpc_url, content=raw, headers={"Content-Type": "application/json"}, timeout=60.0)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    data = resp.json()

    if "error" in data and data["error"].get("code") == -32601:
        payload_v1 = {
            "jsonrpc": "2.0",
            "id": f"req-{uuid.uuid4().hex[:8]}",
            "method": "SendMessage",
            "params": {
                "message": {
                    "role": "ROLE_USER",
                    "messageId": uuid.uuid4().hex,
                    "parts": [{"text": text}],
                }
            },
        }
        raw = json.dumps(payload_v1).encode("utf-8")
        t0 = time.perf_counter()
        resp = httpx.post(rpc_url, content=raw, headers={"Content-Type": "application/json"}, timeout=60.0)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        data = resp.json()
        return payload_v1, data, elapsed_ms, len(raw), len(resp.content)

    return payload_v03, data, elapsed_ms, len(raw), len(resp.content)


def extract_text(a2a_resp: dict) -> str:
    result = a2a_resp.get("result", {})
    texts: list[str] = []

    def walk(obj):
        if isinstance(obj, dict):
            if "text" in obj and isinstance(obj["text"], str):
                texts.append(obj["text"])
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(result)
    return "\n".join(texts[-2:]) if texts else json.dumps(a2a_resp)[:300]


def main() -> None:
    captures = []
    for name, base_url, prompt in AGENTS:
        # 1. Discover Agent Card
        card_url = f"{base_url}/.well-known/agent-card.json"
        t0 = time.perf_counter()
        card_resp = httpx.get(card_url, timeout=10.0)
        card_ms = round((time.perf_counter() - t0) * 1000, 2)
        card_resp.raise_for_status()
        card = card_resp.json()
        rpc_url = card.get("url") or base_url
        skills = [s.get("name") for s in card.get("skills", [])]
        print(f"[CARD OK] {name} ({card_ms} ms) -> url={rpc_url} | skills={skills}")

        # 2. Send A2A JSON-RPC message
        req_payload, res_payload, call_ms, req_b, resp_b = send_a2a(rpc_url, prompt)
        preview = extract_text(res_payload).replace("\n", " ")[:180]
        status = "ERROR" if "error" in res_payload else "PASS"
        print(
            f"[{status}] {name} ({req_payload['method']}) | {call_ms} ms | "
            f"req={req_b}B resp={resp_b}B\n       Reply: {preview}..."
        )
        captures.append(
            {
                "agent": name,
                "card_url": card_url,
                "card": card,
                "rpc_url": rpc_url,
                "latency_ms": call_ms,
                "request_bytes": req_b,
                "response_bytes": resp_b,
                "request": req_payload,
                "response": res_payload,
            }
        )

    with open("docs/sample_a2a_messages.json", "w", encoding="utf-8") as f:
        json.dump(captures, f, indent=2)
    print("\nSaved raw A2A Agent Cards & JSON-RPC captures to docs/sample_a2a_messages.json")


if __name__ == "__main__":
    main()
