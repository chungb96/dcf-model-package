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
    result = data["chart"]["result"]
    if not result:
        raise ValueError(f"no price history returned for {ticker}")
    res        = result[0]
    timestamps = res.get("timestamp") or []
    adj_list   = res.get("indicators", {}).get("adjclose") or [{}]
    adj        = adj_list[0].get("adjclose") if adj_list else None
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
    a = [asset_map[ts] for ts in common]
    m = [market_map[ts] for ts in common]
    # Filter as PAIRS: drop an index if either prior price is falsy, so
    # the two return series can never misalign or differ in length.
    pairs  = [(a[i] / a[i - 1] - 1, m[i] / m[i - 1] - 1)
              for i in range(1, len(a)) if a[i - 1] and m[i - 1]]
    a_rets = [x for x, _ in pairs]
    m_rets = [y for _, y in pairs]
    return a_rets, m_rets


def ols_beta(asset, market):
    if len(asset) != len(market) or not asset:
        return None
    ma, mm = statistics.mean(asset), statistics.mean(market)
    cov = sum((x - ma) * (y - mm) for x, y in zip(asset, market))
    var = sum((y - mm) ** 2 for y in market)
    return cov / var if var else None


def run(inp):
    if "target_dv" in inp and not 0 <= float(inp["target_dv"]) < 1:
        raise ValueError(f"target_dv must be in [0, 1), got "
                         f"{inp['target_dv']} — D/E is undefined at or above 1")
    if "target_de" in inp and float(inp["target_de"]) < 0:
        raise ValueError(f"target_de must be >= 0, got {inp['target_de']}")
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
        if not float(p["equity"]) > 0:
            notes.append(f"{t}: equity {p['equity']} <= 0 — cannot unlever "
                         f"beta; skipped")
            continue
        de = float(p["debt"]) / float(p["equity"])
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
        if de_t < 0:
            raise ValueError(f"target_de must be >= 0, got {de_t}")
    elif "target_dv" in inp:
        dv = float(inp["target_dv"])
        if not 0 <= dv < 1:
            raise ValueError(f"target_dv must be in [0, 1), got {dv} — "
                             f"D/E is undefined at or above 1")
        de_t = dv / (1 - dv)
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
    toks     = sys.argv[1:]
    if "-h" in toks or "--help" in toks:
        print(__doc__)
        sys.exit(0)
    out_path = None
    if "--out" in toks:
        i = toks.index("--out")
        if i + 1 >= len(toks):
            raise SystemExit("usage: python3 beta_peers.py peers.json "
                             "[--out output.json]")
        out_path = toks[i + 1]
        toks     = toks[:i] + toks[i + 2:]
    if len(toks) != 1:
        raise SystemExit("usage: python3 beta_peers.py peers.json "
                         "[--out output.json]")
    with open(toks[0]) as f:
        inp = json.load(f)
    text = json.dumps(run(inp), indent=2, allow_nan=False)
    if out_path:
        with open(out_path, "w") as f:
            f.write(text)
        print(f"wrote {out_path}", file=sys.stderr)
    print(text)
