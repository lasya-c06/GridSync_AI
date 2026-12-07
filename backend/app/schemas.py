from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AssetType(str, Enum):
    SUBSTATION = "SUBSTATION"
    TRANSFORMER = "TRANSFORMER"
    FEEDER = "FEEDER"
    BUS = "BUS"
    METER = "METER"
    SENSOR = "SENSOR"


class AssetStatus(str, Enum):
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"
    UNKNOWN = "UNKNOWN"
    WARNING = "WARNING"


class QualityStatus(str, Enum):
    VALID = "VALID"
    SUSPECT = "SUSPECT"
    INVALID = "INVALID"
    MISSING = "MISSING"


class ConnectionState(str, Enum):
    CONFIGURED = "CONFIGURED"
    REPORTING = "REPORTING"
    STALE = "STALE"
    DISABLED = "DISABLED"
    INTERRUPTED = "INTERRUPTED"


class Asset(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    asset_type: AssetType
    zone: str
    parent_id: str | None = None
    status: AssetStatus
    metadata: dict[str, Any] = Field(default_factory=dict)
    sensor_ids: list[str] = Field(default_factory=list)


class SensorCreate(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    asset_id: str = Field(min_length=2, max_length=64)
    measurement_types: list[str] = Field(min_length=1)
    source: str = Field(default="SIMULATED", min_length=2, max_length=40)
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class SensorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    asset_id: str | None = None
    enabled: bool | None = None
    measurement_types: list[str] | None = None
    metadata: dict[str, Any] | None = None


class Sensor(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    asset_id: str
    asset_name: str | None = None
    measurement_types: list[str]
    source: str
    enabled: bool
    connection_state: ConnectionState
    last_seen: datetime | None = None
    latest_measurement: "TelemetryRecord | None" = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TelemetryRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    sensor_id: str
    asset_id: str
    timestamp: datetime
    voltage: float | None = Field(default=None, ge=0, le=1000)
    current: float | None = Field(default=None, ge=0, le=10000)
    active_power: float | None = Field(default=None, ge=-100000, le=100000)
    reactive_power: float | None = Field(default=None, ge=-100000, le=100000)
    frequency: float | None = Field(default=None, ge=0, le=100)
    power_factor: float | None = Field(default=None, ge=-1, le=1)
    source: str
    quality: QualityStatus
    quality_notes: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class TelemetryInput(BaseModel):
    id: str | None = None
    sensor_id: str
    asset_id: str
    timestamp: datetime
    voltage: float | None = Field(default=None, ge=0, le=1000)
    current: float | None = Field(default=None, ge=0, le=10000)
    active_power: float | None = Field(default=None, ge=-100000, le=100000)
    reactive_power: float | None = Field(default=None, ge=-100000, le=100000)
    frequency: float | None = Field(default=None, ge=0, le=100)
    power_factor: float | None = Field(default=None, ge=-1, le=1)
    source: str = "SIMULATED"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone, preferably UTC")
        return value


class DataQualitySummary(BaseModel):
    valid: int
    suspect: int
    invalid: int
    missing: int
    duplicates: int
    out_of_order: int
    stale_sensors: int
    total: int


class DashboardSummary(BaseModel):
    total_assets: int
    active_sensors: int
    sensors_with_issues: int
    latest_aggregate_power: float | None
    average_frequency: float | None
    average_voltage: float | None
    measurements_received: int
    data_quality: DataQualitySummary
    latest_timestamp: datetime | None
    source_label: str = "DEMO / SIMULATED"


class SimulatorStatus(BaseModel):
    running: bool
    paused: bool
    scenario: str
    interval_seconds: float
    seed: int | None
    last_generated_at: datetime | None


class PaginatedTelemetry(BaseModel):
    items: list[TelemetryRecord]
    total: int
    page: int
    page_size: int


class SimulatorCommand(BaseModel):
    scenario: str | None = None


class DetectionSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class DetectionStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class DetectionRule(BaseModel):
    id: str
    name: str
    description: str
    kind: str
    measurement: str | None = None
    enabled: bool
    severity: DetectionSeverity
    configuration: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class DetectionRuleUpdate(BaseModel):
    enabled: bool | None = None
    severity: DetectionSeverity | None = None
    configuration: dict[str, Any] | None = None


class DetectionEvent(BaseModel):
    id: str
    group_key: str
    rule_id: str
    rule_name: str
    rule_description: str
    severity: DetectionSeverity
    status: DetectionStatus
    sensor_id: str | None = None
    asset_id: str | None = None
    measurement: str | None = None
    observed_value: float | None = None
    threshold: float | None = None
    reference_value: float | None = None
    quality: QualityStatus | None = None
    message: str
    timestamp: datetime
    first_detected_at: datetime
    last_observed_at: datetime
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None
    occurrence_count: int = 1
    source_label: str = "DEMO / SIMULATED"
    metadata: dict[str, Any] = Field(default_factory=dict)


class DetectionSummary(BaseModel):
    open_events: int
    critical_events: int
    warning_events: int
    info_events: int
    acknowledged_events: int
    resolved_recent: int
    total_events: int
    last_evaluated_at: datetime | None = None
    source_label: str = "DEMO / SIMULATED"


class DetectionEventPage(BaseModel):
    items: list[DetectionEvent]
    total: int
    page: int
    page_size: int


class DetectionEvaluationResult(BaseModel):
    evaluated_records: int
    created_or_updated_events: int
    resolved_events: int
    evaluated_at: datetime
