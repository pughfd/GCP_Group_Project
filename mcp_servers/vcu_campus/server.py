import logging
import math
import os
import time
from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [mcp-vcu-campus] %(levelname)s %(message)s",
)
logger = logging.getLogger("mcp-vcu-campus")

mcp = FastMCP("VCU Campus Schedule & Walking Navigation MCP Server")

# Approximate Monroe Park Campus GIS coordinates (lat, lon)
BUILDINGS: dict[str, dict[str, Any]] = {
    "Snead Hall": {"code": "SNEAD", "lat": 37.5489, "lon": -77.4501, "address": "301 W Main St"},
    "James Branch Cabell Library": {"code": "CABELL", "lat": 37.5476, "lon": -77.4533, "address": "901 Park Ave"},
    "University Student Commons": {"code": "COMMONS", "lat": 37.5467, "lon": -77.4539, "address": "907 Floyd Ave"},
    "Hibbs Hall": {"code": "HIBBS", "lat": 37.5483, "lon": -77.4525, "address": "900 Park Ave"},
    "Shafer Court Dining Center": {"code": "SHAFER", "lat": 37.5474, "lon": -77.4521, "address": "810 Cathedral Pl"},
    "Cary Street Gym": {"code": "CARYGYM", "lat": 37.5446, "lon": -77.4520, "address": "101 S Linden St"},
    "Stuart C. Siegel Center": {"code": "SIEGEL", "lat": 37.5529, "lon": -77.4532, "address": "1200 W Broad St"},
    "Gladding Residence Center": {"code": "GRC", "lat": 37.5466, "lon": -77.4513, "address": "711 W Main St"},
    "Brandt Hall": {"code": "BRANDT", "lat": 37.5469, "lon": -77.4498, "address": "710 W Franklin St"},
    "Engineering East Hall": {"code": "ENGE", "lat": 37.5453, "lon": -77.4494, "address": "401 W Main St"},
}

# Synthetic current-semester (Fall 2026) student schedules only — NO real records, NO grades
STUDENT_SCHEDULES: dict[str, list[dict[str, str]]] = {
    "demo_grad_01": [
        {
            "course": "INFO 520",
            "title": "Data Communications",
            "days": "Tuesday,Thursday",
            "start_time": "16:00",
            "end_time": "17:15",
            "building": "Snead Hall",
            "room": "B2165",
        },
        {
            "course": "BUSN 601",
            "title": "Applied Analytics Seminar",
            "days": "Monday,Wednesday",
            "start_time": "14:00",
            "end_time": "15:15",
            "building": "Snead Hall",
            "room": "B3189",
        },
        {
            "course": "STAT 541",
            "title": "Applied Statistics Lab",
            "days": "Friday",
            "start_time": "13:00",
            "end_time": "15:30",
            "building": "Hibbs Hall",
            "room": "312",
        },
    ],
    "demo_undergrad_01": [
        {
            "course": "CMSC 255",
            "title": "Introduction to Programming",
            "days": "Monday,Wednesday,Friday",
            "start_time": "11:00",
            "end_time": "11:50",
            "building": "Engineering East Hall",
            "room": "E2219",
        },
        {
            "course": "ECON 210",
            "title": "Principles of Microeconomics",
            "days": "Tuesday,Thursday",
            "start_time": "12:30",
            "end_time": "13:45",
            "building": "Snead Hall",
            "room": "B2165",
        },
    ],
}

# Published Fall 2026 VCU Academic Calendar deadlines (current semester only)
ACADEMIC_DEADLINES: list[dict[str, str]] = [
    {
        "deadline_id": "DL-01",
        "date": "2026-08-24",
        "title": "Last Day of Add/Drop (Fall 2026)",
        "category": "registration",
        "audience": "all",
    },
    {
        "deadline_id": "DL-02",
        "date": "2026-10-30",
        "title": "Last Day to Withdraw from a Class with a 'W'",
        "category": "registration",
        "audience": "all",
    },
    {
        "deadline_id": "DL-03",
        "date": "2026-12-08",
        "title": "Last Day of Fall 2026 Regular Classes",
        "category": "academic",
        "audience": "all",
    },
    {
        "deadline_id": "DL-04",
        "date": "2026-12-09",
        "title": "Reading Day (No Regular Classes)",
        "category": "exams",
        "audience": "all",
    },
    {
        "deadline_id": "DL-05",
        "date": "2026-12-10",
        "title": "Fall 2026 Final Examinations Begin",
        "category": "exams",
        "audience": "all",
    },
    {
        "deadline_id": "DL-06",
        "date": "2026-12-16",
        "title": "Fall 2026 Final Examinations End & Residence Halls Close at 7:00 PM",
        "category": "exams",
        "audience": "all",
    },
    {
        "deadline_id": "DL-07",
        "date": "2026-12-12",
        "title": "Fall 2026 VCU Commencement Ceremony (Siegel Center)",
        "category": "graduation",
        "audience": "all",
    },
]


def _maybe_inject_latency() -> None:
    delay_ms = int(os.getenv("INJECT_LATENCY_MS", "0"))
    if delay_ms > 0:
        logger.warning("Injecting artificial latency: %d ms", delay_ms)
        time.sleep(delay_ms / 1000.0)


def _resolve_building(name: str) -> tuple[str | None, dict[str, Any] | None]:
    needle = name.strip().lower()
    for bname, info in BUILDINGS.items():
        if needle == bname.lower() or needle == info["code"].lower():
            return bname, info
    for bname, info in BUILDINGS.items():
        if needle in bname.lower() or bname.lower() in needle:
            return bname, info
    return None, None


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "mcp-vcu-campus",
            "building_count": len(BUILDINGS),
        }
    )


@mcp.tool()
def get_student_schedule(student_alias: str = "demo_grad_01", day_of_week: str = "") -> dict[str, Any]:
    """Get a synthetic student's CURRENT semester (Fall 2026) class schedule. Read-only; never includes grades or future terms."""
    _maybe_inject_latency()
    alias = student_alias.strip() or "demo_grad_01"
    classes = STUDENT_SCHEDULES.get(alias)
    if classes is None:
        return {
            "found": False,
            "error": f"Unknown demo alias '{alias}'. Try 'demo_grad_01' or 'demo_undergrad_01'.",
        }

    day = day_of_week.strip().lower()
    if day:
        classes = [c for c in classes if day in c["days"].lower()]

    logger.info("get_student_schedule(alias=%r, day=%r) -> %d classes", alias, day_of_week, len(classes))
    return {
        "found": True,
        "semester": "Fall 2026 (Current Semester Only)",
        "student_alias": alias,
        "classes": classes,
    }


@mcp.tool()
def get_academic_deadlines(category: str = "") -> dict[str, Any]:
    """List published Fall 2026 VCU academic calendar deadlines (registration, academic, exams, graduation)."""
    _maybe_inject_latency()
    cat = category.strip().lower()
    items = [d for d in ACADEMIC_DEADLINES if not cat or d["category"].lower() == cat]
    return {"semester": "Fall 2026", "count": len(items), "deadlines": items}


@mcp.tool()
def list_buildings() -> dict[str, Any]:
    """List supported VCU Monroe Park campus buildings and dorms available for walking-time estimates."""
    _maybe_inject_latency()
    return {
        "campus": "VCU Monroe Park Campus",
        "mode": "walking_only",
        "buildings": [
            {"name": name, "code": info["code"], "address": info["address"]}
            for name, info in BUILDINGS.items()
        ],
    }


@mcp.tool()
def estimate_walk_time(origin_building: str, destination_building: str) -> dict[str, Any]:
    """Estimate ON-CAMPUS WALKING time (minutes) and sidewalk distance between two VCU buildings/dorms using campus GIS coordinates."""
    _maybe_inject_latency()
    orig_name, orig = _resolve_building(origin_building)
    dest_name, dest = _resolve_building(destination_building)

    if not orig or not dest:
        return {
            "found": False,
            "error": (
                f"Could not match building(s): origin='{origin_building}', destination='{destination_building}'. "
                "Only on-campus VCU Monroe Park walking estimates are supported in this version."
            ),
            "supported_buildings": list(BUILDINGS.keys()),
        }

    if orig_name == dest_name:
        return {
            "found": True,
            "origin": orig_name,
            "destination": dest_name,
            "mode": "walking",
            "distance_meters": 0,
            "distance_miles": 0.0,
            "estimated_walk_minutes": 1,
            "note": "Same building — allow ~1 minute to change floors/rooms.",
        }

    straight_m = _haversine_meters(orig["lat"], orig["lon"], dest["lat"], dest["lon"])
    # 1.28 multiplier approximates Richmond city-block sidewalk routing; 1.35 m/s (~3.0 mph) walking speed
    sidewalk_m = round(straight_m * 1.28)
    walk_minutes = max(2, math.ceil((sidewalk_m / 1.35) / 60.0))

    logger.info("estimate_walk_time(%s -> %s) = %d min (%d m)", orig_name, dest_name, walk_minutes, sidewalk_m)
    return {
        "found": True,
        "origin": orig_name,
        "destination": dest_name,
        "mode": "walking",
        "distance_meters": sidewalk_m,
        "distance_miles": round(sidewalk_m / 1609.34, 2),
        "estimated_walk_minutes": walk_minutes,
        "note": "On-campus walking estimate only (driving/off-campus traffic is on the future roadmap).",
    }


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8002"))
    logger.info("Starting VCU Campus MCP server on 0.0.0.0:%d/mcp", port)
    mcp.run(transport="http", host="0.0.0.0", port=port, stateless_http=True)
