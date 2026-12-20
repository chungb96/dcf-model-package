# DCF Model Package

Everything needed to run the valuation workflow end to end: how the data is
pulled, the methodology that governs the assumptions, and the Python scripts
that do the calculation. Mechanical output only — bear/base/bull fair values
plus a reverse DCF, never a buy/sell recommendation.

## How it fits together

1. **Get the data** — `skills/sec-filing-pull/SKILL.md`
   Inputs come from SEC EDGAR's XBRL API (`data.sec.gov`), not from opening
   10-K documents and not from memory. Resolve the ticker to a CIK, verify
   the company name, then pull each financial line item by its us-gaap tag
   (revenue, EBIT, D&A, capex, interest, tax, balance-sheet items, diluted
   shares). Every figure carries its form, accession number, and filed date.
   TTM = full year − prior-year half + current-year half. Missing tags are
   flagged, never estimated; fallbacks are the EDGAR filing index, then the
   company IR page, then an aggregator (flagged as such).

2. **Apply the methodology** — `methodology/`
   - `methodology.md` — standard DCF + reverse DCF, v1.6.1 (effective
     2026-12-16): gated-TTM margins, 6% WACC floor, 4.5% equity risk
     premium, FRED DGS10 risk-free rate, 2.5% terminal growth, 25/50/25
     bear/base/bull weights.
   - `bank-methodology.md` — banks/insurers (dividend discount instead of
     FCFF).
   - `utility-methodology.md` — regulated utilities.
   - `valuation-instructions.md` — report format and house rules.

3. **Run the calculation** — `scripts/` (Python 3, standard library only)
   - `dcf_standard.py` — core standard DCF engine.
   - `dcf_scenarios.py` — bear/base/bull scenario wrapper.
   - `dcf_bank.py`, `dcf_utility.py`, `dcf_hypergrowth.py` — sector variants.
   - `beta_peers.py` — peer-median unlevered beta, relevered to the target.
   Scripts import each other, so keep them in one folder and run from there.

4. **Orchestration** — `skills/stock-valuation/SKILL.md`
   The playbook that ties it together: which methodology routes where, input
   checks, the reverse-DCF "what the market is pricing" frame, and how the
   report is written (load-bearing assumption named up front, stated-
   assumptions table, mechanical output only).

## Example

`example/` holds a complete worked case (Lennar, Dec 16, 2026):
- `len.md` — the financial-data cache: every input with its source filing.
- `len-report-2026-12-16.md` — the finished report those inputs produced.

## Notes

- This package is the machine, not a portfolio: it contains no holdings,
  fair-value lists, or account information.
- The methodology file is self-contained for running the model.
