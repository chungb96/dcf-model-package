# Bank & Financial Institution Valuation — Methodology v1.1
Effective: 2026-10-09

Reference framework: *Valuation* by McKinsey & Company.

Changelog:
- v1.1 (2026-10-09): independent audit fixes. The two models' terminals were
  mutually inconsistent (identical explicit-period inputs produced a ~70% value
  gap in a test case): both now transition to a single defined steady state
  (payout* = 1 − g/ROTCE) so the blend's remaining gap reflects only
  explicit-period differences. Explicit period rebuilt on clean-surplus
  recursion (NI_t = ROTCE × TBV_{t−1}) instead of growing an undefined NI_0 —
  this also fixes the "book compounds at the retention rate" wording error
  (book compounds at g_s = ROTCE × retention). Added the missing per-share
  bridge (diluted shares), the missing Price input, retention definition, flat-
  ROTCE convention, CoE−g guardrail, reverse-DDM bisection bounds, input
  discipline, units, and snapshot storage. Terminal documents the perpetual-
  spread assumption as a deliberate simplification vs McKinsey's ROIC fade.
- v1.0 (2026-10-09): initial version.

## Why not FCFF
For a bank, debt is raw material, not financing — leverage is the business model.
Capex and working-capital lines are meaningless, so unlevered FCFF is the wrong
lens. Value **equity directly**: discount what accrues to shareholders.

## The blend (two models, averaged)
1. **Dividend discount model on total distributions** (primary) — dividends +
   buybacks, since banks return most capital via repurchases.
2. **Residual income on tangible book value** (cross-check) — tangible book
   excludes goodwill and intangibles (McKinsey convention for banks); the model
   values the franchise spread of ROTCE over cost of equity.

Blended fair value = average of the two. (Same blend used in the BAC and WFC reports.)

## Inputs (USD millions unless noted; per-share figures in USD)
- TBV_0: tangible book value, aggregate (latest 10-Q).
- ROTCE: 3-year average return on tangible common equity, applied flat across
  the explicit period. Sanity-check against management's through-the-cycle
  target; if the 3-year window sits at a credit-cycle peak or trough, consider
  a mid-cycle-normalized ROTCE and flag the choice.
- Payout ratio: total distributions (dividends + buybacks) / net income, 3-year
  average. Cross-check against the CET1 target — a bank can't pay out what the
  regulator requires it to retain.
- retention = 1 − payout ratio (defined; used in g_s).
- Price: latest close on the valuation date (for margin of safety).
- Diluted shares outstanding, in millions (latest 10-Q) — the per-share bridge.
- Cost of equity = Rf + Beta × ERP (Rf = 10Y Treasury close, ERP = 4.5% fixed,
  beta = 2-year daily vs S&P 500, fallback 1.00 flagged — same as house DCF).
- Terminal growth g = 2.5% (fixed). Guardrail: flag if CoE − g < 2pp — a
  low-beta bank in a low-rate regime can push CoE toward g and blow up both
  Gordon terminals.

## Explicit period (years 1–5): clean-surplus recursion
- NI_t = ROTCE × TBV_{t−1} (return on beginning tangible book).
- Dist_t = NI_t × payout.
- TBV_t = TBV_{t−1} + NI_t − Dist_t = TBV_{t−1} × (1 + g_s),
  where g_s = ROTCE × retention (sustainable growth).
- RI_t = (ROTCE − CoE) × TBV_{t−1}.
- The single earnings base (ROTCE × TBV_0) is shared by both models — no
  base-mismatch between a TTM net income figure and the ROTCE average.

## Terminal steady state (year 6+): one economics, both models
In perpetuity the bank earns ROTCE on book and grows book at g, so the
steady-state payout must satisfy g = ROTCE × retention*, i.e.
payout* = 1 − g/ROTCE. (Requires ROTCE > g — flag if not.)
- Dist_6 = ROTCE × TBV_5 × payout* = TBV_5 × (ROTCE − g).
- Model 1 terminal: TV_DDM = Dist_6 / (CoE − g), discounted 5 years.
- Model 2 terminal: RI_6 = (ROTCE − CoE) × TBV_5; TV_RI = RI_6 / (CoE − g),
  discounted 5 years.
- The explicit→terminal payout step (payout → payout*) is a deliberate
  steady-state transition — document both rates in the run notes.
- Deliberate simplification, documented: the terminal assumes the ROTCE spread
  persists in perpetuity. McKinsey convention fades ROIC toward cost of capital
  in continuing value; the fade is omitted for comparability, so treat the
  terminal as the optimistic bound on franchise value.

## Valuation
- V_DDM = Σ_{t=1..5} Dist_t / (1+CoE)^t + TV_DDM / (1+CoE)^5.
- V_RI = TBV_0 + Σ_{t=1..5} RI_t / (1+CoE)^t + TV_RI / (1+CoE)^5.
- Fair value per share = V / diluted shares (millions).
- Blended fair value = average of the two per-share values. With consistent
  steady-state terminals, any remaining blend gap reflects explicit-period
  differences only — decompose and explain it, don't just average it away.
- Margin of safety = (FV − Price) / FV.

## Reverse DDM — DDM-leg-implied expectations
Solve for the uniform distribution growth rate g* over 5 years that equates the
**DDM leg** to the market price (label it as DDM-leg-implied — it is not the
expectation embedded in the blended fair value). Bisection on g* in
[-10%, +40%] to $0.01/share; report "outside bisection range" if no solution.
Compare against g_s and historical distribution growth.

## Sanity checks
- P/TBV vs ROTCE: the market prices book at a multiple that should track the
  ROTCE−CoE spread. A high P/TBV with a thin spread is the red flag.
- P/E, dividend yield, and peer multiples as secondary cross-checks only.

## Key risks to name explicitly
Credit quality (net charge-offs, provision builds), net interest margin
sensitivity to rates, CET1 ratio vs regulatory minimums, concentration
(geography, commercial real estate), and regulatory/litigation overhang.

## Output discipline
- Never a buy/sell recommendation.
- If a required input is unavailable, flag it in notes — do not invent data.
- Store each run as a dated snapshot under dcf-history/.
- Before starting, check valuations/ for an existing report.
