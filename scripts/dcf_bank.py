#!/usr/bin/env python3
"""Bank DDM + residual income — implements methodology/bank-methodology.md.

Usage: python3 dcf_bank.py inputs.json
  inputs.json keys (USD millions unless noted):
    price, shares_m, tbv_0 (tangible book, aggregate),
    rotce (3-yr avg, decimal), payout (total distributions / NI, decimal),
    coe (or beta/rf/erp to compute it)
Prints a JSON result to stdout.
"""
import json
import sys

TG = 0.025  # terminal growth, fixed


def run(inp):
    price     = inp["price"]
    shares_m  = inp["shares_m"]
    tbv0      = inp["tbv_0"]
    rotce     = inp["rotce"]
    payout    = inp["payout"]
    retention = 1 - payout
    coe       = inp.get("coe")
    notes     = []
    if coe is None:
        beta = inp.get("beta", 1.0)
        coe  = inp["rf"] + beta * inp.get("erp", 0.045)
        if "beta" not in inp:
            notes.append("beta unavailable — fell back to 1.00")
    if coe - TG < 0.02:
        notes.append(f"WARNING: CoE-g spread {coe - TG:.2%} < 2pp — "
                     f"terminal values unstable")
    if rotce <= TG:
        notes.append("WARNING: ROTCE <= terminal g — steady-state payout undefined")

    gs = rotce * retention  # sustainable growth

    # Explicit period: clean-surplus recursion, single earnings base
    tbv, dists, ris = tbv0, [], []
    for _ in range(5):
        ni = rotce * tbv
        d  = ni * payout
        ris.append((rotce - coe) * tbv)
        tbv = tbv + ni - d  # = tbv * (1 + gs)
        dists.append(d)
    tbv5     = tbv
    tbv_path = []
    _t       = tbv0
    for _ in range(5):
        _t = _t * (1 + gs)
        tbv_path.append(_t)

    # Terminal steady state: payout* = 1 - g/ROTCE (one economics, both models)
    payout_star = 1 - TG / rotce if rotce > TG else float("nan")
    dist6       = rotce * tbv5 * payout_star if rotce > TG else float("nan")
    tv_ddm      = dist6 / (coe - TG) if rotce > TG else float("nan")
    ri6         = (rotce - coe) * tbv5
    tv_ri       = ri6 / (coe - TG)
    notes.append(f"explicit payout {payout:.1%} -> steady-state "
                 f"payout* {payout_star:.1%}")
    notes.append("terminal assumes the ROTCE spread persists in perpetuity "
                 "(deliberate simplification vs McKinsey ROIC fade)")

    v_ddm = (sum(d / (1 + coe) ** (t + 1) for t, d in enumerate(dists))
             + tv_ddm / (1 + coe) ** 5)
    v_ri  = (tbv0
             + sum(r / (1 + coe) ** (t + 1) for t, r in enumerate(ris))
             + tv_ri / (1 + coe) ** 5)
    fv_ddm, fv_ri = v_ddm / shares_m, v_ri / shares_m
    blend = (fv_ddm + fv_ri) / 2
    if blend > 0:
        mos = (blend - price) / blend
    else:
        mos = None
        notes.append("blended fair value <= 0; margin of safety set to None")

    out = {
        "sustainable_growth":  gs,
        "retention":           retention,
        "distributions":       dists,
        "residual_income":     ris,
        "tbv_path":            tbv_path,
        "steady_state_payout": payout_star,
        "fv_ddm":              fv_ddm,
        "fv_residual_income":  fv_ri,
        "blended_fair_value":  blend,
        "margin_of_safety_pct": mos,
        "notes":               notes,
    }

    # Reverse DDM (DDM-leg-implied): bisection on g* in [-10%, +40%]
    dist0 = rotce * tbv0 * payout

    def ddm_val(gs_):
        tb = tbv0
        pv = 0.0
        for t in range(5):
            d = dist0 * (1 + gs_) ** (t + 1)
            pv += d / (1 + coe) ** (t + 1)
            tb = tb + rotce * tb - d  # clean surplus with NI_t = ROTCE * TBV_{t-1}
        d6 = rotce * tb * payout_star if rotce > TG else float("nan")
        pv += (d6 / (coe - TG)) / (1 + coe) ** 5
        return pv / shares_m

    lo, hi = -0.10, 0.40
    if rotce > TG and ddm_val(lo) <= price <= ddm_val(hi):
        for _ in range(100):
            mid = (lo + hi) / 2
            if abs(ddm_val(mid) - price) < 0.01:
                break
            if ddm_val(mid) < price:
                lo = mid
            else:
                hi = mid
        out["implied_5y_dist_cagr_ddm_leg"] = (lo + hi) / 2
    else:
        out["implied_5y_dist_cagr_ddm_leg"] = "outside bisection range"
        notes.append("reverse DDM: no solution in [-10%, +40%]")

    return out


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        inp = json.load(f)
    print(json.dumps(run(inp), indent=2))
