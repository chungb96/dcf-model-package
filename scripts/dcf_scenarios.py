#!/usr/bin/env python3
"""Run bear/base/bull scenarios for a DCF valuation.

Usage:
    python3 dcf_scenarios.py scenarios.json [--model standard|hypergrowth]

scenarios.json:
    {
      "model": "standard",   # or "hypergrowth"; --model flag overrides
      "base_inputs": "path/to/base_inputs.json",
      "weights": {"Bear": 0.25, "Base": 0.50, "Bull": 0.25},   # optional
      "scenarios": [
        {"label": "Base", "overrides": {}},
        {"label": "Bear", "overrides": {"beta": 1.3}},
        {"label": "Bull", "overrides": {"ebit_margin": 0.2213}}
      ]
    }

Each scenario re-runs the model with the base inputs plus its overrides
(any input key, e.g. beta, ebit_margin, tax_rate, fcff_0, stage1_growth,
ronic, beta_u, target_dv). Prints a comparison table and JSON. Terminal
growth stays at the methodology default 2.5% unless a scenario
states a tg override (flagged in that run's notes).

Also reports a probability-weighted fair value (methodology.md Ch. 8/11). Weights come from the spec's "weights" map or a per-scenario
"weight" key; when neither is given and the scenarios are labeled
Bear/Base/Bull, the default is 25% / 50% / 25%. Weights are normalized to
sum to 1. Rows also carry the diagnostics (continuing-value share,
RONIC, EP identity-check gap) when the model produces them.
"""
import json
import sys

from dcf_standard import run as run_standard
from dcf_hypergrowth import run as run_hypergrowth

DEFAULT_WEIGHTS = {"bear": 0.25, "base": 0.50, "bull": 0.25}


def main():
    toks       = sys.argv[1:]
    model_flag = None
    if "--model" in toks:
        i = toks.index("--model")
        if i + 1 >= len(toks):
            print("error: --model requires a value "
                  "(standard|hypergrowth)", file=sys.stderr)
            sys.exit(2)
        model_flag = toks[i + 1]
        toks       = toks[:i] + toks[i + 2:]
    if len(toks) != 1:
        print(__doc__)
        sys.exit(1)
    with open(toks[0]) as f:
        spec = json.load(f)
    model = model_flag or spec.get("model", "standard")
    if model not in ("standard", "hypergrowth"):
        print(f"error: unknown model {model!r} — expected "
              f"'standard' or 'hypergrowth'", file=sys.stderr)
        sys.exit(2)
    run = run_hypergrowth if model == "hypergrowth" else run_standard
    with open(spec["base_inputs"]) as f:
        base = json.load(f)

    spec_weights = {k.lower(): float(v)
                    for k, v in spec.get("weights", {}).items()}
    rows = []
    for sc in spec["scenarios"]:
        inp = dict(base)
        inp.update(sc.get("overrides", {}))
        out = run(inp)
        row = {
            "label":      sc["label"],
            "overrides":  sc.get("overrides", {}),
            "wacc":       round(out["wacc"], 4),
            "fair_value": round(out["fair_value"], 2),
            "upside_pct": round(out["upside_pct"], 4),
            "margin_of_safety_pct": (round(out["margin_of_safety_pct"], 4)
                                     if out.get("margin_of_safety_pct") is not None
                                     else None),
        }
        for key in ("tv_method", "tv_share_of_ev", "ronic",
                    "implied_ronic_gordon", "ep_check_gap_pct"):
            if out.get(key) is not None:
                v        = out[key]
                row[key] = round(v, 4) if isinstance(v, float) else v
        w = sc.get("weight", spec_weights.get(sc["label"].lower()))
        if (w is None and sc["label"].lower() in DEFAULT_WEIGHTS
                and not spec_weights):
            w = DEFAULT_WEIGHTS[sc["label"].lower()]
        if w is not None:
            row["weight"] = float(w)
        rows.append(row)

    print(f"{'Scenario':<10} {'WACC':>7} {'Fair value':>11} "
          f"{'Upside':>8} {'MoS':>8}  Changed inputs")
    for r in rows:
        chg = ", ".join(f"{k}={v}" for k, v in r["overrides"].items()) or "(base)"
        print(f"{r['label']:<10} {r['wacc'] * 100:>6.2f}%"
              f" {r['fair_value']:>11.2f}"
              f" {r['upside_pct'] * 100:>+7.1f}%"
              f" {(r['margin_of_safety_pct'] * 100
                   if r['margin_of_safety_pct'] is not None
                   else float('nan')):>+7.1f}%  {chg}")

    weighted = None
    if rows and all("weight" in r for r in rows):
        tot = sum(r["weight"] for r in rows)
        if tot > 0:
            weighted = sum(r["weight"] * r["fair_value"] for r in rows) / tot
            wdesc    = ", ".join(f"{r['label']} {r['weight'] / tot:.0%}"
                              for r in rows)
            print(f"\nProbability-weighted fair value ({wdesc}): ${weighted:,.2f}")

    print()
    print(json.dumps(rows, indent=2, allow_nan=False))
    if weighted is not None:
        print(json.dumps({"weighted_fair_value": round(weighted, 2)}, indent=2))


if __name__ == "__main__":
    main()
