from state import PipelineState
from utils.article_cache import get_cached, upsert_cache
from utils.article_fetcher import fetch_article


def fetch_bodies_node(state: PipelineState) -> dict:
    """For each article stub: check cache, fetch full body on miss, upsert cache."""
    stubs = state.get("article_stubs", [])
    total = len(stubs)
    w     = len(str(total))
    articles = []

    for i, stub in enumerate(stubs, 1):
        link  = stub["link"]
        title = stub.get("title", "")[:70]

        cached = get_cached(link)
        if cached:
            print(f"  [{i:>{w}}/{total}] [CACHED]  {title}")
            articles.append(cached)
        else:
            try:
                full = fetch_article(link)
                upsert_cache(full)
                articles.append(full)
                print(f"  [{i:>{w}}/{total}] [FETCHED] {title}")
            except Exception as exc:
                print(f"  [{i:>{w}}/{total}] [WARN]    {title} — {exc}")
                stub["body"] = ""
                articles.append(stub)

    return {"articles": articles}
