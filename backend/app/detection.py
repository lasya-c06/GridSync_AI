from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from math import sqrt
from statistics import mean, pstdev
from typing import Any

from .schemas import DetectionRule, DetectionSeverity, DetectionStatus, TelemetryRecord


class DetectionKind(str, Enum):
    RANGE = "RANGE"
    CHANGE = "CHANGE"
    ROLLING_ZSCORE = "ROLLING_ZSCORE"
    QUALITY = "QUALITY"
    FRESHNESS = "FRESHNESS"


@dataclass(frozen=True)
class DetectionFinding:
    rule: DetectionRule
    group_key: str
    sensor_id: str | None
    asset_id: str | None
    measurement: str | None
    observed_value: float | None
    threshold: float | None
    reference_value: float | None
    quality: str | None
    timestamp: datetime
    message: str


@dataclass(frozen=True)
class DetectionEvaluation:
    findings: list[DetectionFinding]
    clear_group_keys: list[str]


def _value(record: TelemetryRecord, measurement: str | None) -> float | None:
    if not measurement:
        return None
    value = getattr(record, measurement, None)
    return float(value) if value is not None else None


def _group(rule: DetectionRule, record: TelemetryRecord) -> str:
    scope = record.sensor_id if rule.kind != DetectionKind.FRESHNESS else (record.sensor_id if record.sensor_id else record.asset_id)
    return f"{rule.id}:{scope}:{rule.measurement or 'quality'}"


def _rule_by_kind(rules: list[DetectionRule], kind: DetectionKind, measurement: str | None = None) -> list[DetectionRule]:
    return [rule for rule in rules if rule.enabled and rule.kind == kind and (measurement is None or rule.measurement == measurement)]


class DetectionEngine:
    """Pure, deterministic screening engine. It makes no claim of fault diagnosis."""

    def evaluate(self, record: TelemetryRecord, previous: TelemetryRecord | None, history: list[TelemetryRecord], rules: list[DetectionRule]) -> DetectionEvaluation:
        findings: list[DetectionFinding] = []
        clear: list[str] = []
        valid_record = record.quality.value == "VALID"

        quality_rules = _rule_by_kind(rules, DetectionKind.QUALITY)
        for rule in quality_rules:
            if record.quality.value == "VALID":
                clear.append(_group(rule, record))
            else:
                severity = DetectionSeverity.WARNING if record.quality.value == "SUSPECT" else DetectionSeverity.INFO
                findings.append(DetectionFinding(rule, _group(rule, record), record.sensor_id, record.asset_id, None, None, None, None, record.quality.value, record.timestamp, f"Telemetry quality is {record.quality.value}; electrical anomaly rules were skipped for this record."))

        if not valid_record:
            return DetectionEvaluation(findings, clear)

        for rule in _rule_by_kind(rules, DetectionKind.RANGE):
            value = _value(record, rule.measurement)
            lower = float(rule.configuration.get("lower"))
            upper = float(rule.configuration.get("upper"))
            group_key = _group(rule, record)
            if value is None:
                clear.append(group_key)
            elif value < lower or value > upper:
                findings.append(DetectionFinding(rule, group_key, record.sensor_id, record.asset_id, rule.measurement, value, lower if value < lower else upper, None, record.quality.value, record.timestamp, f"{rule.measurement} value {value:.3f} is outside the demo range {lower:g}–{upper:g}. This is a possible anomaly, not a confirmed fault."))
            else:
                clear.append(group_key)

        if previous and previous.timestamp < record.timestamp and previous.quality.value == "VALID":
            for rule in _rule_by_kind(rules, DetectionKind.CHANGE):
                current = _value(record, rule.measurement)
                prior = _value(previous, rule.measurement)
                if current is None or prior is None:
                    continue
                absolute = abs(current - prior)
                percent = absolute / abs(prior) if prior else None
                absolute_limit = float(rule.configuration.get("absolute_threshold", 0))
                percentage_limit = float(rule.configuration.get("percentage_threshold", 0))
                threshold = absolute_limit if absolute >= absolute_limit else percentage_limit
                triggered = absolute >= absolute_limit or (percent is not None and percent >= percentage_limit)
                group_key = _group(rule, record)
                if triggered:
                    comparison = f"previous {prior:.3f}; absolute change {absolute:.3f}"
                    if percent is not None:
                        comparison += f" ({percent * 100:.1f}%)"
                    findings.append(DetectionFinding(rule, group_key, record.sensor_id, record.asset_id, rule.measurement, current, threshold, prior, record.quality.value, record.timestamp, f"Unusual {rule.measurement} change detected: {comparison}. This is a screening result, not a confirmed fault."))
                else:
                    clear.append(group_key)

        for rule in _rule_by_kind(rules, DetectionKind.ROLLING_ZSCORE):
            value = _value(record, rule.measurement)
            valid_history = [_value(item, rule.measurement) for item in history if item.quality.value == "VALID" and item.timestamp < record.timestamp]
            valid_history = [item for item in valid_history if item is not None][-int(rule.configuration.get("window_size", 12)):]
            min_samples = int(rule.configuration.get("min_samples", 5))
            group_key = _group(rule, record)
            if value is None or len(valid_history) < min_samples:
                clear.append(group_key)
                continue
            deviation = pstdev(valid_history)
            z_score = abs(value - mean(valid_history)) / deviation if deviation else 0.0
            limit = float(rule.configuration.get("z_score", 3.0))
            if z_score >= limit:
                findings.append(DetectionFinding(rule, group_key, record.sensor_id, record.asset_id, rule.measurement, value, limit, mean(valid_history), record.quality.value, record.timestamp, f"{rule.measurement} deviates {z_score:.2f} standard deviations from the rolling demo baseline. This is a possible anomaly, not a confirmed fault."))
            else:
                clear.append(group_key)

        return DetectionEvaluation(findings, clear)


def default_detection_rules() -> list[DetectionRule]:
    now = datetime.now(timezone.utc)
    return [
        DetectionRule(id="voltage_demo_range", name="Voltage demo range", description="Screens valid voltage readings against the configured fictional demonstration band.", kind=DetectionKind.RANGE, measurement="voltage", enabled=True, severity=DetectionSeverity.WARNING, configuration={"lower": 200, "upper": 260, "unit": "V"}, updated_at=now),
        DetectionRule(id="frequency_demo_range", name="Frequency demo range", description="Screens valid frequency readings against the configured fictional demonstration band.", kind=DetectionKind.RANGE, measurement="frequency", enabled=True, severity=DetectionSeverity.WARNING, configuration={"lower": 45, "upper": 65, "unit": "Hz"}, updated_at=now),
        DetectionRule(id="sudden_voltage_change", name="Sudden voltage change", description="Compares consecutive valid readings for the same sensor.", kind=DetectionKind.CHANGE, measurement="voltage", enabled=True, severity=DetectionSeverity.WARNING, configuration={"absolute_threshold": 10, "percentage_threshold": 0.08, "unit": "V"}, updated_at=now),
        DetectionRule(id="sudden_frequency_change", name="Sudden frequency change", description="Compares consecutive valid frequency readings for the same sensor.", kind=DetectionKind.CHANGE, measurement="frequency", enabled=True, severity=DetectionSeverity.WARNING, configuration={"absolute_threshold": 1, "percentage_threshold": 0.02, "unit": "Hz"}, updated_at=now),
        DetectionRule(id="rolling_voltage_deviation", name="Rolling voltage deviation", description="Uses a rolling z-score only after sufficient valid history exists.", kind=DetectionKind.ROLLING_ZSCORE, measurement="voltage", enabled=True, severity=DetectionSeverity.WARNING, configuration={"window_size": 12, "min_samples": 5, "z_score": 3.0, "unit": "V"}, updated_at=now),
        DetectionRule(id="telemetry_quality_screen", name="Telemetry quality screen", description="Reports suspect, missing, and invalid Stage 1 records separately from electrical anomalies.", kind=DetectionKind.QUALITY, measurement=None, enabled=True, severity=DetectionSeverity.WARNING, configuration={}, updated_at=now),
        DetectionRule(id="sensor_freshness", name="Sensor freshness", description="Reports sensors with no recent telemetry; freshness is not an electrical fault diagnosis.", kind=DetectionKind.FRESHNESS, measurement=None, enabled=True, severity=DetectionSeverity.WARNING, configuration={"stale_seconds": 20}, updated_at=now),
    ]
