# DCF & Reverse DCF — Standard Methodology v1.6.1

Reference framework: *Valuation* by McKinsey & Company (4th edition chapter
references below).
This methodology follows McKinsey conventions (marginal tax rate, market-value
capital structure, operating working capital) unless a simplification is
explicitly documented.

## 0. Locked guardrails (applied every run)
- WACC is bounded to [`wacc_floor`, 15%], where `wacc_floor` is a stated
  input defaulting to 6%. (Prevents terminal-value blowups when a low beta
  pushes WACC near the 2.5% terminal growth rate. The bounds are a house
  invention with no McKinsey equivalent, retained deliberately: even with
  an industry-median beta, a low-beta name can otherwise discount at a
  rate too close to terminal growth for the terminal value to mean
  anything. Runs omit `wacc_floor` and the 6% default applies; pass a
  different floor explicitly only as a stated scenario choice.)
- Year-1 revenue growth g1 is bounded to [-5%, +15%]. With stable D&A/capex/NWC
  ratios this approximately — not exactly, given the ΔNWC term — bounds FCFF
  growth to the same range.
- Beta fallback chain (single rule): peer-median unlevered beta
  (`beta_u` input) → company beta (`beta` input) → 1.00, flagged. Do not carry
  a stale anomalous beta silently, and do not mix fallback rules.
- KVD guardrail: if the model's terminal-year net investment is
  non-positive (FCFF₆ ≥ NOPAT₆) and no RONIC was stated and no invested-
  capital fade applies, the Gordon terminal value is retained for that run
  and the inapplicability is flagged as load-bearing. An explicitly stated
  RONIC always overrides.
- Quotes: the latest available close at valuation time; label the quote date
  explicitly in the run notes.
- Margin of safety = (fair value - price) / fair value (denominator is fair value).

## 1. Valuation date & cadence
One-off valuations use the latest trading day's close. All market inputs
(price, 10Y yield) are as of the valuation date, stated in the run notes.

## 2. Base-case DCF — unlevered FCFF, 5 explicit years + continuing value
Currency: USD millions unless noted.

### 2.1 Financial inputs (SEC EDGAR)
- Latest 10-K for 3-year annual history; latest 10-Q for TTM figures and balance sheet.
- TTM revenue (Rev0), TTM EBIT, TTM interest expense.
- Tax rate: marginal tax rate (McKinsey convention) — US federal statutory 21%
  plus state effect, ≈ 25–26% for typical US filers; use the company's guided
  rate when credibly disclosed. Rationale: valuation taxes incremental operating
  profit, so the marginal rate is correct; effective rates are distorted by
  one-offs.
- D&A: 3-year average D&A / revenue -> d&a_pct.
- Capex: 3-year average capex / revenue -> capex_pct.
- Operating NWC = (current assets - cash) - (current liabilities - short-term debt).
  nwc_pct = 3-year average NWC / revenue. ΔNWC_t = nwc_pct * (Rev_t - Rev_{t-1}).
- Total debt = short-term debt + long-term debt (book, latest quarter).
- Cash = cash + marketable securities (latest quarter).
- net_debt = total debt − cash (used in §3–§4).
- Diluted shares outstanding, in millions (latest 10-Q) — consistent with the
  `diluted_shares_m` output field. Plugging a raw share count into
  equity-value-($M)/shares would be off by 10⁶.
- Invested capital (optional but expected for core positions): operating
  working capital + net PP&E + other operating assets (incl. goodwill)
  − non-debt operating liabilities not already in working capital, per the
  Ch. 7 reorganization. Enables §2.6. State its construction in the
  financial-data file. Operating leases: excluded from BOTH total
  debt and invested capital, matching GAAP EBIT, which already carries the
  lease expense — capitalizing leases on one side only breaks the §2.6
  identity. (Full McKinsey treatment would capitalize both sides and add
  back implicit lease interest to NOPAT; not used here.)
- Preferred stock and noncontrolling (minority) interest: deducted in the
  §2.5 equity bridge when material, via the optional `preferred_stock` /
  `minority_interest` inputs (default 0). Unfunded pension deficits, when
  material and disclosed, go in the same place and are stated in the report.

### 2.2 Revenue projection
- g1 = TTM YoY revenue growth (TTM revenue vs prior TTM), bounded to [-5%, +15%].
- Years 1-5 fade linearly from g1 to 2.5%: g_t = g1 + (t-1) * (2.5% - g1) / 4.
  Check: t=1 -> g1; t=5 -> 2.5%.
- Rev_t = Rev_{t-1} * (1 + g_t). Record all five growth rates in the run log.

### 2.3 Free cash flow
- ebit_margin (gated-TTM rule) = the TTM EBIT margin (TTM EBIT / TTM
  revenue) when the TTM margin is at or above the 3-year average EBIT
  margin; otherwise the 3-year average EBIT / revenue. The chosen margin is
  flat across years 1-5 (documented simplification — McKinsey would model
  margin convergence, flagged per case). Rationale: a flat 3-year average
  alone freezes in trough years for issuers whose current margin is
  sustained; the persistence gate
  (TTM ≥ 3-year average) keeps the base from adopting a margin the issuer
  is not currently delivering, and expansion beyond the TTM margin remains
  a bull-case-only assumption. The input file still carries a single
  `ebit_margin` value — the analyst computes it under this rule and states
  the TTM margin, the 3-year average, and which side of the gate governed,
  in the run notes.
- EBIT_t = Rev_t * ebit_margin.
- NOPAT_t = EBIT_t * (1 - tax_rate).
- FCFF_t = NOPAT_t + d&a_pct * Rev_t - capex_pct * Rev_t - ΔNWC_t.

### 2.4 WACC
- Rf = 10-year Treasury (FRED DGS10) close on the valuation date.
- ERP = 4.5% (fixed; inside the book's recommended 4.5–5.5% range, Ch. 10).
- Beta (Ch. 10): preferred input is `beta_u`, the industry median
  unlevered beta from `scripts/beta_peers.py` (monthly returns, 60
  observations, SPY as the S&P 500 proxy; each peer unlevered at its own
  market D/E). The script relevers: beta = beta_u * (1 + D/E) — the
  non-tax-adjusted form, McKinsey's convention when debt is treated as
  risk-bearing (not the Hamada (1-t) variant; deliberate),
  with D/E from
  the target structure when `target_dv` is given, else the current structure.
  If `beta_u` is absent, the `beta` input (company regression beta) is used;
  if both are absent, fall back to 1.00 and flag (§0). The source used is
  recorded in the output (`beta_source`) and stated in the report.
- Cost of equity = Rf + Beta * ERP.
- Cost of debt = TTM interest expense / average total debt, where "average total
  debt" = (beginning-of-TTM total debt + end-of-TTM total debt) / 2. If total
  debt is negligible (<1% of market cap), use Rf + 1.5%. (The test is
  against market cap, not enterprise value — EV isn't computed until §2.5.)
  - Market cost of debt (Ch. 10): if a market cost of debt (`cod_market` input — YTM on
    traded debt or the rating-implied spread over Rf) is supplied AND debt is
    material (≥ 10% of market cap + total debt), the market figure is used
    and the choice flagged. Otherwise the proxy above is retained.
- Weights (Ch. 10): if `target_dv` is supplied, weights are the target
  debt/value and equity/value at market values; record the target's basis
  (current structure / peer median / stated management policy) in the run
  notes. If absent, current weights are used: E = market cap (price * diluted
  shares); D = book total debt as a proxy for market value of debt. If market
  value of debt differs materially from book (distressed, long-dated
  low-coupon), use the market value and flag it. The equity bridge in §2.5
  always uses actual net debt, regardless of the WACC weights.
- WACC = (E/(D+E)) * CoE + (D/(D+E)) * CoD * (1 - tax_rate), then bounded
  to [`wacc_floor`, 15%] per §0, where `wacc_floor` is an input defaulting
  to 6%.

### 2.5 Terminal value and fair value
- Terminal growth g = 2.5% by default (optional `tg` input; a different
  value is a stated scenario stress, flagged in the run notes). WACC must exceed g — flag if it ever does not
  (unreachable under the §0 WACC bound; retained as a safety net).
- **Terminal value: key value driver formula** (Ch. 9):
  TV = NOPAT_6 * (1 - g / RONIC) / (WACC - g),
  where NOPAT_6 = Rev_5 * (1 + g) * ebit_margin * (1 - tax_rate) and RONIC is
  the perpetual return on new invested capital.
- **RONIC is an explicit assumption**, set per scenario and stated in the
  report. Defaults when a run does not state one:
  - with `invested_capital` supplied: RONIC = halfway fade from normalized
    base ROIC (gated-margin NOPAT / invested capital — not TTM NOPAT when
    the §2.3 gate binds) toward WACC;
  - without it: RONIC = the Gordon-implied RONIC (below), at which the KVD
    and Gordon forms are identical — the terminal value then moves only when
    a RONIC assumption is actually made.
  Scenario guidance: bear RONIC = WACC (growth creates no value); base =
  fade (above); bull = RONIC held near current ROIC.
- **Implied-RONIC diagnostic**: every run also reports the RONIC the
  Gordon form would imply, from the model's own terminal year:
  implied reinvestment rate IR = 1 - FCFF_6 / NOPAT_6 (FCFF_6 = FCFF_5 *
  (1 + g)); implied RONIC = g / IR. If IR ≤ 1%, the diagnostic is reported
  as not meaningful and the §0 KVD guardrail applies.
- **Continuing-value share**: every run reports PV(TV) / EV; above 75%
  the run is flagged (Ch. 9) and the report must carry the caveat that the
  explicit forecast barely constrains the answer.
- **Exit-multiple cross-check (diagnostic)**: every standard run reports
  `implied_terminal_ev_ebitda` (TV over terminal-year EBITDA on the model's
  own margin/D&A) and `wacc_raw` (pre-clamp WACC) so guardrail impact and
  terminal-value plausibility are visible mechanically.
- **Mid-year adjustment (Ch. 11)**: EV = [PV of FCFF_1..5 + PV of TV] *
  (1 + WACC)^0.5 by default. `midyear: false` turns the adjustment off
  (end-of-year discounting).
- Equity value = EV - total debt + cash - preferred stock - minority
  interest (actual balances, always; last two default 0, see §2.1).
- Fair value per share = equity value / diluted shares (millions).
- Upside = (FV - Price) / Price. - Margin of safety = (FV - Price) / FV; None when FV <= 0.

### 2.6 Invested capital, ROIC, and the economic-profit check
With `invested_capital` (IC_0) supplied, the run also reports:
- ROIC for year 1 and year 5: NOPAT_t / IC_{t-1}, with IC rolled forward by
  the model's own net investment (IC_t = IC_{t-1} + NOPAT_t - FCFF_t).
- The economic-profit identity check (Ch. 5; App. B): EV computed with
  end-of-year discounting must equal IC_0 + PV of all future economic
  profit, EP_t = NOPAT_t - WACC * IC_{t-1}, with the tail simulated on the
  same steady state as the terminal value. `ep_check_gap_pct` is reported;
  a gap beyond 1% means the invested-capital input and the FCFF build are
  inconsistent with each other and must be reconciled before the run is
  used. (Verified at implementation: gaps at machine precision, ~1e-8, on
  test cases.) The check is skipped, with a note, when no usable RONIC
  exists for the tail (the §0 guardrail case).

### Hypergrowth variant
`scripts/dcf_hypergrowth.py` inherits §2.4 (WACC incl. beta_u / target_dv /
cod_market) and the mid-year adjustment by default (`midyear: false`
turns it off). Its terminal value uses the KVD formula when the caller
supplies both `nopat_terminal` (NOPAT in the first terminal year) and
`ronic`; otherwise it retains the Gordon form and reports the implied
RONIC when `nopat_terminal` is supplied. It reports `tv_share_of_ev`
with the same 75% flag.

## 3. Reverse DCF — market-implied expectations
**Deliberately simpler than the headline model**: the solve keeps the
Gordon terminal form and end-of-year discounting, so the implied-growth
series stays comparable across runs even as headline-model inputs change.
(Its WACC does follow §2.4, including any beta_u / target_dv inputs used
in the headline run.)
Holding all discount-rate, capital-structure, and terminal assumptions fixed
(the base-case revenue path is bypassed, not held fixed — the method grows
FCFF_0 directly), solve for the single uniform annual growth rate g* applied
to FCFF over years 1-5 (FCFF_t = FCFF_0 * (1+g*)^t) such that the model equity
value per share equals the market price. Bisection on g* in [-10%, +40%] to
$0.01/share. If no solution exists in that range, report "outside bisection
range" and state which bound was hit — do not extrapolate.
- FCFF_0 = TTM FCFF, reconstructed as TTM NOPAT + TTM D&A − TTM capex −
  ΔNWC_TTM (ΔNWC from latest vs prior-year balance sheet).
- 3-year historical FCFF CAGR: reconstruct annual FCFF for the last 3 fiscal
  years from 10-Ks (needs 4 balance-sheet dates for the ΔNWC series), then CAGR.
Report:
- implied_5y_fcff_cagr = g*.
- Context: base-case implied FCFF CAGR (years 0-5 from the projected FCFF series)
  and 3-year historical FCFF CAGR.
- One-line interpretation: "At $P, the market is pricing in ~X% annual free-cash-flow
  growth for 5 years, vs Y% in the base case and Z% historically."

### 3.1 Role discipline for model outputs
*(Why this section exists: used as a buy screen, DCF base values reject
nearly every quality name — a ~0% pass rate carries no information,
because the model's conservative choices — frozen historical margins,
growth clamp, peer-beta WACC, RONIC fade — stack multiplicatively. The
reverse-DCF screen, by contrast, discriminates.)*

**The DCF base value is an anchor and an absurdity veto, never a buy
trigger.** Its job is downside discipline in the permanent-loss frame:
what the business is worth if margins stay at historical averages, growth
stays inside the clamp, and returns on new capital fade. A price above the
base value is the normal condition for a compounder and is not, by itself,
a sell signal or a reason not to buy.

**The reverse DCF is the screen.** A name passes the screen when the
growth its price implies is at or below what the company has already
demonstrated or what the model's own base path delivers:

- Standard model: implied 5-yr FCFF CAGR (g*) ≤ the 3-yr historical FCFF
  CAGR, or ≤ the base-case FCFF CAGR — either comparison passing counts,
  and the report states which one carried it.
- Hypergrowth model: implied stage-1 scalar ≤ 1.00× (the price does not
  require the full base path).
- No solution above the upper bound (or off a non-positive FCFF_0) is an
  automatic fail: the price asks for more than the model can express. No
  solution below the lower bound — price under the −10%/yr floor (standard)
  or the zero-growth value (hypergrowth) — is **pass-below-floor**: it
  passes the growth-expectation screen but is a distress/deep-value check,
  not a clean pass. When `pass-below-floor` coincides with WACC clamped at
  the 6% floor, flag it as a **WACC-floor artifact** rather than a clean
  deep-value pass and cross-check at an unclamped or stress WACC. The script
  reports the bound either way.

**Distorted-anchor rule.** When the historical FCFF anchor is an artifact
rather than a delivery record — a capex-depressed base year (TSM's FY2023),
the AI capex bulge (GOOGL/MSFT/AMZN negative histories), or a small-base
effect (UBER) — the history comparison is void and the verdict rests on
the base-path comparison alone. The report must say the anchor was voided
and why, rather than letting a meaningless history number pass or fail a
name.

**The bear case is the permanent-loss check.** It answers "what is the
downside anchor if the thesis breaks," and feeds the hold/sell
re-underwriting framework; it is not a price target and not a buy level.

**Buy/sell decisions run on the investor's own fair values** translated into
forward expected return vs a stated hurdle (e.g. ~10%/yr).
Model outputs inform that decision; they do not make it.

In the calibration run that motivated this rule, the reverse-DCF screen
split a watchlist roughly 3 pass / 8 fail, while the fair-value column
rejected every name — a screen that discriminates, unlike a base value
used as a buy trigger.

## 4. Per-run outputs (per stock)
ticker, valuation_date, price, fair_value, upside_pct, margin_of_safety_pct,
implied_growth_5y_fcff, base_fcff_cagr_5y, hist_3y_fcff_cagr, wacc, beta,
rf_10y, cost_of_equity, cost_of_debt, terminal_g, net_debt, cash, total_debt,
diluted_shares_m, ttm_revenue, ebit_margin, tax_rate, notes, plus:
methodology_version, beta_source, cod_source, wacc_weights, tv_method,
ronic, ronic_source, implied_ronic_gordon, tv_share_of_ev,
midyear_adjustment, and (with invested_capital) roic_y1, roic_y5,
ep_check_gap_pct. Scenario runs additionally report the probability-weighted
fair value and the weights used. Every run also reports:
- `screen_verdict`: pass / fail / fail-no-solution (per §3.1), with the
  comparison that decided it (history, base path, or scalar) and a note when
  the historical anchor was voided under §3.1's distorted-anchor rule.
Store each run as a dated snapshot under dcf-history/.

## 5. Notes for the analyst
- Never present a valuation as a buy/sell recommendation. "Margin of safety"
  is a valuation gap vs this model's assumptions, nothing more.
- If a required input is unavailable, flag it in notes and keep the run going —
  do not invent data. (No silent carry-forwards.)
- Banks and regulated utilities do not get this FCFF model — use DDM +
  residual income on tangible book (banks) or tangible book equity (utilities);
  see bank-methodology.md and utility-methodology.md. Their cost of equity
  follows the §2.4 beta fallback chain for consistency.
- Before starting a new DCF, check valuations/ for an existing
  report on the company.
