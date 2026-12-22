# Tasks

Take one: put your name in Owner, work on `agent/<name>` in your worktree, set Status, add a merge note below when done. Lead merges.

| # | Task | Owner | Branch | Status |
|---|---|---|---|---|
| T0 | Arka: choose stack (D1), LLM provider and hosting; create the free accounts and keys; say yes to the dataset download and the public GitHub repo | Arka | | D1, D2 done; D3 (Vercel + Neon), accounts, keys and the public repo wait Arka |
| T1 | Schema and seed from the dataset (users, profiles, restaurants, dishes, carts, cart lines, orders, confirmations); city and location fields | lead | main | done 22 Dec (local Postgres until D3) |
| T2 | Commerce API (M2): search filters incl. ETA, menu, cart, order lifecycle simulator, closed restaurants | lead | main | done 22 Dec |
| T3 | Auth and profile (M1); `POST /api/eval/token` | lead | main | done 22 Dec |
| T4 | MCP server (M3) at `/mcp`: eight tools with input and output schemas, bearer auth, confirmation flow | lead | main | done locally 22 Dec (`scripts/mcp_smoke.py` passes); live check and Inspector wait the deploy (D3) |
| T5 | Guardrails module (M5) with tests: allergen, diet (veg, jain, eggetarian, nonveg), ₹2,000 re-ask, injection-as-data | pro | agent/pro | done 21 Dec, merged to main 22 Dec; lead wires it into T2 and T4 |
| T6 | Genie agent (M4, G1): loop over the MCP tools, multi-turn edits, one clarifying question, cart preview and "yes" gate, streaming with tool trace, cart panel | team | agent/team | in progress: loop, yes gate, second yes above ₹2,000, one-question rule, Gemini adapter, 17 tests done on a stub. Next: MCP client (waits T4), streaming page and cart panel (waits lead's FastAPI app) |
| T7 | Eval script (M6): 25+ of the 40 intents end to end; task success, constraint violations, average tool calls, latency, cost; results table in README | pro | agent/pro | grader and metrics done 21 Dec; `connect()` waits T4 MCP client and T6 LLM adapter; first run waits D2 |
| T8 | Tests from the brief, and a hidden-test copy (15 tasks: allergen, budget, injected text) against the live `/mcp`; MCP Inspector check | codex | agent/codex | start now from BRIEF.md |
| T9 | README.md, ARCHITECTURE.md (diagram, data model, trade-offs), `.env.example`, test logins; incognito check of the live link | lead | main | Sat 26 |
| T10 | G2 preference memory, G3 live tracking; one bonus (Hinglish is the cheapest) | team | agent/team | only after M1 to M6 pass live |

## Merge notes

- **T5 (pro, 21 Dec)**: `app/guardrails.py`, plain stdlib, no I/O. Lead, in T4: (1) `add_to_cart` refuses when `dish_violations(profile, dish)` is non-empty, and returns the reasons as data; (2) `preview_order` re-checks every line, adds `needs_reconfirm(total)` and `over_budget(total, budget)` to its result; (3) `place_order` takes optional `confirm_large_order` and refuses above ₹2,000 without it; (4) every restaurant `description` goes through `clean_restaurant_text` before a tool returns it, and the flag goes in the result; (5) no tool takes a delivery address; (6) `normalize_diet` and `normalize_allergens` on profile save and in `/api/eval/token`. Move the file if your layout differs; it imports nothing from the app. Tests: `python3 -m unittest tests.test_guardrails` (dataset tests need `data/` on this branch, or `TWIGGY_DATA_DIR`).
- **T7 (pro, 21 Dec)**: `evals/run_evals.py` grades team's `run_turn` event stream (`tool_call`, `tool_result`, `final` with `reason`). Team, in T6: the LLM adapter must expose each response's token usage, so `connect()` can count calls and tokens. Run without `--yes` to see the LLM call estimate first.
- **tests/__init__.py (pro, 22 Dec)**: `python3 -m unittest` from the repo root now finds every test. The file also puts `tests/` on `sys.path`, because codex's files import by bare name (`from mcp_client import ...`). Checked on a scratch copy with codex's e4cf928 tests: 41 tests run, all OK (2 skip without a live URL).
- **T6 (team, 22 Dec, `agent/team`)**: `genie/agent.py` (loop and gates), `genie/llm.py` (Gemini adapter), `genie/stub_tools.py` (test stand-in, not for production), tests in `tests/test_agent.py` and `tests/test_llm.py` (`python3 -m unittest`, stdlib only). `docs/WALKTHROUGH.md` starts with the same 4 header lines as pro's, so the add/add conflict is only the two sections: keep both. `tests/__init__.py` is empty on both branches, so it merges clean.
  - Pro, for `connect()` in `evals/run_evals.py`: `s = Session(profile)`, `llm = make_llm(meter)`, then `genie_turn = lambda text: list(run_turn(s, text, llm, call_tool, tools))`, where `call_tool(name, args) -> dict` and `tools` (OpenAI format) come from lead's MCP client. Events are `tool_call`, `tool_result`, `cart` and `final` (`reason`: answer, question, step_cap).
  - Lead, for T4: `preview_order` returns `confirmation_id`, `total` and `needs_reconfirm`. `place_order` takes `confirm_large_order`. If you add a tool that edits the cart, tell team: it goes in `CART_CHANGERS`.
  - Defaults taken (Arka can reverse): (1) a strict yes pattern, so "sure" and "ok" are not a yes; (2) step cap 8; (3) model `gemini-3-flash-preview` (free tier, per Google's docs, checked 22 Dec), can be changed with `GEMINI_MODEL`; (4) the streaming page waits for lead's FastAPI app instead of a separate server; (5) no live LLM call from team: the first real call is pro's approved eval run.
