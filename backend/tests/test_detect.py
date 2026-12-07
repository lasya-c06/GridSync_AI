from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.detection import DetectionEngine, default_detection_rules
from app.detection_repository import upsert_detection
from app.main import app
from app.schemas import QualityStatus, TelemetryRecord


def record(*, timestamp: datetime, voltage: float | None = 230, frequency: float | None = 50, quality: QualityStatus = QualityStatus.VALID, sensor_id: str = "S-DETECT") -> TelemetryRecord:
    return TelemetryRecord(id=str(uuid4()), sensor_id=sensor_id, asset_id="FD-NORTH-A", timestamp=timestamp, voltage=voltage, current=30 if voltage is not None else None, active_power=6.4 if voltage is not None else None, reactive_power=1.2 if voltage is not None else None, frequency=frequency, power_factor=0.93 if voltage is not None else None, source="SIMULATED", quality=quality, quality_notes="")


def test_in_range_telemetry_does_not_trigger_anomaly():
    rules = default_detection_rules()
    result = DetectionEngine().evaluate(record(timestamp=datetime.now(timezone.utc)), None, [], rules)
    assert result.findings == []


def test_voltage_outside_demo_band_triggers_range_rule():
    result = DetectionEngine().evaluate(record(timestamp=datetime.now(timezone.utc), voltage=280), None, [], default_detection_rules())
    assert any(finding.rule.id == "voltage_demo_range" for finding in result.findings)


def test_sudden_change_uses_previous_valid_reading():
    now = datetime.now(timezone.utc)
    result = DetectionEngine().evaluate(record(timestamp=now, voltage=250), record(timestamp=now - timedelta(seconds=3), voltage=230), [], default_detection_rules())
    assert any(finding.rule.id == "sudden_voltage_change" for finding in result.findings)


def test_missing_quality_is_separate_from_electrical_rules():
    result = DetectionEngine().evaluate(record(timestamp=datetime.now(timezone.utc), voltage=None, quality=QualityStatus.MISSING), None, [], default_detection_rules())
    assert [finding.rule.id for finding in result.findings] == ["telemetry_quality_screen"]


def test_insufficient_rolling_history_is_quiet():
    rules = [rule for rule in default_detection_rules() if rule.id == "rolling_voltage_deviation"]
    now = datetime.now(timezone.utc)
    history = [record(timestamp=now - timedelta(seconds=step), voltage=230) for step in range(1, 4)]
    result = DetectionEngine().evaluate(record(timestamp=now, voltage=260), history[-1], history, rules)
    assert result.findings == []


def test_out_of_order_reading_does_not_trigger_change_rule():
    now = datetime.now(timezone.utc)
    result = DetectionEngine().evaluate(record(timestamp=now - timedelta(seconds=5), voltage=280), record(timestamp=now, voltage=230), [], default_detection_rules())
    assert not any(finding.rule.kind == "CHANGE" for finding in result.findings)


def test_event_grouping_does_not_increment_for_same_observation():
    rules = [rule for rule in default_detection_rules() if rule.id == "voltage_demo_range"]
    finding = DetectionEngine().evaluate(record(timestamp=datetime.now(timezone.utc), voltage=280, sensor_id=f"S-GROUP-{uuid4().hex}"), None, [], rules).findings[0]
    first, created_first = upsert_detection(finding)
    second, created_second = upsert_detection(finding)
    assert created_first is True
    assert created_second is False
    assert first.id == second.id
    assert second.occurrence_count == 1


def test_detect_api_filters_and_invalid_range():
    with TestClient(app) as client:
        assert client.get("/api/v1/detect/rules").status_code == 200
        assert client.get("/api/v1/detect/events?severity=WARNING").status_code == 200
        invalid = client.get("/api/v1/detect/events?start=2026-02-01T00:00:00%2B00:00&end=2026-01-01T00:00:00%2B00:00")
        assert invalid.status_code == 400
