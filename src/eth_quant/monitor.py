"""Utilities for streaming ETH price data in real time."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import statistics
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Awaitable, Callable, Deque, Optional

import websockets

LOGGER = logging.getLogger(__name__)


@dataclass
class PriceUpdate:
    """Container for a single trade update from the exchange."""

    price: float
    quantity: float
    event_time: datetime
    received_time: datetime

    @property
    def latency(self) -> float:
        """Return latency in seconds between exchange event and receipt."""

        return (self.received_time - self.event_time).total_seconds()


class LatencyTracker:
    """Track latency statistics for the stream."""

    def __init__(self, maxlen: int = 500) -> None:
        self._buffer: Deque[float] = deque(maxlen=maxlen)

    def add(self, latency: float) -> None:
        if latency >= 0:
            self._buffer.append(latency)

    @property
    def count(self) -> int:
        return len(self._buffer)

    @property
    def latest(self) -> Optional[float]:
        return self._buffer[-1] if self._buffer else None

    def mean(self) -> Optional[float]:
        if not self._buffer:
            return None
        return statistics.fmean(self._buffer)

    def percentile(self, pct: float) -> Optional[float]:
        if not self._buffer:
            return None
        ordered = sorted(self._buffer)
        k = int((pct / 100) * (len(ordered) - 1))
        return ordered[k]


class EthPriceMonitor:
    """Stream ETH prices from Binance with reconnection and latency tracking."""

    def __init__(
        self,
        symbol: str = "ethusdt",
        reconnect_delay: float = 5.0,
        max_reconnect_delay: float = 60.0,
        latency_tracker: Optional[LatencyTracker] = None,
    ) -> None:
        self.symbol = symbol.lower()
        self._url = f"wss://stream.binance.com:9443/ws/{self.symbol}@trade"
        self._reconnect_delay = reconnect_delay
        self._max_reconnect_delay = max_reconnect_delay
        self._latency_tracker = latency_tracker or LatencyTracker()
        self._callbacks: list[Callable[[PriceUpdate], Awaitable[None] | None]] = []
        self._running = False

    def add_callback(
        self, callback: Callable[[PriceUpdate], Awaitable[None] | None]
    ) -> None:
        """Register a callback that receives every price update."""

        self._callbacks.append(callback)

    @property
    def latency_tracker(self) -> LatencyTracker:
        return self._latency_tracker

    async def _dispatch(self, update: PriceUpdate) -> None:
        for callback in self._callbacks:
            try:
                result = callback(update)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as exc:  # pragma: no cover - defensive logging
                LOGGER.exception("callback %s failed: %s", callback, exc)

    async def _handle_message(self, message: str) -> None:
        payload = json.loads(message)
        event_time_ms = payload.get("E") or payload.get("eventTime")
        price = float(payload.get("p") or payload.get("price"))
        quantity = float(payload.get("q") or payload.get("quantity", 0.0))
        event_time = datetime.fromtimestamp(event_time_ms / 1000, tz=timezone.utc)
        received_time = datetime.now(tz=timezone.utc)
        update = PriceUpdate(
            price=price, quantity=quantity, event_time=event_time, received_time=received_time
        )
        self._latency_tracker.add(update.latency)
        await self._dispatch(update)

    async def run(self) -> None:
        """Run the monitor until cancelled."""

        self._running = True
        delay = self._reconnect_delay
        while self._running:
            try:
                async with websockets.connect(self._url, ping_interval=20, ping_timeout=20) as ws:
                    LOGGER.info("connected to %s", self._url)
                    delay = self._reconnect_delay
                    async for message in ws:
                        await self._handle_message(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover - network errors
                LOGGER.warning("stream disconnected (%s), retrying in %.1fs", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, self._max_reconnect_delay)

    def stop(self) -> None:
        """Request the monitor to stop streaming."""

        self._running = False


async def stream_prices(
    duration: Optional[float] = None,
    symbol: str = "ethusdt",
    update_handler: Optional[Callable[[PriceUpdate], None]] = None,
) -> LatencyTracker:
    """Convenience helper for streaming prices for a fixed duration."""

    monitor = EthPriceMonitor(symbol=symbol)

    if update_handler is not None:
        monitor.add_callback(update_handler)
    else:
        monitor.add_callback(lambda update: None)

    async def _printer(update: PriceUpdate) -> None:
        LOGGER.info(
            "price=%s qty=%s latency=%.3fs mean_latency=%s",
            f"{update.price:.2f}",
            f"{update.quantity:.4f}",
            update.latency,
            f"{monitor.latency_tracker.mean():.3f}" if monitor.latency_tracker.count else "n/a",
        )

    monitor.add_callback(_printer)

    async def _runner() -> None:
        task = asyncio.create_task(monitor.run())
        try:
            if duration:
                await asyncio.sleep(duration)
                monitor.stop()
            await task
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    await _runner()
    return monitor.latency_tracker
