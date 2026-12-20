#!/usr/bin/env python3
"""Utility DDM + residual income — implements methodology/utility-methodology.md.

Usage: python3 dcf_utility.py inputs.json
  inputs.json keys (USD per share unless noted):
    price, d_0 (current annual dividend),
    hist_div_cagr (decimal), allowed_roe (decimal), retention (decimal),
    tbv_0 (tangible book equity per share),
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
    price       = inp["price"]
    d0          = inp["d_0"]
    allowed_roe = inp["allowed_roe"]
    retention   = inp["retention"]
    tbv0        = inp["tbv_0"]
    coe         = inp.get("coe")
    notes       = []
    if not price > 0:
        raise ValueError(f"price must be > 0, got {price}")
    if "shares_m" in inp and not inp["shares_m"] > 0:
        raise ValueError(f"shares_m must be > 0, got {inp['shares_m']}")
    if "tax_rate" in inp and not 0 <= inp["tax_rate"] < 1:
        raise ValueError(f"tax_rate must be in [0, 1), got {inp['tax_rate']}")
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

    gs = allowed_roe * retention        # sustainable growth
    gd = min(inp["hist_div_cagr"], gs)  # dividend growth (deliberate cap)
    if gd < gs:
        notes.append(f"dividend cap binds (hist "
                     f"{inp['hist_div_cagr']:.2%} < g_s {gs:.2%}): "
                     "Model 1 and Model 2 run on decoupled paths — "
                     "deliberate conservatism")

    # Model 1 — DDM
    ds = [d0 * (1 + gd) ** (t + 1) for t in range(5)]
    tv = ds[-1] * (1 + TG) / (coe - TG)
    v1 = (sum(d / (1 + coe) ** (t + 1) for t, d in enumerate(ds))
          + tv / (1 + coe) ** 5)

    # Model 2 — residual income on tangible book equity
    tbv, ris = tbv0, []
    for _ in range(5):
        ris.append((allowed_roe - coe) * tbv)
        tbv = tbv * (1 + gs)
    # RI_6 on year-5 ending TBV (growing RI_5 by TG would understate the
    # terminal value whenever sustainable growth exceeded TG). The DDM
    # leg keeps its documented decoupling — no steady-state payout forcing.
    ri_6  = (allowed_roe - coe) * tbv
    tv_ri = ri_6 / (coe - TG)
    v2    = (tbv0
             + sum(r / (1 + coe) ** (t + 1) for t, r in enumerate(ris))
             + tv_ri / (1 + coe) ** 5)

    blend = (v1 + v2) / 2
    if blend > 0:
        mos = (blend - price) / blend
    else:
        mos = None
        notes.append("blended fair value <= 0; margin of safety set to None")

    out = {
        "sustainable_growth":  gs,
        "dividend_growth":     gd,
        "fv_ddm":              v1,
        "fv_residual_income":  v2,
        "blended_fair_value":  blend,
        "margin_of_safety_pct": mos,
        "notes":               notes,
    }

    # Reverse DDM: bisection on g* in [-10%, +40%] to $0.01/share
    def val_at(gs_):
        dx  = [d0 * (1 + gs_) ** (t + 1) for t in range(5)]
        tvx = dx[-1] * (1 + TG) / (coe - TG)
        return (sum(d / (1 + coe) ** (t + 1) for t, d in enumerate(dx))
                + tvx / (1 + coe) ** 5)

    lo, hi = -0.10, 0.40
    if val_at(lo) <= price <= val_at(hi):
        for _ in range(100):
            mid = (lo + hi) / 2
            if abs(val_at(mid) - price) < 0.01:
                break
            if val_at(mid) < price:
                lo = mid
            else:
                hi = mid
        out["implied_5y_div_cagr"] = (lo + hi) / 2
    else:
        out["implied_5y_div_cagr"] = "outside bisection range"
        notes.append("reverse DDM: no solution in [-10%, +40%]")

    return _strict_json(out)


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        inp = json.load(f)
    print(json.dumps(run(inp), indent=2, allow_nan=False))
