# VCUCUE — Autonomous Multi-Agent Campus Events System on GCP

**Course:** INFO 520 — Data Communications (Fall 2026 Capstone)  
**Live Web Chat App (Cloud Run):** https://vcucue-coordinator-essmeafoxq-uc.a.run.app  
**GCP Project:** `info520-data-comms-agent` (`us-central1`, Vertex AI `global`)

*(Note: Our earlier INFO 520 extra credit Flask application is preserved under Git tag `extra-credit-final` and archived in `archive_extra_credit/`.)*

## System Overview

**VCUCUE** ("When & Where for VC-YOU") is a student-facing campus events manager powered by **Google ADK**, **Agent-to-Agent (A2A)** JSON-RPC 2.0 over HTTPS, and **Model Context Protocol (MCP)** over Streamable HTTP. All student profiles, schedules, and events are **100% synthetic Fall 2026 data**.

| Cloud Run Service | Role | Protocol | Access & Service Account |
| :--- | :--- | :--- | :--- |
| `vcucue-coordinator` | Web Chat UI + ADK Coordinator + Safety Guardrail | Public HTTPS + **SSE**; A2A Client | Public; `sa-coordinator` (invokes 3 Helpers only) |
| `vcucue-events-agent` | Helper 1: VCU events search & free RSVPs | A2A Server + MCP Client | Private (`403` external); `sa-agent-events` |
| `vcucue-schedule-agent` | Helper 2: Fall 2026 deadlines & schedule conflict checks | A2A Server + MCP Client | Private (`403` external); `sa-agent-schedule` |
| `vcucue-nav-agent` | Helper 3: On-campus Monroe Park walking time estimates | A2A Server + MCP Client | Private (`403` external); `sa-agent-nav` |
| `mcp-vcu-events` | MCP Server 1: `search_events`, `get_event_details`, `rsvp_event`, `list_rsvps` | Streamable HTTP (`/mcp`) | Private (`403` external); `sa-mcp-events` + Secret Manager |
| `mcp-vcu-campus` | MCP Server 2: `get_student_schedule`, `get_academic_deadlines`, `estimate_walk_time`, `list_buildings` | Streamable HTTP (`/mcp`) | Private (`403` external); `sa-mcp-campus` |

## Security & Safety Guardrails

* **Transport & Identity:** Every service-to-service hop uses HTTPS (TLS) with per-service Cloud Run OIDC ID tokens and 6 dedicated least-privilege Service Accounts. Direct unauthenticated calls to Helpers and MCP servers return `403 Forbidden`.
* **Secrets Management:** Internal secrets (`vcu-internal-secret`) are stored in Google Cloud Secret Manager and mounted into Cloud Run rather than committed to source control.
* **Policy & PII Guardrail (`coordinator/safety.py`):** Short-circuits requests involving money/RamBucks/paid tickets, grades/GPAs/transcripts, health records, class add/drop, or credential extraction before downstream delegation, and redacts PII (V-numbers, emails, SSNs, card numbers) on input and output.

## Repository Layout

* `coordinator/` — FastAPI + ADK Coordinator, SSE web chat UI (`index.html`), A2A wire client, and safety guardrail
* `agents/` — 3 standalone ADK A2A helper agents (`events_agent`, `schedule_agent`, `nav_agent`)
* `mcp_servers/` — 2 standalone FastMCP Streamable HTTP servers (`vcu_events`, `vcu_campus`)
* `scripts/` — IAM/Secret Manager setup, Cloud Run deployment, local tests, 20-request benchmark, and 3 failure tests
* `docs/` — Captured wire messages (`sample_mcp_messages.json`, `sample_a2a_messages.json`), benchmark results (`benchmark_20_summary.md`), failure test results (`failure_tests_summary.md`), and Cloud Logging excerpt
* `TROUBLESHOOTING Log.md` — Full implementation and debugging log (Issues 0–6)

## Running & Testing

```bash
# Provision Secret Manager + 6 least-privilege Service Accounts
./scripts/setup_iam_and_secrets.sh

# Deploy all 6 services to Cloud Run and bind per-service IAM
./scripts/deploy_cloud_run.sh

# Run 20-request production benchmark & 3 failure recovery tests
python scripts/benchmark_20.py
python scripts/run_failure_tests.py
```

## AI Assistance Disclosure

Generative AI (Gemini) was used as an engineering pair-programmer during implementation to scaffold FastMCP server modules, Google ADK A2A agent wrappers, Cloud Run deployment scripts, automated benchmark/failure test harnesses, and troubleshooting diagnostics. All architecture decisions, VCU domain scoping, GCP IAM configurations, live deployments, and test verifications were executed and reviewed by the team.
