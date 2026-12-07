"""Stage 1 extension contracts for later GridSync modules.

These protocols deliberately expose validated records, not control authority:
DETECT may subscribe to the telemetry stream, PREDICT may query history,
OPTIMIZE may read assets and operating metadata, and ACT may eventually receive
authorized simulated recommendations through a separate command boundary.
"""
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Protocol

from .schemas import Asset, TelemetryRecord


class ValidatedTelemetryConsumer(Protocol):
    async def __call__(self, record: TelemetryRecord) -> None: ...


class TelemetryHistoryReader(Protocol):
    def history(self, sensor_id: str | None = None, start: datetime | None = None, end: datetime | None = None) -> list[TelemetryRecord]: ...


class AssetMeasurementReader(Protocol):
    def assets(self) -> list[Asset]: ...


TelemetrySubscription = Callable[[ValidatedTelemetryConsumer], Awaitable[None]]
