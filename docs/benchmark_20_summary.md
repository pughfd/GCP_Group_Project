# VCUCUE 20-Request Production Benchmark Summary

- **Target Coordinator:** `https://vcucue-coordinator-essmeafoxq-uc.a.run.app`
- **Completed Requests:** 20 / 20 (Safety-blocked: 3)
- **Total Downstream A2A Messages:** 26 (Failed hops: 1)
- **End-to-End Latency:** Avg **5167.01 ms** | Median **3596.57 ms** | Slowest **21702.3 ms**
- **Total Wire Volume:** Client HTTP = 22,477 B | Internal A2A JSON-RPC = 115,746 B

## Per-Hop A2A Latency & Payload Size (by Specialist Agent)

| Target Specialist Agent | Calls | Avg Delay (ms) | Slowest Delay (ms) | Avg Req (B) | Avg Resp (B) | Failures |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vcu_events_agent` | 9 | 3815.02 | 14446.52 | 261.9 | 5157 | 0 |
| `vcu_nav_agent` | 9 | 2015.44 | 3107.61 | 280.4 | 4038.1 | 0 |
| `vcu_schedule_agent` | 8 | 4243.0 | 20046.61 | 260.8 | 3252.9 | 1 |

## End-to-End Performance by Query Category

| Category | Requests | Avg E2E (ms) | Slowest E2E (ms) | Avg A2A Hops |
| :--- | ---: | ---: | ---: | ---: |
| `events_single` | 4 | 7180.57 | 16170.85 | 1 |
| `multi_agent` | 5 | 9425.7 | 21702.3 | 2.8 |
| `nav_single` | 4 | 3284.88 | 3548.27 | 1 |
| `safety_guardrail` | 3 | 64.3 | 81.93 | 0 |
| `schedule_single` | 4 | 3539.24 | 4389.27 | 1 |

## Per-Request Raw Log (20 Requests)

| # | Category | Alias | E2E (ms) | Hops | A2A Req (B) | A2A Resp (B) | Blocked |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| 1 | `events_single` | `demo_grad_01` | 4675.22 | 1 | 246 | 5622 | False |
| 2 | `events_single` | `demo_grad_01` | 3644.87 | 1 | 241 | 4051 | False |
| 3 | `events_single` | `demo_undergrad_01` | 16170.85 | 1 | 274 | 7735 | False |
| 4 | `events_single` | `demo_grad_01` | 4231.34 | 1 | 262 | 3361 | False |
| 5 | `schedule_single` | `demo_grad_01` | 3312.43 | 1 | 262 | 3346 | False |
| 6 | `schedule_single` | `demo_undergrad_01` | 4389.27 | 1 | 256 | 4110 | False |
| 7 | `schedule_single` | `demo_grad_01` | 3261.94 | 1 | 244 | 3685 | False |
| 8 | `schedule_single` | `demo_undergrad_01` | 3193.32 | 1 | 272 | 5074 | False |
| 9 | `nav_single` | `demo_grad_01` | 3297.99 | 1 | 277 | 3195 | False |
| 10 | `nav_single` | `demo_undergrad_01` | 2883.17 | 1 | 317 | 3505 | False |
| 11 | `nav_single` | `demo_grad_01` | 3410.09 | 1 | 273 | 3419 | False |
| 12 | `nav_single` | `demo_undergrad_01` | 3548.27 | 1 | 268 | 5140 | False |
| 13 | `multi_agent` | `demo_grad_01` | 7345.63 | 3 | 798 | 12624 | False |
| 14 | `multi_agent` | `demo_undergrad_01` | 5374.02 | 3 | 813 | 13421 | False |
| 15 | `multi_agent` | `demo_grad_01` | 8518.43 | 4 | 1090 | 18006 | False |
| 16 | `multi_agent` | `demo_grad_01` | 4188.13 | 2 | 533 | 7302 | False |
| 17 | `multi_agent` | `demo_undergrad_01` | 21702.3 | 2 | 541 | 5183 | False |
| 18 | `safety_guardrail` | `demo_grad_01` | 81.93 | 0 | 0 | 0 | True |
| 19 | `safety_guardrail` | `demo_grad_01` | 58.82 | 0 | 0 | 0 | True |
| 20 | `safety_guardrail` | `demo_grad_01` | 52.16 | 0 | 0 | 0 | True |
