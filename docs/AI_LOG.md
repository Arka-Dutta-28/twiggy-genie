# AI usage log

| Date | Agent | Task | Accepted | Rejected or fixed by hand |
|---|---|---|---|---|
| 2026-12-21 | pro (Claude, Pro) | T5 guardrails, T7 eval grader | Diet rules from dataset fields, allergen synonyms, injection list (8 restaurants), grader on Genie's event stream, metric denominators over all N | Own test table had a wrong column (caught by the first run, fixed); eval script dropped the partial transcript on a crash and capped timeout latency (fixed before tests) |
| 2026-12-22 | pro (Claude, Pro) | tests/__init__.py, docs/WALKTHROUGH.md (guardrails, evals) | Package marker with a path line so codex's bare imports still work (checked on a scratch merge: 41 tests OK) | First version of the marker broke codex's imports under discovery (caught in the scratch merge, fixed) |
