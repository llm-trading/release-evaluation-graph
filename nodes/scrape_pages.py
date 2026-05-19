import CONFIG
from state import PipelineState
from utils.url_builder import build_globenewswire_url
from utils.article_scraper import scrape_articles
from nodes.build_url import _resolve_filters


def scrape_pages_node(state: PipelineState) -> dict:
    """Paginate through GlobeNewswire results until a page returns no articles."""
    filters    = _resolve_filters(state)
    date_range = state.get("date_range", CONFIG.DATE_RANGE)
    page_size  = filters.pop("page_size", CONFIG.PAGE_SIZE)

    stubs = []
    page  = 1
    while True:
        url   = build_globenewswire_url(**filters, date_range=date_range,
                                        page_size=page_size, page=page)
        batch = scrape_articles(url)
        if not batch:
            break
        stubs.extend(batch)
        print(f"  Scraped page {page}: {len(batch)} articles (total {len(stubs)})")
        page += 1

    print(f"Scraping complete: {len(stubs)} article stubs collected")
    return {"article_stubs": stubs}
