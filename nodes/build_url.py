from datetime import date as _date

import CONFIG
from state import PipelineState
from utils.url_builder import build_globenewswire_url


def _resolve_filters(state: PipelineState) -> dict:
    """Merge state filter overrides with CONFIG defaults."""
    return {
        "exchanges":  state.get("exchanges",  CONFIG.EXCHANGES),
        "languages":  state.get("languages",  CONFIG.LANGUAGES),
        "subjects":   state.get("subjects",   CONFIG.SUBJECTS),
        "industries": state.get("industries", CONFIG.INDUSTRIES),
        "tags":       state.get("tags",       CONFIG.TAGS),
        "continents": state.get("continents", CONFIG.CONTINENTS),
        "countries":  state.get("countries",  CONFIG.COUNTRIES),
        "states":     state.get("states",     CONFIG.STATES),
        "page_size":  state.get("page_size",  CONFIG.PAGE_SIZE),
    }


def build_url_node(state: PipelineState) -> dict:
    """Resolve run_mode → effective date_range, then build the base search URL."""
    run_mode = state.get("run_mode", CONFIG.RUN_MODE)

    if run_mode == "live":
        today      = _date.today().strftime("%Y-%m-%d")
        date_range = (today, today)
    else:
        date_range = state.get("date_range", CONFIG.DATE_RANGE)

    filters  = _resolve_filters(state)
    base_url = build_globenewswire_url(**filters, date_range=date_range)

    return {"base_url": base_url, "date_range": date_range}
