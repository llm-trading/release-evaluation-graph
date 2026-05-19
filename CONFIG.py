import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# ── Run Mode ───────────────────────────────────────────────────────────────────
RUN_MODE = "backtest"   # "live" | "backtest"

# ── LLM Provider ──────────────────────────────────────────────────────────────
LLM_PROVIDER     = os.getenv("LLM_PROVIDER", "qgenie")
QGENIE_MODEL     = os.getenv("QGENIE_MODEL", "")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "")

# ── Signal Strategy ────────────────────────────────────────────────────────────
# Must match a key registered in signal_strategies/__init__.py
SIGNAL_STRATEGY = "default"

# ── Scraper Filters ────────────────────────────────────────────────────────────
EXCHANGES   = ["NYSE", "Nasdaq"]
LANGUAGES   = ["English"]
DATE_RANGE  = ("2026-02-27", "2026-04-20")   # used only when RUN_MODE = "backtest"
SUBJECTS    = ["Financing Agreements"]
INDUSTRIES  = None
TAGS        = None
CONTINENTS  = None
COUNTRIES   = None
STATES      = None
PAGE_SIZE   = 50

# ── Database ───────────────────────────────────────────────────────────────────
# Shared DB at GlobeNewsWire/db/ — independent of which pipeline folder is running
_ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(_ROOT, "db", "articles_cache.db")
