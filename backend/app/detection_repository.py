import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .core.config import get_settings
from .db import get_connection, init_db
from .detection import default_detection_rules, DetectionFinding
from .schemas import DetectionEvent, DetectionRule, DetectionRuleUpdate, DetectionSeverity, DetectionStatus, QualityStatus


def _json(value: Any) -> str:
    return json.dumps(value or {})


def _parse(value: str | None) -> dict[str, Any]:
    return json.loads(value or "{}")


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def seed_detection_rules() -> None:
    with get_connection() as conn:
        for rule in default_detection_rules():
            conn.execute("INSERT OR IGNORE INTO detection_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (rule.id, rule.name, rule.description, rule.kind, rule.measurement, int(rule.enabled), rule.severity.value, _json(rule.configuration), rule.updated_at.isoformat()))


def _rule_from_row(row) -> DetectionRule:
    return DetectionRule(id=row["id"], name=row["name"], description=row["description"], kind=row["kind"], measurement=row["measurement"], enabled=bool(row["enabled"]), severity=row["severity"], configuration=_parse(row["configuration"]), updated_at=_dt(row["updated_at"]))


def list_detection_rules() -> list[DetectionRule]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM detection_rules ORDER BY id").fetchall()
    return [_rule_from_row(row) for row in rows]


def get_detection_rule(rule_id: str) -> DetectionRule | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM detection_rules WHERE id=?", (rule_id,)).fetchone()
    return _rule_from_row(row) if row else None


def update_detection_rule(rule_id: str, payload: DetectionRuleUpdate) -> DetectionRule | None:
    fields = payload.model_dump(exclude_none=True)
    if not fields:
        return get_detection_rule(rule_id)
    assignments = []
    values: list[Any] = []
    for key, value in fields.items():
        db_key = key
        if key == "severity":
            value = value.value
        if key == "configuration":
            value = _json(value)
        assignments.append(f"{db_key}=?")
        values.append(int(value) if isinstance(value, bool) else value)
    assignments.append("updated_at=?")
    values.append(datetime.now(timezone.utc).isoformat())
    values.append(rule_id)
    with get_connection() as conn:
        if not conn.execute("SELECT 1 FROM detection_rules WHERE id=?", (rule_id,)).fetchone():
            return None
        conn.execute(f"UPDATE detection_rules SET {', '.join(assignments)} WHERE id=?", values)
    return get_detection_rule(rule_id)


def _event_from_row(row) -> DetectionEvent:
    return DetectionEvent(id=row["id"], group_key=row["group_key"], rule_id=row["rule_id"], rule_name=row["rule_name"], rule_description=row["rule_description"], severity=row["severity"], status=row["status"], sensor_id=row["sensor_id"], asset_id=row["asset_id"], measurement=row["measurement"], observed_value=row["observed_value"], threshold=row["threshold"], reference_value=row["reference_value"], quality=row["quality"] if row["quality"] else None, message=row["message"], timestamp=_dt(row["timestamp"]), first_detected_at=_dt(row["first_detected_at"]), last_observed_at=_dt(row["last_observed_at"]), acknowledged_at=_dt(row["acknowledged_at"]), resolved_at=_dt(row["resolved_at"]), occurrence_count=row["occurrence_count"], source_label=row["source_label"], metadata=_parse(row["metadata"]))


def upsert_detection(finding: DetectionFinding) -> tuple[DetectionEvent, bool]:
    # Repository callers may use the detection service without starting the
    # FastAPI lifespan first (for example, a worker or a unit test). Ensure
    # the local SQLite schema exists before accessing detection_events.
    init_db()
    now = datetime.now(timezone.utc)
    timestamp = finding.timestamp.isoformat()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM detection_events WHERE group_key=? AND status IN ('OPEN', 'ACKNOWLEDGED') ORDER BY first_detected_at DESC LIMIT 1", (finding.group_key,)).fetchone()
        if row:
            same_observation = row["timestamp"] == timestamp
            conn.execute("UPDATE detection_events SET observed_value=?, threshold=?, reference_value=?, quality=?, message=?, timestamp=?, last_observed_at=?, occurrence_count=? WHERE id=?", (finding.observed_value, finding.threshold, finding.reference_value, finding.quality, finding.message, timestamp, timestamp, row["occurrence_count"] if same_observation else row["occurrence_count"] + 1, row["id"]))
            updated = conn.execute("SELECT * FROM detection_events WHERE id=?", (row["id"],)).fetchone()
            return _event_from_row(updated), False
        event_id = str(uuid.uuid4())
        conn.execute("INSERT INTO detection_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (event_id, finding.group_key, finding.rule.id, finding.rule.name, finding.rule.description, finding.rule.severity.value, DetectionStatus.OPEN.value, finding.sensor_id, finding.asset_id, finding.measurement, finding.observed_value, finding.threshold, finding.reference_value, finding.quality, finding.message, timestamp, now.isoformat(), timestamp, None, None, 1, "DEMO / SIMULATED", _json({})))
        row = conn.execute("SELECT * FROM detection_events WHERE id=?", (event_id,)).fetchone()
    return _event_from_row(row), True


def resolve_group(group_key: str, timestamp: datetime) -> bool:
    with get_connection() as conn:
        result = conn.execute("UPDATE detection_events SET status='RESOLVED', resolved_at=?, last_observed_at=? WHERE group_key=? AND status IN ('OPEN', 'ACKNOWLEDGED')", (timestamp.isoformat(), timestamp.isoformat(), group_key))
        return result.rowcount > 0


def acknowledge_event(event_id: str) -> DetectionEvent | None:
    with get_connection() as conn:
        result = conn.execute("UPDATE detection_events SET status='ACKNOWLEDGED', acknowledged_at=? WHERE id=? AND status='OPEN'", (datetime.now(timezone.utc).isoformat(), event_id))
        if result.rowcount == 0:
            row = conn.execute("SELECT * FROM detection_events WHERE id=?", (event_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM detection_events WHERE id=?", (event_id,)).fetchone()
    return _event_from_row(row) if row else None


def get_detection_event(event_id: str) -> DetectionEvent | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM detection_events WHERE id=?", (event_id,)).fetchone()
    return _event_from_row(row) if row else None


def query_detection_events(page: int = 1, page_size: int = 50, sensor_id: str | None = None, asset_id: str | None = None, severity: str | None = None, status: str | None = None, rule_id: str | None = None, start: datetime | None = None, end: datetime | None = None) -> tuple[list[DetectionEvent], int]:
    clauses: list[str] = []
    args: list[Any] = []
    for key, value in (("sensor_id", sensor_id), ("asset_id", asset_id), ("severity", severity), ("status", status), ("rule_id", rule_id)):
        if value:
            clauses.append(f"{key}=?"); args.append(value)
    if start:
        clauses.append("timestamp>=?"); args.append(start.isoformat())
    if end:
        clauses.append("timestamp<=?"); args.append(end.isoformat())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    offset = (page - 1) * page_size
    with get_connection() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM detection_events {where}", args).fetchone()[0]
        rows = conn.execute(f"SELECT * FROM detection_events {where} ORDER BY timestamp DESC LIMIT ? OFFSET ?", args + [page_size, offset]).fetchall()
    return [_event_from_row(row) for row in rows], total


def detection_summary() -> dict[str, Any]:
    recent_cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    with get_connection() as conn:
        rows = conn.execute("SELECT status, severity, COUNT(*) AS n FROM detection_events GROUP BY status, severity").fetchall()
        total = conn.execute("SELECT COUNT(*) FROM detection_events").fetchone()[0]
        recent_resolved = conn.execute("SELECT COUNT(*) FROM detection_events WHERE status='RESOLVED' AND resolved_at>=?", (recent_cutoff,)).fetchone()[0]
        last = conn.execute("SELECT MAX(last_observed_at) FROM detection_events").fetchone()[0]
    counts = {(row["status"], row["severity"]): row["n"] for row in rows}
    return {"open_events": sum(counts.get(("OPEN", severity), 0) for severity in ("INFO", "WARNING", "CRITICAL")), "critical_events": sum(counts.get((status, "CRITICAL"), 0) for status in ("OPEN", "ACKNOWLEDGED")), "warning_events": sum(counts.get((status, "WARNING"), 0) for status in ("OPEN", "ACKNOWLEDGED")), "info_events": sum(counts.get((status, "INFO"), 0) for status in ("OPEN", "ACKNOWLEDGED")), "acknowledged_events": sum(counts.get(("ACKNOWLEDGED", severity), 0) for severity in ("INFO", "WARNING", "CRITICAL")), "resolved_recent": recent_resolved, "total_events": total, "last_evaluated_at": _dt(last)}


def previous_valid_telemetry(sensor_id: str, timestamp: datetime):
    from .repository import _telemetry_from_row
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM telemetry WHERE sensor_id=? AND quality='VALID' AND timestamp<? ORDER BY timestamp DESC LIMIT 1", (sensor_id, timestamp.isoformat())).fetchone()
    return _telemetry_from_row(row) if row else None


def valid_history(sensor_id: str, timestamp: datetime, limit: int = 50):
    from .repository import _telemetry_from_row
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM telemetry WHERE sensor_id=? AND quality='VALID' AND timestamp<? ORDER BY timestamp DESC LIMIT ?", (sensor_id, timestamp.isoformat(), limit)).fetchall()
    return list(reversed([_telemetry_from_row(row) for row in rows]))
