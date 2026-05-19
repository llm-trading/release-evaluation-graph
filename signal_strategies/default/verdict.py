"""Step 3 — Generate a price-movement signal from extracted + enriched data.

LLM provider and model are controlled by CONFIG.LLM_PROVIDER (default: openrouter).
NEVER receives next-day price data — only pre-event facts.
See STRATEGY.md for full signal logic documentation.
"""

import json
import re

from utils.llm_client import chat

_SYSTEM_PROMPT = """\
You are a financial signal generator. Given facts about a press release and
pre-event market data, output a price-movement signal for the NEXT TRADING DAY.

=== SIGNAL SCALE ===
Use exactly one of these seven values:
  speculative_bearish | bearish | mildly_bearish | neutral | mildly_bullish | bullish | speculative_bullish

"speculative" means HIGH potential magnitude but LOW confidence
(non-binding deal, narrative-driven, or extreme dilution with uncertain execution).

=== CONFIDENCE ===
  high   — binding deal, clear math, repeatable pattern
  medium — closed deal but signal is moderate, or partial information available
  low    — non-binding (LOI), narrative-driven (AI pivot), ambiguous language

=== GOODS AND BADS ===
goods = plain-English list of factors POSITIVE for the stock price
bads  = plain-English list of factors NEGATIVE for the stock price
These are absolute (not relative to signal direction).
A bearish signal has a long bads list and a short goods list.
A neutral signal has roughly balanced lists.
The reader must be able to re-derive the signal from reading both lists.

=== DECISION LOGIC ===
1. Dilutive equity (new shares issued)?
   Start at mildly_bearish, then scale:
   - deal_pct_market_cap > 40 → speculative_bearish
   - deal_pct_market_cap 15-40 → bearish
   - deal_pct_market_cap < 10 → mildly_bearish
   - best_efforts subtype → always speculative_bearish
   - offering_discount_pct > 5 → one step more bearish
   - convertible_notes / atm_program / equity_purchase_facility → stay at mildly_bearish
   - reverse_split → bearish (1-for-5 or worse → speculative_bearish)
   - secondary_offering → mildly_bearish (no dilution math; use seller identity)

2. Non-dilutive debt?
   Start at neutral, then:
   - market_cap < 300M + credit facility → mildly_bullish
   - use_of_proceeds = "debt repayment" → mildly_bullish
   - large cap + routine senior notes → stay neutral

3. Balance sheet?
   - debt_refinancing (proactive, better terms) → mildly_bullish
   - debt_restructuring (stress, buying time, "not in default" language) → mildly_bearish
   - note_redemption, tender_offer_debt → neutral
   - deleverage_update → mildly_bullish

4. Asset deals / contracts?
   Start at mildly_bullish, then scale by deal_pct_market_cap:
   - contract win > 50% mktcap → speculative_bullish
   - contract win 20-50% mktcap → bullish
   - contract win < 10% mktcap → mildly_bullish
   - non-binding / narrative-driven (LOI, pivot) → speculative_bullish, low confidence

5. Buyback?
   - buyback_announcement → mildly_bullish
   - buyback_renewal or completion → neutral

6. Governance?
   Always neutral, low confidence.

Confidence downgrades:
   - is_binding = false → always low confidence
   - corporate_pivot, institutional_loi → always low confidence
   - reverse_split → medium confidence

=== OUTPUT FORMAT ===
Return ONLY valid JSON, no explanation, no markdown:
{
  "signal":     "<one of the 7 values>",
  "confidence": "high" | "medium" | "low",
  "goods":      ["...", "..."],
  "bads":       ["...", "..."],
  "reasoning":  "One sentence explaining the signal."
}
"""

_FEW_SHOT = [
    {
        "role": "user",
        "content": json.dumps({
            "article_facts": {
                "ticker": "BIOEX", "exchange": "NASDAQ",
                "event_category": "dilutive_equity",
                "event_subtype": "follow_on_underwritten",
                "dilutive": True, "deal_size_usd": 173000000,
                "offering_price_usd": 13.00, "shares_issued": 13340000,
                "overallotment_exercised": True,
                "use_of_proceeds": "general corporate",
                "is_binding": True, "after_hours": True
            },
            "market_context": {
                "market_cap_usd": 520000000, "prev_close": 13.45,
                "beta": 1.8, "price_vs_52w_range": 0.52,
                "deal_pct_market_cap": 33.3,
                "offering_discount_pct": 3.3, "dilution_pct": 34.2
            }
        }, indent=2)
    },
    {
        "role": "assistant",
        "content": json.dumps({
            "signal": "bearish",
            "confidence": "high",
            "goods": [
                "deal already closed with binding terms — no execution risk",
                "Tier 1 underwriters involved — institutional demand confirmed"
            ],
            "bads": [
                "33% of market cap issued as new shares — severe dilution",
                "34% dilution to existing shareholders' ownership stake",
                "offering priced at 3.3% discount to last close — existing holders immediately underwater",
                "overallotment fully exercised — 13% more shares than headline, extra supply pressure",
                "released after hours — full impact hits next open with no price cushion"
            ],
            "reasoning": "Follow-on representing 33% of market cap closed after hours at a discount with full greenshoe; bads heavily outweigh goods."
        }, indent=2)
    },
    {
        "role": "user",
        "content": json.dumps({
            "article_facts": {
                "ticker": "BIGCO", "exchange": "NYSE",
                "event_category": "non_dilutive_debt",
                "event_subtype": "senior_notes_issuance",
                "dilutive": False, "deal_size_usd": 1500000000,
                "offering_price_usd": None, "shares_issued": None,
                "overallotment_exercised": None,
                "use_of_proceeds": "general corporate",
                "is_binding": True, "after_hours": False
            },
            "market_context": {
                "market_cap_usd": 85000000000, "prev_close": 232.10,
                "beta": 0.7, "price_vs_52w_range": 0.68,
                "deal_pct_market_cap": 1.8,
                "offering_discount_pct": None, "dilution_pct": None
            }
        }, indent=2)
    },
    {
        "role": "assistant",
        "content": json.dumps({
            "signal": "neutral",
            "confidence": "high",
            "goods": [
                "non-dilutive debt — no new shares, existing shareholders unaffected",
                "deal closed with binding terms — no execution risk"
            ],
            "bads": [
                "adds to debt burden — increases leverage on the balance sheet"
            ],
            "reasoning": "Routine senior notes issuance for a large-cap company; 1.8% of market cap is immaterial and the market treats this as standard capital management."
        }, indent=2)
    },
    {
        "role": "user",
        "content": json.dumps({
            "article_facts": {
                "ticker": "SMCO", "exchange": "NASDAQ",
                "event_category": "asset_deals",
                "event_subtype": "institutional_loi",
                "dilutive": False, "deal_size_usd": 150000000,
                "offering_price_usd": None, "shares_issued": None,
                "overallotment_exercised": None,
                "use_of_proceeds": "project development",
                "is_binding": False, "after_hours": False
            },
            "market_context": {
                "market_cap_usd": 45000000, "prev_close": 3.20,
                "beta": 2.4, "price_vs_52w_range": 0.18,
                "deal_pct_market_cap": 333.0,
                "offering_discount_pct": None, "dilution_pct": None
            }
        }, indent=2)
    },
    {
        "role": "assistant",
        "content": json.dumps({
            "signal": "speculative_bullish",
            "confidence": "low",
            "goods": [
                "$150M LOI is 3x the company's entire market cap — transformational if it closes",
                "non-dilutive structure — existing shareholders would not be diluted",
                "institutional investor backing signals third-party validation of the project"
            ],
            "bads": [
                "LOI is non-binding — deal may never close",
                "stock is near its 52-week low (18th percentile) — fragile market position",
                "high beta (2.4) means outsized downside if the deal falls through"
            ],
            "reasoning": "Non-binding LOI worth 3x market cap is transformational on paper but low confidence due to non-binding nature; speculative bullish with risk of full reversal."
        }, indent=2)
    },
]


def verdict(extracted, enriched) -> dict:
    """Generate a price-movement signal from extracted + enriched data.

    Raises ValueError if the LLM response cannot be parsed as JSON.
    """
    user_msg = json.dumps(
        {"article_facts": extracted, "market_context": enriched},
        indent=2,
    )

    messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
    messages.extend(_FEW_SHOT)
    messages.append({"role": "user", "content": user_msg})

    raw = chat(messages, max_tokens=1024)
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned non-JSON: {raw[:200]}") from exc
