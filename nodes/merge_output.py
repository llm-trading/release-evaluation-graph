import json
from datetime import datetime

import CONFIG
from state import PipelineState


def merge_output_node(state: PipelineState) -> dict:
    """Merge signal records into articles list and overwrite JSON in-place."""
    articles       = state.get("articles", [])
    signal_records = state.get("signal_records", {})
    export_path    = state["export_path"]

    merged  = []
    counts  = {"processed": 0, "skipped": 0}

    for article in articles:
        link = article["link"]
        rec  = signal_records.get(link)
        m    = dict(article)

        if rec:
            extracted = dict(rec["extracted"])
            extracted.pop("article_title", None)
            extracted.pop("article_link", None)
            m["extracted"]  = extracted
            m["enriched"]   = rec["enriched"]
            m["signal"]     = rec["signal"]
            m["evaluation"] = rec.get("evaluation")
            counts["processed"] += 1
        else:
            m["extracted"] = m["enriched"] = m["signal"] = m["evaluation"] = None
            counts["skipped"] += 1

        merged.append(m)

    # Overwrite JSON in-place with merged signal data
    with open(export_path, encoding="utf-8") as f:
        data = json.load(f)

    data["signals_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    data["strategy"]   = CONFIG.SIGNAL_STRATEGY
    data["articles"]   = merged

    with open(export_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\nMerged signals into {export_path}")

    run_summary = {
        "total":       len(merged),
        "processed":   counts["processed"],
        "skipped":     counts["skipped"],
        "export_path": export_path,
        "strategy":    CONFIG.SIGNAL_STRATEGY,
    }

    return {"merged_articles": merged, "run_summary": run_summary}
