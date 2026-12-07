import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .core.config import get_settings
from .db import init_db
from .detection_repository import acknowledge_event, detection_summary, get_detection_event, get_detection_rule, list_detection_rules, query_detection_events, seed_detection_rules, update_detection_rule
from .detection_service import DetectionService
from .repository import create_sensor, dashboard_summary, get_asset, get_sensor, latest_telemetry, list_assets, list_sensors, patch_sensor, query_history, seed_demo_data
from .schemas import DashboardSummary, DetectionEvent, DetectionEventPage, DetectionEvaluationResult, DetectionRule, DetectionRuleUpdate, DetectionSummary, PaginatedTelemetry, Sensor, SensorCreate, SensorPatch, SimulatorCommand, SimulatorStatus, TelemetryRecord
from .simulator import TelemetrySimulator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("gridsync")


class ConnectionManager:
    def __init__(self):
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self.connections.discard(websocket)

    async def broadcast(self, record: TelemetryRecord):
        stale = []
        for websocket in self.connections:
            try:
                await websocket.send_json(record.model_dump(mode="json"))
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            self.disconnect(websocket)


manager = ConnectionManager()
detection_manager = ConnectionManager()
detection_service = DetectionService(detection_manager.broadcast)


async def handle_telemetry(record: TelemetryRecord):
    await detection_service.evaluate_record(record)
    await manager.broadcast(record)


simulator = TelemetrySimulator(handle_telemetry)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_demo_data()
    seed_detection_rules()
    await simulator.start("normal")
    yield
    await simulator.stop()


app = FastAPI(title="GridSync AI — SENSE API", version="1.0.0", description="Stage 1 fictional smart-grid telemetry and sensing prototype. All live readings are DEMO / SIMULATED.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok", "service": "gridsync-sense", "database": "sqlite", "simulation": "available"}


@app.get("/api/v1/dashboard/summary", response_model=DashboardSummary)
def dashboard():
    return dashboard_summary()


@app.get("/api/v1/assets")
def assets():
    return list_assets()


@app.get("/api/v1/assets/{asset_id}")
def asset(asset_id: str):
    result = get_asset(asset_id)
    if not result:
        raise HTTPException(404, f"Asset {asset_id} not found")
    return result


@app.get("/api/v1/sensors")
def sensors():
    return list_sensors()


@app.get("/api/v1/sensors/{sensor_id}", response_model=Sensor)
def sensor(sensor_id: str):
    result = get_sensor(sensor_id)
    if not result:
        raise HTTPException(404, f"Sensor {sensor_id} not found")
    return result


@app.post("/api/v1/sensors", response_model=Sensor, status_code=201)
def register_sensor(payload: SensorCreate):
    try:
        return create_sensor(payload)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.patch("/api/v1/sensors/{sensor_id}", response_model=Sensor)
def update_sensor(sensor_id: str, payload: SensorPatch):
    try:
        result = patch_sensor(sensor_id, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not result:
        raise HTTPException(404, f"Sensor {sensor_id} not found")
    return result


@app.get("/api/v1/telemetry/latest", response_model=list[TelemetryRecord])
def telemetry_latest(limit: int = Query(default=100, ge=1, le=1000)):
    return latest_telemetry(limit)


@app.get("/api/v1/telemetry/history", response_model=PaginatedTelemetry)
def telemetry_history(page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=500), sensor_id: str | None = None, asset_id: str | None = None, quality: str | None = None, start: datetime | None = None, end: datetime | None = None):
    if start and end and start > end:
        raise HTTPException(400, "start must be before end")
    items, total = query_history(page, page_size, sensor_id, asset_id, quality, start, end)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@app.get("/api/v1/telemetry/export.csv")
def telemetry_export(sensor_id: str | None = None, asset_id: str | None = None, quality: str | None = None, start: datetime | None = None, end: datetime | None = None):
    items, _ = query_history(1, 5000, sensor_id, asset_id, quality, start, end)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["id", "sensor_id", "asset_id", "timestamp", "voltage_v", "current_a", "active_power_kw", "reactive_power_kvar", "frequency_hz", "power_factor", "source", "quality", "quality_notes"])
    for item in items:
        writer.writerow([item.id, item.sensor_id, item.asset_id, item.timestamp.isoformat(), item.voltage, item.current, item.active_power, item.reactive_power, item.frequency, item.power_factor, item.source, item.quality.value, item.quality_notes])
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=gridsync-telemetry.csv"})


@app.get("/api/v1/data-quality/summary")
def data_quality():
    return dashboard_summary()["data_quality"]


@app.get("/api/v1/detect/summary", response_model=DetectionSummary)
async def detect_summary():
    await detection_service.evaluate_freshness()
    return detection_summary()


@app.get("/api/v1/detect/events", response_model=DetectionEventPage)
async def detect_events(page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200), sensor_id: str | None = None, asset_id: str | None = None, severity: str | None = None, status: str | None = None, rule_id: str | None = None, start: datetime | None = None, end: datetime | None = None):
    if start and end and start > end:
        raise HTTPException(400, "start must be before end")
    items, total = query_detection_events(page, page_size, sensor_id, asset_id, severity, status, rule_id, start, end)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@app.get("/api/v1/detect/events/{event_id}", response_model=DetectionEvent)
def detect_event(event_id: str):
    event = get_detection_event(event_id)
    if not event:
        raise HTTPException(404, f"Detection event {event_id} not found")
    return event


@app.post("/api/v1/detect/events/{event_id}/acknowledge", response_model=DetectionEvent)
def acknowledge_detection_event(event_id: str):
    event = acknowledge_event(event_id)
    if not event:
        raise HTTPException(404, f"Open detection event {event_id} not found")
    return event


@app.get("/api/v1/detect/rules", response_model=list[DetectionRule])
def detect_rules():
    return list_detection_rules()


@app.patch("/api/v1/detect/rules/{rule_id}", response_model=DetectionRule)
def patch_detect_rule(rule_id: str, payload: DetectionRuleUpdate):
    rule = update_detection_rule(rule_id, payload)
    if not rule:
        raise HTTPException(404, f"Detection rule {rule_id} not found")
    return rule


@app.post("/api/v1/detect/evaluate", response_model=DetectionEvaluationResult)
async def evaluate_detection(limit: int = Query(default=100, ge=1, le=1000)):
    return await detection_service.evaluate_recent(limit)


@app.get("/api/v1/simulator/status", response_model=SimulatorStatus)
def simulator_status():
    return simulator.status()


@app.post("/api/v1/simulator/start", response_model=SimulatorStatus)
async def simulator_start(command: SimulatorCommand | None = None):
    await simulator.start(command.scenario if command else None)
    return simulator.status()


@app.post("/api/v1/simulator/stop", response_model=SimulatorStatus)
async def simulator_stop():
    await simulator.stop()
    return simulator.status()


@app.post("/api/v1/simulator/pause", response_model=SimulatorStatus)
def simulator_pause():
    simulator.pause()
    return simulator.status()


@app.post("/api/v1/simulator/resume", response_model=SimulatorStatus)
def simulator_resume():
    simulator.resume()
    return simulator.status()


@app.websocket("/ws/telemetry")
async def telemetry_socket(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


@app.websocket("/ws/detections")
async def detection_socket(websocket: WebSocket):
    await detection_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        detection_manager.disconnect(websocket)
    except Exception:
        detection_manager.disconnect(websocket)
