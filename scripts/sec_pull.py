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
    try:
        data = get("https://www.sec.gov/files/company_tickers.json")
    except urllib.error.HTTPError as e:
        raise SystemExit(
            f"EDGAR company list request failed: HTTP {e.code} {e.reason} — "
            f"set SEC_USER_AGENT=\"Your Name you@example.com\" (SEC requires "
            f"contact info in User-Agent)")
    except urllib.error.URLError as e:
        raise SystemExit(f"EDGAR company list request failed: {e.reason} — "
                         f"network error")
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


def instant_by_end(ents):
    """Map period_end -> val for instant (balance-sheet) entries."""
    return {e["end"]: e["val"] for e in ents if "start" not in e}


def annual_series(ents, n=3):
    """Latest n full-year 10-K/20-F entries as {period_end: val}."""
    fys = sorted((e for e in ents if e.get("form") in ("10-K", "20-F")
                  and days(e) and 330 <= days(e) <= 400),
                 key=lambda e: e["end"])
    return {e["end"]: e["val"] for e in fys[-n:]}


def latest_quarter_or_fy(ents):
    """Prefer the latest 3-month (70-110d) 10-Q/6-K entry after the latest FY;
    fall back to latest interim YTD, then latest FY."""
    fy = latest_fy(ents)
    if fy is not None:
        q3m = [e for e in ents if e.get("form") in ("10-Q", "6-K")
               and days(e) and 70 <= days(e) <= 110
               and e["end"] > fy["end"]]
        if q3m:
            return max(q3m, key=lambda e: e["end"])
        cur, _ = ytd_pair(ents, fy["end"])
        if cur is not None:
            return cur
        return fy
    q3m = [e for e in ents if e.get("form") in ("10-Q", "6-K")
           and days(e) and 70 <= days(e) <= 110]
    return max(q3m, key=lambda e: e["end"]) if q3m else None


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
    """(entry, stale_end, ents): latest instant for tag if current vs ref_end."""
    ents = entries(concept(cik, tag))
    e    = latest_instant(ents)
    if e is None:
        return None, None, []
    if ref_end and (date.fromisoformat(ref_end)
                    - date.fromisoformat(e["end"])).days > 400:
        return None, e["end"], ents
    return e, None, ents


def pull_debt_current(cik, ref_end):
    """Current debt, summing distinct components.

    DebtCurrent already aggregates current debt, so when present (and
    current) it is used alone. Otherwise sum LongTermDebtCurrent plus
    ShortTermBorrowings — or CommercialPaper when ShortTermBorrowings is
    absent (CP is typically inside short-term borrowings, so adding both
    would double count). Returns (value_or_None, report_entry, by_end_map).
    """
    e, stale, ents = current_instant(cik, "DebtCurrent", ref_end)
    if e is not None:
        return e["val"], {"tag": "DebtCurrent", "usd": e["val"],
                          "source": src(e, "DebtCurrent")}, instant_by_end(ents)
    parts = []
    for tag in ("LongTermDebtCurrent", "ShortTermBorrowings"):
        e, _, ents = current_instant(cik, tag, ref_end)
        if e is not None:
            parts.append((tag, e, instant_by_end(ents)))
    if not any(tag == "ShortTermBorrowings" for tag, _, _ in parts):
        e, _, ents = current_instant(cik, "CommercialPaper", ref_end)
        if e is not None:
            parts.append(("CommercialPaper", e, instant_by_end(ents)))
    if not parts:
        note = "TAG NOT FOUND - supply manually, do not estimate"
        if stale:
            note = (f"STALE TAG DebtCurrent (last period ends {stale}) - "
                    f"supply manually")
        return None, note, {}
    total = sum(e["val"] for _, e, _ in parts)
    all_dates = set().union(*(m.keys() for _, _, m in parts))
    by_end = {d: sum(m.get(d, 0) for _, _, m in parts) for d in all_dates}
    return total, {"tag": "+".join(tag for tag, _, _ in parts),
                   "usd": total,
                   "note": "sum of distinct current-debt components",
                   "sources": [src(e, tag) for tag, e, _ in parts]}, by_end




def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(__doc__)
        sys.exit(0)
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
    cover_ents  = entries(concept(cik, "EntityCommonStockSharesOutstanding",
                                  taxonomy="dei"))
    shares_ents = entries(concept(cik, SHARE_TAGS[0]))
    basic_ents  = entries(concept(cik, "WeightedAverageNumberOfSharesOutstandingBasic"))

    report, vals, bs_ends = {}, {}, {}
    flow_fys, bs_hist = {}, {}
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
        flow_fys[key] = annual_series(ents, 3)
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
        bs_hist[key] = instant_by_end(ents)
        report[key]  = {"tag": tag, "usd": e["val"], "source": src(e, tag)}
    debt_cur, report["debt_current"], dc_hist = pull_debt_current(cik, ref_end)
    if debt_cur is not None:
        vals["debt_current"] = debt_cur
        bs_hist["debt_current"] = dc_hist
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

    # Shares (P0.5): prefer current cover-page shares + latest-quarter dilutive
    # securities; fall back to latest 3M diluted WASO, then interim YTD / FY.
    dil_sh = latest_quarter_or_fy(shares_ents) if shares_ents else None
    cover  = latest_instant(cover_ents) if cover_ents else None
    cover_current = bool(
        cover and (
            not bs_ref_end
            or (date.fromisoformat(bs_ref_end)
                - date.fromisoformat(cover["end"])).days <= 90
        )
    )
    if cover_current:
        dilutive = 0
        dil_note = "dilutive securities unavailable"
        if dil_sh and basic_ents:
            bmatch = [e for e in basic_ents
                      if e.get("start") == dil_sh.get("start")
                      and e["end"] == dil_sh["end"]]
            if bmatch:
                dilutive = max(0, dil_sh["val"] - bmatch[0]["val"])
                dil_note = (f"plus {dilutive:,} dilutive securities "
                            f"({dil_sh.get('form')} ended {dil_sh['end']}, "
                            f"{days(dil_sh)}d)")
        total_sh = cover["val"] + dilutive
        vals["shares"] = total_sh
        report["shares"] = {
            "tag":                 "dei:EntityCommonStockSharesOutstanding",
            "shares":              total_sh,
            "cover_shares":        cover["val"],
            "dilutive_securities": dilutive,
            "basis":               f"cover-page shares ({dil_note})",
            "source":              src(cover, "dei:EntityCommonStockSharesOutstanding"),
            "warning":             "check for splits after period end; "
                                   "triangulate price x shares vs "
                                   "independent market cap",
        }
    elif dil_sh:
        dlen = days(dil_sh)
        if dil_sh.get("form") in ("10-Q", "6-K") and dlen and 70 <= dlen <= 110:
            basis = "latest 3M diluted WASO"
        elif dil_sh.get("form") in ("10-Q", "6-K"):
            basis = "latest interim YTD diluted WASO"
        else:
            basis = "FY diluted WASO"
        vals["shares"]   = dil_sh["val"]
        report["shares"] = {"tag": SHARE_TAGS[0], "shares": dil_sh["val"],
                            "basis": basis,
                            "source": src(dil_sh, SHARE_TAGS[0]),
                            "warning": "check for splits after period end; "
                                       "triangulate price x shares vs "
                                       "independent market cap"}
    else:
        report["shares"] = "TAG NOT FOUND - supply manually"

    m     = 1e6
    draft = {"ticker": ticker, "_review": "DRAFT - fill price, beta_u, rf; "
             "verify every figure against sources below"}
    rev_fys = flow_fys.get("revenue", {})
    if vals.get("revenue"):
        draft["ttm_revenue"] = vals["revenue"] / m
        if vals.get("revenue_prior"):
            draft["ttm_revenue_prior"] = vals["revenue_prior"] / m
        # EBIT margin (P0.6): gated-TTM rule (methodology §2.3)
        if vals.get("ebit") is not None:
            ttm_m = vals["ebit"] / vals["revenue"]
            eb_fys = flow_fys.get("ebit", {})
            yrs = sorted(d for d in rev_fys if d in eb_fys and rev_fys[d])
            if yrs:
                avg_3y = sum(eb_fys[d] / rev_fys[d] for d in yrs) / len(yrs)
                if ttm_m >= avg_3y:
                    draft["ebit_margin"] = ttm_m
                    gate = "TTM >= 3-yr avg (TTM passes persistence gate)"
                else:
                    draft["ebit_margin"] = avg_3y
                    gate = "TTM < 3-yr avg (3-yr avg governs)"
                report["ebit_margin"] = {
                    "basis":         gate,
                    "ttm_margin":    round(ttm_m, 4),
                    "avg_3y_margin": round(avg_3y, 4),
                    "years":         yrs,
                }
            else:
                draft["ebit_margin"] = ttm_m
        # D&A and Capex % of revenue (P0.6): 3-year annual averages (§2.1)
        for k, dk in (("da", "da_pct"), ("capex", "capex_pct")):
            if vals.get(k) is not None:
                k_fys = flow_fys.get(k, {})
                yrs   = sorted(d for d in rev_fys if d in k_fys and rev_fys[d])
                if yrs:
                    avg_pct = sum(k_fys[d] / rev_fys[d] for d in yrs) / len(yrs)
                    draft[dk] = avg_pct
                    report[dk] = {
                        "basis":      f"{len(yrs)}-yr annual average",
                        "avg_pct":    round(avg_pct, 4),
                        "ttm_pct":    round(vals[k] / vals["revenue"], 4),
                        "years":      yrs,
                    }
                else:
                    draft[dk] = vals[k] / vals["revenue"]
    # Marginal tax rate default (P0.6, methodology §2.1); report TTM effective
    ttm_eff_tax = (round(vals["tax"] / vals["pretax"], 4)
                   if vals.get("pretax") and vals.get("tax") is not None
                   else None)
    draft["tax_rate"] = 0.25
    report["tax_rate"] = {
        "value":                  0.25,
        "basis":                  "marginal US rate default (methodology §2.1)",
        "ttm_effective_tax_rate": ttm_eff_tax,
    }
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
    debt_complete_current = False
    if have_cur and have_non:
        if dc_stale or dn_stale or (dc_end and dn_end and dc_end != dn_end):
            report["total_debt"] = (
                f"WARNING: debt period mismatch (debt_current={dc_end}, "
                f"debt_noncurrent={dn_end}, balance_sheet={bs_ref_end}) — "
                f"total_debt omitted from draft; pull from 10-Q balance sheet "
                f"/ R-file"
            )
        else:
            draft["total_debt"]   = (vals["debt_current"]
                                     + vals["debt_noncurrent"]) / m
            debt_complete_current = True
    elif have_cur or have_non:
        side = "current" if have_cur else "noncurrent"
        end  = dc_end if have_cur else dn_end
        if (have_cur and dc_stale) or (have_non and dn_stale):
            report["total_debt"] = (
                f"WARNING: only {side} debt found and its period_end ({end}) "
                f"!= balance_sheet ({bs_ref_end}) — total_debt omitted from "
                f"draft; supply manually"
            )
        else:
            report["total_debt"] = (
                f"WARNING: only {side} debt found — total_debt omitted from "
                f"draft to avoid understating leverage; supply full "
                f"short-term + long-term debt manually"
            )
    else:
        report["total_debt"] = ("TAG NOT FOUND - total_debt omitted from "
                                "draft; supply manually, do not assume 0")
    if vals.get("cash") is not None:
        draft["cash"] = vals["cash"] / m
    if vals.get("shares"):
        draft["shares_m"] = vals["shares"] / m

    # avg_total_debt and invested_capital (P0.6) when debt is complete/current
    eq_ok   = bool(bs_ref_end and vals.get("equity") is not None
                   and bs_ends.get("equity") == bs_ref_end)
    cash_ok = bool(bs_ref_end and vals.get("cash") is not None
                   and bs_ends.get("cash") == bs_ref_end)
    if debt_complete_current and bs_ref_end:
        if eq_ok and cash_ok:
            ic = vals["equity"] + vals["debt_current"] + vals["debt_noncurrent"] - vals["cash"]
            draft["invested_capital"] = ic / m
            report["invested_capital"] = {
                "usd":        ic,
                "period_end": bs_ref_end,
                "basis":      "financing side: equity + total_debt - cash "
                              "(operating leases excluded per §2.1)",
            }
        # Prior-year same-quarter debt (~365 +/- 20 days before bs_ref_end)
        dc_m = bs_hist.get("debt_current", {})
        dn_m = bs_hist.get("debt_noncurrent", {})
        ref_dt = date.fromisoformat(bs_ref_end)
        prior_dates = [
            d for d in (set(dc_m) & set(dn_m))
            if 345 <= (ref_dt - date.fromisoformat(d)).days <= 385
        ]
        if prior_dates:
            p_end = max(prior_dates)
            p_debt = dc_m[p_end] + dn_m[p_end]
            c_debt = vals["debt_current"] + vals["debt_noncurrent"]
            draft["avg_total_debt"] = ((p_debt + c_debt) / 2) / m
            report["avg_total_debt"] = {
                "usd":         (p_debt + c_debt) / 2,
                "prior_end":   p_end,
                "current_end": bs_ref_end,
                "basis":       "average of prior-year and current-period total debt",
            }
    elif eq_ok and cash_ok:
        report["invested_capital"] = (
            f"WARNING: invested_capital omitted because total_debt is missing "
            f"— supply equity + total_debt - cash "
            f"(= {vals['equity'] / m:,.1f} + total_debt - "
            f"{vals['cash'] / m:,.1f} $M as of {bs_ref_end}) to enable "
            f"ROIC/KVD terminal value"
        )

    # Operating NWC / revenue (P0.1 + P0.6): 3-year annual average when
    # balance-sheet history covers the last 3 FYs, else latest quarter.
    ca_m = bs_hist.get("assets_current", {})
    cl_m = bs_hist.get("liabilities_current", {})
    cs_m = bs_hist.get("cash", {})
    dc_m = bs_hist.get("debt_current", {})

    def nwc_at(d):
        if d in ca_m and d in cl_m and d in cs_m and d in dc_m:
            return (ca_m[d] - cs_m[d]) - (cl_m[d] - dc_m[d])
        return None

    nwc_yrs = sorted(
        d for d in rev_fys
        if nwc_at(d) is not None and rev_fys[d]
    )
    if nwc_yrs:
        annual_nwc_pcts = {d: nwc_at(d) / rev_fys[d] for d in nwc_yrs}
        avg_nwc_pct = sum(annual_nwc_pcts.values()) / len(annual_nwc_pcts)
        draft["nwc_pct"] = avg_nwc_pct
        report["nwc_pct"] = {
            "basis":  f"{len(nwc_yrs)}-yr annual average Operating NWC / revenue",
            "values": {d: round(v, 4) for d, v in annual_nwc_pcts.items()},
        }
    elif vals.get("assets_current") and vals.get("liabilities_current"):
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

    # TTM component FCFF (fcff_0) and 3-yr historical component FCFF (hist_fcff)
    # to enable the reverse DCF screen automatically in the manual flow.
    tax_r = draft["tax_rate"]
    if (bs_ref_end and nwc_at(bs_ref_end) is not None
            and vals.get("ebit") is not None
            and vals.get("da") is not None
            and vals.get("capex") is not None):
        ref_dt = date.fromisoformat(bs_ref_end)
        nwc_prior_dates = [
            d for d in (set(ca_m) & set(cl_m) & set(cs_m) & set(dc_m))
            if 345 <= (ref_dt - date.fromisoformat(d)).days <= 385
        ]
        if nwc_prior_dates:
            p_end    = max(nwc_prior_dates)
            dnwc_ttm = nwc_at(bs_ref_end) - nwc_at(p_end)
            fcff0    = (vals["ebit"] * (1 - tax_r)
                        + vals["da"] - vals["capex"] - dnwc_ttm)
            draft["fcff_0"] = round(fcff0 / m, 1)
            report["fcff_0"] = {
                "usd":        round(fcff0, 1),
                "basis":      f"TTM component FCFF (NOPAT@{tax_r:.0%} + D&A "
                              f"- Capex - dNWC from {p_end} to {bs_ref_end})",
                "dnwc_usd":   dnwc_ttm,
            }
    eb_fys = flow_fys.get("ebit", {})
    da_fys = flow_fys.get("da", {})
    cx_fys = flow_fys.get("capex", {})
    all_nwc_dates = set(ca_m) & set(cl_m) & set(cs_m) & set(dc_m)
    hist_rows = []
    for fy_end in sorted(rev_fys):
        if (fy_end in eb_fys and fy_end in da_fys and fy_end in cx_fys
                and nwc_at(fy_end) is not None):
            fy_dt = date.fromisoformat(fy_end)
            p_fys = [d for d in all_nwc_dates
                     if 345 <= (fy_dt - date.fromisoformat(d)).days <= 385]
            if p_fys:
                p_fy   = max(p_fys)
                dnwc_y = nwc_at(fy_end) - nwc_at(p_fy)
                fcff_y = (eb_fys[fy_end] * (1 - tax_r)
                          + da_fys[fy_end] - cx_fys[fy_end] - dnwc_y)
                hist_rows.append((fy_end, round(fcff_y / m, 1)))
    if len(hist_rows) == 3:
        draft["hist_fcff"] = [v for _, v in hist_rows]
        report["hist_fcff"] = {
            "basis":  f"3-yr annual component FCFF (NOPAT@{tax_r:.0%} + D&A "
                      f"- Capex - dNWC)",
            "values": {d: v for d, v in hist_rows},
        }

    result = {"draft_inputs": draft, "sources": report}
    text   = json.dumps(result, indent=2, allow_nan=False)
    if out_path:
        with open(out_path, "w") as f:
            f.write(text)
        print(f"wrote {out_path}", file=sys.stderr)
    print(text)


if __name__ == "__main__":
    main()
