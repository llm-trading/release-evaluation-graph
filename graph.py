from __future__ import annotations

import CONFIG
from langgraph.graph import StateGraph, END

from state import PipelineState
from signal_strategies import get_strategy
from nodes.build_url import build_url_node
from nodes.scrape_pages import scrape_pages_node
from nodes.fetch_bodies import fetch_bodies_node
from nodes.save_articles import save_articles_node
from nodes.run_signals import build_run_signals_node
from nodes.merge_output import merge_output_node


def _route_after_scrape(state: PipelineState) -> str:
    if not state.get("article_stubs"):
        print("No articles found. Exiting pipeline.")
        return END
    return "fetch_bodies"


def build_pipeline_graph(strategy_name: str | None = None):
    """Compile and return the main pipeline StateGraph.

    strategy_name : overrides CONFIG.SIGNAL_STRATEGY.
                    When None, CONFIG.SIGNAL_STRATEGY is used.
    """
    name     = strategy_name or CONFIG.SIGNAL_STRATEGY
    strategy = get_strategy(name)

    builder = StateGraph(PipelineState)

    builder.add_node("build_url",     build_url_node)
    builder.add_node("scrape_pages",  scrape_pages_node)
    builder.add_node("fetch_bodies",  fetch_bodies_node)
    builder.add_node("save_articles", save_articles_node)
    builder.add_node("run_signals",   build_run_signals_node(strategy))
    builder.add_node("merge_output",  merge_output_node)

    builder.set_entry_point("build_url")
    builder.add_edge("build_url", "scrape_pages")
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
