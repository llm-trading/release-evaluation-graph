"""Step 2 — Enrich extracted article facts with pre-event market data.

Uses yfinance. NEVER fetches T+1 or later data — only data that would
have been observable before the market could react to the press release.

All computed fields are anchored to the article's published_date (T-1).
See STRATEGY.md for full documentation on data integrity constraints.
"""

from datetime import datetime, timedelta

import yfinance as yf


def enrich(ticker, published_date, after_hours=False) -> dict:
    """Fetch pre-event market data for a ticker, anchored to published_date."""
    pub_date = datetime.strptime(published_date, "%Y-%m-%d")

    t = yf.Ticker(ticker)

    hist_start = (pub_date - timedelta(days=370)).strftime("%Y-%m-%d")
    hist_end   = (pub_date + timedelta(days=1)).strftime("%Y-%m-%d")
    hist = t.history(start=hist_start, end=hist_end)

    if after_hours:
        pre = hist[hist.index.date <= pub_date.date()]
    else:
        pre = hist[hist.index.date < pub_date.date()]

    prev_close = float(pre["Close"].iloc[-1]) if len(pre) > 0 else None

    start_52w  = pub_date - timedelta(days=365)
    window_52w = pre[pre.index.date >= start_52w.date()]
    high_52w   = float(window_52w["High"].max()) if len(window_52w) > 0 else None
    low_52w    = float(window_52w["Low"].min())  if len(window_52w) > 0 else None

    recent_30 = pre.tail(30)
    avg_vol   = int(recent_30["Volume"].mean()) if len(recent_30) > 0 else None

    info       = t.info or {}
    shares_out = info.get("sharesOutstanding")

    market_cap = round(prev_close * shares_out) if prev_close and shares_out else None
    beta = info.get("beta")

    price_vs_range = None
    if prev_close and high_52w and low_52w and (high_52w - low_52w) > 0:
        price_vs_range = round((prev_close - low_52w) / (high_52w - low_52w), 3)

    return {
        "market_cap_usd":        market_cap,
        "shares_outstanding":    shares_out,
        "prev_close":            prev_close,
        "beta":                  beta,
        "52w_high":              high_52w,
        "52w_low":               low_52w,
        "avg_volume_30d":        avg_vol,
        "price_vs_52w_range":    price_vs_range,
        "deal_pct_market_cap":   None,
        "offering_discount_pct": None,
        "dilution_pct":          None,
    }


def compute_ratios(enriched, extracted) -> dict:
    """Fill derived ratio fields that need both enriched and extracted data."""
    result = dict(enriched)

    deal       = extracted.get("deal_size_usd")
    mktcap     = enriched.get("market_cap_usd")
    offer_px   = extracted.get("offering_price_usd")
    prev       = enriched.get("prev_close")
    shares_new = extracted.get("shares_issued")
    shares_out = enriched.get("shares_outstanding")

    if deal and mktcap and mktcap > 0:
        result["deal_pct_market_cap"] = round(deal / mktcap * 100, 2)

    if offer_px and prev and prev > 0:
        result["offering_discount_pct"] = round((prev - offer_px) / prev * 100, 2)

    if shares_new and shares_out and shares_out > 0:
        result["dilution_pct"] = round(shares_new / shares_out * 100, 2)

    return result
