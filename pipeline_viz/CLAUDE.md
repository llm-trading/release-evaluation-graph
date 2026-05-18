# pipeline_viz — Live Web Visualization for GlobeNewsWire Signal Pipeline

## What this project does

A standalone FastAPI web server that wraps the `release_evaluation_langgraph/` pipeline with a live, browser-based visualization. Users configure run parameters, click Execute, and watch the LangGraph pipeline execute in real time: nodes light up as they run, article cards stream into the feed as each body is fetched and each signal is processed, and a click on any card opens a rich modal with the full extracted/enriched/signal data.

**Zero changes to the pipeline** — all pipeline code in `release_evaluation_langgraph/` is treated as read-only. This project only imports from it.

---

## Project structure

```
pipeline_viz/
├── web_app.py          ← FastAPI server: SSE bridge, graph construction, API routes
├── requirements.txt    ← fastapi, uvicorn[standard], sse-starlette, python-dotenv
├── design.md           ← Design system spec (Field Notes theme — see Design section below)
└── web/
    ├── index.html      ← Single-page app: header, pipeline SVG, config panel, activity feed, modal
    ├── style.css       ← All styling: dual dark/light theme via CSS custom properties, responsive
    └── app.js          ← All frontend logic: SSE client, SVG builder, state machine, modal
```

---

## Running

```bash
cd pipeline_viz
pip install -r requirements.txt
python web_app.py
# → http://localhost:8000
```

API keys are loaded automatically from `../release_evaluation_langgraph/.env`.

---

## Architecture

### Python path bootstrap

`web_app.py` inserts `../release_evaluation_langgraph` into `sys.path` before any pipeline imports. This is the only coupling point. Never import `pipeline_viz` modules from the pipeline.

### Graph construction

The pipeline's `build_pipeline_graph()` is **not used**. Instead, `_build_viz_graph()` in `web_app.py` reconstructs the identical graph from its individual building blocks, substituting two nodes with instrumented versions:

| Node | Source | Why reimplemented |
|---|---|---|
| `build_url` | `nodes/build_url.py` as-is | No per-article events needed |
| `scrape_pages` | `nodes/scrape_pages.py` as-is | One batch event on complete |
| `fetch_bodies` | **`_make_fetch_bodies_node(fetch_cb)`** | Per-article FETCHED/CACHED/ERROR events |
| `save_articles` | `nodes/save_articles.py` as-is | One event on complete |
| `run_signals` | **`_make_run_signals_node(strategy, signal_cb)`** | Per-article PROCESSING/DONE/CACHED/SKIPPED/ERROR events |
| `merge_output` | `nodes/merge_output.py` as-is | One event on complete |

The instrumented nodes are **line-for-line faithful to the originals** — same cache logic, same error handling — with optional callbacks inserted at each outcome. If the originals change, the instrumented versions must be kept in sync manually.

### SSE bridge (sync → async)

The pipeline runs in a `threading.Thread` (LangGraph is synchronous). Events are passed to the async SSE generator via a `queue.Queue(maxsize=2000)`:

```
pipeline thread → sync_q.put(event) → loop.run_in_executor(q.get) → EventSourceResponse yields
```

`emit()` uses `timeout=5` and silently drops events if the queue is full. The SSE generator yields a `keepalive` event every 30 s of queue silence to prevent the browser dropping the connection.

`graph.stream(initial_state, stream_mode="updates")` yields `{node_name: state_delta}` after each node completes. This is the only source of node-level events. Per-article events come from the callbacks above, which fire **during** node execution (before the stream chunk is yielded).

### Active runs registry

`_RUNS: dict[str, queue.Queue]` maps `run_id → queue`. The queue is deleted when the sentinel `None` is consumed by the SSE generator, or when the client reconnects after a disconnect. Limit: `maxsize=2000` prevents unbounded memory growth if the client is slow.

---

## SSE event schema

All events have the shape `{ type: string, data: object }`.

| Event | Key data fields | When |
|---|---|---|
| `run_started` | `run_id`, `strategy` | Thread start |
| `node_start` | `node`, `label` | Inferred from stream order; emitted when prior node completes |
| `node_complete` | `node`, `label`, `stats` | After each `graph.stream()` chunk |
| `article_fetched` | `index`, `total`, `title`, `link`, `source`, `date`, `status` | Per article in fetch_bodies |
| `signal_processed` | `index`, `total`, `title`, `link`, `source`, `date`, `ticker`, `signal`, `confidence`, `status` | Per article in run_signals |
| `run_complete` | `summary`, `export_path`, `export_filename` | After stream exhausts |
| `run_error` | `message`, `traceback` | On any unhandled exception |
| `keepalive` | — | Every 30 s of queue silence |

`article_fetched.status` values: `fetched` · `cached` · `error`

`signal_processed.status` values: `processing` · `done` · `cached` · `skipped` · `error`

`node_complete.stats` shape varies per node:
- `build_url` → `{ base_url }`
- `scrape_pages` → `{ article_count }`
- `fetch_bodies` → `{ fetched, cached, errors }`
- `save_articles` → `{ export_path }`
- `run_signals` → `{ done, cached, skipped, errors }`
- `merge_output` → `{ total, processed, skipped, export_path, strategy }`

---

## API routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Serve `web/index.html` |
| `GET` | `/api/config` | Current `CONFIG.*` values as JSON (read-only, pre-fills the UI) |
| `GET` | `/api/filter-options` | Parsed `filter_mapping.json` — all valid chip values for each filter field |
| `POST` | `/api/run` | Body: `RunConfig` → starts pipeline thread, returns `{ run_id }` |
| `GET` | `/api/stream/{run_id}` | SSE stream for the given run |
| `GET` | `/api/export/{filename}` | Serves the pipeline's export JSON inline (no Content-Disposition) |

`RunConfig` fields all default to `None`; any unset field falls back to the corresponding `CONFIG.*` value. **Languages and page_size are intentionally omitted from the UI** — they always use CONFIG defaults (`["English"]` and `50`). The model accepts them but the frontend never sends them.

---

## Frontend architecture

### UI state machine (`app.js`)

All state transitions go through a single `setUiState(newState)` function. Never manipulate the DOM from SSE handlers directly — route through the state machine.

```
idle → running → complete
             ↘ error
complete / error → idle   (New Run / Retry button)
```

State effects:
- `idle`: resets feed, counters, filters, pipeline nodes; enables all config inputs
- `running`: disables config inputs; shows Cancel button; resets feed
- `complete`: re-enables inputs; shows "New Run"; shows export link; prefetches export JSON
- `error`: re-enables inputs; shows "Retry"; prepends error card

### JS app state object

```javascript
state = {
  ui:              'idle',          // current UI state
  runId:           null,
  evtSource:       null,            // active EventSource
  counters:        { articles, fetched, signals },
  cardsByLink:     Map<link, DOMElement>,  // for update-in-place
  exportFile:      null,            // filename for /api/export/
  articleData:     Map<link, article>,    // prefetched from export JSON
  articleDataReady: false,
}
```

### SVG pipeline visualization

Built once in `buildPipelineSVG()` on DOMContentLoaded. Nodes are `<g class="pipeline-node" data-node="..." data-state="pending">` elements. CSS drives all visual states via `data-state` attribute selectors — do not set inline styles on nodes.

Edge colors use `data-state` on `<line class="pipeline-edge">` and `<polygon class="pipeline-arrow">` elements, also driven by CSS custom properties. This means theme switching (dark/light) automatically updates edge colors without JS intervention.

```javascript
setNodeState(nodeId, 'running' | 'complete' | 'error' | 'pending', statsText)
```

### Article cards

Cards use `data-link`, `data-status`, `data-ticker`, `data-confidence`, and `data-signal` attributes. CSS border-left color is driven by `data-signal` (or `data-status` before a signal arrives). The feed filter (`applyFilters()`) uses these attributes directly — keep them accurate.

`updateOrCreateSignalCard(data)` updates an existing card in place if one exists for the link, otherwise creates a new card. Always call `applyFilters()` after mutating the feed.

### Article modal

Opens only when `state.ui === 'complete'` and `state.articleDataReady === true`. Data is prefetched from `/api/export/{filename}` after `run_complete` fires and stored in `state.articleData`. The modal is built from the full article dict including `extracted`, `enriched`, `signal`, and `body` fields from the export JSON.

### Theme system

Theme is stored in `localStorage` under key `'gnw-pipeline-theme'`. Applied as `data-theme="dark"|"light"` on `<html>`. All colors are CSS custom properties defined in `:root` (dark) and overridden in `html[data-theme="light"]`. No JS color logic — if you need to add a new colored element, add it to both `:root` and `html[data-theme="light"]` blocks in `style.css`.

---

## Design system

Defined in `design.md`. The UI deviates from the "Field Notes" botanical aesthetic for the dark mode (which uses a true-black terminal theme) but follows it for light mode.

**Light mode** (`#FFF8ED` background):
- Warm parchment base with white elevated panels
- Borders: `rgba(180,130,50,0.18)` — warm amber-tinted
- Accent: `#0070A8` deep ocean blue
- Green: `#1E7A30`, Amber: `#A05800`, Red: `#C42020`

**Dark mode** (`#0a0a0a` background):
- True black base, no blue tint
- Accent: `#00d4ff` electric cyan with glow effects
- Green: `#00ff80` neon, Red: `#ff4040`

**Typography**: Inter (body/UI), JetBrains Mono (labels, code, monospace values). Loaded from Google Fonts.

**Key CSS variable groups in `:root`**:
- `--bg*` — backgrounds
- `--border`, `--border-hi` — borders
- `--text`, `--text-sec`, `--text-dim`, `--text-disabled` — text hierarchy
- `--cyan`, `--green`, `--amber`, `--red` — accent palette
- `--sig-*` — signal value colors (7-point scale)
- `--s-*` — article status colors (fetched, cached, processing, done, skipped, error)
- `--edge-*`, `--node-*` — SVG pipeline element colors

---

## Config panel conventions

Fields currently shown: Run Mode, Date Range, Exchanges, Subjects, Industries, Tags, LLM Provider (read-only).

**Intentionally removed from UI** (always use CONFIG defaults):
- `languages` → always `["English"]`
- `page_size` → always `50`
- `continents` → always `None` (all)
- `countries` → always `None` (all)

If a field is removed from the UI, remove it from `collectConfig()` in `app.js`. The server's `RunConfig` pydantic model accepts all fields; `None` falls back to CONFIG.

---

## Conventions

**Never modify files in `release_evaluation_langgraph/`** — that is the reference pipeline. Import from it, never write to it.

**Keep instrumented nodes in sync with originals.** `_make_fetch_bodies_node` mirrors `nodes/fetch_bodies.py` and `_make_run_signals_node` mirrors `nodes/run_signals.py`. If those files change, update the viz copies to match, adding callbacks back in.

**All DOM color state goes through CSS data-attributes.** Don't call `el.setAttribute('style', ...)` or `el.setAttribute('fill', ...)` in the SVG node/edge management code. Use `el.dataset.state = newState` and let CSS handle it.

**`applyFilters()` must be called after every feed mutation.** Any function that adds, removes, or updates cards should call it. This ensures the active filter stays correct.

**`setUiState()` is the only place that resets the feed.** Don't clear `innerHTML` or reset counters anywhere else.

**SSE events are the only source of truth during a run.** Don't poll or re-read the export file mid-run.

---

## Adding a new filter field to the config panel

1. Add the field HTML to the `config-fields` div in `index.html`
2. Add the field ID to `populateFilterOptions()` mapping in `app.js`
3. Add pre-selection to `applyConfig()` if CONFIG has a default
4. Add it to `collectConfig()` return object
5. `RunConfig` in `web_app.py` already has all pipeline fields — no server change needed unless you're adding a completely new pipeline parameter

## Adding a new SSE event type

1. Emit from `_run_pipeline_thread` via the `emit(event_type, data)` closure
2. Add a handler in the `handlers` dict inside `openSSE()` in `app.js`
3. Document the event in the schema table above
