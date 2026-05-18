# GlobeNewswire Pipeline Visualizer — Learning Project

> **Personal Learning Project**: This is an educational project created in my free time to learn about real-time web applications, Server-Sent Events (SSE), and live visualization of LLM agentic pipelines. All data used is publicly available.

## Project Overview

This project is a hands-on learning exercise to understand:
- **FastAPI** for building lightweight Python web servers
- **Server-Sent Events (SSE)** for real-time, one-way streaming from server to browser
- **Async/sync bridging** — connecting a synchronous LangGraph pipeline to an async FastAPI server
- **Frontend state machines** — managing complex UI state driven by a live event stream
- **SVG-based visualizations** — animating a pipeline diagram purely with CSS data-attributes

This project wraps `release_evaluation_langgraph/` with a live browser-based visualization. Users configure run parameters, click Execute, and watch the LangGraph pipeline execute in real time — nodes light up as they run, article cards stream in as each body is fetched and each signal is processed.

**Zero changes to the pipeline** — all pipeline code in `release_evaluation_langgraph/` is treated as read-only. This project only imports from it.

**Disclaimer**: This is purely for educational purposes. Not financial advice. All data is from public sources.

---

## Learning Objectives

### What I'm Learning

1. **FastAPI & SSE**
   - Building REST API routes with FastAPI
   - Streaming real-time events with `sse-starlette` and `EventSourceResponse`
   - Serving static files (HTML/CSS/JS) from FastAPI
   - Pydantic models for request validation

2. **Async/Sync Bridging**
   - Running a synchronous LangGraph pipeline in a background `threading.Thread`
   - Passing events from the sync thread to the async SSE generator via `queue.Queue`
   - Using `loop.run_in_executor()` to await blocking queue reads from async code

3. **Frontend Engineering**
   - Building a UI state machine in vanilla JS (`idle → running → complete/error`)
   - Consuming SSE streams with the browser `EventSource` API
   - Updating DOM elements in-place as new events arrive
   - CSS custom properties for dual dark/light theming without JS color logic
   - SVG pipeline diagrams animated entirely via `data-state` attributes and CSS selectors

4. **LangGraph Instrumentation**
   - Reconstructing a LangGraph `StateGraph` with instrumented nodes (callbacks inserted at each outcome)
   - Using `graph.stream(stream_mode="updates")` to observe node-by-node state changes
   - Keeping instrumented nodes faithful to the originals while adding event emission

5. **Software Architecture**
   - Clean separation: visualization layer never modifies the pipeline layer
   - Event schema design for a streaming API
   - State-driven UI that avoids scattered DOM mutations

---

## What This Project Does

### Live Pipeline Visualization
- **Configure** — set run mode, date range, exchanges, subjects, and signal strategy from a browser UI
- **Execute** — click Execute to start the pipeline; the server spawns a background thread
- **Watch** — nodes in the SVG diagram light up as they complete; article cards stream into the feed showing fetch status and signal results
- **Inspect** — after the run completes, click any card to open a modal with the full extracted/enriched/signal data

### Architecture

```
Browser (EventSource)
        ↑
        │  SSE stream (one event per article / per node)
        │
FastAPI server (async)
        ↑
        │  queue.Queue (sync → async bridge)
        │
LangGraph pipeline thread (sync)
        ↑
        │  imports (read-only)
        │
release_evaluation_langgraph/
```

### SSE Event Types
| Event | When |
|---|---|
| `run_started` | Pipeline thread starts |
| `node_start` | Next node is about to run |
| `node_complete` | A graph node finishes |
| `article_fetched` | One article body fetched or served from cache |
| `signal_processed` | One article's signal computed, cached, or skipped |
| `run_complete` | All nodes finished |
| `run_error` | Unhandled exception in pipeline |
| `keepalive` | Every 30s of queue silence (prevents browser disconnect) |

---

## Technical Stack

### Backend
- **Python 3.11** — core language
- **FastAPI** — web server and REST API
- **sse-starlette** — Server-Sent Events support
- **uvicorn** — ASGI server
- **LangGraph** — pipeline graph (imported from `release_evaluation_langgraph/`)
- **python-dotenv** — loads API keys from `../release_evaluation_langgraph/.env`

### Frontend
- **Vanilla JS** — no framework; state machine + EventSource API
- **CSS custom properties** — dual dark/light theme
- **SVG** — pipeline diagram, animated via CSS `data-state` attribute selectors
- **Google Fonts** — Inter (UI) + JetBrains Mono (monospace values)

---

## Project Structure

```
pipeline_viz/
├── web_app.py          ← FastAPI server: SSE bridge, graph builder, API routes
├── requirements.txt    ← fastapi, uvicorn[standard], sse-starlette, python-dotenv
├── design.md           ← Design system spec (Field Notes / dual dark-light theme)
└── web/
    ├── index.html      ← Single-page app: header, pipeline SVG, config panel, feed, modal
    ├── style.css       ← All styling: dual dark/light theme via CSS custom properties
    └── app.js          ← All frontend logic: SSE client, SVG builder, state machine, modal
```

**Dependencies on `release_evaluation_langgraph/` (sibling folder, read-only):**
- `CONFIG.py` — run settings and filters
- `graph.py` / nodes / `signal_strategies/` — pipeline building blocks
- `utils/` — article cache, signal cache, article fetcher
- `filter_mapping.json` — chip values for the config panel
- `.env` — API keys (loaded automatically by `web_app.py`)

---

## Getting Started

### Prerequisites
- Python 3.11+
- `release_evaluation_langgraph/` set up and working (see its README)
- API keys configured in `../release_evaluation_langgraph/.env`

### Installation

1. **Clone the repository** (if not already done)
   ```bash
   git clone <repo-url>
   ```

2. **Install dependencies**
   ```bash
   cd pipeline_viz
   pip install -r requirements.txt
   ```

3. **Run the server**
   ```bash
   python web_app.py
   # → open http://localhost:8000
   ```

API keys are loaded automatically from `../release_evaluation_langgraph/.env` — no separate `.env` file needed for this project.

---

## API Routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Serve `web/index.html` |
| `GET` | `/api/config` | Current CONFIG values as JSON (pre-fills the UI) |
| `GET` | `/api/filter-options` | All valid chip values from `filter_mapping.json` |
| `POST` | `/api/run` | Start pipeline, returns `{ run_id }` |
| `GET` | `/api/stream/{run_id}` | SSE stream for the given run |
| `GET` | `/api/export/{filename}` | Serves the pipeline's output JSON |

---

## Legal & Ethical Considerations

### Data Sources
- All data is **publicly available**
- No proprietary or confidential information
- Respects rate limits and public API terms

### Usage
- **Educational purposes only**
- Not financial advice
- No commercial use
- Personal learning project

### Compliance
- No CCI (Confidential Company Information)
- No PII (Personally Identifiable Information)
- No API keys or credentials in code (all inherited from `../release_evaluation_langgraph/.env`, gitignored)
- No internal company systems, endpoints, or infrastructure references

---

## What I Learned

### Technical Skills
- Bridging a synchronous long-running process (LangGraph) into an async SSE stream
- Designing an event schema for a streaming API and consuming it in the browser
- Building a self-contained frontend state machine without a framework
- Driving all visual state through CSS `data-*` attributes (no inline styles)
- Serving a complete single-page app from FastAPI with static file mounting

### Best Practices
- Visualization layer as a separate, non-invasive wrapper over the pipeline
- Clean event-driven architecture: SSE as the single source of truth during a run
- Keeping instrumented nodes faithful to originals (same logic, added callbacks only)

---

## Important Notes

1. **Not Financial Advice** — this project is for learning FastAPI, SSE, and real-time web UIs
2. **Public Data Only** — all data sources are publicly available
3. **Educational Purpose** — built in free time for skill development
4. **Depends on sibling folder** — requires `release_evaluation_langgraph/` to be present and configured
5. **Personal Project** — not affiliated with any organization

---

**Status**: Active Learning Project  
**Purpose**: Educational — FastAPI, SSE, real-time browser UI, LangGraph visualization
