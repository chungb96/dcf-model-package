# Valuation instructions

The valuation workflow lives in the `stock-valuation` skill (`skills/stock-valuation/SKILL.md`) — that is the canonical checklist. This file exists so the package reads standalone; for the actual steps, read the skill.

Quick map:
1. Check `valuations/` for an existing report → refresh vs rebuild.
2. Categorize into one methodology (bank / utility / standard).
3. Check `financial-data/<ticker>.md` (verify freshness vs next earnings date); if stale/missing, use the `sec-filing-pull` skill.
4. Run the matching script in `scripts/`; save inputs/outputs to `dcf-history/`.
5. Report bear / base / bull with stated assumptions (use `scripts/dcf_scenarios.py`); keep the reverse DCF.
6. Write the report into `valuations/`. Analysis only — never a recommendation.
