"""DefaultSignalStrategy — Extract → Enrich → Verdict pipeline.

Internally uses a LangGraph StateGraph so each step is a distinct,
observable node. Swap this strategy by implementing BaseSignalStrategy
and registering in signal_strategies/__init__.py.

See STRATEGY.md for the full taxonomy, schema, and signal logic.
"""

from __future__ import annotations

from langgraph.graph import StateGraph, END

from signal_strategies.base import BaseSignalStrategy
from state import ArticleSignalState
from utils.signal_cache import upsert_signal, mark_skipped
from .extractor import extract
from .enricher import enrich, compute_ratios
from .verdict import verdict


# ── Subgraph nodes ─────────────────────────────────────────────────────────────

def _extract_node(state: ArticleSignalState) -> dict:
    """Step 1: LLM extraction of structured facts."""
    article   = state["article"]
    extracted = extract(article)
    extracted["article_title"] = article.get("title", "")
    return {"extracted": extracted}


def _enrich_node(state: ArticleSignalState) -> dict:
    """Step 2: yfinance pre-event market data."""
    extracted = state["extracted"]
    raw       = enrich(
        extracted["ticker"],
        extracted["published_date"],
        extracted.get("after_hours", False),
    )
    enriched = compute_ratios(raw, extracted)
    return {"enriched": enriched}


def _verdict_node(state: ArticleSignalState) -> dict:
    """Step 3: LLM verdict → 7-point signal."""
    sig = verdict(state["extracted"], state["enriched"])
    return {"signal_record": {
        "link":       state["article"]["link"],
        "extracted":  state["extracted"],
        "enriched":   state["enriched"],
        "signal":     sig,
        "evaluation": None,
    }}


def _save_signal_node(state: ArticleSignalState) -> dict:
    """Persist completed signal record to SQLite cache."""
    rec  = state["signal_record"]
    upsert_signal(rec["link"], rec)
    return {}


def _mark_skipped_node(state: ArticleSignalState) -> dict:
    """Mark article as skipped in cache (no ticker or error)."""
    mark_skipped(state["article"]["link"])
    return {"skipped": True, "skip_reason": "no_ticker"}


# ── Routing ────────────────────────────────────────────────────────────────────

def _route_after_extract(state: ArticleSignalState) -> str:
    ticker = (state.get("extracted") or {}).get("ticker")
    if not ticker:
        return "mark_skipped"
    return "enrich"


# ── Subgraph builder ───────────────────────────────────────────────────────────

def _build_subgraph():
    builder = StateGraph(ArticleSignalState)
    builder.add_node("extract",      _extract_node)
    builder.add_node("enrich",       _enrich_node)
    builder.add_node("verdict",      _verdict_node)
    builder.add_node("save_signal",  _save_signal_node)
    builder.add_node("mark_skipped", _mark_skipped_node)

    builder.set_entry_point("extract")
    builder.add_conditional_edges(
        "extract",
        _route_after_extract,
        {"enrich": "enrich", "mark_skipped": "mark_skipped"},
    )
    builder.add_edge("enrich",       "verdict")
    builder.add_edge("verdict",      "save_signal")
    builder.add_edge("save_signal",  END)
    builder.add_edge("mark_skipped", END)

    return builder.compile()


# ── Strategy class ─────────────────────────────────────────────────────────────

class DefaultSignalStrategy(BaseSignalStrategy):
    """Three-step signal strategy: Extract → Enrich → Verdict.

    Uses a LangGraph subgraph internally so each step is a visible,
    modifiable node. See STRATEGY.md for full documentation.
    """

    def __init__(self):
        self._subgraph = _build_subgraph()

    def process_article(self, article: dict) -> dict | None:
        """Run the subgraph for one article. Returns record or None (skip)."""
        try:
            result = self._subgraph.invoke({"article": article})
        except Exception as exc:
            mark_skipped(article["link"])
            print(f"  [skip] {article.get('link', '')} — error: {exc}")
            return None

        if result.get("skipped"):
            return None

        return result.get("signal_record")

    def name(self) -> str:
        return "default"
