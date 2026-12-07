import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .core.config import get_settings


def _database_path() -> str:
    url = get_settings().database_url
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        return str(Path(path).resolve())
    raise RuntimeError("This prototype supports SQLite locally. Set DATABASE_URL to sqlite:///./gridsync.db.")


@contextmanager
def get_connection():
    connection = sqlite3.connect(_database_path(), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS assets (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                zone TEXT NOT NULL,
                parent_id TEXT,
                status TEXT NOT NULL DEFAULT 'ONLINE',
                metadata TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS sensors (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                asset_id TEXT NOT NULL,
                measurement_types TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'SIMULATED',
                enabled INTEGER NOT NULL DEFAULT 1,
                connection_state TEXT NOT NULL DEFAULT 'CONFIGURED',
                last_seen TEXT,
                metadata TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );
            CREATE TABLE IF NOT EXISTS telemetry (
                id TEXT PRIMARY KEY,
                sensor_id TEXT NOT NULL,
                asset_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                voltage REAL,
                current REAL,
                active_power REAL,
                reactive_power REAL,
                frequency REAL,
                power_factor REAL,
                source TEXT NOT NULL,
                quality TEXT NOT NULL,
                quality_notes TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                UNIQUE(sensor_id, timestamp),
                FOREIGN KEY(sensor_id) REFERENCES sensors(id),
                FOREIGN KEY(asset_id) REFERENCES assets(id)
            );
            CREATE INDEX IF NOT EXISTS idx_telemetry_timestamp ON telemetry(timestamp);
            CREATE INDEX IF NOT EXISTS idx_telemetry_sensor ON telemetry(sensor_id);
            CREATE INDEX IF NOT EXISTS idx_telemetry_asset ON telemetry(asset_id);
            CREATE TABLE IF NOT EXISTS detection_rules (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                kind TEXT NOT NULL,
                measurement TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                severity TEXT NOT NULL,
                configuration TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS detection_events (
                id TEXT PRIMARY KEY,
                group_key TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                rule_name TEXT NOT NULL,
                rule_description TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL,
                sensor_id TEXT,
                asset_id TEXT,
                measurement TEXT,
                observed_value REAL,
                threshold REAL,
                reference_value REAL,
                quality TEXT,
                message TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                first_detected_at TEXT NOT NULL,
                last_observed_at TEXT NOT NULL,
                acknowledged_at TEXT,
                resolved_at TEXT,
                occurrence_count INTEGER NOT NULL DEFAULT 1,
                source_label TEXT NOT NULL DEFAULT 'DEMO / SIMULATED',
                metadata TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(rule_id) REFERENCES detection_rules(id)
            );
            CREATE INDEX IF NOT EXISTS idx_detection_events_status ON detection_events(status);
            CREATE INDEX IF NOT EXISTS idx_detection_events_timestamp ON detection_events(timestamp);
            CREATE INDEX IF NOT EXISTS idx_detection_events_group ON detection_events(group_key);
            """
        )
