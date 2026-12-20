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

## Running it

Requirements: Python 3 (standard library only — nothing to install) and
internet access for SEC EDGAR and FRED. Clone the repo and work from its
root:

```bash
git clone https://github.com/chungb96/dcf-model-package.git
cd dcf-model-package
```

### With an LLM agent (preferred)

> **Warning:** the agent workflow is the preferred method. The manual
> script below pulls what EDGAR tags cleanly, but filers stop tagging
> lines, dimensionalize others, or report unclassified balance sheets —
> the script flags those gaps rather than guessing, and a human has to
> fill them from the filings. An agent following the skills handles the
> fallbacks, cross-checks, and judgment calls (gated margins, share-count
> triangulation, screen construction) that the manual path leaves to you.
> Expect gaps and a rougher result without one.


This package is designed to be run by an LLM agent with shell and web
access (Claude Code, Codex, Muse, or similar). The two files in `skills/`
are the playbooks: `stock-valuation` is the end-to-end workflow and
`sec-filing-pull` is the data-extraction procedure it calls. Point your
agent at the repo and ask, for example:

> Read skills/stock-valuation/SKILL.md and skills/sec-filing-pull/SKILL.md,
> then run a valuation on AAPL following them exactly: pull inputs from SEC
> EDGAR (never from memory), use the methodology in methodology/, run the
> scripts in scripts/, and write the report with bear/base/bull, the
> reverse-DCF screen verdict, and the load-bearing assumption named up
> front. Mechanical output only, no recommendation.

The agent should resolve the ticker to a CIK, pull each line item from
EDGAR's XBRL API with its accession number, build the input JSON, run the
matching script, and save inputs/outputs so the run is reproducible. If
your agent supports skills natively, install the two `skills/` folders as
skills and just ask for a valuation by ticker.

### Manually, from the command line

Every script takes one JSON input file and prints a JSON result. Run them
from the `scripts/` folder (they import each other):

Pull the filing inputs first with the EDGAR script (SEC fair-access rules
require a User-Agent with contact info):

```bash
cd scripts
export SEC_USER_AGENT="Your Name you@example.com"
python3 sec_pull.py AAPL --out aapl-draft.json
```

`sec_pull.py` resolves the ticker to a CIK, pulls the standard us-gaap
tags from EDGAR's XBRL API, computes TTM figures, and emits a draft input
JSON with a sources report (tag, period, form, accession, filed date per
figure). Tags a filer stopped reporting are flagged STALE rather than
silently used, and missing tags are flagged, never estimated. Review the
draft, fill in price / beta / risk-free rate, then run the model:

```bash
python3 beta_peers.py peers.json          # peer-median unlevered beta
python3 dcf_standard.py inputs.json       # standard DCF + reverse DCF
python3 dcf_hypergrowth.py inputs.json    # two-stage hypergrowth variant
python3 dcf_bank.py inputs.json           # banks / insurers
python3 dcf_utility.py inputs.json        # regulated utilities
python3 dcf_scenarios.py scenarios.json   # bear/base/bull wrapper
```

A standard-model `inputs.json` (USD millions unless noted; full key list
and defaults are in the header of `dcf_standard.py`, and the governing
rules for each input are in `methodology/methodology.md`):

```json
{
  "ticker": "LEN",
  "price": 69.93,
  "shares_m": 235.493,
  "total_debt": 5856.1,
  "cash": 1287.3,
  "ttm_revenue": 30251.6,
  "ttm_revenue_prior": 34186.9,
  "ebit_margin": 0.0885,
  "tax_rate": 0.25,
  "da_pct": 0.0035,
  "capex_pct": 0.0044,
  "nwc_pct": 0.53,
  "ttm_interest": 244.5,
  "avg_total_debt": 5865.5,
  "cod_market": 0.058,
  "beta_u": 1.0375,
  "target_dv": 0.2623,
  "rf": 0.0484,
  "erp": 0.045,
  "invested_capital": 26145.0
}
```

The output JSON carries the fair value, margin of safety, WACC build,
terminal-value share, implied RONIC, and the reverse-DCF screen verdict
(`screen.verdict`, with the bound direction when there is no solution).
`dcf_scenarios.py` takes a spec with bear/base/bull input overrides and
returns the three values plus the 25/50/25 probability-weighted value.
Inputs are the hard part, not the arithmetic: `sec_pull.py` implements
`skills/sec-filing-pull/SKILL.md`; never take filing figures from memory.

## Example

`example/` holds a complete worked case (Lennar, Dec 16, 2026):
- `len.md` — the financial-data cache: every input with its source filing.
- `len-report-2026-12-16.md` — the finished report those inputs produced.

## Notes

- This package is the machine, not a portfolio: it contains no holdings,
  fair-value lists, or account information.
- The methodology file is self-contained for running the model.
