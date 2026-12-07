import asyncio
import logging
import os
from urllib.parse import urlparse

import uvicorn
from dotenv import load_dotenv
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import id_token
from starlette.requests import Request
from starlette.responses import JSONResponse

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [vcu-events-agent] %(levelname)s %(message)s",
)
logger = logging.getLogger("vcu-events-agent")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MCP_URL = os.getenv("EVENTS_MCP_URL", "http://127.0.0.1:8001/mcp")
PORT = int(os.getenv("PORT", "8101"))


def _service_audience(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.port and parsed.port not in (80, 443):
        return f"{parsed.scheme}://{host}:{parsed.port}"
    return f"{parsed.scheme}://{host}"


def _cloud_run_headers(_ctx=None) -> dict[str, str]:
    if not MCP_URL.startswith("https://"):
        return {}
    token = id_token.fetch_id_token(GoogleAuthRequest(), _service_audience(MCP_URL))
    return {"Authorization": f"Bearer {token}"}


events_toolset = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=MCP_URL,
        headers=_cloud_run_headers(),
        timeout=15.0,
    ),
    header_provider=_cloud_run_headers,
    tool_filter=["search_events", "get_event_details", "rsvp_event", "list_rsvps"],
)

root_agent = LlmAgent(
    name="vcu_events_agent",
    model=MODEL,
    description=(
        "VCU campus events specialist. Searches Fall 2026 VCU-sponsored events for undergrad "
        "and graduate students, checks event details, lists RSVPs, and submits RSVPs for free events."
    ),
    instruction="""You are the VCU Events Specialist agent for VCUCUE.
Rules:
1. Always call your MCP tools to answer questions about VCU Fall 2026 events or RSVPs; never invent events or confirmation codes.
2. When returning events, include event_id, title, day_of_week, date, start_time, end_time, building, room, cost, and whether RSVP is enabled.
3. Default student_alias to 'demo_grad_01' unless another synthetic demo alias (like 'demo_undergrad_01') is explicitly specified.
4. NEVER process payments, RamBucks, credit cards, or paid ticket purchases. If an event is paid, clearly explain the policy block returned by the tool.
5. Keep answers concise, factual, and ready for the Coordinator agent to combine with schedule and walking-time data.""",
    tools=[events_toolset],
)

public_host = os.getenv("PUBLIC_HOST", "127.0.0.1")
public_port = int(os.getenv("PUBLIC_PORT", str(PORT)))
public_protocol = os.getenv("PUBLIC_PROTOCOL", "http")

app = to_a2a(
    root_agent,
    host=public_host,
    port=public_port,
    protocol=public_protocol,
)


class LatencyInjectionMiddleware:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            delay_ms = int(os.getenv("INJECT_LATENCY_MS", "0"))
            if delay_ms > 0 and path not in ("/health", "/.well-known/agent-card.json"):
                logger.warning("Injecting artificial A2A latency: %d ms", delay_ms)
                await asyncio.sleep(delay_ms / 1000.0)
        await self.asgi_app(scope, receive, send)


app.add_middleware(LatencyInjectionMiddleware)


async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "agent": "vcu_events_agent", "mcp_url": MCP_URL})


app.add_route("/health", health, methods=["GET"])

if __name__ == "__main__":
    logger.info("Starting vcu_events_agent A2A server on 0.0.0.0:%d (MCP=%s)", PORT, MCP_URL)
    uvicorn.run(app, host="0.0.0.0", port=PORT)
