# Regulated Utility Valuation — Methodology v1.2
Effective: 2026-12-16 (v1.1 effective 2026-10-09)

Reference framework: *Valuation* by McKinsey & Company.

Changelog:
- v1.2 (2026-12-16): RI terminal value uses RI_6 = (allowed ROE − CoE) ×
  TBV_5 (year-5 ending tangible book) instead of RI_5 × (1+g), which
  understated TV whenever sustainable growth exceeded g (standard-methodology
  v1.6.1 audit). DDM leg decoupling unchanged. EIX base blend $91.96 →
  $92.35, PCG $24.31 → $24.89 on Dec 11 inputs.
- v1.1 (2026-10-09): independent audit fixes. RI base aligned to tangible book
  equity (ex-goodwill) for consistency with the bank methodology — goodwill is
  not part of rate base; where regulated-segment equity is disclosed, prefer it.
  (Note: the EIX report of 2026-10-07 used GAAP book equity; refresh it on the
  next update.) Documented the Model 1/Model 2 path decoupling when the
  min() dividend-growth cap binds (deliberate conservatism). Added: CoE−g
  spread guardrail, reverse-DDM bisection bounds, retention definition,
  per-share units statement, equity-issuance check, snapshot storage.
- v1.0 (2026-10-09): initial version.

## Why not FCFF
A regulated utility's value is created by **rate base × allowed ROE**, not by
unlevered cash flow. Heavy regulated capex (which *grows* the rate base and
therefore earnings) makes FCFF actively misleading — the capex is the growth
engine. Value **equity directly**.

## The blend (two models, averaged)
1. **Dividend discount model** (primary) — utilities are dividend vehicles; the
   payout is the return.
2. **Residual income on tangible book equity** (cross-check) — the model values
   the spread of allowed ROE over cost of equity on the regulated equity base.

Blended fair value = average of the two. (Same blend used in the EIX report.)

## Inputs (per-share figures in USD; rate base in $B unless noted)
- Rate base (latest disclosed) and the approved capex program → rate-base growth.
- Allowed ROE by jurisdiction (e.g., CPUC vs FERC), blended by rate-base mix.
- Authorized capital structure → equity ratio.
- Current dividend (D_0), payout target (as % of core earnings, usually company-guided).
- retention = 1 − payout target (defined).
- Tangible book equity per share (latest 10-Q): book equity minus goodwill and
  intangibles. Goodwill is not part of rate base, so tangible book is the
  correct RI base — consistent with the bank methodology. Preference order:
  (1) disclosed regulated-segment equity, (2) tangible book ex-goodwill,
  (3) GAAP book equity flagged as an approximation. The earnings identity below
  (RateBase × EquityRatio × AllowedROE) only equals return on the RI base for a
  pure-play utility; holding companies with unregulated businesses break the
  identity — flag the approximation whenever it applies.
- Price: latest close on the valuation date (for margin of safety).
- Equity issuance: verify whether the capex program is funded with new equity.
  Per-share DDM and RI both break under material issuance — if forecast,
  model the share-count path explicitly instead of holding shares flat.
- Cost of equity = Rf + Beta × ERP (Rf = 10Y Treasury close, ERP = 4.5% fixed,
  beta = 2-year daily vs S&P 500, fallback 1.00 flagged — same as house DCF).
  Note: utility betas run low (~0.4–0.6), so the 10Y yield dominates CoE —
  utilities are bond proxies and every 1pp of CoE moves fair value hard.
- Terminal growth g = 2.5% (fixed). Guardrail: flag if CoE − g < 2pp.

## Core earnings identity
- Earnings_t ≈ RateBase_t × EquityRatio × AllowedROE.
- Sustainable growth g_s = AllowedROE × retention.
- Use the **allowed** ROE as the sustainable earned ROE. Earned GAAP ROE is
  noisy (storm accruals, wildfire charges, one-offs) and is not a sustainable
  base — document the adjustment whenever they differ.

## Model 1 — Dividend discount model
- Dividend growth g_d = min(historical dividend CAGR, g_s) for 5 explicit years:
  D_t = D_0 × (1 + g_d)^t.
- V_0 = Σ_{t=1..5} D_t / (1+CoE)^t + TV / (1+CoE)^5,
  where TV = D_5 × (1+g) / (CoE − g).
- Documented decoupling: Model 2 compounds book at g_s via the retention rate,
  while Model 1 grows dividends at g_d ≤ g_s. When the historical leg binds
  (hist CAGR < g_s), the two models run on different earnings/dividend paths —
  the min() is deliberate conservatism, and the blend then averages two
  different trajectories. Say so in the run notes instead of presenting the
  average as a single coherent forecast.

## Model 2 — Residual income on tangible book equity
- RI_t = (AllowedROE − CoE) × TBV_{t-1}; book compounds at the retention rate
  (TBV_t = TBV_{t−1} × (1 + g_s)).
- V_0 = TBV_0 + Σ_{t=1..5} RI_t / (1+CoE)^t + TV_RI / (1+CoE)^5,
  where TV_RI = RI_6 / (CoE − g) and RI_6 = (allowed ROE − CoE) × TBV_5
  (year-5 ending tangible book; v1.6.1 fix — the prior RI_5 × (1+g) form
  understated the terminal value whenever sustainable growth exceeded g).
  The DDM leg is NOT forced to a steady-state payout: the documented
  Model 1 / Model 2 decoupling above is deliberate and stays.
- The excess-return spread here is narrow by design — it is a regulated return,
  not a franchise spread. The debate is whether the allowed ROE survives the
  next rate case.

## Reverse DDM — market-implied expectations
Holding CoE and payout fixed, solve for the uniform dividend growth rate g*
over 5 years that equates model value to price. Bisection on g* in
[-10%, +40%] to $0.01/share; report "outside bisection range" if no solution.
A negative implied g* means the market is pricing a dividend *cut trajectory* —
usually the market pricing a liability (e.g., wildfire exposure) as an
impairment of the equity base.

## Key risks to name explicitly
Regulatory disallowances and ROE resets, large contingent liabilities
(wildfire in California), interest-rate sensitivity, load-growth shortfalls,
and political/commission turnover in the service territory.

## Output discipline
- Never a buy/sell recommendation; margin of safety = (FV − Price) / FV.
- If a required input is unavailable, flag it in notes — do not invent data.
- Store each run as a dated snapshot under dcf-history/.
- Before starting, check valuations/ for an existing report.
