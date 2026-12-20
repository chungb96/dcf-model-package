#!/usr/bin/env python3
"""Two-stage hypergrowth DCF — for names where dcf_standard.py's +15% year-1
growth cap and 15% WACC ceiling structurally underprice sustained hypergrowth
(e.g. AI-capex / hypergrowth names whose reverse DCF has no solution).

Implements methodology/methodology.md v1.6.1 on top of the standard model.

Usage: python3 dcf_hypergrowth.py inputs.json
  inputs.json: everything dcf_standard.py takes, PLUS:
    stage1_growth: [g1, g2, ...] explicit annual FCFF growth rates (list, decimals)
    fcf_0: TTM FCFF in $M (REQUIRED here). May be a NORMALIZED figure chosen by
           the caller (e.g. working-capital or capex normalization) — the script
           uses it exactly as given and reports it. State the normalization in
           the valuation report, not here.

  WACC is computed EXACTLY as in dcf_standard (same inputs, same 6% floor /
  15% ceiling guardrails, same beta/target-structure/CoD rules) by
  reusing its run() and reading the wacc field. Optional inputs inherited
  from dcf_standard include preferred_stock / minority_interest (bridge)
  and tg (terminal growth, default 0.025, flagged when changed).

  Stage 1: fcf_t = fcf_{t-1} * (1 + g_t) for each rate in stage1_growth.
  Terminal value at end of stage 1:
    - if the caller supplies BOTH nopat_terminal (NOPAT in the first
      terminal year, $M) and ronic: key value driver formula
      TV = NOPAT * (1 - g/RONIC) / (WACC - g);
    - otherwise the Gordon form TV = fcf_n * 1.025 / (WACC - 0.025), with
      the implied RONIC reported when nopat_terminal is supplied.
  Mid-year discounting applies by default; set "midyear": false to turn
  it off. EV = PV(stage-1 FCFFs) + PV(TV), discounted at WACC.
  Equity = EV - total_debt + cash. Fair value = equity / diluted shares.
Prints a JSON result to stdout.
"""
import json
import sys

from dcf_standard import run as _std_run, TG, _strict_json, _validate

METHODOLOGY_VERSION = "1.6.1"


def run(inp):
    price      = inp["price"]
    shares_m   = inp["shares_m"]
    total_debt = inp["total_debt"]
    cash       = inp["cash"]
    net_debt   = total_debt - cash
    g          = [float(x) for x in inp["stage1_growth"]]
    n          = len(g)
    if n == 0:
        raise ValueError("stage1_growth must be a non-empty list")
    fcf_0 = inp.get("fcf_0", inp.get("fcff_0"))
    if fcf_0 is None:
        raise ValueError("fcf_0 (or fcff_0) is required for the hypergrowth model")
    _validate(price, shares_m, inp.get("tax_rate"))
    midyear           = inp.get("midyear", True)
    tg                = float(inp.get("tg", TG))
    preferred_stock   = float(inp.get("preferred_stock", 0.0))
    minority_interest = float(inp.get("minority_interest", 0.0))

    # WACC: reuse dcf_standard's audited computation exactly.
    std  = _std_run(inp)
    wacc = std["wacc"]
    if wacc <= tg:
        raise ValueError(f"WACC {wacc:.2%} <= terminal growth {tg:.2%} — "
                         f"terminal value undefined")
    # Inherit only the WACC-construction notes from dcf_standard, matched
    # by their exact prefixes (substring matching broke silently whenever
    # note wording changed).
    _wacc_note_prefixes = ("beta:", "beta unavailable", "debt <1%",
                           "avg_total_debt", "CoD:", "cod_market",
                           "WACC ")
    notes = [t for t in std["notes"]
             if t.startswith(_wacc_note_prefixes)]
    notes.append(f"hypergrowth model: {n}-year explicit stage 1, "
                 f"terminal g {tg:.1%}, WACC taken from dcf_standard")

    # Stage-1 FCFF projection
    fcffs = []
    f     = float(fcf_0)
    for gt in g:
        f = f * (1 + gt)
        fcffs.append(f)

    # Terminal value (KVD when NOPAT + RONIC are supplied)
    nopat_t       = inp.get("nopat_terminal")
    ronic         = inp.get("ronic")
    implied_ronic = None
    if nopat_t is not None and float(nopat_t) != 0:
        fcff_t1 = fcffs[-1] * (1 + tg)
        ir      = 1 - fcff_t1 / float(nopat_t)
        if ir > 0.01:
            implied_ronic = tg / ir
    if nopat_t is not None and ronic is not None:
        ronic = float(ronic)
        if ronic <= tg:
            notes.append(f"RONIC {ronic:.2%} <= terminal growth — floored at "
                         f"{tg + 0.01:.2%} for the KVD formula")
            ronic = tg + 0.01
        tv        = float(nopat_t) * (1 - tg / ronic) / (wacc - tg)
        tv_method = "kvd"
    else:
        tv        = fcffs[-1] * (1 + tg) / (wacc - tg)
        tv_method = "gordon"
        if nopat_t is not None and ronic is None:
            notes.append("nopat_terminal given without ronic — Gordon TV used; "
                         "implied RONIC reported")
        elif nopat_t is None:
            notes.append("no nopat_terminal/ronic — Gordon TV (supply both "
                         "for the key value driver TV)")

    def value(fcfs, tvx):
        pv_f = sum(f_ / (1 + wacc) ** (t + 1) for t, f_ in enumerate(fcfs))
        pv_t = tvx / (1 + wacc) ** n
        ev_  = pv_f + pv_t
        if midyear:
            ev_ *= (1 + wacc) ** 0.5
        return ev_, pv_t

    ev, pv_tv = value(fcffs, tv)
    tv_share = pv_tv / (pv_tv + sum(f_ / (1 + wacc) ** (t + 1)
                                    for t, f_ in enumerate(fcffs))) if tv else None
    if tv_share is not None and tv_share > 0.75:
        notes.append(f"continuing value is {tv_share:.0%} of EV (>75% — Ch. 9 flag)")
    eq     = ev - total_debt + cash - preferred_stock - minority_interest
    fv     = eq / shares_m
    upside = (fv - price) / price
    if fv > 0:
        mos = (fv - price) / fv
    else:
        mos = None
        notes.append("fair value per share <= 0 (implied equity value wiped "
                     "out); margin of safety set to None")

    out = {
        "model":                "hypergrowth",
        "methodology_version":  METHODOLOGY_VERSION,
        "fcf_0":                fcf_0,
        "stage1_growth":        g,
        "fcff":                 fcffs,
        "wacc":                 wacc,
        "wacc_raw":             std.get("wacc_raw"),
        "cost_of_equity":       std["cost_of_equity"],
        "cost_of_debt":         std["cost_of_debt"],
        "tv_method":            tv_method,
        "implied_ronic_gordon": implied_ronic,
        "terminal_value":       tv,
        "tv_share_of_ev":       tv_share,
        "midyear_adjustment":   bool(midyear),
        "enterprise_value":     ev,
        "terminal_growth":      tg,
        "preferred_stock":      preferred_stock,
        "minority_interest":    minority_interest,
        "net_debt":             net_debt,
        "fair_value":           fv,
        "upside_pct":           upside,
        "margin_of_safety_pct": mos,
        "notes":                notes,
    }

    # Reverse DCF: bisect a uniform scalar s applied to every stage-1 rate
    # (g_t' = s * g_t) such that fair value == market price. Mirrors the
    # headline TV method and mid-year setting.
    def val_at(s):
        gs = [s * gt for gt in g]
        fs = []
        ff = float(fcf_0)
        for gt in gs:
            ff = ff * (1 + gt)
            fs.append(ff)
        if tv_method == "kvd":
            # Scale terminal NOPAT with the stage-1 endpoint: holding it
            # fixed would freeze most of EV and distort the scalar.
            scale = fs[-1] / fcffs[-1] if fcffs[-1] > 0 else 1.0
            tvx   = float(nopat_t) * scale * (1 - tg / ronic) / (wacc - tg)
        else:
            tvx = fs[-1] * (1 + tg) / (wacc - tg)
        evx, _ = value(fs, tvx)
        return (evx - total_debt + cash - preferred_stock
                - minority_interest) / shares_m

    max_g             = max(g)
    # implied single-year rate <= 100%
    s_max             = (1.0 / max_g) if max_g > 0 else 0.0
    scalar            = None
    no_solution_bound = None
    if float(fcf_0) < 0:
        # Off a negative base, faster stage-1 growth makes FCFF more
        # negative, so value FALLS as the scalar rises: a mathematical
        # crossing may exist, but "scalar <= 1 passes" would invert its
        # meaning. Like dcf_standard's negative-FCFF_0 rule, report an
        # explicit no-solution (screen fail) instead.
        no_solution_bound            = "negative_fcf_0"
        out["implied_stage1_scalar"] = "no solution"
        out["notes"].append(
            "reverse DCF: no solution — fcf_0 is negative, so growth "
            "scaling is not an admissible expression of the price")
    elif s_max == 0:
        no_solution_bound            = "nonpositive_stage1_growth"
        out["implied_stage1_scalar"] = "no solution"
        out["notes"].append(
            "reverse DCF: no solution — no positive stage-1 growth rate "
            "to scale")
    else:
        v0, vhi    = val_at(0.0), val_at(s_max)
        increasing = vhi >= v0  # value vs scalar; normally increasing
        lo_v, hi_v = (v0, vhi) if increasing else (vhi, v0)
        if price > hi_v:
            no_solution_bound            = "above_upper"
            out["implied_stage1_scalar"] = "no solution"
            out["notes"].append(
                "reverse DCF: no solution above the scaling bound — "
                "matching the market price would require a stage-1 year "
                "above +100% growth")
        elif price < lo_v:
            no_solution_bound            = "below_lower"
            out["implied_stage1_scalar"] = "no solution"
            out["notes"].append(
                "reverse DCF: no solution below the scaling bound — market "
                "price is below the zero-growth value")
        else:
            lo, hi = 0.0, s_max
            for _ in range(100):
                mid = (lo + hi) / 2
                vm  = val_at(mid)
                if abs(vm - price) < 0.01:
                    break
                if (vm < price) == increasing:
                    lo = mid
                else:
                    hi = mid
            scalar = (lo + hi) / 2
            out["implied_stage1_scalar"] = scalar
            out["implied_stage1_growth"] = [scalar * gt for gt in g]
    out["reverse_no_solution_bound"] = no_solution_bound
    # §3.1 screen verdict, mechanical: scalar <= 1.00x passes.
    if scalar is None and no_solution_bound == "below_lower":
        verdict = "pass-below-floor"
    elif scalar is None:
        verdict = "fail-no-solution"
    elif scalar <= 1.0 + 1e-6:
        verdict = "pass"
    else:
        verdict = "fail"
    out["screen"] = {"verdict":           verdict,
                     "no_solution_bound": no_solution_bound}

    return _strict_json(out)


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        inp = json.load(f)
    print(json.dumps(run(inp), indent=2, allow_nan=False))
