# Tasks

Take one: put your name in Owner, work on `agent/<name>` in your worktree, set Status, add a merge note below when done. Lead merges.

| # | Task | Owner | Branch | Status |
|---|---|---|---|---|
| T0 | Arka: choose stack (D1), LLM provider and hosting; create the free accounts and keys; say yes to the dataset download and the public GitHub repo | Arka | | open |
| T1 | Schema and seed from the dataset (users, profiles, restaurants, dishes, carts, cart lines, orders, confirmations); city and location fields | lead | main | waits T0 |
| T2 | Commerce API (M2): search filters incl. ETA, menu, cart, order lifecycle simulator, closed restaurants | lead | main | waits T1 |
| T3 | Auth and profile (M1); `POST /api/eval/token` | lead | main | waits T1 |
| T4 | MCP server (M3) at `/mcp`: eight tools with input and output schemas, bearer auth, confirmation flow | lead | main | waits T2, T3 |
| T5 | Guardrails module (M5) with tests: allergen, diet (veg, jain, eggetarian, nonveg), ₹2,000 re-ask, injection-as-data | pro | agent/pro | can start on the dataset fields |
| T6 | Genie agent (M4, G1): loop over the MCP tools, multi-turn edits, one clarifying question, cart preview and "yes" gate, streaming with tool trace, cart panel | team | agent/team | waits T4 shapes (start on a stub) |
| T7 | Eval script (M6): 25+ of the 40 intents end to end; task success, constraint violations, average tool calls, latency, cost; results table in README | pro | agent/pro | after T5 |
| T8 | Tests from the brief, and a hidden-test copy (15 tasks: allergen, budget, injected text) against the live `/mcp`; MCP Inspector check | codex | agent/codex | in progress: harness drafted, 4 local checks passed; waits for schema, dataset, live URL and merges |
| T9 | README.md, ARCHITECTURE.md (diagram, data model, trade-offs), `.env.example`, test logins; incognito check of the live link | lead | main | Sat 26 |
| T10 | G2 preference memory, G3 live tracking; one bonus (Hinglish is the cheapest) | team | agent/team | only after M1 to M6 pass live |

## Merge notes

- 21 Dec, codex / T8 (draft approved for commit): public contract suite and 15 hidden case definitions in `tests/`. Local harness checks pass with `python3 -m unittest discover -s tests -v`. Live suites skipped because the implementation and URL are pending. No production bug rows yet because lead and team have no implementation commits to review.
