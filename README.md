# GridSync AI

GridSync AI is a transparent smart-grid sensing and anomaly-screening prototype for a fictional demonstration network. It combines a FastAPI backend with a React/Vite operator console.

> **Demo only:** all readings are simulated. This project is not utility-grid monitoring, a safety system, or a controller for electrical equipment.

## What it includes

- **SENSE:** simulated telemetry, validation, SQLite persistence, CSV export, and live WebSocket updates.
- **DETECT:** deterministic, explainable range, change, rolling-window, quality, and freshness rules.
- **Operator console:** Overview, Live Grid, Detect, Assets, Sensors, History, Data Quality, and Settings pages.
- **Event lifecycle:** grouped events with `OPEN`, `ACKNOWLEDGED`, and `RESOLVED` states.
- **Future-stage boundary:** contracts document where PREDICT, OPTIMIZE, and ACT could be added without pretending those capabilities exist today.

## Technology

| Layer | Technology |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| Persistence | SQLite behind repository classes |
| Frontend | React, TypeScript, Vite, Recharts, Lucide |
| Testing | Pytest |

## Repository layout

```text
backend/
  app/                 FastAPI application and domain services
  tests/               backend unit and API tests
  requirements.txt     Python dependencies
frontend/
  src/                 React application, components, and pages
  package.json         frontend scripts and dependencies
README.md
```

Generated environments, caches, local databases, build output, and secrets are intentionally ignored by Git. Install dependencies locally from the committed manifests instead.

## Quick start on Windows

### 1. Start the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

The interactive API docs are available at <http://127.0.0.1:8000/docs>.

### 2. Start the frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The frontend defaults to `http://127.0.0.1:8000`; override it in `frontend/.env` with `VITE_API_URL` when needed.

## Tests and production build

Run backend tests:

```powershell
cd backend
pytest
```

Build the frontend:

```powershell
cd frontend
npm run build
```

## Detection model

DETECT evaluates the same validated telemetry record that SENSE persists. The default demo rules are:

- Voltage outside 200–260 V: warning.
- Frequency outside 45–65 Hz: warning.
- Sudden voltage change: at least 10 V or 8% from the previous valid reading.
- Sudden frequency change: at least 1 Hz or 2% from the previous valid reading.
- Rolling voltage deviation: z-score ≥ 3 after at least 5 valid samples in a 12-sample window.
- Non-`VALID` telemetry quality: a separate information/warning event.
- No report for 20 seconds: freshness warning, not an electrical-fault diagnosis.

Configuration and event data are persisted in SQLite. The main detection endpoints are:

```text
GET   /api/v1/detect/summary
GET   /api/v1/detect/events
GET   /api/v1/detect/events/{event_id}
POST  /api/v1/detect/events/{event_id}/acknowledge
GET   /api/v1/detect/rules
PATCH /api/v1/detect/rules/{rule_id}
POST  /api/v1/detect/evaluate?limit=100
WS    /ws/telemetry
WS    /ws/detections
```

## Data and safety notes

The simulator uses the explicitly stated single-phase-equivalent demonstration assumption `P = V × I × PF / 1000`. It is not a universal three-phase calculation. Missing values remain `null`; out-of-range values are labelled `SUSPECT`; structurally impossible values are `INVALID`.

This prototype intentionally does not include authentication, production retention, PostgreSQL migrations, hardware drivers, GIS, role-based access, operational approvals, ML diagnosis, forecasting, dispatch, or control workflows.

## License

No open-source license has been declared yet. Add one before distributing this project outside the intended repository or team.
