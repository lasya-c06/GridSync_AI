import logging
from datetime import datetime, timezone

from .core.config import get_settings
from .detection import DetectionEngine
from .detection_repository import detection_summary, get_detection_rule, list_detection_rules, previous_valid_telemetry, query_detection_events, resolve_group, upsert_detection, valid_history
from .repository import list_sensors
from .schemas import DetectionEvaluationResult, DetectionEvent, DetectionRule, TelemetryRecord

logger = logging.getLogger("gridsync.detect")


class DetectionService:
    def __init__(self, broadcast):
        self.engine = DetectionEngine()
        self.broadcast = broadcast
        self.last_evaluated_at: datetime | None = None

    async def evaluate_record(self, record: TelemetryRecord) -> list[DetectionEvent]:
        rules = list_detection_rules()
        previous = previous_valid_telemetry(record.sensor_id, record.timestamp)
        history = valid_history(record.sensor_id, record.timestamp, 50)
        evaluation = self.engine.evaluate(record, previous, history, rules)
        events: list[DetectionEvent] = []
        for finding in evaluation.findings:
            event, _ = upsert_detection(finding)
            events.append(event)
            await self.broadcast(event)
        for group_key in evaluation.clear_group_keys:
            if resolve_group(group_key, record.timestamp):
                logger.info("Resolved detection group %s after a normal observation", group_key)
        self.last_evaluated_at = datetime.now(timezone.utc)
        return events

    async def evaluate_recent(self, limit: int = 100) -> DetectionEvaluationResult:
        from .repository import latest_telemetry
        records = list(reversed(latest_telemetry(limit)))
        created_or_updated = 0
        resolved = 0
        for record in records:
            before = detection_summary()["total_events"]
            events = await self.evaluate_record(record)
            after = detection_summary()["total_events"]
            created_or_updated += len(events) if after >= before else 0
        await self.evaluate_freshness()
        return DetectionEvaluationResult(evaluated_records=len(records), created_or_updated_events=created_or_updated, resolved_events=resolved, evaluated_at=self.last_evaluated_at or datetime.now(timezone.utc))

    async def evaluate_freshness(self) -> list[DetectionEvent]:
        rule = next((item for item in list_detection_rules() if item.kind == "FRESHNESS" and item.enabled), None)
        if not rule:
            return []
        now = datetime.now(timezone.utc)
        stale_seconds = int(rule.configuration.get("stale_seconds", get_settings().stale_telemetry_seconds))
        events: list[DetectionEvent] = []
        for sensor in list_sensors():
            last_seen = sensor.last_seen
            age = (now - last_seen).total_seconds() if last_seen else None
            group_key = f"{rule.id}:{sensor.id}:freshness"
            if not sensor.enabled:
                continue
            if age is None or age > stale_seconds:
                from .detection import DetectionFinding
                finding = DetectionFinding(rule, group_key, sensor.id, sensor.asset_id, None, age, stale_seconds, None, None, last_seen or now, f"Sensor has no telemetry newer than the {stale_seconds:g}-second freshness limit. This is a communication indicator, not a confirmed electrical fault.")
                event, _ = upsert_detection(finding); events.append(event); await self.broadcast(event)
            else:
                resolve_group(group_key, now)
        return events
