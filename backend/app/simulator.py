import asyncio
import math
import random
import uuid
from datetime import datetime, timezone

from .core.config import get_settings
from .repository import insert_telemetry, list_sensors
from .schemas import QualityStatus, SimulatorStatus, TelemetryInput, TelemetryRecord
from .validation import validate_measurement


class TelemetrySimulator:
    """Non-blocking demo source. It publishes only fictional SIMULATED records."""

    def __init__(self, broadcast):
        self.broadcast = broadcast
        self.running = False
        self.paused = False
        self.scenario = "normal"
        self.last_generated_at = None
        self._task: asyncio.Task | None = None
        self._rng = random.Random(get_settings().simulator_seed)
        self._tick = 0

    def status(self) -> SimulatorStatus:
        return SimulatorStatus(running=self.running, paused=self.paused, scenario=self.scenario, interval_seconds=get_settings().simulator_interval_seconds, seed=get_settings().simulator_seed, last_generated_at=self.last_generated_at)

    async def start(self, scenario: str | None = None):
        if scenario:
            self.scenario = scenario
        if self.running:
            self.paused = False
            return
        self.running = True
        self.paused = False
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False
        self.paused = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def pause(self):
        if self.running:
            self.paused = True

    def resume(self):
        if self.running:
            self.paused = False

    async def _loop(self):
        while self.running:
            if not self.paused:
                await self.generate_once()
            await asyncio.sleep(get_settings().simulator_interval_seconds)

    async def generate_once(self):
        self._tick += 1
        now = datetime.now(timezone.utc)
        for index, sensor in enumerate(list_sensors()):
            if not sensor.enabled or (self.scenario == "communication interruption" and sensor.id.endswith("02")):
                continue
            phase = self._tick * 0.18 + index
            demand = 1 + 0.08 * math.sin(phase)
            if self.scenario == "increasing demand":
                demand += min(self._tick * 0.004, 0.3)
            elif self.scenario == "reduced demand":
                demand -= 0.22
            voltage = 230 * (1 + 0.012 * math.sin(phase / 2)) + self._rng.uniform(-0.6, 0.6)
            current = max(2, 32 * demand + self._rng.uniform(-1.2, 1.2))
            power_factor = min(0.99, max(0.82, 0.93 + self._rng.uniform(-0.015, 0.015)))
            frequency = 50 + 0.05 * math.sin(phase) + self._rng.uniform(-0.025, 0.025)
            quality_override = None
            if self.scenario == "missing or invalid measurement" and self._tick % 5 == 0:
                voltage = None
                quality_override = QualityStatus.MISSING
            elif self.scenario == "missing or invalid measurement" and self._tick % 7 == 0:
                frequency = 72
                quality_override = QualityStatus.SUSPECT
            input_record = TelemetryInput(sensor_id=sensor.id, asset_id=sensor.asset_id, timestamp=now, voltage=voltage, current=current, active_power=voltage * current * power_factor / 1000 if voltage else None, reactive_power=voltage * current * math.sqrt(max(0, 1 - power_factor**2)) / 1000 if voltage else None, frequency=frequency, power_factor=power_factor, source="SIMULATED", metadata={"scenario": self.scenario, "assumption": "single-phase equivalent demonstration values"})
            quality, notes = validate_measurement(input_record)
            if quality_override:
                quality = quality_override
            input_data = input_record.model_dump(exclude={"id"})
            record = TelemetryRecord(id=str(uuid.uuid4()), **input_data, quality=quality, quality_notes=notes)
            if insert_telemetry(record):
                await self.broadcast(record)
        self.last_generated_at = now
