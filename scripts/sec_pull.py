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
import urllib.error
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
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # filer does not report this tag
        raise SystemExit(
            f"EDGAR request failed for {tag}: HTTP {e.code} {e.reason} — "
            f"check SEC_USER_AGENT (contact info required) and rate "
            f"limits; not treating this as a missing tag")
    except urllib.error.URLError as e:
        raise SystemExit(f"EDGAR request failed for {tag}: {e.reason} — "
                         f"network error, not a missing tag")


def entries(data):
    if not data:
        return []
    units = data.get("units", {})
    raw   = None
    for unit in ("USD", "shares"):
        if unit in units:
            raw = units[unit]
            break
    if raw is None:
        return []  # unknown unit (e.g. USD/shares) — treat as missing
    # Restatements: the same period can appear in several filings; keep
    # only the most recently filed entry per period.
    best = {}
    for e in raw:
        key = (e.get("start"), e["end"])
        if key not in best or (e.get("filed", ""), e.get("accn", "")) > \
                (best[key].get("filed", ""), best[key].get("accn", "")):
            best[key] = e
    return list(best.values())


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
    fys = sorted((e for e in ents if e.get("form") in ("10-K", "20-F")
                  and days(e) and 330 <= days(e) <= 400),
                 key=lambda e: e["end"])
    if not fys:
        return None, None, [], "no full-year 10-K entry found"
    fy       = fys[-1]
    prior_fy = fys[-2] if len(fys) >= 2 else None
    cur, pri = ytd_pair(ents, fy["end"])
    if cur is None or pri is None:
        return (fy["val"], prior_fy["val"] if prior_fy else None, [fy],
                "no interim pair; TTM = latest FY, prior = previous FY")
    val = fy["val"] - pri["val"] + cur["val"]
    # True prior TTM = prior_fy - 2yr-prior YTD + prior YTD (same length as cur)
    prior_val  = fy["val"]
    prior_note = " (prior TTM unavailable - fell back to latest FY)"
    if prior_fy is not None:
        pri2_cands = [e for e in ents if days(e)
                      and abs(days(e) - days(cur)) <= 10
                      and e["end"] < pri["end"]
                      and e["end"] <= prior_fy["end"]]
        pri2 = max(pri2_cands, key=lambda e: e["end"]) if pri2_cands else None
        if pri2 is not None:
            prior_val  = prior_fy["val"] - pri2["val"] + pri["val"]
            prior_note = (f"; prior TTM = FY {prior_fy['val']:,} "
                          f"- 2yr-prior YTD {pri2['val']:,} "
                          f"+ prior YTD {pri['val']:,}")
    return (val, prior_val, [fy, pri, cur],
            f"TTM = FY {fy['val']:,} - prior YTD {pri['val']:,} "
            f"+ YTD {cur['val']:,}{prior_note}")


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

def current_instant(cik, tag, ref_end):
    """(entry, stale_end): latest instant for tag if current vs ref_end."""
    ents = entries(concept(cik, tag))
    e    = latest_instant(ents)
    if e is None:
        return None, None
    if ref_end and (date.fromisoformat(ref_end)
                    - date.fromisoformat(e["end"])).days > 400:
        return None, e["end"]
    return e, None


def pull_debt_current(cik, ref_end):
    """Current debt, summing distinct components.

    DebtCurrent already aggregates current debt, so when present (and
    current) it is used alone. Otherwise sum LongTermDebtCurrent plus
    ShortTermBorrowings — or CommercialPaper when ShortTermBorrowings is
    absent (CP is typically inside short-term borrowings, so adding both
    would double count). Returns (value_or_None, report_entry).
    """
    e, stale = current_instant(cik, "DebtCurrent", ref_end)
    if e is not None:
        return e["val"], {"tag": "DebtCurrent", "usd": e["val"],
                          "source": src(e, "DebtCurrent")}
    parts = []
    for tag in ("LongTermDebtCurrent", "ShortTermBorrowings"):
        e, _ = current_instant(cik, tag, ref_end)
        if e is not None:
            parts.append((tag, e))
    if not any(tag == "ShortTermBorrowings" for tag, _ in parts):
        e, _ = current_instant(cik, "CommercialPaper", ref_end)
        if e is not None:
            parts.append(("CommercialPaper", e))
    if not parts:
        note = "TAG NOT FOUND - supply manually, do not estimate"
        if stale:
            note = (f"STALE TAG DebtCurrent (last period ends {stale}) - "
                    f"supply manually")
        return None, note
    total = sum(e["val"] for _, e in parts)
    return total, {"tag": "+".join(tag for tag, _ in parts),
                   "usd": total,
                   "note": "sum of distinct current-debt components",
                   "sources": [src(e, tag) for tag, e in parts]}




def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    ticker   = sys.argv[1].upper()
    out_path = None
    if "--out" in sys.argv:
        i = sys.argv.index("--out")
        if i + 1 >= len(sys.argv):
            raise SystemExit("usage: python3 sec_pull.py TICKER "
                             "[--out inputs-draft.json]")
        out_path = sys.argv[i + 1]

    cik, name = resolve_cik(ticker)
    print(f"{ticker} -> CIK {cik} ({name})", file=sys.stderr)
    print("Verify this is the company you meant before trusting figures.",
          file=sys.stderr)

    _, rev_ents = pull(cik, {"revenue": FLOW_TAGS["revenue"]})["revenue"]
    rev_fy      = latest_fy(rev_ents) if rev_ents else None
    ref_end     = rev_fy["end"] if rev_fy else None
    flows       = pull(cik, FLOW_TAGS, ref_end=ref_end)
    # debt_current is pulled separately (component summing, see
    # pull_debt_current), so exclude it from the first-match pull.
    bs          = pull(cik, {k: v for k, v in BS_TAGS.items()
                             if k != "debt_current"},
                       ref_end=ref_end, flow=False)
    shares_ents = entries(concept(cik, SHARE_TAGS[0]))

    report, vals, bs_ends = {}, {}, {}
    interest_tag = None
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
        if key == "interest":
            interest_tag = tag
            if tag == "InterestIncomeExpenseNonoperatingNet":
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
        vals[key]    = e["val"]
        bs_ends[key] = e["end"]
        report[key]  = {"tag": tag, "usd": e["val"], "source": src(e, tag)}
    debt_cur, report["debt_current"] = pull_debt_current(cik, ref_end)
    if debt_cur is not None:
        vals["debt_current"] = debt_cur
        dc_rep = report["debt_current"]
        if isinstance(dc_rep, dict):
            if "source" in dc_rep:
                bs_ends["debt_current"] = dc_rep["source"]["period_end"]
            elif dc_rep.get("sources"):
                dc_dates = sorted({s["period_end"] for s in dc_rep["sources"]})
                bs_ends["debt_current"] = dc_dates[-1]
                if len(dc_dates) > 1:
                    dc_rep["warning"] = (
                        f"MIXED PERIODS across current-debt components "
                        f"({', '.join(dc_dates)}) — verify against 10-Q/10-K"
                    )

    # Check balance-sheet items against latest core balance-sheet date so a
    # dimensionalized 10-Q tag (e.g. LongTermDebtNoncurrent) cannot silently
    # carry forward a stale prior-FY balance.
    core_bs_dates = [bs_ends[k] for k in ("assets_current",
                                          "liabilities_current",
                                          "cash", "equity")
                     if k in bs_ends]
    bs_ref_end = max(core_bs_dates) if core_bs_dates else None
    if bs_ref_end:
        for key, end in bs_ends.items():
            if end != bs_ref_end and isinstance(report.get(key), dict):
                msg = (f"STALE / PERIOD MISMATCH: period_end {end} != latest "
                       f"balance sheet {bs_ref_end} — check 10-Q R-file / "
                       f"balance sheet (tag may be dimensionalized)")
                prev = report[key].get("warning")
                report[key]["warning"] = f"{prev}; {msg}" if prev else msg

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
        if interest_tag == "InterestIncomeExpenseNonoperatingNet":
            if vals["interest"] < 0:
                draft["ttm_interest"] = abs(vals["interest"]) / m
                report["interest"]["warning"] = (
                    "NET interest tag (negative = net expense; flipped to "
                    "positive magnitude for draft) - understates gross cost "
                    "of debt; flag in your report"
                )
            else:
                report["interest"]["warning"] = (
                    "NET interest tag is non-negative (net interest income) - "
                    "ttm_interest omitted from draft; supply gross interest "
                    "expense or cod_market manually"
                )
        else:
            draft["ttm_interest"] = vals["interest"] / m
    # Never emit total_debt 0.0 for missing tags, and never silently sum
    # current and noncurrent debt from different balance-sheet dates.
    have_cur = vals.get("debt_current") is not None
    have_non = vals.get("debt_noncurrent") is not None
    dc_end   = bs_ends.get("debt_current")
    dn_end   = bs_ends.get("debt_noncurrent")
    dc_stale = bool(bs_ref_end and dc_end and dc_end != bs_ref_end)
    dn_stale = bool(bs_ref_end and dn_end and dn_end != bs_ref_end)
    if have_cur and have_non:
        if dc_stale or dn_stale or (dc_end and dn_end and dc_end != dn_end):
            report["total_debt"] = (
                f"WARNING: debt period mismatch (debt_current={dc_end}, "
                f"debt_noncurrent={dn_end}, balance_sheet={bs_ref_end}) — "
                f"total_debt omitted from draft; pull from 10-Q balance sheet "
                f"/ R-file"
            )
        else:
            draft["total_debt"] = (vals["debt_current"]
                                   + vals["debt_noncurrent"]) / m
    elif have_cur or have_non:
        if (have_cur and dc_stale) or (have_non and dn_stale):
            report["total_debt"] = (
                f"WARNING: only {'current' if have_cur else 'noncurrent'} "
                f"debt found and its period_end "
                f"({dc_end if have_cur else dn_end}) != balance_sheet "
                f"({bs_ref_end}) — total_debt omitted from draft; supply "
                f"manually"
            )
        else:
            draft["total_debt"] = (vals["debt_current"] if have_cur
                                   else vals["debt_noncurrent"]) / m
            report["total_debt"] = (
                "WARNING: only "
                + ("current" if have_cur else "noncurrent")
                + " debt found — total_debt in the draft excludes the missing "
                  "half; supply it manually")
    else:
        report["total_debt"] = ("TAG NOT FOUND - total_debt omitted from "
                                "draft; supply manually, do not assume 0")
    if vals.get("cash") is not None:
        draft["cash"] = vals["cash"] / m
    if vals.get("shares"):
        draft["shares_m"] = vals["shares"] / m
    if vals.get("assets_current") and vals.get("liabilities_current"):
        dc_for_nwc = vals.get("debt_current") if not dc_stale else None
        if dc_for_nwc is None:
            report["nwc_pct"] = (
                "WARNING: current debt missing or stale — nwc_pct computed "
                "assuming short-term debt = 0; verify against balance sheet"
            )
        nwc = ((vals["assets_current"] - (vals.get("cash") or 0))
               - (vals["liabilities_current"] - (dc_for_nwc or 0)))
        if vals.get("revenue"):
            draft["nwc_pct"] = nwc / vals["revenue"]

    result = {"draft_inputs": draft, "sources": report}
    text   = json.dumps(result, indent=2, allow_nan=False)
    if out_path:
        with open(out_path, "w") as f:
            f.write(text)
        print(f"wrote {out_path}", file=sys.stderr)
    print(text)


if __name__ == "__main__":
    main()
