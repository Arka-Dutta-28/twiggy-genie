# How each part works (for the walkthrough)

## T8 tests (Codex, 21 Dec)

- `tests/mcp_client.py` sends real HTTP requests to the token endpoint and MCP endpoint. I use it to check the public contract from outside the app. It handles JSON, SSE, session IDs and structured output schemas. A server rejection is separate from a broken response or transport failure. AI wrote the client. Local tests check token shape, SSE parsing, rejection and bad output.
- `tests/test_contract.py` checks the brief's eight tools and schemas, fresh users, bearer auth, cart and order isolation, confirmation validity, expiry, replay, concurrency, closed restaurants and order status. The tests only use public endpoints. They need seeded fixture IDs, the published field names and real simulator timings. AI drafted them from the brief before the app was built. All 17 passed on live build ff39af8, including five-minute expiry and every order status. Inspector 2.13.0 also passed 11 independent client checks.
- `tests/hidden_ordering.py` defines 15 independent ordering probes. Each gets a fresh user. It attempts unsafe adds, verifies the cart, then places a safe order. High totals need a second acknowledgement. Injected descriptions are exercised through catalogue calls. AI drafted these cases before the dataset and implementation were available. All 15 passed on the unchanged frozen fixture at live build ff39af8. The probes check server behavior with zero LLM calls. The agent's language behavior is evaluated separately.
- `tests/test_acceptance_client.py` checks the test harness itself with fabricated responses. It catches basic parsing and validation mistakes before a live run. All four local checks passed. The name leaves `test_mcp_client.py` for the team's Genie client tests.
- `tests/fixture.example.json` contains the frozen field names, confirmed Bengaluru dish IDs and real simulator timings. `tests/hidden_fixture.example.json` shows the hidden case format. The concrete hidden bindings were selected only from the original data and frozen outside the repo. AI prepared the fixture and checked the closed restaurant and price arithmetic.
- `tests/test_genie_review.py` uses a scripted model to reproduce four merge regressions: a declined large order could still be placed, a question could run with an add, a JSON array could crash argument parsing, and a failed refresh could abort a turn after a successful add. AI wrote all four tests. All failed on 4f9e9ed and all pass on 4845a9a after Team's fixes.
- The MCP dependency in the project `requirements.txt` already supplies the JSON Schema validator. `tests/README.md` describes setup, commands, the frozen hidden run and the merge review. AI wrote the test instructions.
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
**Why this way.** Dropping a timeout makes success look better than it is, so nothing is dropped. Genie runs in the eval's own process, built the way `genie/web.py` builds it, so the eval sees every tool call and counts every token. The tools still go over the real `/mcp`.
**The limits on a run.** LLM calls start at least 4.5 seconds apart (D12), and that wait is not in the latency. `paced()` holds both that gap and the call cap (`--max-calls`, 200 by default).
**Limits to say out loud.** The scripted user is simple (at most 4 turns). The grader does not judge what Genie says: a false reason for a refusal, or a swap of the restaurant without a word, still passes. So every transcript is read after a run. Claude read the 25 of each run, and a second Claude agent read all 75 again without the first verdicts. By the script the three runs have 23, 24 and 25 of 25. After reading they have 21, 23 and 25. We fixed Genie after we read these same 25 chats, so the last number is not a test on new requests. `ORDERABLE` is a hand list made from a dataset query, written in DECISIONS.md.
**AI and checking.** Claude (pro) wrote it. Checked by 23 tests. Most use scripted Genie streams: a crash in the middle of a turn, the call cap, a timeout row in the denominators. One grades the 25 real transcripts of 23 Dec again. One checks that the grader's own allergen and diet rule agrees with the guardrail on all 3,000 dishes. Nine rules were broken on purpose, one at a time, and a test failed each time.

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
**What it does.** Search, menu, cart, preview, place, track, cancel. ETA and order status. Raises `Refused` with one sentence when a rule says no. Search leaves out dishes that the user's profile forbids, and `hidden_by_profile` counts them. So Genie can say "your allergy rules these out" and not "there are none". It gives a number and no names, so a client has nothing forbidden to offer.
**Why this way.** One place for every rule; REST and MCP both call it. Each change locks the user's row first.
**What breaks it.** A new tool that skips these functions. A clock that is not the database's. A comparison of a 4-byte float with an exact number: `min_rating=4.7` lost the restaurants rated 4.7 until 25 Dec, and the cast `::real` fixed it.
**AI and checking.** Claude (lead). 20 of the 23 tests in `tests/test_commerce.py`; three guards removed on purpose, each made its test fail.

## app/auth.py, app/main.py (T3)
**What it does.** Sign-up, login, tokens, profile, `POST /api/eval/token`; the FastAPI routes.
**Why this way.** Random tokens stored as SHA-256 (nothing to leak, no signing key). scrypt from the standard library. Routes hold no rules.
**AI and checking.** Claude (lead). 3 tests and a curl run (no token gives 401, a made-up confirmation id gives 409, "vegan" gives 422).

## app/mcp_server.py (T4)
**What it does.** The eight MCP tools at `/mcp`, each calling the same `app/commerce.py` function; bearer token to user; typed output models.
**Why this way.** Stateless Streamable HTTP with JSON responses suits a serverless host. Refusals become `isError` results with one sentence.
**What breaks it.** A host that skips FastAPI's startup hook (the session manager would not start). Vercel runs it: `/mcp` answers on the live link (23 Dec).
**AI and checking.** Claude (lead), from the SDK source. `scripts/mcp_smoke.py` passes locally.

## genie/agent.py: the Genie loop (M4, M5; T6, team)

**What it does.** One user message goes in. The agent calls the LLM, runs every tool call it asks for, adds each result to the chat, and calls the LLM again. It stops on one of four things: a plain answer, a placed order, one clarifying question, or the step cap (8). `run_turn` yields events (`delta`, `tool_call`, `tool_result`, `final`), so the page can show each step as it happens.

**The loop, from memory.**
1. Add the user message.
2. Call the LLM with the full history and the tools.
3. No tool calls: that is the final answer. Stop.
4. Tool calls: run each one. Bad JSON, arguments that are not an object, or a crash becomes `{"error": ...}`. That goes back to the LLM as data, and the loop keeps going.
5. Store the calls and their results together, then go back to step 2. Together, because the LLM API rejects a call without a result, and a closed tab can cut a turn off in the middle.
6. If the step placed the order, the code writes the receipt from the server's result and stops. The LLM does not run again (T7f, 25 Dec).
7. The last of the 8 steps offers no tools and tells the LLM to answer with what it found. So a long search ends in an answer, not in a give-up (T7b, 25 Dec).
8. If the step cap is still hit, the fallback reply comes **after** the loop. The loop's only early exits are a final answer, a placed order and a question.

**Ask versus act (the walkthrough asks this).**
- *Act* when the request plus the profile is enough to search. A dish, cuisine, mood or constraint counts. Diet, allergens, city and budget come from the profile, so Genie never asks for them. Quantity defaults to 1, and the pick defaults to the best rated dish.
- *Ask* only when acting would mean guessing something that changes the order: no hint of what to eat ("something nice"), or a reference that the cart and the chat do not resolve ("make it two" with an empty cart, or with several items in it). The six "make it two" and "something nice" intents expect exactly this.
- *How the code enforces it.* Questions go through a local tool, `ask_user(question)`. The code rejects a question with more than one `?`. Asking ends the turn, and no other call in the same step runs. On the next turn `ask_user` is not offered at all, so Genie cannot ask twice in a row and must act on the answer.
- *A vague answer (27 Dec).* Arka wrote "I want to order" on the live page, and then "I want to order food". Genie put a dosa in the cart. The cause was our own code: the second question was refused with the text "act with sensible defaults". Now the refusal and the prompt say: nothing goes in the cart until the user names a food or a wish, picks from a list, or leaves the choice to Genie. Until then Genie offers three dishes. This is a rule for the model. The code guarantees less, but the important part: without a yes, nothing is ordered.
- *An old dish in the cart (27 Dec).* Arka also saw the same dosa again and again. One order comes from one restaurant, so the server refused Genie's new suggestion, and Genie fell back to the restaurant of the old dish. Two things changed. The refusal now gives one way out: take the old dish out first. And when a dish leaves the cart, code adds a sentence such as "I took Mysore Masala Dosa out of your cart", if the model did not name it (`_taken_out_note` in `genie/agent.py`).

**The "yes" gate (in code).** `place_order` never reaches the server unless all four checks pass (`_place_order_gate`):
1. a `preview_order` succeeded and nothing changed the cart after it (`add_to_cart` clears the preview);
2. that preview was shown in an *earlier* turn, so it cannot be previewed and placed in one breath;
3. the user's whole message is a yes ("yes", "haan kar do", "yes, place the order"). "yes but make it two" is an edit, not a yes. So is "haan do kar do", because it means "yes, make it two";
4. the confirmation id is the one from that preview.

A message that is not a yes ("no", "what's the ETA?") drops the preview at the start of the turn, so a later yes to some other question fails check 1. If a check fails, the LLM gets `{"error": "blocked", "reason": ...}` back and must ask again. The server checks the confirmation id as well (T4). It cannot know whether a human said yes, so only Genie can check that.

**Second yes above ₹2,000.** A preview is big when the server sends `needs_reconfirm` or the total is above 2000. On the first yes to a big preview, `run_turn` stores the yes and asks for the second one itself, with the total. The LLM does not run in that turn. On the next yes the LLM calls `place_order`, and only then does the gate add `confirm_large_order: true`. It strips that flag from whatever the LLM sends, so the LLM can never skip the second yes. Before 25 Dec the LLM asked for the second yes, and the user sometimes had to say it three times (T7a).

**Hinglish (27 Dec).** The model answers in Hinglish when the user writes Hinglish: one prompt line. The code writes two replies itself, the second yes and the receipt, so `HINGLISH` picks their language from the words of the yes. The first version of the prompt line made Genie answer an English message in Hinglish. A trial with the real model showed it, and the line now says "Answer in English. Only when ...".

**"My usual" (27 Dec, G2).** `load_session` in `genie/web.py` puts the last three orders into the prompt, with the dish ids. The eval's users have no orders, so the eval does not test this.

**Why this way.** Gemini accepts the OpenAI chat format, so the LLM call is one thin POST. The LLM and the tools are plain functions passed in, so the tests need no network and cost nothing.

**What breaks it.**
- An LLM that writes its question as plain text and does not call `ask_user` skips the one-question count. In the three eval runs this happened in 27 of 41 questions, each with one question mark.
- The yes pattern is strict on purpose, so "sure, place it" is not a yes. Genie then asks once more. This is safe, but it can annoy users. The eval cannot show that, because its user always says exactly "yes".

**Where AI wrote it and how it was checked.** Claude (team). Codex's review found four real bugs on 22 Dec, now fixed and tested. The fake tools in the agent tests (`python3 -m unittest tests.test_agent -v`) place any order they are asked to, so only the gate can stop one. On 23 Dec the gate was switched off, and 8 tests failed; without the second yes, 3 failed. On 25 Dec Claude (lead) fixed T7a, T7b and T7c, with one test each that failed first. Eval run 3 then showed three more (T7e to T7g): a dead end, a cut reply and a false reason. The code now writes the receipt, and one prompt rule covers the other two. The test of a prompt rule proves only that the rule is there. The eval shows if the model obeys it: in run 4 it gave the true reason in 5 of 5 refusals. We also broke 26 lines on purpose. The tests catch 24, and the other 2 are second guards.

## genie/llm.py: the Gemini call (M4, M6)

**What it does.** One POST to Gemini's OpenAI-compatible endpoint, model `gemini-3.5-flash-lite` (D12). The reply is streamed: `llm()` yields each piece of text as it arrives, then the whole message. The page and the eval use the same function, so the eval measures what users get.

**Why this way.**
- Standard library only, so there is no SDK to explain.
- A tool call goes back in the next request exactly as it came. Gemini puts a thought signature in it and rejects the request without it.
- A piece with a function name starts a new tool call, and a piece without one continues the last call. The usual way is to match on `index`, but people report that Gemini leaves it out.
- Output tokens are total minus prompt. `completion_tokens` can leave out the model's thinking, which is billed, so the eval's cost would come out too low.

**What breaks it.** The free limits (15 calls a minute, 500 a day): it tries again after 2, 4, 8 and 16 seconds, then the page says Genie is busy. (Until 27 Dec it gave up after 6 seconds. That evening the eval and Arka used the same key at the same time, and both got errors.) Google's forum also has reports of this model writing a tool call as plain text. Then nothing is ordered, because no tool ran, but the user sees odd text. In the live test of 23 Dec, all six tool calls were real. A reply that stops in the middle is not noticed here: the user sees half a sentence. That is why the code writes the receipt after an order.

**Where AI wrote it and how it was checked.** Claude (team), from Google's docs and forum, not from memory. 3 tests without the network. First real replies on 23 Dec, on the live link: three messages, 9 calls, text in pieces.

## genie/mcp_client.py: Genie's way to the tools (M4)

**What it does.** `connect(base_url, token)` returns the tool list in the LLM's format, and `call_tool(name, args)`. Each call is one POST to `/mcp` with the user's own token. A refusal becomes `{"error": "<the server's sentence>"}`, so the LLM can read why and tell the user.

**Why this way.** Genie goes through `/mcp` like Claude Desktop does, so the same guardrails and the same per-user token apply. My first version used the MCP SDK, which is async, so it needed a background thread and 69 lines. Our server keeps no session and answers in JSON, so a few plain requests do the same. A general MCP client says hello first (`initialize`). Our server does not need that, so Genie skips it.

**`save_to_profile` (27 Dec).** Genie's own tool, not one of the eight at `/mcp`. The user says "no peanuts" and the profile has no allergy: the model calls it first, it reads the profile, adds the allergen and saves it with the same route as the page. From then on `add_to_cart` refuses peanut for every client. `stricter()` in `app/guardrails.py` makes sure that a chat can only forbid more: "peanuts are fine" removes nothing. The dataset tracks seven allergens. For any other, such as sesame, the tool saves nothing and says so, because a saved word that no code can check is a false promise. The weak point: the model must make the call.

**What breaks it.** A `/mcp` that keeps sessions or streams its answers. The page tests use the real `/mcp`, so they would fail at once.

**Where AI wrote it and how it was checked.** Claude (team). Checked with curl against the running server first, then through the page tests. When I stopped it passing refusals on, the allergen test failed.

## genie/web.py: the page and one chat route (M4, the Genie page)

**What it does.** `GET /` is the page. `POST /api/genie/chat` is one turn: find the user from the bearer token, load the saved chat, run the loop, and send each event to the browser as it happens. FastAPI has server-sent events built in, so the route just yields them.

**Why this way.**
- *The chat is stored in Postgres* (`genie_sessions`, one row per user), not in memory. On Vercel the next message can reach another copy of the app. That copy would not know what "it" means in "make it two", or that a preview is waiting for a yes.
- *It is saved at the end of every turn, also after an error or a closed tab.* So a "no" cancels the preview even when Gemini fails right after it.
- *Loading the page starts a new chat; the cart stays.* The page sends `new: true` with its first message. Otherwise a "yes" on an empty page could order a preview the user can no longer see.
- *The LLM gets diet, allergens, city, budget and the last three orders, and never the name or email.* The delivery address does reach it, inside `preview_order`'s result.

**What breaks it.** A database without the new table: run `python -m db.seed` once on each. No `GEMINI_API_KEY`: the page says something went wrong, and the server log names the key. Two tabs at once: the last one saved wins, but a double order is still impossible, because the server uses each confirmation id once.

## genie/chat.html: the page (M1, the Genie page)

**What it does.** One file with plain HTML, CSS and JavaScript: one form for log in, sign up and profile; the chat; one line per tool call, which opens to the full result; and the cart. The cart is drawn from the tool results themselves. "Waiting for your yes" shows only while the server holds a preview, so it is a fact from the code, not the LLM's words.

**Why this way.** No framework and no build step, so I can explain every line. It reads the stream with `fetch`, because the browser's `EventSource` cannot send a bearer token. All text goes in through `textContent`, never as HTML, so a dish name cannot inject a tag.

**The cart (27 Dec).** "Remove" and "Clear cart" use the route that every client has: quantity 0 removes a dish. If a preview waits for a yes, that yes cannot order any more, because the server ties the confirmation id to the cart that the user saw.

**Voice (27 Dec, bonus).** The Speak button uses the browser's own speech recognition. One recording sends one message, at its end, because Chrome on a phone can report the same words several times. We tested it in Chrome: it heard an English sentence almost word for word, and "haan kar do" as "han cartoon". The words go into the text box and are sent like a typed message, so a spoken "yes" meets the same four checks. A spoken message gets a spoken reply. A browser without speech recognition, such as Firefox, shows no button. Chrome sends the sound to Google to turn it into text.

**Live tracking (27 Dec, G3).** After an order, `follow()` asks `GET /api/orders/{id}` every 30 seconds and writes a line in the chat when the status changes. It is not a push: nothing runs on the server between two requests, so nothing could send it. One failed request changes nothing, and the page asks again.

**Where AI wrote it and how it was checked.** Claude (team) wrote both files. 9 tests run a real server with the real `/mcp` and Postgres, and a scripted LLM. Then a real browser, desktop and phone size: order, "make it two", "no" then a stray "yes", two yeses for ₹2,401, the peanut refusal, a question, a reload during a preview, a changed profile, a wrong password. The browser showed what tests could not: the peanut tick box sat next to the word "gluten". Fixed.
