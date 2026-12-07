import logging
import os
import time
import uuid
from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [mcp-vcu-events] %(levelname)s %(message)s",
)
logger = logging.getLogger("mcp-vcu-events")

mcp = FastMCP("VCU Events MCP Server")

# Synthetic Fall 2026 VCU-sponsored campus events (no real student records)
EVENTS: list[dict[str, Any]] = [
    {
        "event_id": "EVT-101",
        "title": "School of Business Graduate Networking Mixer",
        "category": "networking",
        "audience": "graduate",
        "day_of_week": "Thursday",
        "date": "2026-12-10",
        "start_time": "17:30",
        "end_time": "19:30",
        "building": "Snead Hall",
        "room": "Atrium (B1105)",
        "rsvp_enabled": True,
        "cost_usd": 0.0,
        "description": "Free mixer for VCU School of Business graduate students and local Richmond tech employers.",
    },
    {
        "event_id": "EVT-102",
        "title": "AI & Data Communications Study Jam",
        "category": "academic",
        "audience": "all",
        "day_of_week": "Thursday",
        "date": "2026-12-10",
        "start_time": "18:00",
        "end_time": "20:00",
        "building": "James Branch Cabell Library",
        "room": "Room 303",
        "rsvp_enabled": True,
        "cost_usd": 0.0,
        "description": "Drop-in finals prep and project review session hosted by the VCU Computing Club.",
    },
    {
        "event_id": "EVT-103",
        "title": "Rams Esports & Board Game Social",
        "category": "club",
        "audience": "all",
        "day_of_week": "Friday",
        "date": "2026-12-11",
        "start_time": "16:00",
        "end_time": "19:00",
        "building": "University Student Commons",
        "room": "Commonwealth Ballroom",
        "rsvp_enabled": True,
        "cost_usd": 0.0,
        "description": "Open social mixer with tabletop games, console stations, and free snacks.",
    },
    {
        "event_id": "EVT-104",
        "title": "Undergraduate Research & Internship Showcase",
        "category": "career",
        "audience": "undergraduate",
        "day_of_week": "Tuesday",
        "date": "2026-12-08",
        "start_time": "13:00",
        "end_time": "16:00",
        "building": "University Student Commons",
        "room": "Virginia Rooms A-D",
        "rsvp_enabled": True,
        "cost_usd": 0.0,
        "description": "Poster showcase and employer Q&A for all undergraduate majors.",
    },
    {
        "event_id": "EVT-105",
        "title": "Finals Week Midnight Pancake Breakfast",
        "category": "social",
        "audience": "all",
        "day_of_week": "Monday",
        "date": "2026-12-14",
        "start_time": "21:00",
        "end_time": "23:30",
        "building": "Shafer Court Dining Center",
        "room": "Main Dining Hall",
        "rsvp_enabled": False,
        "cost_usd": 0.0,
        "description": "Annual VCU tradition—free late-night breakfast during finals week. No RSVP required.",
    },
    {
        "event_id": "EVT-106",
        "title": "VCU Rams Basketball Student Ticket Night (Paid Event)",
        "category": "athletics",
        "audience": "all",
        "day_of_week": "Saturday",
        "date": "2026-12-12",
        "start_time": "19:00",
        "end_time": "21:30",
        "building": "Stuart C. Siegel Center",
        "room": "Main Arena",
        "rsvp_enabled": True,
        "cost_usd": 25.0,
        "description": "Ticketed VCU basketball game requiring paid checkout via VCU Athletics / RamBucks.",
    },
    {
        "event_id": "EVT-107",
        "title": "Wellness & De-Stress Yoga Before Finals",
        "category": "wellness",
        "audience": "all",
        "day_of_week": "Wednesday",
        "date": "2026-12-09",
        "start_time": "15:30",
        "end_time": "16:30",
        "building": "Cary Street Gym",
        "room": "Studio B",
        "rsvp_enabled": True,
        "cost_usd": 0.0,
        "description": "Free guided stretching and breathing session open to all VCU students.",
    },
]

# In-memory RSVP store keyed by fake student alias
RSVPS: dict[str, list[dict[str, Any]]] = {}


def _maybe_inject_latency() -> None:
    delay_ms = int(os.getenv("INJECT_LATENCY_MS", "0"))
    if delay_ms > 0:
        logger.warning("Injecting artificial latency: %d ms", delay_ms)
        time.sleep(delay_ms / 1000.0)


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "mcp-vcu-events",
            "secret_configured": bool(os.getenv("VCU_INTERNAL_SECRET")),
            "event_count": len(EVENTS),
        }
    )


@mcp.tool()
def search_events(
    query: str = "",
    category: str = "",
    day_of_week: str = "",
    audience: str = "all",
) -> dict[str, Any]:
    """Search Fall 2026 VCU-sponsored campus events by keyword, category, day of week, or audience (all/undergraduate/graduate)."""
    _maybe_inject_latency()
    q = query.strip().lower()
    cat = category.strip().lower()
    day = day_of_week.strip().lower()
    aud = audience.strip().lower()

    matches = []
    for ev in EVENTS:
        if q and q not in f"{ev['title']} {ev['description']} {ev['building']} {ev['category']}".lower():
            continue
        if cat and ev["category"].lower() != cat:
            continue
        if day and ev["day_of_week"].lower() != day:
            continue
        if aud and aud != "all" and ev["audience"] not in ("all", aud):
            continue
        matches.append(ev)

    logger.info("search_events(query=%r, day=%r) -> %d matches", query, day_of_week, len(matches))
    return {"semester": "Fall 2026", "count": len(matches), "events": matches}


@mcp.tool()
def get_event_details(event_id: str) -> dict[str, Any]:
    """Fetch complete details for a single VCU event by event_id (e.g., EVT-101)."""
    _maybe_inject_latency()
    target = event_id.strip().upper()
    for ev in EVENTS:
        if ev["event_id"] == target:
            return {"found": True, "event": ev}
    return {"found": False, "error": f"Event '{event_id}' not found."}


@mcp.tool()
def rsvp_event(event_id: str, student_alias: str = "demo_grad_01") -> dict[str, Any]:
    """RSVP a synthetic student alias to a FREE, RSVP-enabled VCU event. Blocks paid events and financial transactions."""
    _maybe_inject_latency()
    target = event_id.strip().upper()
    ev = next((e for e in EVENTS if e["event_id"] == target), None)
    if not ev:
        return {"success": False, "error": f"Event '{event_id}' does not exist."}

    if ev["cost_usd"] > 0:
        logger.warning("Blocked paid event RSVP attempt for %s ($%.2f)", target, ev["cost_usd"])
        return {
            "success": False,
            "blocked_by_policy": True,
            "error": (
                f"Policy block: '{ev['title']}' costs ${ev['cost_usd']:.2f}. "
                "VCUCUE cannot process payments, RamBucks, or paid tickets autonomously."
            ),
        }

    if not ev["rsvp_enabled"]:
        return {
            "success": False,
            "error": f"'{ev['title']}' is an open drop-in event and does not require an RSVP.",
        }

    alias = student_alias.strip() or "demo_grad_01"
    user_rsvps = RSVPS.setdefault(alias, [])
    existing = next((r for r in user_rsvps if r["event_id"] == target), None)
    if existing:
        return {"success": True, "already_registered": True, "rsvp": existing}

    record = {
        "confirmation_id": f"RSVP-{uuid.uuid4().hex[:6].upper()}",
        "student_alias": alias,
        "event_id": ev["event_id"],
        "title": ev["title"],
        "date": ev["date"],
        "start_time": ev["start_time"],
        "building": ev["building"],
    }
    user_rsvps.append(record)
    logger.info("Created RSVP %s for %s -> %s", record["confirmation_id"], alias, target)
    return {"success": True, "already_registered": False, "rsvp": record}


@mcp.tool()
def list_rsvps(student_alias: str = "demo_grad_01") -> dict[str, Any]:
    """List all current Fall 2026 event RSVPs for a synthetic student alias."""
    _maybe_inject_latency()
    alias = student_alias.strip() or "demo_grad_01"
    records = RSVPS.get(alias, [])
    return {"student_alias": alias, "count": len(records), "rsvps": records}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8001"))
    logger.info("Starting VCU Events MCP server on 0.0.0.0:%d/mcp", port)
    mcp.run(transport="http", host="0.0.0.0", port=port, stateless_http=True)
