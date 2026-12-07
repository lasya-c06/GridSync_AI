import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .core.config import get_settings
from .db import get_connection
from .schemas import Asset, AssetStatus, AssetType, ConnectionState, Sensor, SensorCreate, SensorPatch, TelemetryRecord


def _json(value: Any) -> str:
    return json.dumps(value or {})


def _parse(value: str | None) -> dict[str, Any]:
    return json.loads(value or "{}")


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def seed_demo_data() -> None:
    with get_connection() as conn:
        if conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0] > 0:
            return
        assets = [
            ("SUB-NORTH", "North Ridge Substation", "SUBSTATION", "North zone", None, "ONLINE", _json({"demo": True, "voltage_level": "33 kV"})),
            ("TR-NORTH-01", "North Ridge Transformer", "TRANSFORMER", "North zone", "SUB-NORTH", "ONLINE", _json({"demo": True, "rating_mva": 12})),
            ("FD-NORTH-A", "North Ridge Feeder A", "FEEDER", "North zone", "TR-NORTH-01", "ONLINE", _json({"demo": True})),
            ("BUS-CENTRAL", "Central Operations Bus", "BUS", "Central zone", "SUB-NORTH", "ONLINE", _json({"demo": True})),
            ("SUB-EAST", "East Meadow Substation", "SUBSTATION", "East zone", None, "ONLINE", _json({"demo": True, "voltage_level": "33 kV"})),
            ("TR-EAST-01", "East Meadow Transformer", "TRANSFORMER", "East zone", "SUB-EAST", "WARNING", _json({"demo": True, "rating_mva": 8})),
            ("FD-EAST-B", "East Meadow Feeder B", "FEEDER", "East zone", "TR-EAST-01", "WARNING", _json({"demo": True})),
        ]
        conn.executemany("INSERT INTO assets VALUES (?, ?, ?, ?, ?, ?, ?)", assets)
        sensors = [
            ("SEN-NORTH-01", "North Ridge voltage/current", "FD-NORTH-A", _json(["voltage", "current", "active_power", "frequency"]), "SIMULATED", 1, "REPORTING", None, _json({"demo": True})),
            ("SEN-NORTH-02", "North Ridge power quality", "BUS-CENTRAL", _json(["voltage", "frequency", "power_factor"]), "SIMULATED", 1, "REPORTING", None, _json({"demo": True})),
            ("SEN-EAST-01", "East Meadow feeder monitor", "FD-EAST-B", _json(["voltage", "current", "active_power", "reactive_power"]), "SIMULATED", 1, "REPORTING", None, _json({"demo": True})),
            ("SEN-EAST-02", "East Meadow backup sensor", "TR-EAST-01", _json(["voltage", "frequency"]), "SIMULATED", 1, "INTERRUPTED", None, _json({"demo": True, "scenario": "communication interruption"})),
        ]
        conn.executemany("INSERT INTO sensors VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", sensors)


def list_assets() -> list[Asset]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM assets ORDER BY asset_type, name").fetchall()
        sensor_rows = conn.execute("SELECT id, asset_id FROM sensors").fetchall()
    sensors_by_asset: dict[str, list[str]] = {}
    for row in sensor_rows:
        sensors_by_asset.setdefault(row["asset_id"], []).append(row["id"])
    return [Asset(id=r["id"], name=r["name"], asset_type=AssetType(r["asset_type"]), zone=r["zone"], parent_id=r["parent_id"], status=AssetStatus(r["status"]), metadata=_parse(r["metadata"]), sensor_ids=sensors_by_asset.get(r["id"], [])) for r in rows]


def get_asset(asset_id: str) -> Asset | None:
    return next((asset for asset in list_assets() if asset.id == asset_id), None)


def _telemetry_from_row(row) -> TelemetryRecord:
    return TelemetryRecord(id=row["id"], sensor_id=row["sensor_id"], asset_id=row["asset_id"], timestamp=_dt(row["timestamp"]), voltage=row["voltage"], current=row["current"], active_power=row["active_power"], reactive_power=row["reactive_power"], frequency=row["frequency"], power_factor=row["power_factor"], source=row["source"], quality=row["quality"], quality_notes=row["quality_notes"], metadata=_parse(row["metadata"]))


def list_sensors() -> list[Sensor]:
    with get_connection() as conn:
        rows = conn.execute("SELECT s.*, a.name AS asset_name FROM sensors s LEFT JOIN assets a ON a.id=s.asset_id ORDER BY s.name").fetchall()
        latest = {row["sensor_id"]: row for row in conn.execute("SELECT t.* FROM telemetry t JOIN (SELECT sensor_id, MAX(timestamp) AS max_ts FROM telemetry GROUP BY sensor_id) x ON t.sensor_id=x.sensor_id AND t.timestamp=x.max_ts").fetchall()}
    now = datetime.now(timezone.utc)
    result = []
    for row in rows:
        last_seen = _dt(row["last_seen"])
        state = ConnectionState(row["connection_state"])
        if not row["enabled"]:
            state = ConnectionState.DISABLED
        elif last_seen and (now - last_seen).total_seconds() > get_settings().stale_telemetry_seconds:
            state = ConnectionState.STALE
        result.append(Sensor(id=row["id"], name=row["name"], asset_id=row["asset_id"], asset_name=row["asset_name"], measurement_types=json.loads(row["measurement_types"]), source=row["source"], enabled=bool(row["enabled"]), connection_state=state, last_seen=last_seen, latest_measurement=_telemetry_from_row(latest[row["id"]]) if row["id"] in latest else None, metadata=_parse(row["metadata"])))
    return result


def get_sensor(sensor_id: str) -> Sensor | None:
    return next((sensor for sensor in list_sensors() if sensor.id == sensor_id), None)


def create_sensor(payload: SensorCreate) -> Sensor:
    with get_connection() as conn:
        if not conn.execute("SELECT 1 FROM assets WHERE id=?", (payload.asset_id,)).fetchone():
            raise ValueError(f"Asset {payload.asset_id} does not exist")
        if conn.execute("SELECT 1 FROM sensors WHERE id=?", (payload.id,)).fetchone():
            raise ValueError(f"Sensor {payload.id} already exists")
        conn.execute("INSERT INTO sensors VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (payload.id, payload.name, payload.asset_id, _json(payload.measurement_types), payload.source, int(payload.enabled), "CONFIGURED", None, _json(payload.metadata)))
    return get_sensor(payload.id)


def patch_sensor(sensor_id: str, payload: SensorPatch) -> Sensor | None:
    fields = payload.model_dump(exclude_none=True)
    if not fields:
        return get_sensor(sensor_id)
    with get_connection() as conn:
        if not conn.execute("SELECT 1 FROM sensors WHERE id=?", (sensor_id,)).fetchone():
            return None
        if "asset_id" in fields and not conn.execute("SELECT 1 FROM assets WHERE id=?", (fields["asset_id"],)).fetchone():
            raise ValueError(f"Asset {fields['asset_id']} does not exist")
        values = []
        updates = []
        for key, value in fields.items():
            db_key = {"measurement_types": "measurement_types", "metadata": "metadata"}.get(key, key)
            updates.append(f"{db_key}=?")
            values.append(_json(value) if isinstance(value, (list, dict)) else int(value) if isinstance(value, bool) else value)
        values.append(sensor_id)
        conn.execute(f"UPDATE sensors SET {', '.join(updates)} WHERE id=?", values)
    return get_sensor(sensor_id)


def insert_telemetry(record: TelemetryRecord) -> bool:
    with get_connection() as conn:
        try:
            conn.execute("INSERT INTO telemetry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (record.id, record.sensor_id, record.asset_id, record.timestamp.isoformat(), record.voltage, record.current, record.active_power, record.reactive_power, record.frequency, record.power_factor, record.source, record.quality.value, record.quality_notes, _json(record.metadata), datetime.now(timezone.utc).isoformat()))
            conn.execute("UPDATE sensors SET last_seen=?, connection_state='REPORTING' WHERE id=?", (record.timestamp.isoformat(), record.sensor_id))
            return True
        except Exception as exc:
            if "UNIQUE constraint" in str(exc):
                return False
            raise


def query_history(page: int = 1, page_size: int = 50, sensor_id: str | None = None, asset_id: str | None = None, quality: str | None = None, start: datetime | None = None, end: datetime | None = None) -> tuple[list[TelemetryRecord], int]:
    clauses = []
    args: list[Any] = []
    if sensor_id:
        clauses.append("sensor_id=?"); args.append(sensor_id)
    if asset_id:
        clauses.append("asset_id=?"); args.append(asset_id)
    if quality:
        clauses.append("quality=?"); args.append(quality)
    if start:
        clauses.append("timestamp>=?"); args.append(start.isoformat())
    if end:
        clauses.append("timestamp<=?"); args.append(end.isoformat())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    offset = (page - 1) * page_size
    with get_connection() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM telemetry {where}", args).fetchone()[0]
        rows = conn.execute(f"SELECT * FROM telemetry {where} ORDER BY timestamp DESC LIMIT ? OFFSET ?", args + [page_size, offset]).fetchall()
    return [_telemetry_from_row(row) for row in rows], total


def latest_telemetry(limit: int = 100) -> list[TelemetryRecord]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM telemetry ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
    return [_telemetry_from_row(row) for row in rows]


def quality_summary() -> dict[str, int]:
    with get_connection() as conn:
        counts = {row["quality"].lower(): row["n"] for row in conn.execute("SELECT quality, COUNT(*) n FROM telemetry GROUP BY quality")}
        total = conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
        stale = conn.execute("SELECT COUNT(*) FROM sensors WHERE enabled=1 AND (last_seen IS NULL OR last_seen < ?)", ((datetime.now(timezone.utc) - timedelta(seconds=get_settings().stale_telemetry_seconds)).isoformat(),)).fetchone()[0]
    return {"valid": counts.get("valid", 0), "suspect": counts.get("suspect", 0), "invalid": counts.get("invalid", 0), "missing": counts.get("missing", 0), "duplicates": 0, "out_of_order": 0, "stale_sensors": stale, "total": total}


def dashboard_summary() -> dict[str, Any]:
    sensors = list_sensors()
    assets = list_assets()
    records = latest_telemetry(200)
    values = [record for record in records if record.quality.value in ("VALID", "SUSPECT")]
    latest_timestamp = max((record.timestamp for record in records), default=None)
    return {"total_assets": len(assets), "active_sensors": sum(1 for sensor in sensors if sensor.enabled and sensor.connection_state == ConnectionState.REPORTING), "sensors_with_issues": sum(1 for sensor in sensors if sensor.connection_state in (ConnectionState.STALE, ConnectionState.INTERRUPTED, ConnectionState.DISABLED)), "latest_aggregate_power": round(sum(record.active_power or 0 for record in values), 2) if values else None, "average_frequency": round(sum(record.frequency for record in values if record.frequency is not None) / len([record for record in values if record.frequency is not None]), 2) if any(record.frequency is not None for record in values) else None, "average_voltage": round(sum(record.voltage for record in values if record.voltage is not None) / len([record for record in values if record.voltage is not None]), 2) if any(record.voltage is not None for record in values) else None, "measurements_received": len(records), "data_quality": quality_summary(), "latest_timestamp": latest_timestamp}
