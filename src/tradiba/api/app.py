from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
import secure
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

secure_headers = secure.Secure()
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])

from tradiba.api.routers import (
    health,
    metrics,
    portfolio,
    strategies,
    narrative,
    backtest,
    optimization,
    operations,
    market
)
from tradiba.api.auth import routes as auth_routes
from tradiba.api.exceptions import APIError, api_error_handler, global_exception_handler
from tradiba.api import websocket as ws_module

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    from tradiba.events import EventBus
    from tradiba.api.websocket import setup_websockets
    event_bus = EventBus()
    setup_websockets(event_bus)
    yield

def create_app() -> FastAPI:
    app = FastAPI(
        title="Tradiba API",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore
    app.add_middleware(SlowAPIMiddleware)

    @app.middleware("http")
    async def set_secure_headers(request: Request, call_next):
        response = await call_next(request)
        secure_headers.set_headers(response)
        return response

    app.add_exception_handler(APIError, api_error_handler)  # type: ignore
    app.add_exception_handler(Exception, global_exception_handler)  # type: ignore

    app.include_router(auth_routes.router)
    app.include_router(health.router)
    app.include_router(metrics.router)
    app.include_router(portfolio.router)
    app.include_router(strategies.router)
    app.include_router(narrative.router)
    app.include_router(backtest.router)
    app.include_router(optimization.router)
    app.include_router(operations.router)
    app.include_router(market.router)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        if not ws_module.ws_manager:
            await websocket.close(code=1013, reason="WebSocket manager is starting")
            return

        await ws_module.ws_manager.connect(websocket)
        try:
            while True:
                message = await websocket.receive_json()
                message_type = message.get("type") if isinstance(message, dict) else None
                if message_type == "ping":
                    await websocket.send_json({"type": "pong", "payload": {}})
                elif message_type == "hello":
                    await websocket.send_json({
                        "type": "hello_ack",
                        "payload": {"service": "tradiba-api"},
                    })
        except WebSocketDisconnect:
            ws_module.ws_manager.disconnect(websocket)
        except Exception:
            ws_module.ws_manager.disconnect(websocket)
            try:
                await websocket.close(code=1011)
            except Exception:
                pass

    return app

app = create_app()
