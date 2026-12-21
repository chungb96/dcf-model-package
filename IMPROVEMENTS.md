# Recommended Improvements (Post-TMUS Agent Run)

Issues surfaced while executing the end-to-end agent valuation workflow (`skills/stock-valuation/SKILL.md` + `skills/sec-filing-pull/SKILL.md`) on **T-Mobile US, Inc. (`TMUS`)** on 2026-12-21, along with concrete fixes and verification checks.

---

## P0 — Correctness Bugs in `scripts/sec_pull.py`

### 1. Operating NWC omits `debt_current`
* **Location:** `scripts/sec_pull.py:358-362`
* **What happens:**
  ```python
  nwc = (vals["assets_current"] - (vals.get("cash") or 0)
         - vals["liabilities_current"])
  ```
  `methodology/methodology.md` §2.1 defines Operating NWC as `(current assets - cash) - (current liabilities - short-term debt)`. Omitting `debt_current` understated TMUS's NWC by `$6,343M`, yielding `nwc_pct = -8.28%` instead of `-1.52%` (latest quarter) / `-2.92%` (3-year average).
* **Recommended fix:**
  * Subtract `vals.get("debt_current") or 0` from `liabilities_current` when `debt_current` is present:
    ```python
    nwc = ((vals["assets_current"] - (vals.get("cash") or 0))
           - (vals["liabilities_current"] - (vals.get("debt_current") or 0)))
    ```
  * If `debt_current` is missing (`None`), emit a warning in `sources["nwc_pct"]` instead of silently assuming `0`.

### 2. Silent mixed-period balance sheet debt (stale `LongTermDebtNoncurrent`)
* **Location:** `scripts/sec_pull.py:171-177`, `scripts/sec_pull.py:261-269`, `scripts/sec_pull.py:338-350`
* **What happens:** `pull()` checks staleness against `ref_end` (the latest **10-K** fiscal year-end, e.g., `2025-12-31`) with a 400-day window. When TMUS dimensionalized `LongTermDebtNoncurrent` in its Q3 2026 10-Q (`2026-09-30`), the plain tag still had a `2025-12-31` 10-K entry — which passed the `<= 400 days` check against `ref_end = 2025-12-31`! `sec_pull.py` then summed Q3 2026 `ShortTermBorrowings` (`$6,343M`, `2026-09-30`) with FY2025 `LongTermDebtNoncurrent` (`$81,147M`, `2025-12-31`), overstating `total_debt` by **`$3,824M`** with no warning.
* **Recommended fix:**
  1. Set a separate balance-sheet reference date `bs_ref_end` = the latest `period_end` across core balance-sheet tags (`AssetsCurrent`, `LiabilitiesCurrent`, `StockholdersEquity`, `CashAndCashEquivalentsAtCarryingValue`).
  2. Flag any balance-sheet item whose `period_end != bs_ref_end` as `STALE / PERIOD MISMATCH` (and do **not** silently sum `debt_current` and `debt_noncurrent` from different balance-sheet dates).
  3. Add fallback tags to `BS_TAGS["debt_noncurrent"]` (e.g., `LongTermDebtAndCapitalLeaseObligations` flagged as including leases) and note when dimensionalized R-file fallback (`R2.htm`) is required.

### 3. Negative `ttm_interest` emitted from net interest tag
* **Location:** `scripts/sec_pull.py:285-287`, `scripts/sec_pull.py:334-335`
* **What happens:** `InterestIncomeExpenseNonoperatingNet` is reported as a negative value for net interest expense (`-4,129,000,000` on TMUS). `sec_pull.py` writes `"ttm_interest": -4129.0` directly into `draft_inputs`, whereas `dcf_standard.py` expects a positive interest expense magnitude (a negative value corrupts `cost_of_debt` when `cod_market` is not provided).
* **Recommended fix:**
  * When `tag == "InterestIncomeExpenseNonoperatingNet"`:
    * If `val < 0` (net expense), emit `abs(val) / m` for `ttm_interest` and note the sign flip + net-interest caveat.
    * If `val >= 0` (net interest income, common for cash-rich tech companies), omit `ttm_interest` from `draft_inputs` (or set `None`) and emit a warning rather than writing a misleading figure.
  * In `dcf_standard.py`, add a validation guard raising `ValueError` if `ttm_interest < 0`.

### 4. `ttm_revenue_prior` uses latest FY instead of Prior TTM
* **Location:** `scripts/sec_pull.py:148-151`
* **What happens:**
  ```python
  val = fy["val"] - pri["val"] + cur["val"]
  return (val, fy["val"], [fy, pri, cur], ...)
  ```
  Returning `fy["val"]` as `prior` compares 12M ended Q3 2026 against FY2025 (a 9-month shift, not a 12-month YoY comparison). On TMUS this gave `+6.24%` instead of true YoY TTM growth `+9.28%` (`93,816 / 85,847 - 1`).
* **Recommended fix:**
  * Compute true Prior TTM = `prior_fy - ytd_2yr_ago + pri` (i.e., `FY_{t-1} - YTD_{t-2} + YTD_{t-1}`), matching `skills/sec-filing-pull/SKILL.md` ("compute the prior TTM the same way") and `methodology/methodology.md` §2.2.
  * Fall back to `fy["val"]` only if the 2-year-ago interim YTD entry is absent, and flag it explicitly.

### 5. Shares pull ignores cover-page shares and picks 9M YTD diluted WASO over Q3 3M
* **Location:** `scripts/sec_pull.py:51`, `scripts/sec_pull.py:303-316`
* **What happens:** `sec_pull.py` only queries `WeightedAverageNumberOfDilutedSharesOutstanding` and calls `ytd_pair()`, which picks the longest interim duration (9M YTD = `1,085.48M` on TMUS) instead of the latest quarter's 3M diluted WASO (`1,071.63M`) or cover-page `dei:EntityCommonStockSharesOutstanding` (`1,059.27M` + `0.98M` dilutive securities = `1,060.26M`). On active buyback names like TMUS, 9M YTD WASO lags actual diluted share count by 2%+.
* **Recommended fix:**
  1. Query `dei:EntityCommonStockSharesOutstanding` (latest instant) first, plus compute latest-quarter dilutive securities (`3M Diluted WASO - 3M Basic WASO`), matching `skills/sec-filing-pull/SKILL.md` line 17.
  2. When falling back to `WeightedAverageNumberOfDilutedSharesOutstanding`, prefer the **3-month** (70–110 day) entry from the latest 10-Q rather than the 6M/9M YTD entry.

### 6. Draft ratios use single-period TTM / effective tax instead of 3-year averages & gated-TTM rule
* **Location:** `scripts/sec_pull.py:323-333`
* **What happens:** `ebit_margin`, `da_pct`, `capex_pct`, `nwc_pct` are populated from single-period TTM/latest-Q figures, and `tax_rate` uses TTM effective tax (`23.83%`). `methodology/methodology.md` §2.1 & §2.3 require 3-year annual averages for `da_pct`, `capex_pct`, `nwc_pct`, the gated-TTM rule (`max(ttm_margin, 3y_avg_margin)` when TTM ≥ 3-yr avg, else 3-yr avg) for `ebit_margin`, and a marginal tax rate (~`25%`).
* **Recommended fix:**
  * Extract the last 3 `10-K` fiscal years for revenue, EBIT, D&A, capex, and balance-sheet NWC (already fetched in `companyconcept` responses — zero extra HTTP calls!) and compute:
    * `da_pct`, `capex_pct`, `nwc_pct` as 3-year averages.
    * `ebit_margin` using the §2.3 persistence gate (recording both TTM and 3-yr avg in `sources`).
    * `tax_rate` defaulted to `0.25` (with TTM effective tax reported in `sources` for reference).
  * Also emit `avg_total_debt` (using Q3 prior-year vs Q3 current-year debt) and `invested_capital` (`equity + total_debt - cash`) when all components share `bs_ref_end`.

---

## P1 — Script & CLI Ergonomics

### 7. `dcf_scenarios.py` resolves `base_inputs` relative to CWD instead of the spec file
* **Location:** `scripts/dcf_scenarios.py:62-63`
* **What happens:** `open(spec["base_inputs"])` breaks unless the caller's working directory matches whatever relative path was written into `scenarios-spec.json`.
* **Recommended fix:** Resolve relative `base_inputs` paths against `os.path.dirname(os.path.abspath(spec_path))` first, falling back to CWD if not found.

### 8. `dcf_scenarios.py` mixes ASCII table and two JSON documents on stdout
* **Location:** `scripts/dcf_scenarios.py:95-119`
* **What happens:** Stdout prints a human-readable table followed by a JSON array and a second JSON object (`{"weighted_fair_value": ...}`), so redirecting stdout to a `.json` file produces invalid JSON that cannot be parsed by `jq` or `json.load()`.
* **Recommended fix:**
  * Add a `--json` flag (or `--out <file>`) that emits a single valid JSON object: `{"scenarios": rows, "weighted_fair_value": ..., "weights": ...}`.
  * Alternatively, print the ASCII table to `stderr` and the single combined JSON object to `stdout` (consistent with `sec_pull.py`, `beta_peers.py`, and `dcf_standard.py`).

### 9. Add a `--out` flag or clean JSON-only mode to all scripts
* **Location:** `scripts/dcf_standard.py`, `scripts/dcf_scenarios.py`, `scripts/beta_peers.py`
* **What happens:** Only `sec_pull.py` supports `--out`. Supporting `--out` consistently across all scripts makes agent runs and shell pipelines cleaner and avoids shell redirection issues.

---

## P2 — Skill & Methodology Clarifications

### 10. Handle FRED rate-limiting & retry guidance
* **Context:** Issuing two concurrent requests to `https://fred.stlouisfed.org/graph/fredgraph.csv` (`DGS10` and `BAMLC0A4CBBB`) triggered an Akamai 403 block on the second request.
* **Recommended fix:** Note in `skills/stock-valuation/SKILL.md` to fetch FRED series sequentially (with a brief delay or single-request habit) and use a descriptive `User-Agent`.

### 11. Peer XBRL staleness guidance for `beta_peers.py`
* **Context:** Telecom peers (`VZ`, `T`, `CMCSA`, `CHTR`) had deprecated plain `us-gaap:LongTermDebtNoncurrent` and `dei:EntityCommonStockSharesOutstanding` tags ending in 2009–2016.
* **Recommended fix:** Add a short note in `skills/stock-valuation/SKILL.md` (under *Methodology inputs*) or a helper flag in `beta_peers.py` reminding callers to verify peer debt/share period-end dates (and check `LongTermDebtAndCapitalLeaseObligations` / latest 10-Q balance sheet) so stale 2012 debt figures don't distort peer unlevering.

### 12. Clarify treatment of WACC-floor-driven `pass-below-floor` & `CoE < CoD`
* **Context:** On TMUS, peer-median unlevered beta (`0.1326`) produced `CoE = 5.87%` — *lower* than pre-tax market `CoD = 6.19%` — and clamped raw WACC (`5.47%`) to `6.00%`. That floor alone pushed the reverse DCF to `pass-below-floor` (`$241.30/sh` at `-10%/yr` vs `$164.96` price).
* **Recommended fix:**
  * In `dcf_standard.py`, emit an explicit diagnostic note whenever `cost_of_equity < cost_of_debt` (a strong signal that the equity beta is anomalously low / bond-proxy regime).
  * In `methodology/methodology.md` §3.1, note that `pass-below-floor` when WACC is clamped at the 6% floor should be flagged as a **WACC-floor artifact** rather than a clean deep-value pass, and cross-checked at an unclamped/stress WACC.

### 13. Telecom / spectrum capex & debt fair-value guidance
* **Context:** For wireless carriers (`TMUS`, `VZ`, `T`), periodic spectrum license purchases sit on a separate cash-flow line outside `PaymentsToAcquirePropertyPlantAndEquipment`, causing `D&A > Capex` and negative terminal net investment (`implied_ronic_gordon = null`). Additionally, fixed-rate long-dated debt can trade materially below book value (`~$9.3B` discount on TMUS).
* **Recommended fix:** Add a brief sector note in `skills/stock-valuation/SKILL.md` recommending that for spectrum-intensive telecoms, analysts explicitly flag excluded spectrum purchases (and test spectrum-inclusive `capex_pct` in the Bear case) and check Note 10 / Fair Value of Debt when long-dated fixed debt differs materially from book.

---

## Suggested Verification Tests
After implementing P0/P1 fixes, run a regression check on `TMUS` and `LEN`:
1. `python3 sec_pull.py TMUS` should:
   * Emit `nwc_pct` ≈ `-0.0292` (3-yr avg, with `debt_current` subtracted from `liabilities_current`).
   * Flag `LongTermDebtNoncurrent` as stale/mismatched vs `2026-09-30` rather than summing FY2025 LT debt with Q3 2026 ST debt.
   * Emit positive `ttm_interest = 4129.0` with the net-interest + sign-flip warning.
   * Emit `ttm_revenue_prior = 85847.0` (true Prior TTM, `+9.28%` growth).
   * Emit `shares_m ≈ 1060.26` (cover-page + Q3 dilutive securities) or `1071.63` (Q3 3M diluted WASO), not 9M YTD `1085.48`.
2. `python3 dcf_scenarios.py dcf-history/tmus-2026-12-21-scenarios-spec.json --json | jq .weighted_fair_value` should succeed from **both** repo root and `scripts/`.
