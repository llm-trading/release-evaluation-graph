import json
import os
from datetime import datetime


def build_filename(mode: str = "") -> str:
    suffix = f"_{mode}" if mode else ""
    return f"articles_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}{suffix}.json"


def save_articles(articles: list[dict], url: str, mode: str = "") -> str:
    filename    = build_filename(mode)
    export_dir  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "export")
    os.makedirs(export_dir, exist_ok=True)
    output_path = os.path.join(export_dir, filename)
    payload = {
        "fetched_at":     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_articles": len(articles),
        "url":            url,
        "articles":       articles,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(articles)} articles -> {filename}")
    return output_path
