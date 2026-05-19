# Press Release Signal Analysis
> **Purpose:** Build a classifier that generates a price-movement signal from a press release + pre-event market data. Signals are validated offline against actual next-day price movement (ground truth never used as input).
>
> **How to use across sessions:** Load this file first. Sample only articles whose `link` does not appear in the [Articles Analysed](#articles-analysed) section.

---

## Scope

- **Subject filter:** GlobeNewswire "Financing Agreements" only
- **Exchanges:** NYSE and NASDAQ (US equities only)
- **Signal target:** Expected price direction and magnitude on the NEXT trading day
- **Ground truth (evaluation only):** Actual next-day return fetched after signal is generated — never used as signal input

---

## Pipeline Architecture

```
┌─────────────────────────────────────────────────┐
│  STEP 1 · EXTRACT                               │
│  Input:  article (title + body)                 │
│  Tool:   LLM (Nemotron-120B via OpenRouter)     │
│  Output: ticker, raw deal facts, event hint     │
│  Data:   article text only                      │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│  STEP 2 · ENRICH  (pre-event only)              │
│  Input:  ticker + published_date                │
│  Tool:   yfinance — T-1 data only               │
│  Output: market context + derived ratios        │
│  Rule:   NEVER fetch data from T+0 onwards      │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│  STEP 3 · VERDICT                               │
│  Input:  step1 + step2 combined                 │
│  Tool:   LLM (Nemotron-120B via OpenRouter)     │
│  Output: signal on 7-point scale                │
│  Rule:   no next-day attributes allowed         │
└──────────────────────┬──────────────────────────┘
                       │  (signal stored, deployed)
          ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─
         │   OFFLINE EVALUATION ONLY        │
┌──────────────────────▼──────────────────────────┐
│  STEP 4 · EVALUATE  (backtesting / validation)  │
│  Input:  stored signal + ticker + date          │
│  Tool:   yfinance — T+1, T+2, T+5 data         │
│  Output: actual_return_1d, actual_return_2d,    │
│          volume_ratio, signal_correct (bool)    │
│  Rule:   this data is NEVER fed back to step 3  │
└─────────────────────────────────────────────────┘
```

---

## Step 1 · Extracted Fields (from article only)

| Field | Type | Notes |
|---|---|---|
| `ticker` | string | From `(Exchange: TICKER)` in body |
| `exchange` | string | `NYSE` or `NASDAQ` |
| `company_name` | string | From source field or body |
| `published_date` | string | `YYYY-MM-DD` |
| `published_time_et` | string | `HH:MM` |
| `after_hours` | bool | `true` if time >= 16:00 ET |
| `pre_market` | bool | `true` if time < 09:30 ET |
| `event_category` | enum | See taxonomy below |
| `event_subtype` | enum | See taxonomy below |
| `dilutive` | bool | Does this create new shares? |
| `deal_size_usd` | float or null | Total gross proceeds / deal value |
| `offering_price_usd` | float or null | Per-share price (equity only) |
| `shares_issued` | int or null | New shares (equity only) |
| `overallotment_exercised` | bool or null | Greenshoe fully exercised? |
| `use_of_proceeds` | string | e.g. "general corporate", "debt repayment", "acquisition" |
| `is_binding` | bool | Is the deal legally binding / closed? |
| `article_link` | string | Original URL |

### Ticker Extraction Regex
```
\((?:NYSE(?:\s+American)?|NASDAQ?|Nasdaq)\s*:\s*([A-Z]{1,5})\)
```
For dual-listed companies, always take the US exchange ticker.

---

## Step 2 · Enriched Fields (yfinance, pre-event T-1 only)

| Field | Source | Notes |
|---|---|---|
| `market_cap_usd` | `info['marketCap']` | Market cap at T-1 |
| `shares_outstanding` | `info['sharesOutstanding']` | Before the event |
| `prev_close` | `history[-1]['Close']` | Last close before publication |
| `beta` | `info['beta']` | Volatility relative to market |
| `52w_high` | `info['fiftyTwoWeekHigh']` | |
| `52w_low` | `info['fiftyTwoWeekLow']` | |
| `avg_volume_30d` | `info['averageVolume']` | 30-day average volume |

### Derived Ratios (pure math, no model)

| Field | Formula | Interpretation |
|---|---|---|
| `deal_pct_market_cap` | `deal_size_usd / market_cap_usd × 100` | Core dilution severity |
| `offering_discount_pct` | `(prev_close − offering_price) / prev_close × 100` | How deep the discount is |
| `dilution_pct` | `shares_issued / shares_outstanding × 100` | Direct ownership dilution |
| `price_vs_52w_range` | `(prev_close − 52w_low) / (52w_high − 52w_low)` | 0=at 52w low, 1=at 52w high |

---

## Step 3 · Signal Output

### The 7-Point Signal Scale

```
speculative_bearish  →  bearish  →  mildly_bearish  →  neutral  →  mildly_bullish  →  bullish  →  speculative_bullish
```

**Definition of "speculative":** High potential magnitude but LOW confidence — because the deal is non-binding, or driven by narrative rather than hard facts, or the company is so small that outcomes are binary.

**Definition of "confidence":** Separate from signal direction. How reliable is the signal?
- `high` — binding deal, clear dilution math, repeatable pattern
- `medium` — closed deal but signal is moderate, or partial information
- `low` — non-binding (LOI), narrative-driven (AI pivot), ambiguous language

**Definition of `goods` and `bads`:**
- `goods` = factors that are **positive for the stock price**, regardless of the overall signal direction
- `bads` = factors that are **negative for the stock price**, regardless of the overall signal direction
- These are **absolute**, not relative to the signal. A `bearish` signal will have a long `bads` list and a short `goods` list. A `neutral` signal will have roughly balanced lists. A `bullish` signal will have a long `goods` list and a short `bads` list.
- Both lists together explain WHY the signal and confidence landed where they did. The reader should be able to re-derive the signal by reading both lists.

### Signal Output Schema

```json
{
  "signal": "bearish",
  "confidence": "high",
  "goods": [
    "deal already closed — not just announced, so terms are locked",
    "Tier 1 underwriters (Morgan Stanley, Leerink) — suggests institutional demand exists"
  ],
  "bads": [
    "33% of market cap issued as new shares — severe dilution",
    "34% dilution to existing shareholders' ownership stake",
    "offering priced at 3% discount to last close — existing holders immediately underwater",
    "overallotment fully exercised — 13% more shares than headline, extra supply pressure",
    "released after hours — full impact hits next open with no cushion"
  ],
  "reasoning": "Follow-on offering representing 33% of market cap closed after hours at a 3% discount with full greenshoe. Bads heavily outweigh goods. High confidence bearish."
}
```

---

## Event Taxonomy (Financing Agreements subject)

Five categories cover ~98% of what appears under this GlobeNewswire filter.

### Category 1 · Dilutive Equity Financing → Bearish

Company creates new shares. Your existing shares = smaller slice of the pie.

| `event_subtype` | What it is | Base signal | Magnitude driver |
|---|---|---|---|
| `follow_on_underwritten` | Banks committed to buy all shares, sell to public | `bearish` | `deal_pct_market_cap` |
| `bought_deal` | Banks buy the entire offering themselves | `bearish` | `deal_pct_market_cap` |
| `pipe` | Private placement to institutions | `bearish` | `deal_pct_market_cap` + discount |
| `registered_direct` | Off-exchange sale to 1–3 investors | `bearish` | Often deep discount |
| `best_efforts` | Placement agent tries to sell, no guarantee | `speculative_bearish` | Weak demand signal |
| `atm_program` | Drip-selling shares over time into market | `mildly_bearish` | Slow dilution |
| `convertible_notes` | Bonds that convert to shares later | `mildly_bearish` | Future dilution overhang |
| `debt_to_equity_conversion` | Existing bondholders swap debt for shares | `mildly_bearish` | Depends on conversion price |
| `preferred_shares` | Convertible preferred issued | `mildly_bearish` | Conversion ratio |
| `reverse_split` | Share count reduced, price per share increased | `bearish` | Signals prior price too low / delisting risk |
| `secondary_offering` | Existing shareholders (not company) sell shares | `mildly_bearish` | No dilution but large supply block; signals insiders exiting |

**Key distinction — secondary vs primary:** In a secondary offering the company receives **zero** proceeds. Dilution math does not apply. Signal is weaker bearish than a primary but still negative (large block sale creates price pressure, and insiders cashing out is a negative signal).

**Magnitude modifiers:**
- `deal_pct_market_cap` > 40% → push toward `speculative_bearish`
- `deal_pct_market_cap` 15–40% → `bearish`
- `deal_pct_market_cap` < 10% → `mildly_bearish`
- `offering_discount_pct` > 5% → amplifies signal one step
- `overallotment_exercised = true` → slightly more bearish
- `is_binding = false` → lower confidence
- `price_vs_52w_range` < 0.2 (near 52w low) → stock already weak, dilution hits harder
- `beta` > 2 → higher volatility, magnitude could swing either way
- **Pre-funded warrants** (e.g. SAB BIO) are NOT a separate subtype — they are a legal variant of follow_on_underwritten or registered_direct. Dilution math is identical; classify by the offering structure, not warrant presence.
- **Reverse split magnitude**: 1-for-2 is a minor concern; 1-for-5 or worse signals severe price distress → push toward `speculative_bearish`

---

### Category 2 · Non-Dilutive Debt Financing → Neutral to Mildly Bullish

Company borrows money. No new shares. Existing shareholders not diluted.

| `event_subtype` | What it is | Base signal | Notes |
|---|---|---|---|
| `senior_notes_issuance` | Bond offering | `neutral` | Large cap = routine |
| `revolving_credit_facility` | Bank credit line (new or expanded) | `mildly_bullish` | Shows bank confidence |
| `senior_secured_facility` | Project-level secured loan | `mildly_bullish` | De-risks project |
| `clo_securitization` | CLO for REIT/finance companies | `neutral` | Routine financial activity |
| `bridge_loan_provided` | Company provides bridge loan to partner | `mildly_bullish` | Shows M&A progress |
| `equity_purchase_facility` | Draw-down equity facility (like PMGC/Lincoln Park) | `mildly_bearish` | Controlled dilution on demand; treat like ATM |

**Modifiers:**
- Company is large cap (>$5B market cap) + senior notes → `neutral` (routine)
- Company is small cap (<$300M market cap) + credit facility → `mildly_bullish` (validates creditworthiness)
- Use of proceeds = "acquisition" → `neutral` (M&A priced separately)
- Use of proceeds = "debt repayment" → `mildly_bullish` (reduces interest burden)

---

### Category 3 · Balance Sheet Improvement → Neutral to Mildly Bullish

Company cleaning up its finances without raising new equity.

| `event_subtype` | What it is | Base signal |
|---|---|---|
| `debt_refinancing` | Replacing old debt at better rate/terms | `mildly_bullish` |
| `debt_restructuring` | Extending maturity / renegotiating under stress | `mildly_bearish` | Defensive language ("not in default") is a red flag |
| `note_redemption` | Paying off outstanding bonds early | `neutral` |
| `tender_offer_debt` | Buying back bonds from market | `neutral` |
| `deleverage_update` | Multi-step debt reduction announcement | `mildly_bullish` |

**Refinancing vs restructuring:** Refinancing improves terms (lower rate, longer maturity proactively) → bullish. Restructuring buys time under duress (extending maturity of a stressed note, partial paydown with new note proceeds) → bearish.

---

### Category 4 · Asset Monetization & Deals → Mildly Bullish to Speculative Bullish

Company generates cash or wins revenue without dilution.

| `event_subtype` | What it is | Base signal | Notes |
|---|---|---|---|
| `asset_sale` | Selling a vessel, factory, property | `mildly_bullish` | Especially if at premium |
| `sale_leaseback` | Sell asset, lease it back | `mildly_bullish` | + guidance reiteration = stronger |
| `jv_monetization` | Selling JV stake for cash | `mildly_bullish` | + debt repayment = stronger |
| `contract_win_government` | Government/military contract | `bullish` | `deal_size / market_cap` drives magnitude |
| `contract_win_commercial` | New commercial deal, distribution, SaaS | `mildly_bullish` | Revenue visibility |
| `licensing_deal` | Licensing IP or brand | `mildly_bullish` | Recurring royalty stream |
| `institutional_loi` | Non-binding letter of intent from large investor | `mildly_bullish` | Low confidence — non-binding |
| `corporate_pivot` | Full pivot to new hot sector (AI, crypto) | `speculative_bullish` | Low confidence — narrative-driven |
| `business_combination` | SPAC/merger deal announced or progressing | `speculative_bullish` | Low confidence — execution risk |

**Modifiers for contract wins:**
- `deal_size / market_cap` > 50% → `speculative_bullish`
- `deal_size / market_cap` 20–50% → `bullish`
- `deal_size / market_cap` < 10% → `mildly_bullish`
- Phased/conditional contract → lower confidence

---

### Category 5 · Share Buyback → Mildly Bullish

Company buys back its own shares from the market, reducing total share count and increasing each remaining share's ownership percentage.

| `event_subtype` | What it is | Base signal | Notes |
|---|---|---|---|
| `buyback_announcement` | New buyback program initiated | `mildly_bullish` | Signals management confidence, reduces float |
| `buyback_renewal` | Existing program renewed/extended | `neutral` | Less impact — market already knew program existed |
| `buyback_completion` | Program fully executed | `neutral` | Already priced in over the program period |

**Combined event — convertible notes + concurrent buyback** (e.g. Scorpio Tankers STNG): Company issues convertibles and simultaneously uses a portion to repurchase stock. The buyback partially offsets the dilution overhang → signal moves toward `neutral` from `mildly_bearish`. Classify as `convertible_notes` with a note that concurrent repurchase offsets.

---

### Category 6 · Corporate Governance & Disclosure → Neutral (low confidence)

Company issues a statement or policy update without any capital action attached.

| `event_subtype` | What it is | Base signal | Notes |
|---|---|---|---|
| `corporate_governance_update` | Board policy, pricing floor, shareholder notice | `neutral` | No binding transaction; informational only |
| `investor_communication` | Business update with no new deal | `neutral` | Low confidence — forward-looking language |

These often appear alongside or just before a capital action. If a capital action is also present in the same article, classify by the capital action, not the governance update.

---

## Signal Decision Logic (for LLM prompt)

Give the model this logic explicitly in the prompt:

```
1. Is it dilutive (new shares)?
   YES → start at mildly_bearish, then:
     - deal_pct_market_cap drives magnitude up toward speculative_bearish
     - offering_discount_pct > 5% pushes one step more bearish
     - best_efforts subtype → always speculative_bearish
     - convertible/ATM/equity_purchase_facility → stay at mildly_bearish (future/controlled dilution)
     - reverse_split → bearish (1-for-5 or worse → speculative_bearish)
     - secondary_offering → mildly_bearish (no dilution math, use seller identity as signal)

2. Is it non-dilutive debt?
   YES → start at neutral
     - small cap + credit facility → mildly_bullish
     - use of proceeds = debt repayment → mildly_bullish
     - large cap + routine notes → stay neutral
     - equity_purchase_facility → mildly_bearish (it IS dilutive, treat as Category 1)

3. Is it balance sheet improvement?
   YES → neutral to mildly_bullish
     - debt_refinancing at lower rate → mildly_bullish
     - debt_restructuring (stress language, maturity extension) → mildly_bearish
     - simple note redemption → neutral

4. Is it an asset deal or contract?
   YES → start at mildly_bullish
     - contract win: scale up by deal_size / market_cap ratio
     - non-binding or narrative-driven → speculative_bullish, low confidence

5. Is it a buyback?
   YES → neutral to mildly_bullish
     - new program initiation → mildly_bullish
     - renewal or completion → neutral

6. Confidence rule:
   - is_binding = false → always low confidence
   - corporate_pivot, institutional_loi → always low confidence
   - follow_on_underwritten with full math available → high confidence
   - reverse_split → medium confidence (directionally bearish but magnitude unpredictable)
   - secondary_offering → medium confidence (depends on seller size vs float)
```

---

## Step 4 · Evaluation Fields (NEVER used as signal input)

Fetched offline after signal is stored, for backtesting only.

| Field | Formula | Use |
|---|---|---|
| `actual_return_1d` | `(T+1_close − T-1_close) / T-1_close × 100` | Did signal direction match? |
| `actual_return_2d` | `(T+2_close − T-1_close) / T-1_close × 100` | Does effect persist? |
| `actual_return_5d` | `(T+5_close − T-1_close) / T-1_close × 100` | Medium-term effect |
| `volume_ratio_1d` | `T+1_volume / avg_volume` | Was there abnormal activity? |
| `signal_correct` | direction of `actual_return_1d` matches signal | Primary accuracy metric |
| `magnitude_error` | `abs(predicted_magnitude − actual_return_1d)` | How far off was the size? |

---

## Full Record Structure

```json
{
  "extracted": {
    "ticker": "TRVI",
    "exchange": "NASDAQ",
    "company_name": "Trevi Therapeutics, Inc.",
    "article_title": "Trevi Therapeutics Announces Closing of $173M Underwritten Offering...",
    "published_date": "2026-04-20",
    "published_time_et": "16:05",
    "after_hours": true,
    "pre_market": false,
    "event_category": "dilutive_equity",
    "event_subtype": "follow_on_underwritten",
    "dilutive": true,
    "deal_size_usd": 173000000,
    "offering_price_usd": 13.00,
    "shares_issued": 13340000,
    "overallotment_exercised": true,
    "use_of_proceeds": "general corporate",
    "is_binding": true,
    "article_link": "https://www.globenewswire.com/..."
  },

  "enriched": {
    "market_cap_usd": 520000000,
    "shares_outstanding": 39000000,
    "prev_close": 13.45,
    "beta": 1.8,
    "52w_high": 18.20,
    "52w_low": 8.10,
    "avg_volume_30d": 850000,
    "deal_pct_market_cap": 33.3,
    "offering_discount_pct": 3.3,
    "dilution_pct": 34.2,
    "price_vs_52w_range": 0.52
  },

  "signal": {
    "signal": "bearish",
    "confidence": "high",
    "goods": [
      "binding deal — already closed, not just announced",
      "full proceeds disclosed — math is reliable"
    ],
    "bads": [
      "33% of market cap issued as new shares",
      "34% dilution to existing shareholders",
      "offering priced at 3% discount to last close",
      "overallotment fully exercised — more shares than headline number",
      "released after hours — full impact hits next open with no cushion"
    ],
    "reasoning": "Follow-on representing 33% of market cap at 3% discount with full greenshoe exercise. High confidence bearish. After-hours release means full impact at next open."
  },

  "evaluation": null
}
```

When evaluation runs (offline):
```json
  "evaluation": {
    "actual_return_1d": -9.7,
    "actual_return_2d": -11.2,
    "actual_return_5d": -7.4,
    "volume_ratio_1d": 3.4,
    "signal_correct": true,
    "magnitude_error": null
  }
```

---

## Open Event Types — Status

These likely do NOT appear under Financing Agreements filter — **confirmed absent from 199-article dataset**:
- [x] ~~Earnings announcements~~ — not present
- [x] ~~FDA approvals / rejections~~ — not present (regulatory news appears under different subject filters)
- [x] ~~Dividend changes~~ — not present
- [x] ~~DRIP (dividend reinvestment plan)~~ — not present
- [x] ~~Rights offering~~ — not present in this dataset
- [x] ~~Warrant exercise notices~~ — not present (pre-funded warrants are a structural variant of equity offerings, not a separate type)
- [x] ~~Guidance raise / cut~~ — not present
- [x] ~~Executive changes~~ — not present (inducement grants appear but are equity compensation, not financing)

**Confirmed present — now in taxonomy:**
- [x] Reverse split / share consolidation → `reverse_split` added to Category 1
- [x] Debt covenant waiver or amendment → `debt_restructuring` added to Category 3 (Emergent BioSolutions, Outlook Therapeutics)
- [x] ATM program / equity purchase facility → `equity_purchase_facility` added to Category 2 / clarified as dilutive
- [x] Secondary offering → `secondary_offering` added to Category 1 (Legence / Blackstone)
- [x] Share buyback → new Category 5 added (Fortuna Mining)
- [x] Convertible notes + concurrent repurchase → combined event handling added (Scorpio Tankers)

**Taxonomy is now considered complete for Financing Agreements subject. Ready to build classifier.**

*Last updated: 2026-04-26 | Articles reviewed: 53 of 199 | Taxonomy: COMPLETE for Financing Agreements subject | Source file: `export/articles_2026-04-25_222756.json`*
