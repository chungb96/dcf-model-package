#!/usr/bin/env python3
"""SEC EDGAR pull for the manual workflow — implements
skills/sec-filing-pull/SKILL.md.

Usage: python3 sec_pull.py TICKER [--out inputs-draft.json]

Resolves the ticker to a CIK, pulls the standard us-gaap tag set from
EDGAR's XBRL company-concept API, computes TTM figures
(full year - prior-year YTD + current-year YTD), and prints a draft
dcf_standard.py input JSON plus a sources report. Every figure carries
its tag, period, form, accession number and filed date. Missing tags are
flagged, never estimated. Review the draft before running the model:
price, beta, rf and scenario assumptions are yours to supply.

SEC fair-access rules require a descriptive User-Agent with contact
info. Set SEC_USER_AGENT="your-name your-email" in the environment.
"""
import json
import os
import sys
import urllib.request
from datetime import date

UA = os.environ.get("SEC_USER_AGENT",
                    "dcf-model-package sec_pull (set SEC_USER_AGENT)")

FLOW_TAGS = {
    "revenue":  ["RevenueFromContractWithCustomerExcludingAssessedTax",
                 "Revenues"],
    "ebit":     ["OperatingIncomeLoss"],
    "da":       ["DepreciationDepletionAndAmortization",
                 "DepreciationAmortizationAndAccretionNet", "Depreciation"],
    "capex":    ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "interest": ["InterestExpense", "InterestExpenseDebt",
                 "InterestIncomeExpenseNonoperatingNet"],
    "pretax":   ["IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
                 "ExtraordinaryItemsNoncontrollingInterest"],
    "tax":      ["IncomeTaxExpenseBenefit"],
}

BS_TAGS = {
    "assets_current":      ["AssetsCurrent"],
    "cash":                ["CashAndCashEquivalentsAtCarryingValue"],
    "liabilities_current": ["LiabilitiesCurrent"],
    "debt_current":        ["DebtCurrent", "LongTermDebtCurrent",
                            "ShortTermBorrowings", "CommercialPaper"],
    "debt_noncurrent":     ["LongTermDebtNoncurrent"],
    "equity":              ["StockholdersEquity"],
}
SHARE_TAGS = ["WeightedAverageNumberOfDilutedSharesOutstanding"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def resolve_cik(ticker):
    data = get("https://www.sec.gov/files/company_tickers.json")
    for row in data.values():
        if row["ticker"].upper() == ticker.upper():
            return row["cik_str"], row["title"]
    raise SystemExit(f"ticker {ticker} not found in EDGAR company list")


def concept(cik, tag, taxonomy="us-gaap"):
    url = (f"https://data.sec.gov/api/xbrl/companyconcept/"
           f"CIK{cik:010d}/{taxonomy}/{tag}.json")
    try:
        return get(url)
    except Exception:
        return None


def entries(data):
    if not data:
        return []
    units = data.get("units", {})
    for unit in ("USD", "shares"):
        if unit in units:
            return units[unit]
    return next(iter(units.values()), [])


def days(e):
    if "start" not in e:
        return None
    return (date.fromisoformat(e["end"]) -
            date.fromisoformat(e["start"])).days


def latest_fy(ents):
    fy = [e for e in ents if e.get("form") in ("10-K", "20-F")
          and days(e) and 330 <= days(e) <= 400]
    return max(fy, key=lambda e: e["end"]) if fy else None


def ytd_pair(ents, fy_end):
    """Latest interim YTD after fy_end, and the same-length prior-year YTD."""
    interims = [e for e in ents if e.get("form") in ("10-Q", "6-K")
                and days(e) and 60 <= days(e) <= 300
                and e["end"] > fy_end]
    if not interims:
        return None, None
    cur   = max(interims, key=lambda e: (e["end"], days(e)))
    prior = [e for e in ents if days(e) and abs(days(e) - days(cur)) <= 10
             and e["end"] < cur["end"] and e["end"] <= fy_end]
    pri = max(prior, key=lambda e: e["end"]) if prior else None
    return cur, pri


def ttm(ents):
    """Return (ttm_value, prior_ttm_value, source_entries, note)."""
    fy = latest_fy(ents)
    if fy is None:
        return None, None, [], "no full-year 10-K entry found"
    cur, pri = ytd_pair(ents, fy["end"])
    if cur is None or pri is None:
        fys = sorted((e for e in ents if e.get("form") in ("10-K", "20-F")
                      and days(e) and 330 <= days(e) <= 400),
                     key=lambda e: e["end"])
        prior_fy = fys[-2]["val"] if len(fys) >= 2 else None
        return (fy["val"], prior_fy, [fy],
                "no interim pair; TTM = latest FY, prior = previous FY")
    val = fy["val"] - pri["val"] + cur["val"]
    return (val, fy["val"], [fy, pri, cur],
            f"TTM = FY {fy['val']:,} - prior YTD {pri['val']:,} "
            f"+ YTD {cur['val']:,}")


def latest_instant(ents):
    inst = [e for e in ents if "start" not in e]
    return max(inst, key=lambda e: e["end"]) if inst else None


def pull(cik, tag_map, ref_end=None, flow=True):
    """First tag with usable entries. A tag whose latest full year (flow)
    or latest instant (balance sheet) ends more than ~13 months before
    ref_end is stale - the filer stopped tagging it - so fall through to
    the next tag, and flag it if none is current."""
    out = {}
    for key, tags in tag_map.items():
        stale = None
        for tag in tags:
            ents = entries(concept(cik, tag))
            if not ents:
                continue
            if ref_end:
                anchor = latest_fy(ents) if flow else latest_instant(ents)
                if anchor is None or (date.fromisoformat(ref_end)
                                      - date.fromisoformat(anchor["end"])
                                      ).days > 400:
                    stale = (tag, anchor["end"] if anchor else None)
                    continue
            out[key] = (tag, ents)
            break
        else:
            out[key] = (("STALE:" + stale[0], stale[1]) if stale
                        else (None, []))
    return out


def src(e, tag):
    return {
        "tag":        tag,
        "period_end": e["end"],
        "form":       e.get("form"),
        "accession":  e.get("accn"),
        "filed":      e.get("filed"),
    }


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    ticker   = sys.argv[1].upper()
    out_path = None
    if "--out" in sys.argv:
        out_path = sys.argv[sys.argv.index("--out") + 1]

    cik, name = resolve_cik(ticker)
    print(f"{ticker} -> CIK {cik} ({name})", file=sys.stderr)
    print("Verify this is the company you meant before trusting figures.",
          file=sys.stderr)

    rev_tag, rev_ents = pull(cik, {"revenue": FLOW_TAGS["revenue"]})["revenue"]
    rev_fy      = latest_fy(rev_ents) if rev_ents else None
    ref_end     = rev_fy["end"] if rev_fy else None
    flows       = pull(cik, FLOW_TAGS, ref_end=ref_end)
    bs          = pull(cik, BS_TAGS, ref_end=ref_end, flow=False)
    shares_ents = entries(concept(cik, SHARE_TAGS[0]))

    report, vals = {}, {}
    for key, (tag, ents) in flows.items():
        if tag is None:
            report[key] = "TAG NOT FOUND - supply manually, do not estimate"
            continue
        if tag.startswith("STALE:"):
            report[key] = (f"STALE TAG {tag[6:]} (last FY ends {ents}) - "
                           "filer stopped tagging; supply manually")
            continue
        val, prior, srcs, note = ttm(ents)
        vals[key], vals[key + "_prior"] = val, prior
        report[key] = {"tag": tag, "ttm_usd": val, "note": note,
                       "sources": [src(e, tag) for e in srcs]}
        if key == "interest" and tag == "InterestIncomeExpenseNonoperatingNet":
            report[key]["warning"] = ("NET interest tag - understates cost "
                                      "of debt; flag in your report")
    for key, (tag, ents) in bs.items():
        if tag and tag.startswith("STALE:"):
            report[key] = (f"STALE TAG {tag[6:]} (last period ends {ents}) - "
                           "supply manually")
            continue
        e = latest_instant(ents)
        if e is None:
            report[key] = "TAG NOT FOUND - supply manually, do not estimate"
            continue
        vals[key]   = e["val"]
        report[key] = {"tag": tag, "usd": e["val"], "source": src(e, tag)}

    sh = None
    if shares_ents:
        fy = latest_fy(shares_ents)
        cur, _ = ytd_pair(shares_ents, fy["end"]) if fy else (None, None)
        sh = cur or fy
    if sh:
        vals["shares"]   = sh["val"]
        report["shares"] = {"tag": SHARE_TAGS[0], "shares": sh["val"],
                            "basis": "latest interim diluted WASO"
                            if sh.get("form") == "10-Q" else "FY diluted WASO",
                            "source": src(sh, SHARE_TAGS[0]),
                            "warning": "check for splits after period end; "
                                       "triangulate price x shares vs "
                                       "independent market cap"}
    else:
        report["shares"] = "TAG NOT FOUND - supply manually"

    m     = 1e6
    draft = {"ticker": ticker, "_review": "DRAFT - fill price, beta_u, rf; "
             "verify every figure against sources below"}
    if vals.get("revenue"):
        draft["ttm_revenue"] = vals["revenue"] / m
        if vals.get("revenue_prior"):
            draft["ttm_revenue_prior"] = vals["revenue_prior"] / m
        if vals.get("ebit") is not None:
            draft["ebit_margin"] = vals["ebit"] / vals["revenue"]
        for k, dk in (("da", "da_pct"), ("capex", "capex_pct")):
            if vals.get(k) is not None:
                draft[dk] = vals[k] / vals["revenue"]
    if vals.get("pretax") and vals.get("tax") is not None:
        draft["tax_rate"] = vals["tax"] / vals["pretax"]
    if vals.get("interest") is not None:
        draft["ttm_interest"] = vals["interest"] / m
    debt                = ((vals.get("debt_current") or 0)
                           + (vals.get("debt_noncurrent") or 0))
    draft["total_debt"] = debt / m
    if vals.get("cash") is not None:
        draft["cash"] = vals["cash"] / m
    if vals.get("shares"):
        draft["shares_m"] = vals["shares"] / m
    if vals.get("assets_current") and vals.get("liabilities_current"):
        nwc = (vals["assets_current"] - (vals.get("cash") or 0)
               - vals["liabilities_current"])
        if vals.get("revenue"):
            draft["nwc_pct"] = nwc / vals["revenue"]

    result = {"draft_inputs": draft, "sources": report}
    text   = json.dumps(result, indent=2)
    if out_path:
        with open(out_path, "w") as f:
            f.write(text)
        print(f"wrote {out_path}", file=sys.stderr)
    print(text)


if __name__ == "__main__":
    main()
