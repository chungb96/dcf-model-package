# Lennar (LEN) — DCF Valuation
Valuation date: **2026-12-16** (price as of Wed Dec 16, 2026 close; Q4 FY2026 reported after the close that day, stock −9% after hours to ~$63 — not used, methodology takes the latest close). Methodology: `methodology/methodology.md` **v1.6** — standard DCF (5-yr unlevered FCFF, KVD terminal value g = 2.5%, ERP 4.5%, WACC ∈ [6%, 15%], g1 ∈ [−5%, +15%], mid-year discounting). Inputs: `financial-data/len.md`; run snapshots: `dcf-history/len-2026-12-16-{inputs,output,peers,beta-output,scenarios-spec,scenarios}.*`.

**FY2026 10-K not yet filed** (EDGAR checked Dec 16, 2026). FY2026 figures are from the Dec 16, 2026 8-K Exhibit 99.1 release (accession 0001628280-26-079770, unaudited) plus the Q3 FY2026 10-Q where the release is silent — every such gap is flagged below.

**One-line interpretation:** Under v1.6's mechanical inputs — 9.38% WACC (peer-median beta 1.41 relevered), revenue fading from the clamped −5% to +2.5%, and an 8.85% EBIT margin (3-yr average, gated-TTM rule) — Lennar supports ≈ **$72.52/share** base case, **$86.85 probability-weighted**, against the **$69.93** close. The reverse DCF has **no solution**: FY2026 component FCFF is **−$1,462M** (trough earnings consumed by a $2,270M working-capital build), so the screen **FAILs (no solution)** on a broken base, with the history anchor voided. *Mechanical model output, not a buy/sell recommendation.*

## Load-bearing assumptions (read first)

1. **Margin recovery is still the whole debate, but the anchor moved down.** Base margin is the 3-yr average **8.85%** (FY2024 14.63% / FY2025 8.23% / FY2026 3.69%; pretax basis) because the TTM margin (3.69%) fails the v1.6 persistence gate. The Oct 13 run averaged FY2023–2025 and got 12.69%. Hold the FY2026 trough margin flat (bear case) and fair value collapses to **$16.59**; even ex-items (adding back $263M impairments, $128M tech-investment mark-to-market losses, $39M FS one-times → 5.11% margin) the bear is **$28.97**. Worth a thesis review.
2. **Beta source changed and it matters as much as the margin.** Peer-median unlevered beta (DHI/PHM/NVR/TOL/KBH) is 1.0375, relevered to **1.4064** — corroborated by published betas (Finnhub 1.34–1.41). The Oct run's in-house 0.7405, measured while LEN decoupled from the index (corr 0.33), is superseded. WACC 7.19% → **9.38%**.
3. **Constructed NWC proxy = 53.00% of revenue** (3-yr avg; FY2026 alone 59.45%). Lennar's balance sheet is unclassified, so operating NWC = (receivables + inventories + deposits & pre-acquisition costs − accounts payable − liabilities related to consolidated inventory not owned), Homebuilding captions, deposits **in** ($7.32B). With revenue falling, the model mechanically releases ~$0.8B of working capital in year 1 — but Lennar *added* $2,270M of proxy NWC in FY2026 while revenue fell 11.5%. If land-option spending continues, realized FCFF will trail the projection.
4. **Release-only inputs (10-K pending).** FY2026 D&A and capex are not in the release, so da_pct/capex_pct are the FY2023–2025 3-yr averages (0.35% / 0.44%). Cash is Homebuilding cash only ($1,287.3M; consolidated not disclosed — non-HB cash was ~$315M at Nov 2025, ~$1.34/share if similar, so the bridge is conservative). Financial Services debt is the Aug 31, 2026 figure ($1,584.4M; Nov-2026 split not in the release). FCFF₀'s D&A/capex legs are ratio-implied. All flagged in the inputs snapshot; refresh when the 10-K lands (expected late Jan 2027).
5. **Guardrail binds once.** Raw FY2026 revenue growth is −11.51%; g1 clamps to the **−5% floor**. WACC 9.38% is well inside [6%, 15%] — no floor effect this run (the Oct bull case was floored at 7%).
6. **Capitalized interest.** "EBIT" is earnings before income taxes. Homebuilding interest is capitalized into inventory ($244.5M incurred in FY2026, mostly capitalized), so unlevered EBIT is understated by roughly the relieved-capitalized-interest flow (~0.7pp of margin); the model is conservative here. Symmetrically, pretax income is after Financial Services interest expense, which sits in FS costs.
7. **RONIC / terminal value.** Base RONIC 8.53% is the script default (halfway fade from script-computed current ROIC 7.68% — which uses base-margin NOPAT; actual FY2026 ROIC on delivered NOPAT is **3.20%**) toward WACC. Gordon-implied RONIC is 11.95%. Continuing value is **61.2% of EV** — below the 75% flag, but still terminal-driven. Legacy-mode dual report (Gordon TV, no mid-year, v1.4 mechanics on today's inputs): **$74.87**.

## Inputs

| Input | Value | Source / note |
|---|---|---|
| Close (Wed 2026-12-16) | **$69.93** | Yahoo Finance official close (pre-earnings; −9% after hours) |
| Risk-free rate | **4.84%** | FRED DGS10, Mon Dec 15, 2026 (latest published) |
| Beta | **1.4064** | Peer-median unlevered 1.0375 (DHI 1.1021, PHM 1.0375, NVR 0.8542, TOL 1.0604, KBH 0.8945; 60 monthly obs vs SPY, `beta_peers.py`), relevered at D/E 0.356. Published: 1.34–1.41 |
| ERP | 4.5% | Methodology |
| Cost of equity | **11.17%** | 4.84% + 1.4064 × 4.5% |
| Cost of debt (pre-tax) | **5.80% market** | Oct 2026 new issues: 5.700% due 2029 + 5.950% due 2032, both ~par (release). Debt material (26.2% of cap+debt) → market CoD per v1.5 P9; incurred/avg-debt proxy would be 4.17% |
| WACC | **9.38%** | 73.77% equity / 26.23% debt (target = current structure); no clamp |
| TTM revenue | **$30,251.6M** | FY2026 (year ended Nov 30, 2026), 8-K Ex. 99.1 |
| Revenue growth (g1) | **−11.51% raw → −5.00% clamped** | vs FY2025 $34,186.9M |
| EBIT margin (base) | **8.85%** | 3-yr avg FY2024–2026 (14.63% / 8.23% / 3.69%); TTM 3.69% fails persistence gate |
| Tax rate | **25.0%** | Marginal rate per methodology (FY2026 effective 24.5%) |
| D&A / revenue | **0.35%** | FY2023–2025 3-yr avg (FY2026 pending 10-K) |
| Capex / revenue | **0.44%** | FY2023–2025 3-yr avg (FY2026 pending 10-K) |
| NWC / revenue | **53.00%** | Constructed proxy, 3-yr avg: 53.59% / 45.97% / 59.45% — see assumption 3 |
| Total debt | **$5,856.1M** | HB senior notes & other debts payable Nov 30, 2026 $4,271.6M (release) + FS debt Aug 31, 2026 $1,584.4M (Q3 10-Q; mixed dates flagged) |
| Cash | **$1,287.3M** | Homebuilding cash Nov 30, 2026 (release; consolidated not disclosed — conservative) |
| Net debt | **$4,568.8M** | |
| Diluted shares | **235.493M** | Q4 FY2026 diluted WASO (release; FY2026 239.616M). Split check: no split in any filing after Aug 31, 2026; trend smooth, declining on buybacks (10M shares repurchased in FY2026). Triangulation: $69.93 × 235.493M = $16,468M vs independent market cap $16.64B (stockanalysis.com, 237.9M basic shares) — 1.0% gap, reconciled |
| FCFF₀ (FY2026, §3 component) | **−$1,462.2M** | NOPAT $836.6M + ratio-implied D&A $104.9M − ratio-implied capex $133.8M − ΔNWC $2,269.9M. OCF-basis cross-check unavailable until 10-K (9M FY2026 OCF was −$822.2M) |
| Invested capital | **$26,145.0M** | Financing side: equity $21,576.2M + debt $5,856.1M − HB cash $1,287.3M (leases excluded — not in release). EP identity check gap ~0% |

## Scenarios

| Scenario | Changed assumptions | WACC | Fair value | Upside | Margin of safety |
|---|---|---:|---:|---:|---:|
| **Bear** | Beta 1.9064 (beta_u 1.4064); EBIT margin **3.69%** (FY2026 trough, held flat); RONIC 11.04% (= bear WACC); revenue prior +5% (inert — g1 at floor) | 11.04% | **$16.59** | −76.3% | −321.6% |
| **Base** | Mechanical methodology run (above) | 9.38% | **$72.52** | +3.7% | +3.6% |
| **Bull** | Beta 0.9064 (beta_u 0.6686); EBIT margin **14.63%** (FY2024 level); RONIC 11.95% (Gordon-implied); revenue prior −5% (inert) | 7.72% | **$185.78** | +165.7% | +62.4% |

**Probability-weighted (25/50/25): $86.85** (+24.2% vs price). The spread is almost entirely the margin dial: trough margin held flat supports ~$17–29; 3-yr-average margin supports ~$73; FY2024 margin supports ~$186. These are not three independent views.

## Base-case projection

| Year | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| Revenue growth | −5.00% | −3.13% | −1.25% | +0.63% | +2.50% |
| Revenue ($M) | 28,739 | 27,841 | 27,493 | 27,665 | 28,357 |
| FCFF ($M) | 2,682 | 2,297 | 1,983 | 1,719 | 1,488 |

Terminal value $19,820M; PV of terminal value = 61.2% of EV ($21,646M). ROIC (model) 7.30% year 1 → 7.56% year 5, below the 9.38% WACC throughout — on base-case margins the model has Lennar earning under its cost of capital for the whole explicit period; the value above net debt comes from the terminal fade, not from near-term economic profit. Worth a thesis review.

## Reverse DCF

- **No solution in [−10%, +40%] — FAIL (no solution), history anchor voided.** FCFF₀ is **−$1,462M**: FY2026 NOPAT of $837M was consumed by a $2,270M proxy-NWC build (deposits +$939M, inventory +$1,100M) as Lennar kept controlling land through the downturn. Growing a negative base cannot reach a $69.93 equity value at any admissible rate. The base-case FCFF CAGR is likewise undefined (FCFF crosses zero).
- **History comparison void** per §3.1 distorted-anchor rule: component FCFF history is FY2024 $1,909M → FY2025 $5,336M (inflated by the non-cash Millrose spin-off transfer, Feb 2025) → FY2026 −$1,462M. That is an artifact series, not a delivery record; it neither passes nor fails the name.
- **Reading:** the screen cannot speak here — the base is broken by the trough, as it was in October (then FCFF₀ was +$34M, also no solution; the OCF-basis cross-check gave +3.2%/yr implied). The OCF cross-check is unavailable this run until the 10-K prints FY2026 operating cash flow. What the price embeds must be read off the scenario table instead: at $69.93 the market sits essentially on the base case (8.85% margin recovery, peer beta) and far above the trough-margin bear.

## What changed vs the Oct 13 v1.4 run

| | Oct 13 (v1.4) | Dec 16 (v1.6) |
|---|---|---|
| Price | $74.65 (Oct 12 close) | $69.93 (Dec 16 close, pre-earnings) |
| Base fair value | $193.02 | **$72.52** |
| Weighted fair value | n/a (scenarios $79.27 / $193.02 / $247.56) | **$86.85** (bear $16.59 / base $72.52 / bull $185.78) |
| WACC | 7.19% (beta 0.7405 in-house, CoD 4.10% proxy, Rf 5.22%) | 9.38% (beta 1.4064 peer-median, CoD 5.80% market, Rf 4.84%) |
| EBIT margin (base) | 12.69% (FY2023–2025 avg) | 8.85% (FY2024–2026 avg, gated-TTM) |
| Revenue base | TTM thru Aug 2026 $31,973M | FY2026 $30,252M |
| NWC / revenue | 49.81% | 53.00% |
| Reverse DCF | No solution (§3 base $33.7M); +3.2%/yr OCF-basis | No solution (§3 base −$1,462M); OCF-basis pending 10-K |

**Attribution of the base-FV drop ($193.02 → $72.52):** v1.6 mechanics alone (mid-year + KVD) would have *raised* the Oct run to $200.50. The margin-window roll (12.69% → 8.85% as peak FY2023 exits and trough FY2026 enters) cuts it to ~$127. The peer beta (WACC 7.19% → ~9.4%) cuts it to ~$86. The rest — lower revenue base, higher NWC ratio, market CoD, partly offset by lower Rf — takes it to $72.52. So roughly: **the new filing (margin window + revenue base) and the beta-method change each account for about half the drop**; market inputs (Rf down 38bp) were a small offset, not a driver.

## Caveats

- **Q4 was worse than the model fade assumes near-term.** Q4 gross margin 12.2% (14.4% ex-impairments), deliveries −16%, orders −20%, backlog 13,363 homes; Q1 FY2027 guidance ~15,500 deliveries at ~11% gross margin and ~$350K ASP, FY2027 deliveries planned ~70,000 (vs 77,670 in FY2026). Year-1 model revenue (−5%) is shallower than guidance-implied home-sales revenue. Worth a thesis review.
- **The working-capital release is mechanical.** The model releases ~$0.8B in year 1; Lennar added $2.27B in FY2026 and controls 97% of 488,000 homesites via options — deposits keep absorbing cash while homesites are held longer. Realized FCFF will trail the projection if that continues.
- **Balance-sheet strength is not the question.** $21.6B equity vs $4.6B net debt, HB debt/total capital 16.6%, revolver undrawn. The market is pricing an earnings downturn, not distress. The bear case is an earnings-permanence anchor, not a solvency scenario.
- **Refresh triggers:** FY2026 10-K (expected late Jan 2027) for D&A, capex, OCF, consolidated cash, FS debt split; Q1 FY2027 results (estimated mid-Mar 2027, not company-confirmed).

*Not a recommendation. A mechanical DCF output for learning; at the Dec 16 close the price sits on the model's base case, and the entire disagreement space is whether EBIT margins recover toward the 8.85% three-year average, stay at the 3.69% trough, or return to FY2024's 14.63%.*
