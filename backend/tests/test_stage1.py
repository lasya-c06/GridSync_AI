from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import QualityStatus, TelemetryInput
from app.validation import validate_measurement


def test_measurement_validation_is_explicit():
    record = TelemetryInput(sensor_id="S", asset_id="A", timestamp=datetime.now(timezone.utc), voltage=None, current=2, active_power=None, frequency=50)
    assert validate_measurement(record)[0] == QualityStatus.MISSING


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValueError):
        TelemetryInput(sensor_id="S", asset_id="A", timestamp=datetime.now(), voltage=230, current=2, active_power=0.4, frequency=50)


def test_api_health_and_assets():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/api/v1/assets")
        assert response.status_code == 200
        assert len(response.json()) >= 4


def test_api_rejects_invalid_history_range():
    with TestClient(app) as client:
        response = client.get("/api/v1/telemetry/history?start=2026-02-01T00:00:00%2B00:00&end=2026-01-01T00:00:00%2B00:00")
        assert response.status_code == 400
