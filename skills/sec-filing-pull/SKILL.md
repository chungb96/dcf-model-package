# SEC Filing Pull

## Resolve the filer and pull from the XBRL API

- Resolve the CIK through the SEC EDGAR company browse and verify the company name matches the ticker before pulling anything.

- Prefer the XBRL company concept API at `https://data.sec.gov/api/xbrl/companyconcept/CIK##########/us-gaap/<Tag>.json`, which returns lightweight JSON with per period values and form and filing metadata.

- Never open the full 10-K HTML or iXBRL in the browser, because multi megabyte filings can hang the renderer and the API is the reliable route.

- Pull the standard tag set for the last three fiscal years from 10-K filings plus the latest two 10-Q interim periods (3M/6M/9M year-to-date).

- Pull the flow tags `RevenueFromContractWithCustomerExcludingAssessedTax`, `OperatingIncomeLoss`, `DepreciationDepletionAndAmortization`, `PaymentsToAcquirePropertyPlantAndEquipment`, `IncomeTaxExpenseBenefit` and `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`. For interest, pull gross expense first: `InterestExpense`, then `InterestExpenseDebt`. Use `InterestIncomeExpenseNonoperatingNet` only when no gross tag exists, and flag it explicitly — net interest (often net income for cash-rich filers) understates the cost of debt.

- Pull the balance sheet tags `AssetsCurrent`, `CashAndCashEquivalentsAtCarryingValue`, `LiabilitiesCurrent`, `ShortTermBorrowings` and `LongTermDebtNoncurrent`.

- Pull shares preferring cover-page shares outstanding (`EntityCommonStockSharesOutstanding`, dei) plus the latest period's dilutive securities; fall back to the latest quarter's `WeightedAverageNumberOfDilutedSharesOutstanding`, not the full-year figure, which lags buybacks. State which basis was used.

## Handle missing and dimensional tags

- Use the contract revenue tag above when `us-gaap:Revenues` is stale or ended for a filer, as learned on TMUS on 2026-10-09.

- Use `ShortTermBorrowings` when `DebtCurrent` or `MarketableSecuritiesCurrent` do not exist, and note absent marketable securities lines.

- Use the net interest tag only when `InterestExpense` / `InterestExpenseDebt` ended years back, and flag the substitution in the output.

- Fall back to the 10-Q R file or balance sheet view when `LongTermDebtNoncurrent` is dimensionalized, such as on a related party axis, with no plain entries for the period.

- Say so explicitly when a tag is missing, and never estimate or interpolate a missing figure.

## Compute trailing twelve months and fall back in order

- Compute TTM as the latest full year minus the prior-year year-to-date interim period (3M, 6M, or 9M, matching the latest 10-Q) plus the current-year year-to-date interim period of the same length, and compute the prior TTM the same way.

- Show the TTM arithmetic in the output so the caller can check it.

- Fall back in this order when the API cannot serve a figure, first the EDGAR filing index, then the company investor relations page with earnings releases fastest for the latest quarter, then stockanalysis.com as a last resort aggregator flagged as such.

## Return the output contract

- Return every figure with its value, us-gaap tag, period, form, filing accession number and filed date.

- State all figures in USD millions unless noted, and state the unit when it differs.

- Include explicit tag not found notes where applicable, with no silent gaps and no estimates.

- Keep the pull read only and return data only, because the caller such as the stock valuation skill writes the financial data cache and runs the model.


## Websites

- [SEC EDGAR](https://www.sec.gov/edgar/browse/) for resolving the CIK and confirming the filer, the filing form and the filed date behind a figure. Carry the ticker and company name into the browser and verify them there before trusting a pulled figure.

## Alternatives for better results

- Prefer a fresh API pull over a stale financial data cache when earnings have been reported since the cache data date, because the cache figures no longer cover the latest period.

- Record the accession numbers with every pull even when the caller does not ask, because the financial data cache needs them to stay auditable.
