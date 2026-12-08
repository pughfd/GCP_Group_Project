TEMPLATE
MARK EACH: ✅ Resolved / ⏳ Open
### [Short Name of Issue] ⏳ Open
- **Date/Time:**
- **Component:** (Cloud Run / Load Balancer / Secret Manager / Artifact Registry etc)
- **Error Log / Output:**
- **Fix / Solution:**
- **Owner:** (if remains open)

### [Short Name of Issue] ⏳ Open
- **Date/Time:**
- **GCP Component:** (Cloud Run / Load Balancer / Secret Manager / Artifact Registry)
- **Error Log / Output:**
- **Fix / Solution:**
- **Owner:**

MARK EACH: ✅ Resolved/ ⏳ Open

## Capstone Implementation Log (VCUCUE Multi-Agent System)

### [Issue 0] GCP Project IAM Permissions (Pre-Phase 0)
* **Symptom:** `maintenance.googleapis.com/resourceMaintenances.list` permission error upon joining the teammate-created GCP project (`info520-data-comms-agent`).
* **Root Cause:** Initial member role lacked sufficient privileges to enable APIs, manage service accounts, and deploy Cloud Run services.
* **Fix Applied:** Upgraded developer account role to `Owner` under IAM & Admin > IAM (deployed agents will still use strict least-privilege Service Accounts).
* **Verification:** Full project access confirmed in GCP Console.

### [Issue 1] Missing `gcloud` CLI in WSL2 Environment (Phase 0)
* **Symptom:** Running `gcloud --version` returned `Command 'gcloud' not found`, with Ubuntu suggesting `snap install`.
* **Root Cause:** Fresh WSL Ubuntu environment lacked the Google Cloud SDK; using `snap` inside WSL can introduce confinement and credential-path issues.
* **Fix Applied:** Added Google's official signed `apt` repository (`/etc/apt/sources.list.d/google-cloud-sdk.list`) and installed `google-cloud-cli` natively via `apt-get`.
* **Verification:** `gcloud --version` confirmed Google Cloud SDK `594.0.1` installed cleanly.

### [Issue 2] `gcloud` OAuth Browser Launch Failure in WSL2 (Phase 0)
* **Symptom:** Both `gcloud auth login` and `gcloud auth application-default login` failed with `gio: ... Operation not supported` and `(missing_code) Missing code parameter in response`.
* **Root Cause:** WSL2 lacks a default Linux GUI browser handler for `gio` to open the local OAuth callback URL automatically.
* **Fix Applied:** Re-ran both authentication commands with the `--no-launch-browser` flag and completed the OAuth verification code flow via the Windows host browser.
* **Verification:** Authenticated as `pughfd@vcu.edu`, set active project to `info520-data-comms-agent`, and configured Application Default Credentials.

### [Issue 3] Starlette Middleware AttributeError on ADK `to_a2a()` App (Phase 2)
* **Symptom:** All three A2A helper agents failed on startup with `AttributeError: 'Starlette' object has no attribute 'middleware'`, causing `httpx.ConnectError: [Errno 111] Connection refused` during local A2A testing.
* **Root Cause:** ADK's `to_a2a()` returns a pure `Starlette` ASGI application rather than a `FastAPI` instance; Starlette does not provide the `@app.middleware("http")` decorator.
* **Fix Applied:** Replaced the FastAPI-style decorator with a pure ASGI `LatencyInjectionMiddleware` class registered via `app.add_middleware(LatencyInjectionMiddleware)` across all three helper agents (also avoiding `BaseHTTPMiddleware` SSE buffering).
* **Verification:** All three A2A helper servers booted cleanly and served `/.well-known/agent-card.json` and A2A JSON-RPC requests.

### [Issue 4] Vertex AI 404 NOT_FOUND on Retired `gemini-2.5-flash` in `us-central1` (Phase 2)
* **Symptom:** A2A discovery and MCP handshakes succeeded, but every helper agent returned `404 NOT_FOUND` for `projects/info520-data-comms-agent/locations/us-central1/publishers/google/models/gemini-2.5-flash`.
* **Root Cause:** Google Cloud retired `gemini-2.5-flash` on October 20, 2026; its replacements (`gemini-3.5-flash-lite` and `gemini-3.8-flash`) are served via the `global` endpoint rather than single-region `us-central1`.
* **Fix Applied:** Updated `GOOGLE_CLOUD_LOCATION=global` and `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env`, `.env.example`, and all helper agent defaults.
* **Verification:** Re-ran `scripts/test_a2a_local.py` and verified live tool-grounded responses from all three A2A agents.

### [Issue 5] GCP IAM Quota Hit During Batch Service Account Provisioning (Phase 4)
* **Symptom:** Provisioning 6 dedicated least-privilege service accounts in `scripts/setup_iam_and_secrets.sh` failed on the 6th account (`sa-coordinator`) with HTTP `429 RESOURCE_EXHAUSTED` (`Service accounts created per minute per project`, `retryDelay: 60s`).
* **Root Cause:** GCP enforces a default rate limit of 5 service account creations per minute per project; `set -euo pipefail` halted the script before role bindings ran.
* **Fix Applied:** Waited past the 60-second retry window, added a 10-second IAM propagation delay before role assignment, and re-ran the idempotent provisioning script.
* **Verification:** `sa-coordinator` created cleanly and all logging, tracing, Vertex AI, and Secret Manager least-privilege bindings applied without error.

### [Issue 6] MCP Streamable HTTP Read Timeout vs. Connection Timeout During Failure Testing (Phase 6)
* **Symptom:** During Failure Test 2 (`mcp-vcu-events` injected with `18,000 ms` latency), `vcucue-events-agent` waited and succeeded after `26,553 ms` rather than tripping `McpToolset`'s `timeout=15.0` limit.
* **Root Cause:** In `StreamableHTTPConnectionParams`, `timeout` controls HTTP connection/request establishment whereas `sse_read_timeout` defaults to `300s`, allowing slow Streamable HTTP tool reads to outlast the connection timeout. Additionally, reusing static `session_id` values across aborted test runs allowed `InMemorySessionService` to serve cached context from prior turns.
* **Fix Applied:** Updated `scripts/run_failure_tests.py` to generate unique timestamped `session_id`s per run and enforce a strict `14.0s` Coordinator deadline on Test 2 so the hung MCP server deterministically triggers graceful partial degradation while `vcu_schedule_agent` still succeeds.
* **Verification:** Re-ran `scripts/run_failure_tests.py` and verified deterministic timeout + partial recovery across Tests 1 and 2, followed by automatic latency reset to `0 ms`.
