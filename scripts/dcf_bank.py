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
import math
import sys

TG = 0.025  # terminal growth, fixed


def _strict_json(obj):
    """Replace NaN/Infinity floats with None so output is strict JSON."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _strict_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_strict_json(v) for v in obj]
    return obj


def run(inp):
    price     = inp["price"]
    shares_m  = inp["shares_m"]
    tbv0      = inp["tbv_0"]
    rotce     = inp["rotce"]
    payout    = inp["payout"]
    retention = 1 - payout
    if not price > 0:
        raise ValueError(f"price must be > 0, got {price}")
    if not shares_m > 0:
        raise ValueError(f"shares_m must be > 0, got {shares_m}")
    if "tax_rate" in inp and not 0 <= inp["tax_rate"] < 1:
        raise ValueError(f"tax_rate must be in [0, 1), got {inp['tax_rate']}")
    coe       = inp.get("coe")
    notes     = []
    if coe is None:
        beta = inp.get("beta", 1.0)
        coe  = inp["rf"] + beta * inp.get("erp", 0.045)
        if "beta" not in inp:
            notes.append("beta unavailable — fell back to 1.00")
    if coe <= TG:
        raise ValueError(f"cost of equity {coe:.2%} <= terminal growth "
                         f"{TG:.2%} — terminal value undefined")
    if coe - TG < 0.02:
        notes.append(f"WARNING: CoE-g spread {coe - TG:.2%} < 2pp — "
                     f"terminal values unstable")
    if rotce <= TG:
        notes.append("WARNING: ROTCE <= terminal g — steady-state payout "
                     "undefined; DDM leg and blend set to None")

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
    payout_star = 1 - TG / rotce if rotce > TG else None
    dist6       = rotce * tbv5 * payout_star if payout_star is not None else None
    tv_ddm      = dist6 / (coe - TG) if dist6 is not None else None
    ri6         = (rotce - coe) * tbv5
    tv_ri       = ri6 / (coe - TG)
    if payout_star is not None:
        notes.append(f"explicit payout {payout:.1%} -> steady-state "
                     f"payout* {payout_star:.1%}")
    notes.append("terminal assumes the ROTCE spread persists in perpetuity "
                 "(deliberate simplification vs McKinsey ROIC fade)")

    v_ddm = (sum(d / (1 + coe) ** (t + 1) for t, d in enumerate(dists))
             + tv_ddm / (1 + coe) ** 5) if tv_ddm is not None else None
    v_ri  = (tbv0
             + sum(r / (1 + coe) ** (t + 1) for t, r in enumerate(ris))
             + tv_ri / (1 + coe) ** 5)
    fv_ddm = v_ddm / shares_m if v_ddm is not None else None
    fv_ri  = v_ri / shares_m
    blend  = (fv_ddm + fv_ri) / 2 if fv_ddm is not None else None
    if blend is not None and blend > 0:
        mos = (blend - price) / blend
    else:
        mos = None
        if blend is not None:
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
        d6 = rotce * tb * payout_star  # caller guards payout_star is not None
        pv += (d6 / (coe - TG)) / (1 + coe) ** 5
        return pv / shares_m

    lo, hi = -0.10, 0.40
    if payout_star is not None and ddm_val(lo) <= price <= ddm_val(hi):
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

    return _strict_json(out)


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        inp = json.load(f)
    print(json.dumps(run(inp), indent=2, allow_nan=False))
