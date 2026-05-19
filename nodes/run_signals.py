from __future__ import annotations

from signal_strategies.base import BaseSignalStrategy
from state import PipelineState
from utils.signal_cache import get_signal, mark_skipped


def build_run_signals_node(strategy: BaseSignalStrategy):
    """Return a node function that runs the strategy sequentially over all articles."""

    def run_signals_node(state: PipelineState) -> dict:
        articles = state.get("articles", [])
        records  = {}
        total    = len(articles)
        w        = len(str(total))

        print(f"\nSignal pipeline: {total} articles | strategy: {strategy.name()}")

        for i, article in enumerate(articles, 1):
            link  = article.get("link", "")
            title = article.get("title", "")[:70]

            # Cache check — handled here so the strategy only runs on cache misses
            cached_sig = get_signal(link)
            if cached_sig is not None:
                if cached_sig.get("skipped"):
                    print(f"  [{i:>{w}}/{total}] [SKIP]   {title}")
                    continue
                print(f"  [{i:>{w}}/{total}] [CACHED] {title}")
                records[link] = {
                    "link":       link,
                    "extracted":  cached_sig["extracted"],
                    "enriched":   cached_sig["enriched"],
                    "signal":     cached_sig["signal"],
                    "evaluation": cached_sig.get("evaluation"),
                }
                continue

            # Cache miss — run strategy (extract → enrich → verdict)
            try:
                record = strategy.process_article(article)
                if record:
                    records[link] = record
                    print(f"  [{i:>{w}}/{total}] [DONE]   {title}")
                else:
                    print(f"  [{i:>{w}}/{total}] [SKIP]   {title}")
            except Exception as exc:
                mark_skipped(link)
                print(f"  [{i:>{w}}/{total}] [ERROR]  {title} — {exc}")

        processed = len(records)
        skipped   = total - processed
        print(f"\nSignals done: {processed} processed, {skipped} skipped")
        return {"signal_records": records}

    return run_signals_node
