"""Step 1 — Extract structured facts from a press release article.

LLM provider and model are controlled by CONFIG.LLM_PROVIDER (default: openrouter).
Dates and timing flags are computed in Python; the LLM handles
only the financial/event fields.
"""

import json
import re
from datetime import datetime

from utils.llm_client import chat

_SYSTEM_PROMPT = """\
You are a financial press release data extractor.
Read the press release and return a single JSON object with the fields below.
Return ONLY valid JSON — no explanation, no markdown, no code fences.

=== OUTPUT FIELDS ===
{
  "ticker":                  string or null,
  "exchange":                "NYSE" | "NASDAQ" | null,
  "company_name":            string,
  "event_category":          see enum below,
  "event_subtype":           see enum below,
  "dilutive":                true | false,
  "deal_size_usd":           number or null,
  "offering_price_usd":      number or null,
  "shares_issued":           number or null,
  "overallotment_exercised": true | false | null,
  "use_of_proceeds":         string or null,
  "is_binding":              true | false
}

=== TICKER ===
Extract from the pattern (NYSE: XX), (Nasdaq: XX), or (NASDAQ: XX) in the body.
For dual-listed companies (e.g. TSXV: NFG | NYSE American: NFGC) always use the US exchange ticker.
Return null if no US-listed ticker is found.

=== event_category ENUM ===
dilutive_equity   — company issues NEW shares (increases share count)
non_dilutive_debt — company borrows money (bonds, notes, credit facility)
balance_sheet     — company manages EXISTING debt (refinancing, redemption, restructuring)
asset_deals       — company sells assets or wins contracts/deals/partnerships
buyback           — company repurchases its OWN shares
governance        — board statements, policy updates, no capital transaction

=== event_subtype ENUM ===
Dilutive equity subtypes:
  follow_on_underwritten  — banks committed; shares sold to public
  bought_deal             — banks purchase entire offering themselves
  pipe                    — private placement to institutions
  registered_direct       — off-exchange sale to 1-3 investors
  best_efforts            — placement agent only; no bank commitment or guarantee
  atm_program             — at-the-market drip-sell program (Lincoln Park style)
  equity_purchase_facility — draw-down equity facility (similar to ATM)
  convertible_notes       — bonds that can convert to shares later
  debt_to_equity_conversion — existing noteholders swap debt for shares
  preferred_shares        — convertible preferred stock issued
  reverse_split           — share count reduced; price per share increases
  secondary_offering      — EXISTING shareholders sell; company receives zero proceeds

Non-dilutive debt subtypes:
  senior_notes_issuance      — bond / note offering
  revolving_credit_facility  — bank credit line (new or expanded)
  senior_secured_facility    — project-level secured loan
  clo_securitization         — CLO for REITs or finance companies
  bridge_loan_provided       — company provides bridge loan to a partner

Balance sheet subtypes:
  debt_refinancing    — replacing debt at better terms (proactive)
  debt_restructuring  — extending maturity / partial paydown under stress
  note_redemption     — paying off outstanding bonds
  tender_offer_debt   — buying back bonds from market
  deleverage_update   — multi-step debt reduction announcement

Asset deal subtypes:
  asset_sale             — selling a vessel, factory, building, product line
  sale_leaseback         — selling asset then leasing it back
  jv_monetization        — selling a joint-venture stake for cash
  contract_win_government — government or military contract award
  contract_win_commercial — commercial deal, distribution, SaaS agreement
  licensing_deal         — licensing IP or brand
  institutional_loi      — non-binding letter of intent from large investor
  corporate_pivot        — pivot to new sector (AI, crypto, etc.)
  business_combination   — SPAC merger or acquisition deal

Buyback subtypes:
  buyback_announcement — new repurchase program initiated
  buyback_renewal      — existing program renewed or extended
  buyback_completion   — program fully executed

Governance subtypes:
  corporate_governance_update — board policy, pricing floor, shareholder notice
  investor_communication      — business update with no new capital transaction

=== DISAMBIGUATION RULES ===
is_binding:
  true  → article uses "closing", "closed", "completed", "has been priced", "we have entered into"
  false → article uses "proposed", "announces intention to", "plans to", "subject to closing conditions"

secondary_offering:
  Use ONLY when the article explicitly states the company receives zero proceeds and
  selling shareholders are existing investors (e.g. Blackstone, founders).

best_efforts:
  Use when no bank underwriting commitment exists; a placement agent will "try" to sell.

reverse_split:
  dilutive = false (share count DECREASES; this is not dilutive, it is consolidating).

deal_size_usd:
  Gross proceeds before fees, in USD. If stated in another currency with no conversion, use as-is.
  For reverse splits, buyback renewals, and governance updates: null.

overallotment_exercised:
  true  → "full exercise", "greenshoe exercised"
  false → "granted underwriters option" but not yet exercised
  null  → no mention of overallotment option
"""


def _parse_date(raw: str):
    """Parse 'April 20, 2026 16:05 ET' → ('2026-04-20', '16:05')."""
    raw = raw.replace(" ET", "").strip()
    for fmt in ("%B %d, %Y %H:%M", "%B  %d, %Y %H:%M"):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")
        except ValueError:
            continue
    return raw, "00:00"


def extract(article: dict) -> dict:
    """Extract structured Step 1 fields from a press release article dict.

    Raises ValueError if the LLM response cannot be parsed as JSON.
    """
    pub_date, pub_time = _parse_date(article.get("published_date", ""))

    user_msg = (
        f"Title: {article['title']}\n"
        f"Published: {pub_date} {pub_time} ET\n"
        f"Source: {article.get('source', '')}\n\n"
        f"Body:\n{article['body'][:4000]}"
    )

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user",   "content": user_msg},
    ]

    raw = chat(messages, max_tokens=1024)
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw)

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned non-JSON: {raw[:200]}") from exc

    result["published_date"]    = pub_date
    result["published_time_et"] = pub_time
    result["after_hours"]       = pub_time >= "16:00"
    result["pre_market"]        = pub_time < "09:30"
    result["article_link"]      = article.get("link", "")

    return result
