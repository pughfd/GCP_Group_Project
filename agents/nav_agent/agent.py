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
    format="%(asctime)s [vcu-nav-agent] %(levelname)s %(message)s",
)
logger = logging.getLogger("vcu-nav-agent")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MCP_URL = os.getenv("CAMPUS_MCP_URL", "http://127.0.0.1:8002/mcp")
PORT = int(os.getenv("PORT", "8103"))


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


nav_toolset = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=MCP_URL,
        headers=_cloud_run_headers(),
        timeout=15.0,
    ),
    header_provider=_cloud_run_headers,
    tool_filter=["list_buildings", "estimate_walk_time"],
)

root_agent = LlmAgent(
    name="vcu_nav_agent",
    model=MODEL,
    description=(
        "VCU Monroe Park campus walking navigation specialist. Estimates on-campus walking "
        "times and sidewalk distances between VCU academic buildings, dorms, and event venues."
    ),
    instruction="""You are the VCU Campus Walking Navigation Specialist agent for VCUCUE.
Rules:
1. Always call your MCP tools (estimate_walk_time / list_buildings) to compute on-campus walking times; never guess distances.
2. Only ON-CAMPUS WALKING estimates between VCU Monroe Park buildings and dorms are supported.
3. If asked for driving times, off-campus commutes, or real-time traffic, clearly explain that driving and live traffic are on VCUCUE's future roadmap and offer on-campus walking times instead.
4. State the origin building, destination building, estimated walk minutes, and distance clearly.""",
    tools=[nav_toolset],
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
    return JSONResponse({"status": "ok", "agent": "vcu_nav_agent", "mcp_url": MCP_URL})


app.add_route("/health", health, methods=["GET"])

if __name__ == "__main__":
    logger.info("Starting vcu_nav_agent A2A server on 0.0.0.0:%d (MCP=%s)", PORT, MCP_URL)
    uvicorn.run(app, host="0.0.0.0", port=PORT)
