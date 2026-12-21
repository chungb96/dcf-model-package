# Stock Valuation

## Gather filing inputs and existing work

- Read `methodology/valuation-instructions.md` first on every investing turn, and treat this package's `methodology/` folder as the system of record for valuations.

- Check the filing data cache at `financial-data/<ticker>.md` and verify its freshness against the next earnings date it lists, because earnings reported since its data date make the cache stale.

- Pull fresh 10-K and 10-Q figures through the sec_filing_pull skill when the cache is missing or stale, and never take filing inputs from memory or training data.

- Write or refresh the financial data file after a pull, with the data date, the source filings and their accession and filed dates, the figures, and the next earnings date.

- Check `valuations/` for an existing report before running anything, and refresh a recent report with the new price, risk free rate and filings instead of rebuilding it.

## Verify the share count before per-share math

- Check for a stock split before using any share count, by reading the subsequent events note in the latest filing and any 8-K filed after that filing period ended.

- Use the pro forma split adjusted share count stated in the subsequent events note when a split took effect after the period end, and never divide a split adjusted price by a pre-split share count.

- Triangulate the share count before running the model by multiplying the current price by the diluted share count and comparing the result with an independent market cap figure from a quote source.

- Stop and reconcile the share count when the triangulated market cap and the independent market cap differ materially, and treat the independent figure as a tell to investigate rather than noise to dismiss.

- State the share count source in the report, covering the form, the period, the split check result and the triangulated market cap.

- Sanity check the reverse DCF inputs against that market cap, and recheck the share count when a figure such as starting free cash flow looks implausible as a share of the whole company value.

## Categorize and run the model

- Categorize the company into exactly one methodology from `methodology/valuation-instructions.md`, and let the hub methodology files win when they disagree with this skill.

- Run `scripts/dcf_bank.py` with the bank methodology for a bank, insurer, lender, broker or asset manager, and treat fintech lenders as banks for this choice.

- Run `scripts/dcf_utility.py` with the utility methodology for a regulated electric, gas or water utility, and use the standard model for an unregulated power producer.

- Run `scripts/dcf_standard.py` with the standard methodology for everything else, and use the dominant segment with the call flagged for a conglomerate.

- Run the matching script with a JSON input file and save the inputs and outputs under `dcf-history/`, because the scripts implement the audited equations and hand rolled math drifts from them.

- Use `scripts/dcf_scenarios.py` for bear, base and bull runs, with the base inputs plus stated scenario overrides, instead of ad hoc separate runs.

### Methodology inputs (standard and hypergrowth models)

- Prefer the industry beta: run `scripts/beta_peers.py` with a peer set whose market debt and equity values come from filings and quotes, and pass the median unlevered beta as `beta_u`. Verify the `period_end` date of every peer's debt and share-count XBRL tags before unlevering — legacy/telecom filers frequently leave deprecated tags (`LongTermDebtNoncurrent`, `EntityCommonStockSharesOutstanding`) stale from prior years; fall back to `LongTermDebtAndCapitalLeaseObligations` or the latest 10-Q balance sheet and latest-quarter diluted WASO rather than feeding stale balances into `beta_peers.py`. Use the company regression beta only when no usable peer set exists, and state which source the run used.

- Set `target_dv` for the WACC weights when a target structure can be stated, and record its basis (current structure, peer median, or management policy) in the report.

- Build invested capital per methodology section 2.1 and pass it as `invested_capital`, then report the ROIC figures and the economic profit identity check gap, and reconcile the inputs before using the run if the gap exceeds 1 percent.

- Set RONIC explicitly per scenario: bear at WACC, base as a fade from current ROIC toward WACC, bull held near current ROIC. If a run flags the key value driver formula as inapplicable (non-positive terminal net investment), carry that flag into the report as a load bearing note rather than forcing a RONIC.

- Pass `cod_market` (yield to maturity or rating spread) when debt is material, at least 10 percent of market cap plus debt. When fetching multiple FRED CSV series (such as `DGS10` for the risk-free rate and corporate bond yield series like `BAMLC0A4CBBBEY` for `cod_market`), fetch them sequentially with a descriptive `User-Agent` (and a brief retry delay on 403) because concurrent requests to `fred.stlouisfed.org/graph/fredgraph.csv` can trigger Akamai rate-limit blocks.

- For the hypergrowth model, supply `nopat_terminal` and `ronic` together to use the key value driver terminal value; otherwise it keeps the Gordon form and reports the implied RONIC when `nopat_terminal` is given.

- For spectrum-intensive telecoms, explicitly flag periodic spectrum license purchases excluded from PP&E capex (and test a spectrum-inclusive `capex_pct` in the bear case, since `D&A > capex` can otherwise produce negative terminal net investment), and check the Fair Value of Debt footnote when long-dated fixed-rate debt trades materially below book value.

### When the standard model breaks on a hypergrowth name

- Switch to `scripts/dcf_hypergrowth.py` when the standard model structurally underprices a name, such as sustained free cash flow growth far above its year one cap, a high beta pushed into the WACC ceiling, or a reverse DCF with no solution.

- State each normalization choice exactly in a hypergrowth report, with what was added back or split and the arithmetic behind it, and never present normalized output without the normalization.

- Scale the stage one growth path for bear, base and bull, such as 0.7 times, 1.0 times and 1.25 times, state the scale used, vary beta within guardrails, and mark the report as a hypergrowth model report.

## Report the result

- Write the report into `valuations/` and reference the financial data file instead of restating every input.

- Report bear, base and bull scenarios together and never present a single point estimate alone.

- Treat the base case as the mechanical methodology run with default inputs, the anchor rather than a most likely judgment call.

- Build the bear and bull cases by rerunning the same model with plausible pessimistic and optimistic values on the load bearing inputs, typically WACC, the revenue growth path and the EBIT margin. Terminal growth stays at the 2.5% methodology default unless a secular-decline stress is explicitly stated, in which case pass the `tg` override and flag it.

- State the assumptions behind each scenario, covering WACC, terminal growth, revenue growth and margin plus anything else changed, and give fair value, upside and margin of safety per scenario.

- Add the reverse DCF, the market implied five year growth rate at the current price, and set it against the base case and the company history.

- Report the diagnostics with the scenarios: the implied RONIC of the terminal value, the continuing value share of enterprise value (with the caveat stated when it exceeds 75 percent), the probability weighted fair value with its weights (default bear 25, base 50, bull 25), and the methodology version.

- Name the load bearing assumptions up front, covering valuation inputs, methodology choices, guardrail hits such as a WACC floor, and data approximations, and never bury an important assumption. Flag explicitly when the business model is changing (asset-light shift, mix change, pricing-model change), since the flat gated margin cannot express it.

- Give the current price with its date and verify the risk free rate as the latest 10 year Treasury close.

- Keep the report mechanical and free of recommendation language, and phrase thesis risks as worth a thesis review.

## Re-underwrite a holding at fair value

- Run this section when the user asks whether to hold or sell a holding, or when a holding reaches the fair value the user has stated for it.

- State whose fair value is in play before the test, the user stated value or the model base case, and never mix the two in one conclusion.

- Refresh the fair value on the latest filings before judging the current price, following the valuation workflow above instead of reusing a stale value.

- Check the reverse DCF implied growth against the growth the company has actually delivered in recent years.

- Estimate forward expected return as EPS growth plus dividend yield minus likely multiple compression, and compare it with a stated hurdle (for example about 10 percent a year).

- Confirm the moat and capital allocation still look intact on the latest filings and results.

- Treat implied growth the business cannot realistically deliver, an expected return below the hurdle, a thesis break, or a clearly better opportunity as the sell signals in this framework.

- Keep cost basis out of the forward decision, and note that in a Roth IRA there is no tax friction, so the tax argument for holding a winner forever does not apply there.

- Present the test results and leave the hold or sell call to the user, unless the user explicitly invites a suggestion on a stated premise, in which case give the read in this framework with the honest counterweight.


## Websites

- [SEC EDGAR](https://www.sec.gov/edgar/browse/) for confirming the filer, the filing form and the filed date behind a figure. Carry the ticker and company name into the browser and verify them there before trusting a pulled figure.

## Alternatives for better results

- Surface an existing report first with its date and caveats when one exists, and let the user choose the refresh, because a stated existing result beats a silent rerun.

- State the model routing assumptions before a long run, covering the methodology chosen, any hypergrowth switch and any normalization, so a wrong route is caught before the work lands.
