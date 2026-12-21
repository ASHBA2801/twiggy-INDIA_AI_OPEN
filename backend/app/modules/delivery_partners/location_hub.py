"""Lightweight in-process pub/sub hub for live WebSocket package tracking.

ONLY used to connect delivery partner GPS WebSocket updates (`WS /api/delivery/location/ws`)
and pickup/delivery transitions to customer tracking WebSockets (`WS /api/customer/orders/{id}/ws`).
"""

from __future__ import annotations

import asyncio
import threading
from collections import defaultdict
from typing import Any


class DeliveryLocationHub:
    """Thread-safe asyncio.Event notifier keyed by order_id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiters: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = (
            defaultdict(set)
        )

    def subscribe(self, order_id: str) -> tuple[asyncio.AbstractEventLoop, asyncio.Event]:
        loop = asyncio.get_running_loop()
        event = asyncio.Event()
        with self._lock:
            self._waiters[order_id].add((loop, event))
        return loop, event

    def unsubscribe(
        self, order_id: str, handle: tuple[asyncio.AbstractEventLoop, asyncio.Event]
    ) -> None:
        with self._lock:
            bucket = self._waiters.get(order_id)
            if bucket is not None:
                bucket.discard(handle)
                if not bucket:
                    self._waiters.pop(order_id, None)

    def notify_order(self, order_id: str) -> None:
        with self._lock:
            targets = list(self._waiters.get(order_id, ()))
        for loop, event in targets:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(event.set)
                except RuntimeError:
                    pass

    def notify_partner_orders(self, conn: Any, partner_id: str) -> None:
        rows = conn.execute(
            """
            SELECT id FROM orders
            WHERE assigned_partner_id = ?
              AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')
            """,
            (partner_id,),
        ).fetchall()
        for r in rows:
            self.notify_order(str(r["id"]))


location_hub = DeliveryLocationHub()
