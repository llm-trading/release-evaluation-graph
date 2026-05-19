# GlobeNewswire LLM Signal Pipeline

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_Pipeline-FF6B35?style=flat-square)
![LangChain](https://img.shields.io/badge/LangChain-Core-1C3C3C?style=flat-square&logo=chainlink&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Caching-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Yahoo Finance](https://img.shields.io/badge/yfinance-Market_Data-6001D2?style=flat-square)
![OpenRouter](https://img.shields.io/badge/OpenRouter-LLM_Provider-000000?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

---

## Problem Statement

Public equity markets react to press releases — dilutive offerings, financing agreements, and partnership announcements all carry short-term price signals. However, manually reading and contextualizing hundreds of press releases per day is impractical. Existing solutions either require expensive data subscriptions or produce coarse classifications with no market context.

**This pipeline solves that problem** by automatically scraping public press releases from GlobeNewswire, enriching each one with pre-event market data (price, volume, dilution, discount), and producing a structured 7-point directional signal via a multi-step LLM reasoning chain — all with SQLite caching to make iterative runs fast and cost-efficient.

---

## Solution Overview

```
Press Release (Text) + Market Data (yfinance) → Structured LLM Reasoning → 7-Point Signal
```

The pipeline produces a fully annotated JSON file per run. Each article record contains:
- LLM-extracted structured facts (ticker, event type, deal size, offering price)
- Pre-event market context (prev close, 52-week range, avg volume, dilution %, discount %)
- Directional signal with confidence, supporting evidence, and reasoning
- A reserved `evaluation` block for post-hoc accuracy scoring (Step 4)

---

## Signal Scale

```
speculative_bearish  →  bearish  →  mildly_bearish  →  neutral  →  mildly_bullish  →  bullish  →  speculative_bullish
```

---

## Architecture

### Pipeline Flow

```mermaid
flowchart TD
    A([START]) --> B[build_url_node\nResolve date range\nBuild GlobeNewswire search URL]
    B --> C[scrape_pages_node\nPaginate search results\nCollect article stubs]
    C -->|no stubs| Z([END])
    C --> D[fetch_bodies_node\nFetch full article bodies\nSQLite-cached]
    D --> E[save_articles_node\nWrite raw articles JSON]
    E --> F[run_signals_node\nLoop articles\nInvoke signal strategy per article]
    F --> G[merge_output_node\nMerge signal records\nOverwrite export JSON]
    G --> Z

    subgraph STRATEGY [Signal Strategy Subgraph — per article]
        S1[extract_node\nLLM → structured facts\nticker, event type, deal size] -->|no ticker| S4[mark_skipped_node]
        S1 --> S2[enrich_node\nyfinance market data\nanchored to T-1]
        S2 --> S3[verdict_node\nLLM → 7-point signal\nconfidence + reasoning]
        S3 --> S5[save_signal_node\nUpsert to SQLite]
    end

    F -->|cache miss| STRATEGY
```

### State Flow

```mermaid
flowchart LR
    PS["PipelineState\n---\nrun_mode\ndate_range\nexchanges / languages / subjects\nbase_url\narticle_stubs\narticles\nexport_path\nsignal_records\nmerged_articles\nrun_summary"]

    ASS["ArticleSignalState\n---\narticle dict\nextracted facts\nenriched market data\nsignal record\nskipped / skip_reason"]

    PS -->|run_signals_node spawns| ASS
    ASS -->|returns signal_record| PS
```

---

## Project Structure

```
release_evaluation_langgraph/
│
├── CONFIG.py                           ← single source of truth for all settings
├── run.py                              ← entry point
├── graph.py                            ← main LangGraph StateGraph
├── state.py                            ← PipelineState + ArticleSignalState TypedDicts
│
├── nodes/                              ← one file per graph node
│   ├── build_url.py
│   ├── scrape_pages.py
│   ├── fetch_bodies.py
│   ├── save_articles.py
│   ├── run_signals.py
│   └── merge_output.py
│
├── signal_strategies/
│   ├── base.py                         ← BaseSignalStrategy abstract class
│   ├── __init__.py                     ← strategy registry
│   └── default/
│       ├── strategy.py                 ← DefaultSignalStrategy (LangGraph subgraph)
│       ├── STRATEGY.md                 ← taxonomy, schema, and signal decision rules
│       ├── extractor.py                ← Step 1: LLM extraction
│       ├── enricher.py                 ← Step 2: yfinance market enrichment
│       └── verdict.py                  ← Step 3: LLM verdict
│
├── utils/                              ← infrastructure — not strategy-specific
│   ├── url_builder.py
│   ├── article_scraper.py
│   ├── article_fetcher.py
│   ├── article_cache.py                ← SQLite cache for article bodies
│   ├── signal_cache.py                 ← SQLite cache for signal records
│   ├── llm_client.py                   ← unified LLM abstraction (QGenie / OpenRouter)
│   └── utils.py
│
├── filter_mapping.json                 ← maps human labels to GlobeNewswire URL codes
└── export/                             ← output JSON files (runtime, gitignored)
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- API key for [QGenie](https://qgenie.ai) or [OpenRouter](https://openrouter.ai)

### Installation

```bash
git clone <repo-url>
cd release_evaluation_langgraph

python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate

pip install langgraph langchain-core requests beautifulsoup4 yfinance python-dotenv openai
pip install qgenie          # if using QGenie
```

### Configuration

```bash
cp .env.example .env
# Fill in QGENIE_API_KEY or OPENROUTER_API_KEY
```

Edit [CONFIG.py](CONFIG.py):

```python
RUN_MODE        = "backtest"                       # "live" | "backtest"
DATE_RANGE      = ("2026-04-01", "2026-04-20")    # backtest only
LLM_PROVIDER    = "qgenie"                         # "qgenie" | "openrouter"
SIGNAL_STRATEGY = "default"
```

### Run

```bash
python run.py
```

Output: `export/articles_YYYY-MM-DD_HHMMSS_<mode>.json`

---

## Output Schema

```json
{
  "fetched_at":     "2026-04-20 14:30:22",
  "total_articles": 42,
  "url":            "https://www.globenewswire.com/en/search/...",
  "signals_at":     "2026-04-20 16:45:30",
  "strategy":       "default",
  "articles": [
    {
      "title":          "...",
      "published_date": "April 20, 2026 16:05 ET",
      "source":         "...",
      "link":           "...",
      "body":           "...",
      "extracted": {
        "ticker":              "TRVI",
        "event_category":      "dilutive_equity",
        "deal_size_usd":       5000000,
        "offering_price_usd":  1.20
      },
      "enriched": {
        "prev_close":             1.45,
        "offering_discount_pct":  17.2,
        "dilution_pct":           8.3,
        "deal_pct_market_cap":    9.1
      },
      "signal": {
        "signal":     "bearish",
        "confidence": "high",
        "goods":      [],
        "bads":       ["17% discount to prev close", "8.3% dilution"],
        "reasoning":  "..."
      },
      "evaluation": null
    }
  ]
}
```

---

## Adding a Signal Strategy

The main graph is strategy-agnostic. To add a custom strategy:

1. Create `signal_strategies/my_strategy/strategy.py` implementing `BaseSignalStrategy`
2. Create `signal_strategies/my_strategy/STRATEGY.md` documenting the logic
3. Register in `signal_strategies/__init__.py`
4. Set `SIGNAL_STRATEGY = "my_strategy"` in `CONFIG.py`

No changes to `graph.py`, `nodes/`, or `state.py` required.

---

## Roadmap

- [ ] **Step 4 — Evaluator**: fetch T+1/T+2/T+5 closes, score signal accuracy, populate `evaluation` block
- [ ] Parallel article processing
- [ ] Additional strategies (earnings, M&A, partnerships)
- [ ] REST API wrapper (FastAPI)
- [ ] Signal distribution and accuracy visualizations

---

## Data Sources

| Source | Data | Access |
|--------|------|--------|
| [GlobeNewswire](https://www.globenewswire.com) | Press releases | Public |
| [Yahoo Finance](https://finance.yahoo.com) | Market data (price, volume, shares) | Public (`yfinance`) |

All credentials are loaded from `.env` — never hardcoded.
