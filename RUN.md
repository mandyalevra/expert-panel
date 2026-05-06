# Running The Expert Panel locally

Two terminals.

### Terminal 1 — backend (FastAPI)

```sh
cd ~/Desktop/projects/expert_panel
.venv/bin/uvicorn server:app --reload --port 8000
```

Listens on **http://localhost:8000**. Sanity check: `curl http://localhost:8000/api/health`.

### Terminal 2 — frontend (Vite + React)

```sh
cd ~/Desktop/projects/expert_panel/web
npm run dev
```

Opens **http://localhost:5173** in your browser. The Vite dev config proxies all `/api/*` requests to the FastAPI backend on port 8000, so there's no CORS hassle.

### What you can do

- Pick a mode in the sidebar (Ask question / Upload document / Live search / Interview synthesis).
- Toggle which agents convene (minimum 2).
- Type a question (or upload a file), click **Convene the Panel**.
- Watch the routing card → loading grid (real SSE streaming, each agent column flips to "ready" as that agent's response arrives) → results tabs.
- Tabs: **Panel Summary** (executive summary, agree/disagree/uncertainty/next), **Agent Responses** (per-agent with claims table + faithfulness ✓/⚠), **Sources** (URLs for search mode, excerpts for document mode), **Eval Dashboard** (faithfulness rate, calibration table, contradictions list).

### Quick non-cost test (smaller panel, faster)

In the sidebar, toggle off three of the five agent stickers — just leave **Engineer** and **Finance** on. Then click "Use sample question" to populate a query and submit. The full pipeline runs in ~30s instead of ~90s and uses far fewer Anthropic tokens.

### Where things live

- `agents/`, `modes/`, `evals/`, `core/` — the Python pipeline. Untouched by the frontend; same library as Phase 1–4 tests.
- `server.py` — FastAPI wrapper with `/api/health`, `/api/route`, `/api/upload`, `/api/panel/stream`.
- `web/` — Vite + React + TypeScript app.
- `outputs/anonymization_maps/` — interview de-anonymization keys (gitignored, local only).
