#!/usr/bin/env python3
"""Standard DCF + reverse DCF — implements methodology/methodology.md v1.6.1.

Usage: python3 dcf_standard.py inputs.json
  inputs.json keys (USD millions unless noted):
    price, shares_m, total_debt, cash,
    ttm_revenue, ttm_revenue_prior, ebit_margin, tax_rate,
    da_pct, capex_pct, nwc_pct,
    ttm_interest, avg_total_debt, beta, rf,
    erp (default 0.045),
    fcff_0 (optional, TTM FCFF $M — enables reverse DCF),
    hist_fcff (optional, [f1, f2, f3] annual FCFF $M for 3-yr CAGR),
    preferred_stock, minority_interest (optional, $M, default 0 — deducted
           in the EV-to-equity bridge when material),
    tg (optional, terminal growth, default 0.025 — methodology fixes 2.5%;
           a different value is a stated scenario stress and is flagged),
    hist_anchor_void (optional bool — §3.1 distorted-anchor rule; the
           history leg of the screen is voided, verdict rests on base path),
    hist_anchor_void_reason (optional str, stated in the output notes)

  Further optional inputs:
    tv_method: "kvd" (default) | "gordon" (Gordon terminal value)
    ronic: perpetuity return on new invested capital for the KVD terminal
           value. Defaults (methodology §2.5): with invested_capital
           supplied, halfway fade from current ROIC to WACC; otherwise the
           Gordon-implied RONIC, at which KVD == Gordon — the terminal
           value then moves only when a RONIC is actually stated.
    midyear: true (default) | false — mid-year discounting adjustment
             multiplies EV by (1+WACC)^0.5 (Ch. 11).
    target_dv: target debt/value weight for WACC (Ch. 10). Default:
             current market-cap/book-debt weights.
    beta_u: industry median UNLEVERED beta (Ch. 10). If given, the levered
             beta is beta_u * (1 + D/E) at the target structure (or the
             current structure if target_dv is absent) and overrides beta.
    cod_market: market cost of debt (YTM / rating spread). Used only when
             debt is material (>= 10% of market cap + total debt); flagged
             either way (Ch. 10).
    invested_capital: invested capital at the valuation date (Ch. 7
             reorganization). Enables ROIC outputs and the economic-profit
             identity cross-check (App. B): EV must equal IC + PV(EP).

    wacc_floor: lower bound of the WACC guardrail (default 0.06; the 15%
           cap is fixed). Methodology §0/§2.4.

Prints a JSON result to stdout.
"""
import json
import math
import sys

# terminal growth, methodology default (input "tg" overrides)
TG                  = 0.025
METHODOLOGY_VERSION = "1.6.1"


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _strict_json(obj):
    """Replace NaN/Infinity floats with None so output is strict JSON."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _strict_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_strict_json(v) for v in obj]
    return obj


def _validate(price, shares_m=None, tax_rate=None):
    if not price > 0:
        raise ValueError(f"price must be > 0, got {price}")
    if shares_m is not None and not shares_m > 0:
        raise ValueError(f"shares_m must be > 0, got {shares_m}")
    if tax_rate is not None and not 0 <= tax_rate < 1:
        raise ValueError(f"tax_rate must be in [0, 1), got {tax_rate}")


def run(inp):
    price       = inp["price"]
    shares_m    = inp["shares_m"]
    total_debt  = inp["total_debt"]
    cash        = inp["cash"]
    net_debt    = total_debt - cash
    rev0        = inp["ttm_revenue"]
    ebit_margin = inp["ebit_margin"]
    tax         = inp["tax_rate"]
    da_pct, capex_pct, nwc_pct = inp["da_pct"], inp["capex_pct"], inp["nwc_pct"]
    rf          = inp["rf"]
    erp         = inp.get("erp", 0.045)
    notes       = []
    _validate(price, shares_m, tax)
    if "ttm_interest" in inp and inp["ttm_interest"] < 0:
        raise ValueError(
            f"ttm_interest must be >= 0 (positive expense magnitude), "
            f"got {inp['ttm_interest']}"
        )

    tg = float(inp.get("tg", TG))
    if tg != TG:
        notes.append(f"terminal growth {tg:.2%} differs from methodology "
                     f"default {TG:.2%} — stated scenario stress")
    preferred_stock   = float(inp.get("preferred_stock", 0.0))
    minority_interest = float(inp.get("minority_interest", 0.0))
    tv_method         = inp.get("tv_method", "kvd")
    midyear           = inp.get("midyear", True)
    if tv_method not in ("kvd", "gordon"):
        raise ValueError("tv_method must be 'kvd' or 'gordon'")

    # 2.2 revenue fade: g1 bounded [-5%, +15%], linear fade to 2.5%
    g1      = clamp(rev0 / inp["ttm_revenue_prior"] - 1, -0.05, 0.15)
    g_rates = [g1 + t * (tg - g1) / 4 for t in range(5)]

    # 2.3 FCFF build (track revenue and NOPAT paths for diagnostics)
    rev, fcffs, nopats = rev0, [], []
    for gt in g_rates:
        rev_prev, rev = rev, rev * (1 + gt)
        ebit  = rev * ebit_margin
        nopat = ebit * (1 - tax)
        dnwc  = nwc_pct * (rev - rev_prev)
        nopats.append(nopat)
        fcffs.append(nopat + da_pct * rev - capex_pct * rev - dnwc)
    rev5   = rev
    nopat6 = rev5 * (1 + tg) * ebit_margin * (1 - tax)

    # 2.4 WACC, bounded [wacc_floor (input, default 6%), 15%]
    market_cap = price * shares_m
    # --- beta: industry unlevered beta, relevered, beats company beta
    if "target_dv" in inp:
        w_d            = float(inp["target_dv"])
        w_e            = 1.0 - w_d
        de_for_beta    = w_d / w_e if w_e > 0 else 0.0
        weights_source = "target capital structure (input)"
    else:
        V0             = market_cap + total_debt
        w_d            = total_debt / V0 if V0 else 0.0
        w_e            = market_cap / V0 if V0 else 1.0
        de_for_beta    = total_debt / market_cap if market_cap else 0.0
        weights_source = "current market cap / book debt (market-value weights)"
    if "beta_u" in inp:
        beta        = float(inp["beta_u"]) * (1 + de_for_beta)
        beta_source = (f"industry median unlevered beta {inp['beta_u']}, "
                       f"relevered at D/E {de_for_beta:.3f}")
        notes.append(f"beta: {beta_source} -> {beta:.4f}")
    elif "beta" in inp:
        beta        = inp["beta"]
        beta_source = "company beta (input)"
    else:
        beta        = 1.0
        beta_source = "fallback"
        notes.append("beta unavailable — fell back to 1.00")
    coe = rf + beta * erp

    # --- cost of debt (P9: market yield when debt is material)
    if total_debt < 0.01 * market_cap:
        cod        = rf + 0.015
        cod_source = "Rf+1.5% (debt <1% of market cap)"
        notes.append("debt <1% of market cap — CoD set to Rf+1.5%")
    else:
        if "avg_total_debt" in inp:
            avg_debt = inp["avg_total_debt"]
        else:
            avg_debt = total_debt
            notes.append("avg_total_debt not given — CoD uses "
                         "end-of-period total debt")
        cod        = inp["ttm_interest"] / avg_debt if avg_debt else rf + 0.015
        cod_source = "TTM interest / average total debt"
        if "cod_market" in inp:
            if total_debt >= 0.10 * (market_cap + total_debt):
                cod        = float(inp["cod_market"])
                cod_source = "market yield (input; debt material >=10% of EV proxy)"
                notes.append(f"CoD: market yield {cod:.2%} used (debt material)")
            else:
                notes.append("cod_market given but debt <10% of EV proxy — "
                             "house interest/average-debt proxy retained")
    if coe < cod:
        notes.append(
            f"WARNING: cost of equity {coe:.2%} < pre-tax cost of debt "
            f"{cod:.2%} (beta {beta:.4f} may reflect an anomalously low / "
            f"bond-proxy regime)"
        )
    wacc_raw   = w_e * coe + w_d * cod * (1 - tax)
    wacc_floor = float(inp.get("wacc_floor", 0.06))
    wacc       = clamp(wacc_raw, wacc_floor, 0.15)
    if wacc != wacc_raw:
        notes.append(f"WACC {wacc_raw:.2%} hit guardrail, clamped to {wacc:.2%}")
    if wacc <= tg:
        raise ValueError(f"WACC {wacc:.2%} <= terminal growth {tg:.2%} — "
                         f"terminal value undefined")

    # 2.5 terminal value (P3: key value driver formula; P1: implied RONIC)
    fcff6_gordon = fcffs[-1] * (1 + tg)
    ir_implied   = 1 - fcff6_gordon / nopat6 if nopat6 else None
    if ir_implied is not None and ir_implied > 0.01:
        implied_ronic = tg / ir_implied
    else:
        implied_ronic = None
        notes.append("Gordon-implied reinvestment rate <= 1% — implied RONIC "
                     "not meaningful (terminal FCFF >= NOPAT)")
    # RONIC selection. An explicitly supplied RONIC always governs.
    # Otherwise the default follows methodology §2.5: with invested
    # capital available, fade halfway from current ROIC toward WACC; with
    # no invested capital, use the Gordon-implied RONIC itself — at that
    # RONIC the KVD and Gordon forms are identical, so the terminal value
    # only moves when a RONIC assumption is actually stated.
    # Normalized base NOPAT uses the gated ebit_margin, which may be the
    # 3-year average rather than the TTM margin — label it as such, not
    # "TTM ROIC".
    normalized_nopat     = rev0 * ebit_margin * (1 - tax)
    normalized_base_roic = (normalized_nopat / float(inp["invested_capital"])
                            if inp.get("invested_capital") else None)
    if "ronic" in inp:
        ronic        = float(inp["ronic"])
        ronic_source = "input"
    elif normalized_base_roic is not None:
        ronic        = (normalized_base_roic + wacc) / 2
        ronic_source = "default: halfway fade, normalized base ROIC -> WACC"
        notes.append(f"ronic not given — defaulted to {ronic:.2%} (halfway "
                     f"fade from normalized base ROIC {normalized_base_roic:.2%} "
                     f"(gated margin) to WACC)")
    elif implied_ronic is not None:
        ronic        = implied_ronic
        ronic_source = ("default: Gordon-implied RONIC (KVD == Gordon at "
                        "this RONIC; no fade applied)")
        notes.append(f"ronic not given — set to the Gordon-implied "
                     f"{ronic:.2%}; terminal value is unchanged from the "
                     "Gordon form until a RONIC is stated (supply ronic "
                     "or invested_capital to apply a fade)")
    else:
        ronic        = wacc + 0.05
        ronic_source = "default: WACC + 5pp (implied RONIC unavailable)"
        notes.append(f"ronic not given — defaulted to WACC + 5pp = {ronic:.2%}")
    if ronic <= tg:
        notes.append(f"RONIC {ronic:.2%} <= terminal growth — floored at "
                     f"{tg + 0.01:.2%} for the KVD formula")
        ronic = tg + 0.01
    # Guardrail: the KVD form cannot represent a terminal year whose implied
    # reinvestment is non-positive (model FCFF >= NOPAT, e.g. D&A persistently
    # above capex or negative-NWC inflow). Forcing an assumed RONIC there
    # manufactures a fair-value change out of a build artifact, so unless the
    # caller stated a RONIC explicitly (or an invested-capital fade applies),
    # the Gordon form is retained for the run and the inapplicability is
    # flagged as load-bearing.
    kvd_inapplicable = (tv_method == "kvd" and "ronic" not in inp
                        and normalized_base_roic is None and implied_ronic is None)
    if kvd_inapplicable:
        tv             = fcff6_gordon / (wacc - tg)
        tv_method_used = "gordon (KVD inapplicable: non-positive implied reinvestment)"
        notes.append("LOAD-BEARING: terminal-year net investment is "
                     "non-positive in the model build (FCFF >= NOPAT), so "
                     "the key value driver formula cannot be applied with a "
                     "default RONIC — Gordon terminal value retained for "
                     "this run; supply ronic explicitly to force KVD")
    elif tv_method == "kvd":
        tv             = nopat6 * (1 - tg / ronic) / (wacc - tg)
        tv_method_used = "kvd"
    else:
        tv             = fcff6_gordon / (wacc - tg)
        tv_method_used = "gordon"
        notes.append("terminal value: Gordon form (Gordon-TV reproduction)")

    pv_fcff  = sum(f / (1 + wacc) ** (t + 1) for t, f in enumerate(fcffs))
    pv_tv    = tv / (1 + wacc) ** 5
    ev_nomid = pv_fcff + pv_tv
    tv_share = pv_tv / ev_nomid if ev_nomid else None
    if tv_share is not None and tv_share > 0.75:
        notes.append(f"continuing value is {tv_share:.0%} of EV (>75% — Ch. 9 flag)")
    # P6: mid-year discounting adjustment
    ev     = ev_nomid * (1 + wacc) ** 0.5 if midyear else ev_nomid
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
        "methodology_version": METHODOLOGY_VERSION,
        "g1":                  g1,
        "g_rates":             g_rates,
        "fcff":                fcffs,
        "wacc":                wacc,
        "wacc_raw":            wacc_raw,
        "cost_of_equity":      coe,
        "cost_of_debt":        cod,
        "cod_source":          cod_source,
        "beta":                beta,
        "beta_source":         beta_source,
        "wacc_weights":        {"debt":   w_d,
                                "equity": w_e,
                                "source": weights_source},
        "tv_method":           tv_method_used,
        "ronic":               ronic,
        "ronic_source":        ronic_source,
        "implied_ronic_gordon": implied_ronic,
        "terminal_value":      tv,
        "tv_share_of_ev":      tv_share,
        # Exit-multiple cross-check (diagnostic only): TV over terminal-year
        # EBITDA implied by the model's own margin/D&A assumptions.
        "implied_terminal_ev_ebitda": (
            tv / (rev5 * (1 + tg) * (ebit_margin + da_pct))
            if ebit_margin + da_pct > 0 else None),
        "midyear_adjustment":  bool(midyear),
        "enterprise_value":    ev,
        "terminal_growth":     tg,
        "preferred_stock":     preferred_stock,
        "minority_interest":   minority_interest,
        "normalized_base_roic": normalized_base_roic,
        "net_debt":            net_debt,
        "fair_value":          fv,
        "upside_pct":          upside,
        "margin_of_safety_pct": mos,
        "notes":               notes,
    }

    # P7: invested capital — ROIC outputs + economic-profit identity check.
    # Identity (App. B): EV (end-of-year discounting) == IC_0 + PV(all EP).
    # Explicit years use the model's NOPAT/FCFF; the tail uses the same
    # steady state as the terminal value (NOPAT grows at g, reinvestment
    # g/RONIC of NOPAT), so any gap is an input inconsistency, not method.
    if "invested_capital" in inp:
        ic0      = float(inp["invested_capital"])
        ronic_ep = ronic if tv_method_used == "kvd" else implied_ronic
        ics, eps = [ic0], []
        for t in range(5):
            eps.append(nopats[t] - wacc * ics[-1])
            ics.append(ics[-1] + (nopats[t] - fcffs[t]))
        out["roic_y1"] = nopats[0] / ic0 if ic0 else None
        out["roic_y5"] = nopats[4] / ics[4] if ics[4] else None
        if ronic_ep is None or ronic_ep <= tg:
            out["ep_check_gap_pct"] = None
            notes.append("EP identity check skipped — no usable RONIC for "
                         "the terminal EP tail (see terminal-value notes)")
        else:
            pv_ep = sum(e / (1 + wacc) ** (t + 1) for t, e in enumerate(eps))
            nopat_t, ic_t = nopat6, ics[-1]
            t     = 5
            while t < 405:
                t += 1
                ep_t = nopat_t - wacc * ic_t
                pv_ep += ep_t / (1 + wacc) ** t
                ic_t += nopat_t * tg / ronic_ep
                nopat_t *= (1 + tg)
            ev_ep                   = ic0 + pv_ep
            out["ep_check_gap_pct"] = ((ev_ep - ev_nomid) / ev_nomid
                                       if ev_nomid else None)
            if (out["ep_check_gap_pct"] is None
                    or abs(out["ep_check_gap_pct"]) > 0.01):
                notes.append("EP identity check: gap "
                             f"{out['ep_check_gap_pct']} exceeds 1% — invested "
                             "capital is inconsistent with the FCFF build")

    # base-case FCFF CAGR (years 0-5 if fcff_0 given,
    # else years 1-5 of projection)
    fcff_0 = inp.get("fcff_0")
    if fcff_0:
        ratio = fcffs[-1] / fcff_0
        if ratio > 0:
            out["base_fcff_cagr_5y"] = ratio ** (1 / 5) - 1
        else:
            out["base_fcff_cagr_5y"] = None
            notes.append("base FCFF CAGR undefined — FCFF crosses zero "
                         "(negative base or terminal FCFF)")
    else:
        ratio = fcffs[-1] / fcffs[0] if fcffs[0] else 0
        if ratio > 0:
            out["base_fcff_cagr_5y"] = ratio ** (1 / 4) - 1
        else:
            out["base_fcff_cagr_5y"] = None
            notes.append("base FCFF CAGR undefined — projected FCFF crosses zero")
        notes.append("fcff_0 not given — base CAGR computed over projected years 1-5")
    hist = inp.get("hist_fcff")
    if hist and len(hist) == 3:
        if hist[0] > 0 and hist[-1] > 0:
            out["hist_3y_fcff_cagr"] = (hist[-1] / hist[0]) ** (1 / 2) - 1
        else:
            out["hist_3y_fcff_cagr"] = None
            notes.append("hist_3y_fcff_cagr set to None: non-positive FCFF "
                         "endpoint (sign-crossing history has no CAGR)")

    # 3. reverse DCF: bisection on g* in [-10%, +40%] to $0.01/share.
    # Deliberately simpler than the headline model (Gordon terminal,
    # end-of-year discounting) so the implied-growth series stays
    # comparable across runs — documented in methodology.md §3.
    implied           = None
    no_solution_bound = None
    if fcff_0:
        def val_at(gs):
            fs  = [fcff_0 * (1 + gs) ** (t + 1) for t in range(5)]
            tvx = fs[-1] * (1 + tg) / (wacc - tg)
            evx = (sum(f / (1 + wacc) ** (t + 1)
                       for t, f in enumerate(fs))
                   + tvx / (1 + wacc) ** 5)
            return (evx - total_debt + cash - preferred_stock
                    - minority_interest) / shares_m

        lo, hi = -0.10, 0.40
        v_lo, v_hi = val_at(lo), val_at(hi)
        if fcff_0 < 0:
        # Value falls as growth rises off a negative base; no admissible
        # growth rate expresses the price (§3.1 automatic fail).
            no_solution_bound = "negative_fcff_0"
            notes.append("reverse DCF: no solution — FCFF_0 is negative, so "
                         "no admissible growth rate reaches the price")
        elif v_lo <= price <= v_hi:
            for _ in range(100):
                mid = (lo + hi) / 2
                if abs(val_at(mid) - price) < 0.01:
                    break
                if val_at(mid) < price:
                    lo = mid
                else:
                    hi = mid
            implied = (lo + hi) / 2
        elif price < v_lo:
            no_solution_bound = "below_lower"
            notes.append(f"reverse DCF: no solution below the -10% bound — "
                         f"even -10%/yr values at ${v_lo:,.2f} vs price "
                         f"${price:,.2f} (market prices a steeper decline "
                         f"than the model floor)")
        else:
            no_solution_bound = "above_upper"
            notes.append(f"reverse DCF: no solution above the +40% bound — "
                         f"even +40%/yr values at ${v_hi:,.2f} vs price "
                         f"${price:,.2f}")
        out["implied_5y_fcff_cagr"]      = (implied if implied is not None
                                            else "outside bisection range")
        out["reverse_no_solution_bound"] = no_solution_bound
    elif fcff_0 is not None:
        out["implied_5y_fcff_cagr"]      = "outside bisection range"
        out["reverse_no_solution_bound"] = "zero_fcff_0"
        notes.append("reverse DCF: no solution — FCFF_0 is zero")
    else:
        notes.append("fcff_0 not given — reverse DCF skipped")

    # §3.1 screen verdict, mechanical: each leg reported separately;
    # voiding the history anchor is a stated input, never inferred here.
    hist_void = bool(inp.get("hist_anchor_void", False))
    hist_cagr = out.get("hist_3y_fcff_cagr")
    base_cagr = out.get("base_fcff_cagr_5y")
    if hist_void:
        history_leg = "void"
        reason      = inp.get("hist_anchor_void_reason", "no reason stated")
        notes.append(f"screen: history anchor voided ({reason}) — verdict "
                     f"rests on the base-path leg")
    elif implied is None or hist_cagr is None:
        history_leg = "unavailable"
    else:
        history_leg = "pass" if implied <= hist_cagr else "fail"
    if implied is None or base_cagr is None:
        base_leg = "unavailable"
    else:
        base_leg = "pass" if implied <= base_cagr else "fail"
    if fcff_0 is None:
        verdict = "indeterminate"
    elif implied is None and no_solution_bound == "below_lower":
        # Price below the -10%/yr floor: passes the growth screen, but is a
        # distress/deep-value check, not a clean pass (§3.1).
        verdict = "pass-below-floor"
    elif implied is None:
        verdict = "fail-no-solution"
    elif "pass" in (history_leg, base_leg):
        verdict = "pass"
    elif "fail" in (history_leg, base_leg):
        verdict = "fail"
    else:
        verdict = "indeterminate"
    out["screen"] = {
        "verdict":           verdict,
        "history_leg":       history_leg,
        "base_path_leg":     base_leg,
        "hist_anchor_void":  hist_void,
        "no_solution_bound": no_solution_bound,
    }

    return _strict_json(out)


if __name__ == "__main__":
    toks     = sys.argv[1:]
    if "-h" in toks or "--help" in toks:
        print(__doc__)
        sys.exit(0)
    out_path = None
    if "--out" in toks:
        i = toks.index("--out")
        if i + 1 >= len(toks):
            raise SystemExit("usage: python3 dcf_standard.py inputs.json "
                             "[--out output.json]")
        out_path = toks[i + 1]
        toks     = toks[:i] + toks[i + 2:]
    if len(toks) != 1:
        raise SystemExit("usage: python3 dcf_standard.py inputs.json "
                         "[--out output.json]")
    with open(toks[0]) as f:
        inp = json.load(f)
    text = json.dumps(run(inp), indent=2, allow_nan=False)
    if out_path:
        with open(out_path, "w") as f:
            f.write(text)
        print(f"wrote {out_path}", file=sys.stderr)
    print(text)
