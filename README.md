# 10-min Delivery

Family grocery ordering via WhatsApp + Zepto. Family members post items on WhatsApp; the app syncs them to a Zepto cart hourly and triggers a daily COD order at 6 PM — with admin approval via WhatsApp.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

flask --app wsgi:app run --port 5001
```

Open [http://localhost:5001](http://localhost:5001) for the coming-soon page.

Health check: [http://localhost:5001/health](http://localhost:5001/health)

> On macOS, port 5000 is often used by AirPlay Receiver — use 5001 or disable AirPlay in System Settings.

## Project layout

```
docs/PLAN.md           # Architecture plan
src/app/               # Flask API (backend)
  routes/              # HTTP blueprints
  templates/           # Temporary Jinja UI (moving to React)
  models/              # SQLAlchemy models (upcoming)
  services/            # Business logic (upcoming)
  adapters/            # WhatsApp, Zepto MCP (upcoming)
frontend/              # React SPA (upcoming)
tests/
```

## Local Postgres (optional)

```bash
docker compose up -d db
cp .env.example .env
```

## Tests

```bash
pytest
```

## Architecture

See [docs/PLAN.md](docs/PLAN.md) for the full architecture plan.
