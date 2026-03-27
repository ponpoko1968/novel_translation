# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A novel translation and publishing system that translates English novels to Japanese using vLLM (`pfnet/plamo-2-translate`). It provides a web UI for managing translation tasks and publishing content as EPUB files or sending to Kindle via email.

## Architecture

Three Docker Compose services:

- **API** (`/api`) - Flask (Python 3.13) on port 5000 (exposed as 5001). REST API for task management, EPUB/Markdown generation via Pandoc, and Gmail-based email sending.
- **Frontend** (`/frontend`) - Vue 3 + Vite + Vuetify SPA served by Nginx on port 3000. Nginx proxies `/api/` to the API service. The frontend API client in `src/api/taskQueue.js` hardcodes `http://127.0.0.1:5001` as the base URL.
- **Task Runner** (`/task_runner`) - Background Python process polling SQLite every 1s for pending tasks. Built on `vllm/vllm-openai:latest-cu130`. Loads `pfnet/plamo-2-translate` via vLLM at startup and performs translation directly using `translation_task.split_and_translate`. Chunks text by token count (max 500 tokens via NLTK) and stores results in TinyDB.

### Data Flow

1. User submits URL or raw text via frontend → API creates task in SQLite (status=0)
2. Task Runner picks up pending tasks → updates status to 100 → translates chunk by chunk using local vLLM model → updates progress → stores translations in TinyDB → sets status to 200 (or 500 on error)
3. User views results / downloads EPUB/Markdown / sends to Kindle via frontend

### Databases

- **SQLite** (`data/database.db`) - Task queue metadata. Schema in `api/task_ddl.sql`. Status codes: 0=pending, 100=processing, 200=done, 201=interrupted, 202=cancelled, 500=error.
- **TinyDB** (`data/database.json`) - Translation results (original + translated text pairs keyed by task_id).

## Build & Run Commands

```bash
# Setup
cp .env.example .env
chmod +x init-db.sh && ./init-db.sh

# Start all services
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
| `MAIL_TO` | Recipient email for EPUB sending | none |
| `MAIL_FROM` | Sender email for EPUB sending | none |
| `DATABASE_PATH` | SQLite file path (set by Docker) | — |
| `JSON_DATABASE_PATH` | TinyDB file path (set by Docker) | — |

## Code Conventions

- Comments and log messages are in Japanese
- Commit messages are in Japanese
- The project uses no linter, formatter, or test framework
- API server entry point: `api/server.py` (run with Flask)
- Task runner entry point: `task_runner/runner.py` (run with `python runner.py <db_path> <json_db_path>`)
