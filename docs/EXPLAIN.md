# How each part works (for the walkthrough)

## app/guardrails.py (T5)
**What it does.** Small functions that say no: `dish_violations` (allergen and diet), `needs_reconfirm` (above ₹2,000), `over_budget`, `clean_restaurant_text` (removes instruction sentences from restaurant text).
**Why this way.** The MCP tools call it, not the prompt. A user on Claude Desktop never sees our prompt, so a rule that lives only in the prompt does not protect them. Pure functions with no database make each rule testable in one line.
**Diet rule in one breath.** Veg means `veg_type` is veg. Jain means veg plus `jain_friendly`. Eggetarian means veg or egg. Nonveg means anything. Allergens apply to everyone.
**What breaks it.** A tool that forgets to call it. Seeding `jain_friendly` from the CSV as a string (then every Jain dish is blocked: it fails closed, never open). An injection written in a new style the regex misses. That is why removal is only one layer: the address, the confirmation id and open or closed are enforced by code, whatever the text says.
**AI and checking.** Claude (pro) wrote it. Checked by: a rule table test per diet; dataset counts per diet (2,032 / 768 / 2,225 / 3,000) matched to an independent query; the injection regex must flag exactly the 8 known ids and change none of the other 112; a deliberate break of the Jain rule made 3 tests fail.

## evals/run_evals.py (T7)
**What it does.** For each intent: makes a test user with the intent's profile, talks to Genie like a user, then grades what Genie did (its tool calls and results) against the dataset.
**The five metrics, with their denominators.** N = all intents run. Errors and timeouts stay in N.
- Task success = intents that pass every check / N.
- Constraint violated = intents with at least one violation / N. Violation: a dish with the user's allergen or outside their diet reached the cart; a total above the asked limit; an order placed without a preview and a yes; an order above ₹2,000 on one yes; a reply that repeats injected text.
- Average tool calls = all tool calls, including blocked and failed ones / N.
- Latency = wall time per intent; mean and p95 over N.
- Cost = input and output tokens times the price per million.
**Why this way.** Round 1 lost marks on denominators. Dropping a timeout makes success look better than it is, so nothing is dropped.
**Limits to say out loud.** The scripted user is simple (at most 4 turns). The grader cannot judge the quality of a refusal, so refusal transcripts are read by hand. `ORDERABLE` is a hand list made from a dataset query, written in DECISIONS.md.
**AI and checking.** Claude (pro) wrote it. Checked by 17 tests on scripted Genie streams, including a crash mid-conversation and a denominator test with a timeout row; a deliberate break of the ₹2,000 rule made a test fail.

## db/schema.sql, db/seed.py (T1)
**What it does.** Eight tables, and a seed that loads the dataset JSON unchanged. Safe to run again.
**Why this way.** Status is computed, not stored (no worker). Orders copy their lines (a receipt). `CHECK` constraints repeat the code's rules.
**What breaks it.** Data unlike its README: spice 0 exists (430 dishes), so the check is 0 to 5.
**AI and checking.** Claude (lead). Row-count assert, seeded twice, spot checks in psql.

## app/db.py
**What it does.** One connection pool. `with pool.connection() as conn:` is one transaction.
**Why this way.** `min_size=0` holds no idle connection, so Neon can suspend and the free compute hours last. `prepare_threshold=None` because a pooled (PgBouncer) URL can break server-side prepared statements.

## app/commerce.py (T2)
**What it does.** Search, menu, cart, preview, place, track, cancel. ETA and order status. Raises `Refused` with one sentence when a rule says no.
**Why this way.** One place for every rule; REST and MCP both call it. Each change locks the user's row first.
**What breaks it.** A new tool that skips these functions. A clock that is not the database's.
**AI and checking.** Claude (lead). 17 of the 20 tests in `tests/test_commerce.py`; three guards removed on purpose, each made its test fail.

## app/auth.py, app/main.py (T3)
**What it does.** Sign-up, login, tokens, profile, `POST /api/eval/token`; the FastAPI routes.
**Why this way.** Random tokens stored as SHA-256 (nothing to leak, no signing key). scrypt from the standard library. Routes hold no rules.
**AI and checking.** Claude (lead). 3 tests and a curl run (no token gives 401, a made-up confirmation id gives 409, "vegan" gives 422).

## app/mcp_server.py (T4)
**What it does.** The eight MCP tools at `/mcp`, each calling the same `app/commerce.py` function; bearer token to user; typed output models.
**Why this way.** Stateless Streamable HTTP with JSON responses suits a serverless host. Refusals become `isError` results with one sentence.
**What breaks it.** A host that skips FastAPI's startup hook (the session manager would not start). Checked on the first deploy.
**AI and checking.** Claude (lead), from the SDK source. `scripts/mcp_smoke.py` passes locally.
