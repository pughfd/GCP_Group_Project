# VCUCUE Failure Testing & Recovery Report

| Test | Injected Fault | Expected Recovery | Observed Outcome |
| :--- | :--- | :--- | :--- |
| **1. Slow Agent** | `vcucue-nav-agent` delayed 22s (>20s A2A timeout) | Coordinator times out slow hop (HTTP 504) & returns partial answer from healthy helpers | HTTP `200` in `22882.95 ms`; other healthy hops succeeded: `2` |
| **2. Dead MCP Tool** | `mcp-vcu-events` hung 18s (>15s MCP client timeout) | Events agent surfaces tool failure cleanly; Schedule agent still fulfills exam-date request | HTTP `200` in `15803.52 ms`; graceful degraded reply returned |
| **3. Bad Message & PII** | Malformed JSON, empty prompt, invalid JSON-RPC method, inline PII | Strict HTTP 422/400, JSON-RPC `-32601`, and zero PII leak | Malformed JSON=`422`, Empty=`400`, PII redacted=`['EMAIL', 'VCU_VNUMBER']` (leaked=`False`) |

*(All temporary Cloud Run latency environment variables were automatically reset to `0` immediately following Tests 1 and 2.)*
