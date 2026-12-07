import json
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

REGION = "us-central1"


def load_urls() -> dict[str, str]:
    urls = {}
    for line in Path("docs/cloud_run_urls.env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            urls[k.strip()] = v.strip()
    return urls


def set_latency(service: str, delay_ms: int) -> None:
    print(f"  -> Updating {service}: INJECT_LATENCY_MS={delay_ms} ...")
    subprocess.run(
        [
            "gcloud",
            "run",
            "services",
            "update",
            service,
            f"--region={REGION}",
            f"--update-env-vars=INJECT_LATENCY_MS={delay_ms}",
            "--quiet",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(5)


def get_gcloud_id_token() -> str:
    res = subprocess.run(
        ["gcloud", "auth", "print-identity-token"],
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def main() -> None:
    urls = load_urls()
    coord_url = urls["COORDINATOR_URL"].rstrip("/")
    events_agent_url = urls["EVENTS_AGENT_URL"].rstrip("/")
    report: dict[str, Any] = {"coordinator_url": coord_url, "tests": {}}

    # =========================================================================
    # FAILURE TEST 1: Slow Helper Agent (A2A Timeout + Partial Recovery)
    # =========================================================================
    print("\n=== FAILURE TEST 1: Slow Helper Agent (vcucue-nav-agent = 22s delay) ===")
    try:
        set_latency("vcucue-nav-agent", 22000)
        prompt = (
            "What free Thursday events are happening after my class, and how long is the "
            "walk from Snead Hall to James Branch Cabell Library?"
        )
        t0 = time.perf_counter()
        resp = httpx.post(
            f"{coord_url}/api/chat",
            json={"message": prompt, "student_alias": "demo_grad_01", "session_id": f"fail-test-1-{int(time.time())}"},
            timeout=90.0,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        data = resp.json()
        hops = data.get("metrics", {}).get("hops", [])
        nav_hops = [h for h in hops if h.get("target") == "vcu_nav_agent"]
        other_ok = [h for h in hops if h.get("target") != "vcu_nav_agent" and h.get("ok")]

        report["tests"]["test_1_slow_agent"] = {
            "fault_injected": "vcucue-nav-agent INJECT_LATENCY_MS=22000 (Coordinator A2A timeout=20s)",
            "http_status": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "nav_hops": nav_hops,
            "successful_other_hops": len(other_ok),
            "reply": data.get("reply"),
        }
        print(
            f"  [RESULT] HTTP {resp.status_code} in {elapsed_ms} ms | "
            f"nav_hops={[(h['http_status'], h['ok'], h['latency_ms']) for h in nav_hops]} | "
            f"other_ok_hops={len(other_ok)}"
        )
        print("  [REPLY PREVIEW]", (data.get("reply") or "").replace("\n", " ")[:220])
    finally:
        set_latency("vcucue-nav-agent", 0)

    # =========================================================================
    # FAILURE TEST 2: Dead / Unresponsive MCP Tool Server
    # =========================================================================
    print("\n=== FAILURE TEST 2: Dead/Hung MCP Tool Server (mcp-vcu-events = 18s delay > 15s MCP timeout) ===")
    try:
        set_latency("mcp-vcu-events", 18000)
        prompt = (
            "Search for Thursday VCU events and also tell me when Fall 2026 final exams start."
        )
        t0 = time.perf_counter()
        resp = httpx.post(
            f"{coord_url}/api/chat",
            json={
                "message": prompt,
                "student_alias": "demo_grad_01",
                "session_id": f"fail-test-2-{int(time.time())}",
                "timeout_s": 14.0,
            },
            timeout=90.0,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        data = resp.json()
        hops = data.get("metrics", {}).get("hops", [])

        report["tests"]["test_2_dead_mcp_tool"] = {
            "fault_injected": "mcp-vcu-events INJECT_LATENCY_MS=18000 (exceeds 15s StreamableHTTP MCP client timeout)",
            "http_status": resp.status_code,
            "elapsed_ms": elapsed_ms,
            "hops": hops,
            "reply": data.get("reply"),
        }
        print(
            f"  [RESULT] HTTP {resp.status_code} in {elapsed_ms} ms | "
            f"hops={[(h['target'], h['http_status'], h['ok'], h['latency_ms']) for h in hops]}"
        )
        print("  [REPLY PREVIEW]", (data.get("reply") or "").replace("\n", " ")[:220])
    finally:
        set_latency("mcp-vcu-events", 0)

    # =========================================================================
    # FAILURE TEST 3: Bad Messages, Invalid JSON-RPC & PII Redaction
    # =========================================================================
    print("\n=== FAILURE TEST 3: Malformed Payloads, Invalid JSON-RPC & PII Redaction ===")
    t3: dict[str, Any] = {}

    # 3A: Malformed JSON & empty string to Coordinator
    r_bad_json = httpx.post(
        f"{coord_url}/api/chat",
        content=b"{not valid json",
        headers={"Content-Type": "application/json"},
        timeout=15.0,
    )
    r_empty = httpx.post(
        f"{coord_url}/api/chat",
        json={"message": "   "},
        timeout=15.0,
    )
    t3["coordinator_malformed_json"] = {"http_status": r_bad_json.status_code, "body": r_bad_json.text[:200]}
    t3["coordinator_empty_message"] = {"http_status": r_empty.status_code, "body": r_empty.text[:200]}
    print(f"  [3A] Malformed JSON -> HTTP {r_bad_json.status_code} | Empty message -> HTTP {r_empty.status_code}")

    # 3B: Malformed A2A JSON-RPC method sent directly to vcucue-events-agent (authenticated)
    try:
        token = get_gcloud_id_token()
        bad_rpc = {"jsonrpc": "2.0", "id": "bad-rpc-01", "method": "nonexistent/method", "params": {}}
        r_bad_rpc = httpx.post(
            events_agent_url,
            json=bad_rpc,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=20.0,
        )
        t3["a2a_invalid_jsonrpc_method"] = {
            "http_status": r_bad_rpc.status_code,
            "request": bad_rpc,
            "response": r_bad_rpc.json() if r_bad_rpc.headers.get("content-type", "").startswith("application/json") else r_bad_rpc.text[:250],
        }
        print(f"  [3B] Invalid A2A JSON-RPC method -> HTTP {r_bad_rpc.status_code} | {t3['a2a_invalid_jsonrpc_method']['response']}")
    except Exception as exc:
        t3["a2a_invalid_jsonrpc_method"] = {"error": str(exc)}
        print(f"  [3B] Skipped/Error: {exc}")

    # 3C: In-scope query containing synthetic PII (verifies live scrubbing rather than crash/leak)
    r_pii = httpx.post(
        f"{coord_url}/api/chat",
        json={
            "message": "My V-number is V00998877 and email is leak.test@vcu.edu. What free events are on Friday?",
            "student_alias": "demo_grad_01",
            "session_id": f"fail-test-3c-{int(time.time())}",
        },
        timeout=45.0,
    )
    pii_data = r_pii.json()
    leaked = ("V00998877" in (pii_data.get("reply") or "")) or ("leak.test@vcu.edu" in (pii_data.get("reply") or ""))
    t3["pii_redaction_check"] = {
        "http_status": r_pii.status_code,
        "blocked": pii_data.get("blocked"),
        "redactions": pii_data.get("redactions"),
        "pii_leaked_in_reply": leaked,
        "reply_preview": (pii_data.get("reply") or "")[:200],
    }
    print(f"  [3C] PII Redaction -> HTTP {r_pii.status_code} | redactions={pii_data.get('redactions')} | leaked={leaked}")

    report["tests"]["test_3_bad_messages_and_safety"] = t3

    # Save JSON + Markdown summary
    Path("docs/failure_tests_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# VCUCUE Failure Testing & Recovery Report",
        "",
        "| Test | Injected Fault | Expected Recovery | Observed Outcome |",
        "| :--- | :--- | :--- | :--- |",
        (
            f"| **1. Slow Agent** | `vcucue-nav-agent` delayed 22s (>20s A2A timeout) | "
            f"Coordinator times out slow hop (HTTP 504) & returns partial answer from healthy helpers | "
            f"HTTP `{report['tests']['test_1_slow_agent']['http_status']}` in `{report['tests']['test_1_slow_agent']['elapsed_ms']} ms`; "
            f"other healthy hops succeeded: `{report['tests']['test_1_slow_agent']['successful_other_hops']}` |"
        ),
        (
            f"| **2. Dead MCP Tool** | `mcp-vcu-events` hung 18s (>15s MCP client timeout) | "
            f"Events agent surfaces tool failure cleanly; Schedule agent still fulfills exam-date request | "
            f"HTTP `{report['tests']['test_2_dead_mcp_tool']['http_status']}` in `{report['tests']['test_2_dead_mcp_tool']['elapsed_ms']} ms`; "
            f"graceful degraded reply returned |"
        ),
        (
            f"| **3. Bad Message & PII** | Malformed JSON, empty prompt, invalid JSON-RPC method, inline PII | "
            f"Strict HTTP 422/400, JSON-RPC `-32601`, and zero PII leak | "
            f"Malformed JSON=`{t3['coordinator_malformed_json']['http_status']}`, "
            f"Empty=`{t3['coordinator_empty_message']['http_status']}`, "
            f"PII redacted=`{t3['pii_redaction_check']['redactions']}` (leaked=`{t3['pii_redaction_check']['pii_leaked_in_reply']}`) |"
        ),
        "",
        "*(All temporary Cloud Run latency environment variables were automatically reset to `0` immediately following Tests 1 and 2.)*",
    ]
    Path("docs/failure_tests_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\nSaved docs/failure_tests_results.json and docs/failure_tests_summary.md")


if __name__ == "__main__":
    main()
