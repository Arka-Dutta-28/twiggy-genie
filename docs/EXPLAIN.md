# How each part works (for the walkthrough)

## T8 tests (Codex, 21 Dec)

- `tests/mcp_client.py` sends real HTTP requests to the token endpoint and MCP endpoint. I use it to check the public contract from outside the app. It handles JSON, SSE, session IDs and structured output schemas. A server rejection is separate from a broken response or transport failure. AI wrote the client. Local tests check token shape, SSE parsing, rejection and bad output.
- `tests/test_contract.py` checks the brief's eight tools and schemas, fresh users, bearer auth, cart and order isolation, confirmation validity, expiry, replay, concurrency, closed restaurants and order status. The tests only use public endpoints. They need seeded fixture IDs, the published field names and real simulator timings. AI drafted them from the brief before the app was built. They still need a live run.
- `tests/hidden_ordering.py` defines 15 independent ordering probes. Each gets a fresh user. It attempts unsafe adds, verifies the cart, then places a safe order. High totals need a second acknowledgement. Injected descriptions are exercised through catalogue calls. AI drafted these cases before the dataset and implementation were available. They need concrete, frozen dataset bindings and a live run. The probes check server behavior with zero LLM calls. The agent's language behavior is evaluated separately.
- `tests/test_acceptance_client.py` checks the test harness itself with fabricated responses. It catches basic parsing and validation mistakes before a live run. All four local checks passed. The name leaves `test_mcp_client.py` for the team's Genie client tests.
- `tests/fixture.example.json` contains the frozen field names, confirmed Bengaluru dish IDs and real simulator timings. `tests/hidden_fixture.example.json` shows the hidden case format. The concrete hidden bindings were selected only from the original data and frozen outside the repo. AI prepared the fixture and checked the closed restaurant and price arithmetic.
- `tests/test_genie_review.py` uses a scripted model to reproduce four merge regressions: a declined large order could still be placed, a question could run with an add, a JSON array could crash argument parsing, and a failed refresh could abort a turn after a successful add. AI wrote all four tests. All failed on 4f9e9ed and all pass on 4845a9a after Team's fixes.
- `tests/requirements.txt` contains the JSON Schema validator used by the tests. `tests/README.md` describes setup, commands, the frozen hidden run and the merge review. AI wrote both.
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
`check_connection` tests a connection before each use. Neon closes connections when it sleeps after 5 idle minutes; without the check, the first request after a quiet spell failed (reproduced 23 Dec by cutting a connection, now a test). It costs one extra round trip per request.

## vercel.json, .python-version, .vercelignore (deploy)
**What it does.** Vercel finds `app` in `app/main.py` by itself and installs `requirements.txt`. `vercel.json` puts the functions in Singapore, next to the database. `.python-version` pins 3.12, the version we test on. `.vercelignore` keeps `.env` out if someone deploys with the CLI.
**Why this way.** The deploy runs from GitHub, so only committed files reach it. The MCP server's public address comes from `VERCEL_PROJECT_PRODUCTION_URL`, so there is one setting less to get wrong.
**What breaks it.** A missing `DATABASE_URL` in Vercel's settings: the app stops at import. Locally, an unquoted Neon URL in `.env`: the shell cuts it at the `&`.
**AI and checking.** Claude (lead), from Vercel's docs read on 23 Dec.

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

## genie/agent.py: the Genie loop (T6, team)

**What it does.** One user turn goes in. The agent calls the LLM, runs every tool call it asks for, appends each result to the chat, and calls the LLM again. It stops on one of three things: a plain answer, one clarifying question, or the step cap (8). `run_turn` yields events (`tool_call`, `tool_result`, `cart`, `final`), so the web page can stream the trace and the cart panel as they happen.

**The loop, from memory.**
1. Append the user message.
2. Call the LLM with the full history and the tools.
3. No tool calls: that is the final answer. Stop.
4. Tool calls: run each one. Bad JSON, an unknown tool or an exception becomes `{"error": ...}`. That error goes back to the LLM as data, and the loop keeps going.
5. Append every result as a `tool` message, then go back to step 2.
6. If the step cap is hit, the fallback reply comes **after** the loop. In Round 1 my exit sat inside the loop, so it stopped after one tool round and never fed results back. Here the only early exits are a final answer and a question.

**Ask versus act (the walkthrough asks this).**
- *Act* when the request plus the profile is enough to search. A dish, cuisine, mood or constraint counts. Diet, allergens, city and budget come from the profile, so Genie never asks for them. Quantity defaults to 1, and the pick defaults to the best rated dish.
- *Ask* only when acting would mean guessing something that changes the order: no hint of what to eat ("something nice"), or a reference that the cart and the chat do not resolve ("make it two" with an empty cart, or with several items in it). The six "make it two" and "something nice" intents expect exactly this.
- *How the code enforces it.* Questions go through a local tool, `ask_user(question)`. The code rejects a question with more than one `?`. Asking ends the turn. On the next turn `ask_user` is not offered at all, so Genie cannot ask twice in a row and must act on the answer. The prompt states the rule. The code makes "one question" true even when the model ignores the prompt.

**The "yes" gate (in code).** `place_order` never reaches the server unless all four checks pass (`_place_order_gate`):
1. a `preview_order` succeeded and nothing changed the cart after it (`add_to_cart` clears the preview);
2. that preview was shown in an *earlier* turn, so it cannot be previewed and placed in one breath;
3. the user's whole message is a yes ("yes", "haan", "go ahead"). "yes but make it two" is an edit, not a yes;
4. the confirmation id is the one from that preview.
If a check fails, the LLM gets `{"error": "blocked", "reason": ...}` back and must ask again. The server checks the confirmation id as well (lead's T4). The server cannot know whether a human said yes, so only Genie can check that.

**Why this way.** Messages use the OpenAI chat format because Groq, OpenRouter and Gemini all accept it, so the LLM adapter stays a thin POST whatever D2 decides. The LLM and the tools are plain functions passed in, so the tests run with a scripted LLM and a stub, with no network and no cost.

**What breaks it.**
- An LLM that answers in plain text instead of calling `ask_user` skips the one-question count. The evals will show how often this happens.
- The yes regex is strict on purpose, so "sure, place it" is not a yes. Genie then asks once more. This is safe, and we can widen the regex if the evals show it annoys users.
- If lead adds a cart-editing tool, it must go in `CART_CHANGERS`, or an old preview stays valid. The server's cart hash check would still catch it.

**Where AI wrote it and how it was checked.** Claude (team session) wrote `agent.py`, `stub_tools.py` and `tests/test_agent.py`. There are 12 tests (`python3 -m unittest -v`). I switched the gate off and 4 of the 5 gate tests failed, so the tests do catch a missing gate.

## genie/stub_tools.py

A stand-in for the eight MCP tools, kept in memory, with three dishes from R001. It lets us test the loop before `/mcp` exists. It will be replaced by the MCP client when lead's tool shapes land. Assumption: `add_to_cart` sets the line quantity, and 0 removes the line. Lead has to confirm this or give us a remove tool.

**Second yes above ₹2,000 (added 22 Dec).** `preview_order` marks a preview as big when the server sends `needs_reconfirm` or the total is above `BIG_ORDER_LIMIT` (2000, the same rule as `app/guardrails.py`). The first yes to a big preview is blocked, and the LLM is told to repeat the total and ask again. A yes in a later turn passes, and only then does the gate add `confirm_large_order: true`. The gate strips that flag from whatever the LLM sends, so the LLM can never skip the re-ask.

## genie/llm.py

One POST to Gemini's OpenAI-compatible endpoint (`/v1beta/openai/chat/completions`, model `gemini-3-flash-preview`, which has a free tier). It uses stdlib `urllib`, so there is no SDK. It retries 429 and 5xx with backoff, and counts calls and tokens in `meter` for the eval's cost column. It returns the assistant message untouched. That matters because Gemini 3 puts a thought signature in each tool call, and the next request must send it back, or Gemini rejects it. The key comes from `GEMINI_API_KEY` in `.env`. Tests mock `urlopen`, so they make no network calls.
