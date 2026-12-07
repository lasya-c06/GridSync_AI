from datetime import datetime, timezone

from .schemas import QualityStatus, TelemetryInput


def validate_measurement(measurement: TelemetryInput) -> tuple[QualityStatus, str]:
    """Apply data-quality rules, not physical sensor-accuracy claims.

    A measurement is suspect when it is outside normal demonstration operating bands;
    invalid when a required electrical field is missing or structurally impossible.
    The bands are intentionally configurable in a future settings service.
    """
    required = (measurement.voltage, measurement.current, measurement.active_power, measurement.frequency)
    if any(value is None for value in required):
        return QualityStatus.MISSING, "One or more required fields are missing"
    if measurement.frequency < 45 or measurement.frequency > 65:
        return QualityStatus.SUSPECT, "Frequency is outside the demonstration band of 45–65 Hz"
    if measurement.power_factor is not None and abs(measurement.power_factor) > 1:
        return QualityStatus.INVALID, "Power factor must be between -1 and 1"
    if measurement.voltage == 0 or measurement.current < 0:
        return QualityStatus.INVALID, "Voltage cannot be zero and current cannot be negative"
    if measurement.voltage < 200 or measurement.voltage > 260:
        return QualityStatus.SUSPECT, "Voltage is outside the demonstration band of 200–260 V"
    return QualityStatus.VALID, ""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
