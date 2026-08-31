from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from tradiba.api import websocket as ws_module

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    manager = ws_module.ws_manager
    return {
        "status": "ok",
        "websocket": "running" if manager else "starting",
        "market_data": manager.market_data_status if manager else "starting",
    }


@router.get("/system/status")
async def system_status():
    manager = ws_module.ws_manager
    now = datetime.now(timezone.utc)

    if not manager:
        return JSONResponse(
            status_code=503,
            content={
                "status": "starting",
                "websocket": "starting",
                "market_data": "starting",
            },
        )

    last_data = manager.last_market_data_at
    data_age_seconds = (now - last_data).total_seconds() if last_data else None

    if manager.market_data_status == "connected" and data_age_seconds is not None and data_age_seconds <= 15:
        overall = "healthy"
    elif manager.market_data_status == "connected":
        overall = "degraded"
    else:
        overall = "degraded"

    return {
        "status": overall,
        "websocket": "running",
        "market_data": manager.market_data_status,
        "symbols": list(manager.market_data_symbols),
        "last_data_at": last_data.isoformat() if last_data else None,
        "data_age_seconds": round(data_age_seconds, 3) if data_age_seconds is not None else None,
        "last_error": manager.last_market_data_error,
        "checked_at": now.isoformat(),
    }


@router.get("/live")
async def liveness():
    return JSONResponse(status_code=200, content={"status": "alive"})


@router.get("/ready")
async def readiness():
    manager = ws_module.ws_manager
    ready = manager is not None
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "starting"},
    )
