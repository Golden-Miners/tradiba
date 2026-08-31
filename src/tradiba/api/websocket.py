import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List

from fastapi import WebSocket

from tradiba.events import EventBus, DomainEvent
from tradiba.integrations.brokers.mt5.service import MT5Service


@dataclass(frozen=True, kw_only=True)
class MarketTickEvent(DomainEvent):
    payload: dict


class WebSocketManager:
    """Manage WebSocket clients and expose resilient market-data status."""

    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self.active_connections: List[WebSocket] = []
        self._queue = asyncio.Queue()
        self.market_data_status = "disconnected"
        self.last_market_data_at: datetime | None = None
        self.last_market_data_error: str | None = None
        self.market_data_symbols = ("XAUUSD", "XAGUSD", "EURUSD", "GBPUSD", "USDJPY")

    def _handle_event(self, event: DomainEvent) -> None:
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            pass

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        if websocket not in self.active_connections:
            self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        stale: list[WebSocket] = []
        for connection in list(self.active_connections):
            try:
                await connection.send_text(message)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(connection)

    async def run_broadcaster(self):
        while True:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                msg = json.dumps(
                    {
                        "type": event.__class__.__name__,
                        "payload": getattr(event, "__dict__", {}),
                    },
                    default=str,
                )
                await self.broadcast(msg)
            except asyncio.TimeoutError:
                pass

    async def run_market_poller(self):
        """Continuously poll configured FX/metals symbols and recover from MT5 outages."""
        while True:
            service = MT5Service()
            try:
                service.start()
                self.market_data_status = "connected"
                self.last_market_data_error = None

                while service.connected:
                    for symbol in self.market_data_symbols:
                        try:
                            tick = service.get_tick(symbol)
                            if tick:
                                self.last_market_data_at = tick.timestamp
                                self.last_market_data_error = None
                                await self.broadcast(
                                    json.dumps(
                                        {
                                            "type": "MarketTickEvent",
                                            "payload": {
                                                "symbol": tick.symbol,
                                                "bid": tick.bid,
                                                "ask": tick.ask,
                                                "price": tick.last,
                                                "time": int(tick.timestamp.timestamp()),
                                            },
                                        }
                                    )
                                )
                        except Exception as exc:
                            self.last_market_data_error = f"{symbol}: {exc}"
                    await asyncio.sleep(1)
            except Exception as exc:
                self.market_data_status = "error"
                self.last_market_data_error = str(exc)
            finally:
                try:
                    service.stop()
                except Exception:
                    pass
                self.market_data_status = "disconnected"

            # Keep the application alive if MT5 is closed at startup or temporarily unavailable.
            await asyncio.sleep(5)


ws_manager: WebSocketManager | None = None


def setup_websockets(event_bus: EventBus) -> WebSocketManager:
    global ws_manager
    ws_manager = WebSocketManager(event_bus)
    asyncio.create_task(ws_manager.run_broadcaster())
    asyncio.create_task(ws_manager.run_market_poller())
    return ws_manager
