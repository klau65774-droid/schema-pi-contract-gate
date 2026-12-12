# Usage Guide — schema-pi-contract-gate

## 1. Local CPU Setup (Python 3.12 + Node.js)

### Backend Setup
```bash
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
```

Export OpenAPI schema and run backend verification:
```bash
PYTHONPATH=backend/src python -B -m schema_pi_gate.export_openapi
ruff check backend/src tests/backend benchmarks
mypy --strict backend/src/schema_pi_gate
pytest tests/backend
```

### Frontend Setup
```bash
cd frontend
npm install
npm test
npm run build
```

## 2. Running the Live Console

Start the FastAPI backend (`:8000`) and Vite preview/dev server (`:5173` or `:4173`):
```bash
PYTHONPATH=backend/src python -B -m uvicorn schema_pi_gate.api:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

## 3. Environment Variables (`.env.example`)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `PI_MAX_RAM_MB` | `4096` | Raspberry Pi 4B 4 GB working-set cap |
| `PI_THERMAL_WARN_C` | `75.0` | Thermal throttle threshold (halves batch & AST depth budgets) |
| `PI_THERMAL_TRIP_C` | `80.0` | Thermal trip threshold (fails closed with HTTP `503`) |
| `PI_SIMULATED_TEMP_C` | _(empty)_ | Optional override for deterministic thermal testing |
| `CONTRACT_GATE_DB_PATH` | `data/contract_gate.sqlite3` | SQLite WAL (`synchronous=FULL`) audit database path |
| `CONTRACT_GATE_METRICS_PATH` | `docs/test_metrics.json` | Sealed benchmark metrics JSON for provenance verification |
| `CONTRACT_GATE_CORS_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Allowed frontend origins |

## 4. Packaging Verification

Build wheel and source distribution without `.pyc` contamination:
```bash
python -B -m build
```
