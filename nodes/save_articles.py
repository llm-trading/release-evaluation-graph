import CONFIG
from state import PipelineState
from utils.utils import save_articles


def save_articles_node(state: PipelineState) -> dict:
    """Save articles list to export/articles_*.json and return path."""
    mode        = state.get("run_mode", CONFIG.RUN_MODE)
    export_path = save_articles(state["articles"], state["base_url"], mode=mode)
    return {"export_path": export_path}
