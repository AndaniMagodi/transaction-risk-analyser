# Transaction Risk Analyser

An AI-assisted tool that flags risky financial transactions, built so the AI is never trusted blindly. Exact statistics are computed in Python, an LLM (Groq) interprets them into a structured risk assessment, and every flag the model returns is reconciled against the submitted batch. A transaction ID the model invented is dropped, not stored.

![Transaction Risk Analyser dashboard: risk score 100, Critical risk level, ten flagged transactions with reasons and severity, and recommendations](docs/screenshots/risk-analyser-dashboard.png)

Upload a CSV, get back a risk score, severity-ranked flags with reasons, and recommendations. Every analysis is persisted to PostgreSQL and rolls up into a live dashboard with per-account filtering and follow-up questions.

**Stack:** FastAPI, SQLAlchemy, PostgreSQL, Pydantic, Groq API, React, TypeScript, MUI, TanStack Query, pytest.

## How it works

1. Upload a CSV of transactions or paste raw JSON (up to 2,000 per request, validated by Pydantic).
2. `SignalDetector` computes exact statistics in Python: totals, duplicates, round-number amounts, 3-sigma outliers, repeated merchants, busiest dates.
3. The LLM receives the transactions plus those verified signals and must answer in a fixed JSON schema: risk score, risk level, summary, up to 10 severity-ordered flags, recommendations.
4. The response is extracted from untidy model output by bracket matching, validated against the schema, and retried with a corrective prompt if malformed (up to 2 retries).
5. `_reconcile_flags` drops any flag that references an ID not in the submitted batch, deduplicates by severity, and caps the list.
6. The result is persisted with a stable ID and shown on a dashboard whose aggregate stats are computed in SQL.

## Design decisions

- **Deterministic maths, probabilistic judgement.** The model is handed verified numbers and instructed never to contradict them, instead of being asked to do arithmetic it is unreliable at.
- **Never trust the model's references.** Reconciliation guarantees a hallucinated transaction ID cannot reach the dashboard.
- **Token-aware batching.** Oversized inputs are chunked by estimated token count (6,000 per batch), analysed concurrently (up to 4 workers), and merged into one result.
- **Model as configuration.** Hosted models get retired. `GROQ_MODEL` makes that a redeploy, not a code change.
- **One AI integration point.** `RiskAnalysisService` owns all Groq interaction, so swapping providers touches one file. `SignalDetector` and `BatchProcessor` have no LLM dependency and stay independently testable.
- **Unified deployment.** One FastAPI process serves both the API and the built React frontend: one process, one URL.
- **Native ZAR amounts.** Built for the South African market directly, no currency conversion.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, PostgreSQL, Pydantic |
| AI | Groq API (model set by `GROQ_MODEL`, default `openai/gpt-oss-20b`) |
| Frontend | React, TypeScript, MUI, TanStack Query |
| CSV parsing | PapaParse |
| Tests | pytest |

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/analyze` | Analyse a batch of transactions, persist the result, return it with `id` |
| POST | `/api/analyses/{id}/ask` | Ask a follow-up question about a saved analysis |
| GET | `/api/accounts` | Distinct account/client names |
| GET | `/api/dashboard` | Aggregate stats computed in SQL (optional `?account=` filter) |
| GET | `/api/analyses` | Analysis history (optional `?account=`, `?limit=`, `?offset=`) |
| GET | `/api/analyses/{id}` | Full analysis detail including flags and transactions |
| GET | `/api/health` | Health check, including database connectivity and active model |

## Running locally

Prerequisites: Python 3.12+, Node.js 18+, PostgreSQL, and a free Groq API key (console.groq.com).

```bash
# 1. Build the frontend
cd frontend
npm install
npm run build
mkdir -p ../backend/static
cp -r dist/* ../backend/static/

# 2. Set up the backend
cd ../backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Configure environment (the app refuses to start without these)
cat > .env << 'ENV'
GROQ_API_KEY=your_key_here
DATABASE_URL=postgresql://user@localhost:5432/risk_analyser
ENV

# 4. Create the database
psql postgres -c "CREATE DATABASE risk_analyser;"

# 5. Run
uvicorn app.main:app --reload
```

Visit `http://localhost:8000`; the dashboard and API are served from the same origin. For frontend-only development, `npm run dev` in `frontend/` starts Vite with hot reload and proxies API calls to port 8000.

Optional environment variables: `GROQ_MODEL` (override the default model without a code change) and `ALLOWED_ORIGINS` (comma-separated CORS origins for split deployments).

## Tests

```bash
cd backend
source venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

The suite covers the statistics, batching and merging, JSON extraction from untidy model output, flag reconciliation, and every API route. The LLM is stubbed and the routes run against SQLite, so no API key or PostgreSQL instance is needed.

## CSV format

```csv
id,amount,merchant,date
1,500,Shoprite,2026-06-15
2,50000,Unknown,2026-06-15
```

Each row must include `id`, `amount`, `merchant`, and `date`. Sample files (`sample_transactions.csv`, `realistic_transactions.csv`) and the generator (`generate_data.py`) are in the repo.
