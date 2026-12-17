# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A novel translation and publishing system that translates English novels to Japanese using an external LLM translation server (MLX-based). It provides a web UI for managing translation tasks and publishing content as EPUB files.

## Architecture

Three Docker Compose services + one external dependency:

- **API** (`/api`) - Flask (Python 3.13) on port 5000 (exposed as 5001). REST API for task management, and EPUB/Markdown generation via Pandoc.
- **Frontend** (`/frontend`) - Vue 3 + Vite + Vuetify SPA served by Nginx over HTTPS on port 3443 (port 3000 redirects HTTP to HTTPS). Nginx proxies `/api/` to the API service, and the frontend API client in `src/api/taskQueue.js` uses `/api` as its base URL. Certificates live in `./certs` (`server.crt`/`server.key`); if missing, a self-signed one is generated at startup for `SSL_HOSTNAMES`. Set `ENABLE_SSL=false` to serve plain HTTP on port 3000 instead (no redirect, no certificate); `frontend/select-nginx-conf.sh` picks `nginx/ssl.conf.template` or `nginx/plain.conf.template` at startup.
- **Task Runner** (`/task_runner`) - Background Python process polling SQLite every 1s for pending tasks. Uses `network_mode: host` for direct localhost access. Chunks text by token count (max 500 tokens via NLTK), calls the translation server for each chunk, and stores results in TinyDB.
- **Translation Server** (`/translation_server`) - External FastAPI service on port 8000 using `mlx-community/plamo-2-translate`. Must be running separately before starting other services. Endpoint: `POST /translate-raw` (text/plain body).

### Data Flow

1. User submits URL or raw text via frontend → API creates task in SQLite (status=0)
2. Task Runner picks up pending tasks → updates status to 100 → calls translation server chunk by chunk → updates progress → stores translations in TinyDB → sets status to 200 (or 500 on error)
3. User views results / downloads EPUB/Markdown via frontend

### Databases

- **SQLite** (`data/database.db`) - Task queue metadata. Schema in `api/task_ddl.sql`. Status codes: 0=pending, 100=processing, 200=done, 201=interrupted, 202=cancelled, 500=error.
  `task_glossary` holds per-task glossary pairs (`source`→`target`) given via the `glossary` field of `/enqueue` and `/enqueue-raw`. The task runner passes the terms that appear in each chunk to plamo-3-translate as `chat_template_kwargs.glossary`. The API and runner create the table if it is missing.
- **TinyDB** (`data/database.json`) - Translation results (original + translated text pairs keyed by task_id).

## Build & Run Commands

```bash
# Setup
cp .env.example .env
chmod +x init-db.sh && ./init-db.sh

# Start all services (translation server must be running on port 8000 first)
docker compose up -d

# Rebuild a specific service after code changes
docker compose build api && docker compose up -d api
docker compose build frontend && docker compose up -d frontend
docker compose build task_runner && docker compose up -d task_runner

# View logs
docker compose logs -f [api|frontend|task_runner]

# Initialize database manually
sqlite3 data/database.db < api/task_ddl.sql

# Frontend local dev
cd frontend && npm run dev     # Vite dev server
cd frontend && npm run build   # Production build
```

## Key Environment Variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `TRANSLATE_SERVER_HOST` | Translation server address | `host.docker.internal:8000` |
| `DATABASE_PATH` | SQLite file path (set by Docker) | — |
| `JSON_DATABASE_PATH` | TinyDB file path (set by Docker) | — |

## Code Conventions

- Comments and log messages are in Japanese
- Commit messages are in Japanese
- The project uses no linter, formatter, or test framework
- API server entry point: `api/server.py` (run with Flask)
- Task runner entry point: `task_runner/runner.py` (run with `python runner.py <db_path> <json_db_path>`)
