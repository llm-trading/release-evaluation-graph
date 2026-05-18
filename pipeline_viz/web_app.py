"""
FastAPI server for the GlobeNewsWire Signal Pipeline live visualization.
Imports pipeline building blocks from release_evaluation_langgraph/ without
modifying any pipeline code. Provides SSE-based live event streaming.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import sys
import threading
import traceback
import uuid
from datetime import date as _date
from pathlib import Path
from typing import Optional

# Bootstrap: add pipeline root to sys.path before any pipeline imports
_HERE     = Path(__file__).parent
_PIPELINE = _HERE.parent / "release_evaluation_langgraph"
sys.path.insert(0, str(_PIPELINE))

# Load API keys from the pipeline's .env file
from dotenv import load_dotenv
load_dotenv(_PIPELINE / ".env")

import CONFIG
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.graph import StateGraph, END
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

# Pipeline nodes (used as-is)
from nodes.build_url     import build_url_node
from nodes.scrape_pages  import scrape_pages_node
from nodes.save_articles import save_articles_node
from nodes.merge_output  import merge_output_node
from signal_strategies   import get_strategy
from state               import PipelineState

# Underlying utilities used in instrumented nodes
from utils.article_cache  import get_cached, upsert_cache
from utils.article_fetcher import fetch_article
from utils.signal_cache   import get_signal, mark_skipped

# ── App setup ────────────────────────────────────────────────────────────────

app = FastAPI(title="GlobeNewsWire Signal Pipeline")
app.mount("/static", StaticFiles(directory=str(_HERE / "web")), name="static")

# run_id → queue.Queue (active runs)
_RUNS: dict[str, queue.Queue] = {}

# ── Pydantic models ───────────────────────────────────────────────────────────

class RunConfig(BaseModel):
    run_mode:         Optional[str]        = None
    date_range_start: Optional[str]        = None
    date_range_end:   Optional[str]        = None
    exchanges:        Optional[list[str]]  = None
    languages:        Optional[list[str]]  = None
    subjects:         Optional[list[str]]  = None
    industries:       Optional[list[str]]  = None
    tags:             Optional[list[str]]  = None
    continents:       Optional[list[str]]  = None
    countries:        Optional[list[str]]  = None
    states:           Optional[list[str]]  = None
    page_size:        Optional[int]        = None
    signal_strategy:  Optional[str]        = None

# ── Instrumented node builders ────────────────────────────────────────────────

def _make_fetch_bodies_node(article_cb=None):
    """Reimplements fetch_bodies_node with per-article callback."""
    def _node(state: PipelineState) -> dict:
        stubs    = state.get("article_stubs", [])
        total    = len(stubs)
        articles = []
        for i, stub in enumerate(stubs, 1):
            link   = stub["link"]
            cached = get_cached(link)
            if cached:
                articles.append(cached)
                if article_cb:
                    article_cb(i, total, stub, "cached")
            else:
                try:
                    full = fetch_article(link)
                    upsert_cache(full)
                    articles.append(full)
                    if article_cb:
                        article_cb(i, total, stub, "fetched")
                except Exception:
                    stub["body"] = ""
                    articles.append(stub)
                    if article_cb:
                        article_cb(i, total, stub, "error")
        return {"articles": articles}
    return _node


def _make_run_signals_node(strategy, article_cb=None):
    """Reimplements run_signals_node with per-article callback for all states."""
    def _node(state: PipelineState) -> dict:
        articles = state.get("articles", [])
        records  = {}
        total    = len(articles)
        for i, article in enumerate(articles, 1):
            link       = article.get("link", "")
            cached_sig = get_signal(link)
            if cached_sig is not None:
                if cached_sig.get("skipped"):
                    if article_cb:
                        article_cb(i, total, article, None, "skipped")
                    continue
                rec = {
                    "link":       link,
                    "extracted":  cached_sig["extracted"],
                    "enriched":   cached_sig["enriched"],
                    "signal":     cached_sig["signal"],
                    "evaluation": cached_sig.get("evaluation"),
                }
                records[link] = rec
                if article_cb:
                    article_cb(i, total, article, rec, "cached")
                continue
            try:
                if article_cb:
                    article_cb(i, total, article, None, "processing")
                record = strategy.process_article(article)
                if record:
                    records[link] = record
                    if article_cb:
                        article_cb(i, total, article, record, "done")
                else:
                    if article_cb:
                        article_cb(i, total, article, None, "skipped")
            except Exception:
                mark_skipped(link)
                if article_cb:
                    article_cb(i, total, article, None, "error")
        return {"signal_records": records}
    return _node

# ── Graph builder ─────────────────────────────────────────────────────────────

def _route_after_scrape(state: PipelineState) -> str:
    return "fetch_bodies" if state.get("article_stubs") else END


def _build_viz_graph(strategy_name: str, fetch_cb=None, signal_cb=None):
    strategy = get_strategy(strategy_name)
    builder  = StateGraph(PipelineState)
    builder.add_node("build_url",     build_url_node)
    builder.add_node("scrape_pages",  scrape_pages_node)
    builder.add_node("fetch_bodies",  _make_fetch_bodies_node(fetch_cb))
    builder.add_node("save_articles", save_articles_node)
    builder.add_node("run_signals",   _make_run_signals_node(strategy, signal_cb))
    builder.add_node("merge_output",  merge_output_node)
    builder.set_entry_point("build_url")
    builder.add_edge("build_url",    "scrape_pages")
    builder.add_conditional_edges(
        "scrape_pages",
        _route_after_scrape,
        {"fetch_bodies": "fetch_bodies", END: END},
    )
    builder.add_edge("fetch_bodies",  "save_articles")
    builder.add_edge("save_articles", "run_signals")
    builder.add_edge("run_signals",   "merge_output")
    builder.add_edge("merge_output",  END)
    return builder.compile()

# ── Pipeline thread ───────────────────────────────────────────────────────────

_NODE_ORDER = [
    "build_url", "scrape_pages", "fetch_bodies",
    "save_articles", "run_signals", "merge_output",
]
_NODE_LABELS = {
    "build_url":     "Build URL",
    "scrape_pages":  "Scrape Pages",
    "fetch_bodies":  "Fetch Bodies",
    "save_articles": "Save Articles",
    "run_signals":   "Run Signals",
    "merge_output":  "Merge Output",
}


def _emit_next_node_start(current_node: str, state_delta: dict, emit_fn) -> None:
    """Emit node_start for the next node, respecting the conditional edge."""
    if current_node == "scrape_pages":
        if state_delta.get("article_stubs"):
            emit_fn("node_start", {
                "node": "fetch_bodies", "label": _NODE_LABELS["fetch_bodies"],
            })
        return  # early-exit path: no more nodes
    if current_node in _NODE_ORDER:
        idx = _NODE_ORDER.index(current_node)
        if idx + 1 < len(_NODE_ORDER):
            nxt = _NODE_ORDER[idx + 1]
            emit_fn("node_start", {"node": nxt, "label": _NODE_LABELS[nxt]})


def _extract_node_stats(
    node_name: str,
    state_delta: dict,
    fetch_stats: dict,
    signal_stats: dict,
) -> dict:
    if node_name == "build_url":
        return {"base_url": state_delta.get("base_url", "")}
    if node_name == "scrape_pages":
        return {"article_count": len(state_delta.get("article_stubs", []))}
    if node_name == "fetch_bodies":
        return dict(fetch_stats)
    if node_name == "save_articles":
        return {"export_path": state_delta.get("export_path", "")}
    if node_name == "run_signals":
        return dict(signal_stats)
    if node_name == "merge_output":
        return state_delta.get("run_summary", {})
    return {}


def _run_pipeline_thread(
    run_id: str,
    initial_state: dict,
    strategy_name: str,
    sync_q: queue.Queue,
) -> None:
    def emit(event_type: str, data: dict) -> None:
        try:
            sync_q.put({"type": event_type, "data": data}, timeout=5)
        except queue.Full:
            pass  # drop if consumer is too slow

    fetch_stats  = {"fetched": 0, "cached": 0, "errors": 0}
    signal_stats = {"done": 0, "cached": 0, "skipped": 0, "errors": 0}

    def fetch_cb(index: int, total: int, stub: dict, status: str) -> None:
        key = status if status in fetch_stats else "errors"
        fetch_stats[key] += 1
        emit("article_fetched", {
            "index":  index,
            "total":  total,
            "title":  stub.get("title", "")[:80],
            "link":   stub.get("link", ""),
            "source": stub.get("source", ""),
            "date":   stub.get("published_date", ""),
            "status": status,
        })

    def signal_cb(
        index: int, total: int, article: dict, record, status: str,
    ) -> None:
        key = status if status in signal_stats else "errors"
        signal_stats[key] += 1
        sig_value  = None
        confidence = None
        ticker     = None
        if record:
            sig_obj    = record.get("signal") or {}
            sig_value  = sig_obj.get("signal")
            confidence = sig_obj.get("confidence")
            ticker     = (record.get("extracted") or {}).get("ticker")
        emit("signal_processed", {
            "index":      index,
            "total":      total,
            "title":      article.get("title", "")[:80],
            "link":       article.get("link", ""),
            "source":     article.get("source", ""),
            "date":       article.get("published_date", ""),
            "ticker":     ticker,
            "signal":     sig_value,
            "confidence": confidence,
            "status":     status,
        })

    last_delta      = {}
    completed_nodes = []

    try:
        emit("run_started", {"run_id": run_id, "strategy": strategy_name})
        emit("node_start",  {"node": "build_url", "label": _NODE_LABELS["build_url"]})

        graph = _build_viz_graph(strategy_name, fetch_cb=fetch_cb, signal_cb=signal_cb)

        for chunk in graph.stream(initial_state, stream_mode="updates"):
            node_name   = next(iter(chunk))
            state_delta = chunk[node_name]
            last_delta  = state_delta

            stats = _extract_node_stats(node_name, state_delta, fetch_stats, signal_stats)
            emit("node_complete", {
                "node":  node_name,
                "label": _NODE_LABELS.get(node_name, node_name),
                "stats": stats,
            })
            completed_nodes.append(node_name)
            _emit_next_node_start(node_name, state_delta, emit)

        # Final run_complete event
        if "merge_output" in completed_nodes:
            summary         = last_delta.get("run_summary", {})
            export_path     = summary.get("export_path", "")
            export_filename = Path(export_path).name if export_path else ""
        else:
            summary         = {"total": 0, "processed": 0, "skipped": 0, "strategy": strategy_name}
            export_path     = ""
            export_filename = ""

        emit("run_complete", {
            "summary":         summary,
            "export_path":     export_path,
            "export_filename": export_filename,
        })

    except Exception as exc:
        emit("run_error", {
            "message":   str(exc),
            "traceback": traceback.format_exc(),
        })
    finally:
        sync_q.put(None)  # sentinel: tells SSE generator to close

# ── API routes ────────────────────────────────────────────────────────────────

@app.get("/")
async def serve_index():
    return FileResponse(str(_HERE / "web" / "index.html"))


@app.get("/api/config")
async def get_config():
    return {
        "run_mode":        CONFIG.RUN_MODE,
        "date_range":      list(CONFIG.DATE_RANGE),
        "exchanges":       CONFIG.EXCHANGES,
        "languages":       CONFIG.LANGUAGES,
        "subjects":        CONFIG.SUBJECTS,
        "industries":      CONFIG.INDUSTRIES,
        "tags":            CONFIG.TAGS,
        "continents":      CONFIG.CONTINENTS,
        "countries":       CONFIG.COUNTRIES,
        "states":          CONFIG.STATES,
        "page_size":       CONFIG.PAGE_SIZE,
        "llm_provider":    CONFIG.LLM_PROVIDER,
        "signal_strategy": CONFIG.SIGNAL_STRATEGY,
    }


@app.get("/api/filter-options")
async def get_filter_options():
    with open(_PIPELINE / "filter_mapping.json", encoding="utf-8") as f:
        raw = json.load(f)
    return {
        "exchanges":  list(raw.get("Stock Market",    {}).keys()),
        "languages":  list(raw.get("Language",        {}).keys()),
        "subjects":   list(raw.get("Subject",         {}).keys()),
        "industries": list(raw.get("Industry",        {}).keys()),
        "tags":       list(raw.get("Tag",             {}).keys()),
        "continents": list(raw.get("Continent",       {}).keys()),
        "countries":  list(raw.get("Country",         {}).keys()),
        "states":     list(raw.get("State/Province",  {}).keys()),
    }


@app.post("/api/run")
async def start_run(config: RunConfig):
    run_id   = str(uuid.uuid4())
    run_mode = config.run_mode or CONFIG.RUN_MODE

    if run_mode == "live":
        today      = _date.today().isoformat()
        date_range = (today, today)
    elif config.date_range_start and config.date_range_end:
        date_range = (config.date_range_start, config.date_range_end)
    else:
        date_range = tuple(CONFIG.DATE_RANGE)

    initial_state = {
        "run_mode":   run_mode,
        "date_range": date_range,
        "exchanges":  config.exchanges  or CONFIG.EXCHANGES,
        "languages":  config.languages  or CONFIG.LANGUAGES,
        "subjects":   config.subjects   or CONFIG.SUBJECTS,
        "industries": config.industries or CONFIG.INDUSTRIES,
        "tags":       config.tags       or CONFIG.TAGS,
        "continents": config.continents or CONFIG.CONTINENTS,
        "countries":  config.countries  or CONFIG.COUNTRIES,
        "states":     config.states     or CONFIG.STATES,
        "page_size":  config.page_size  or CONFIG.PAGE_SIZE,
    }
    strategy_name = config.signal_strategy or CONFIG.SIGNAL_STRATEGY

    sync_q: queue.Queue = queue.Queue(maxsize=2000)
    _RUNS[run_id]       = sync_q

    threading.Thread(
        target=_run_pipeline_thread,
        args=(run_id, initial_state, strategy_name, sync_q),
        daemon=True,
    ).start()

    return {"run_id": run_id}


@app.get("/api/stream/{run_id}")
async def stream_run(run_id: str):
    if run_id not in _RUNS:
        raise HTTPException(status_code=404, detail="Run not found")

    sync_q = _RUNS[run_id]

    async def event_generator():
        loop = asyncio.get_running_loop()
        while True:
            try:
                event = await loop.run_in_executor(
                    None, lambda: sync_q.get(timeout=30)
                )
            except queue.Empty:
                yield {"event": "keepalive", "data": ""}
                continue

            if event is None:
                _RUNS.pop(run_id, None)
                return

            yield {
                "event": event["type"],
                "data":  json.dumps(event["data"]),
            }

    return EventSourceResponse(event_generator())


@app.get("/api/export/{filename}")
async def serve_export(filename: str):
    if os.sep in filename or "/" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    export_file = _PIPELINE / "export" / filename
    if not export_file.exists():
        raise HTTPException(status_code=404, detail="Export file not found")
    return FileResponse(
        str(export_file),
        media_type="application/json",
    )

# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
