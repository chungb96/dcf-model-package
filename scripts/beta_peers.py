#!/usr/bin/env python3
"""Industry beta helper — implements the Ch. 10 beta procedure of
methodology/methodology.md.

Usage: python3 beta_peers.py peers.json
  peers.json:
    {
      "peers": [
        {"ticker": "VZ",  "debt": 114000, "equity": 95000},
        {"ticker": "T",   "debt": 123000, "equity": 88000}
      ],
      "target_dv": 0.45,          // subject company's TARGET debt/value
                                  // (or "target_de": 0.82 instead)
      "months": 60                // optional, regression window (default 60)
    }
  debt / equity are MARKET values in $M (equity = price x diluted shares),
  supplied by the caller from filings/quotes — the tool only does prices.

For each peer: monthly returns from Yahoo Finance adjusted closes over the
window (SPY as the S&P 500 proxy), timestamp-aligned with SPY by inner join
(a missing bar cannot silently shift a peer out of phase; peers with
fewer than 36 overlapping monthly observations are skipped and flagged;
net-cash peers are flagged when "cash" is supplied per peer),
OLS beta vs SPY, unlever at the peer's own gross D/E:
beta_u = beta_e / (1 + D/E).  Headline result is the MEDIAN
unlevered beta across peers, relevered at the subject's target structure:
beta_e = beta_u * (1 + D/E_target). Feed "beta_u" (the median) into
dcf_standard.py inputs to use this in a valuation.

Requires at least 3 peers with usable price history.
Prints a JSON result to stdout.
"""
import datetime
import json
import statistics
import sys
import urllib.request

UA      = {"User-Agent": "Mozilla/5.0"}
MIN_OBS = 36  # minimum overlapping monthly returns per peer


def monthly_closes(ticker, years=7):
    """Return {(year, month) UTC: adjusted close} for completed months only,
    so series align by calendar month and the partial current-month candle
    (whose timestamp can tick between fetches) never enters a regression."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
           f"?interval=1mo&range={years}y")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    res        = data["chart"]["result"][0]
    timestamps = res.get("timestamp") or []
    adj        = res.get("indicators", {}).get("adjclose", [{}])[0].get("adjclose")
    series     = adj if adj else res["indicators"]["quote"][0]["close"]
    now        = datetime.datetime.now(datetime.timezone.utc)
    out        = {}
    for ts, px in zip(timestamps, series):
        if px is None:
            continue
        dt = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc)
        if (dt.year, dt.month) == (now.year, now.month):
            continue  # incomplete current month
        out[(dt.year, dt.month)] = float(px)
    return out


def aligned_returns(asset_map, market_map, months):
    """Inner-join on timestamps, then monthly returns over the last
    `months` observations. Returns (asset_rets, market_rets)."""
    common = sorted(set(asset_map) & set(market_map))
    # Keep months+1 closes so the return count is `months` when available.
    common = common[-(months + 1):]
    a      = [asset_map[ts] for ts in common]
    m      = [market_map[ts] for ts in common]
    a_rets = [a[i] / a[i - 1] - 1 for i in range(1, len(a)) if a[i - 1]]
    m_rets = [m[i] / m[i - 1] - 1 for i in range(1, len(m)) if m[i - 1]]
    return a_rets, m_rets


def ols_beta(asset, market):
    if len(asset) != len(market) or not asset:
        return None
    ma, mm = statistics.mean(asset), statistics.mean(market)
    cov = sum((x - ma) * (y - mm) for x, y in zip(asset, market))
    var = sum((y - mm) ** 2 for y in market)
    return cov / var if var else None


def run(inp):
    months  = int(inp.get("months", 60))
    spy_map = monthly_closes("SPY")
    peers_out, unlevered = [], []
    notes   = []
    for p in inp["peers"]:
        t = p["ticker"]
        try:
            rets, spy = aligned_returns(monthly_closes(t), spy_map, months)
        except Exception as e:  # noqa: BLE001 — report and skip the peer
            notes.append(f"{t}: price fetch failed ({e}) — skipped")
            continue
        if len(rets) < MIN_OBS:
            notes.append(f"{t}: only {len(rets)} overlapping monthly "
                         f"observations (< {MIN_OBS}) — skipped")
            continue
        b = ols_beta(rets, spy)
        if b is None:
            notes.append(f"{t}: beta regression failed — skipped")
            continue
        de = float(p["debt"]) / float(p["equity"]) if p["equity"] else 0.0
        bu = b / (1 + de)
        unlevered.append(bu)
        row = {"ticker": t, "beta_raw": round(b, 4),
               "de": round(de, 4), "beta_u": round(bu, 4),
               "n_obs": len(rets)}
        if "cash" in p and float(p["cash"]) > float(p["debt"]):
            row["net_cash"] = True
            notes.append(f"{t}: net-cash peer (cash > debt) — unlevered at "
                         f"gross D/E per methodology; beta_u may be "
                         f"understated")
        peers_out.append(row)
    if len(unlevered) < 3:
        raise ValueError(f"only {len(unlevered)} usable peers — need >= 3")
    med_u = statistics.median(unlevered)
    if "target_de" in inp:
        de_t = float(inp["target_de"])
    elif "target_dv" in inp:
        dv   = float(inp["target_dv"])
        de_t = dv / (1 - dv) if dv < 1 else 0.0
    else:
        de_t = 0.0
        notes.append("no target structure given — relevered beta uses D/E = 0; "
                     "use beta_u directly in dcf_standard inputs")
    return {
        "peers":          peers_out,
        "median_beta_u":  round(med_u, 4),
        "target_de":      round(de_t, 4),
        "relevered_beta": round(med_u * (1 + de_t), 4),
        "window_months":  months,
        "index_proxy":    "SPY",
        "notes":          notes,
    }


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        inp = json.load(f)
    print(json.dumps(run(inp), indent=2))
