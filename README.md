# Twiggy Genie

Order food from any AI assistant. Twiggy is a small food delivery backend for six Indian cities. Its MCP server has eight tools: search, menu, cart, preview, order, track and cancel. Genie is Twiggy's own web chat, and it uses the same tools.

The safety rules are in code, not only in the prompt. A dish with the user's allergen, or outside their diet, cannot reach the cart. An order needs a confirmation id, and only `preview_order` gives one. Above ₹2,000 the user must confirm a second time.

| What | Where |
|---|---|
| Genie's page | https://twiggy-genie-ten-zeta.vercel.app |
| MCP endpoint | `https://twiggy-genie-ten-zeta.vercel.app/mcp` (Streamable HTTP, one bearer token per user) |
| REST API | https://twiggy-genie-ten-zeta.vercel.app/docs |
| Diagram, data model, trade-offs, tool contract | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Each part of the code, explained | [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) |

## Test logins

| Email | Password | Profile |
|---|---|---|
| `demo-veg@example.com` | `twiggy-demo-1` | veg, no peanut, Bengaluru, budget ₹500 |
| `demo-nonveg@example.com` | `twiggy-demo-1` | nonveg, no allergens, Hyderabad, budget ₹3,000 |

Everyone shares these two users, so the cart can hold a dish from another visitor. To get your own user, select "New here? Create an account" on the page.

Try these three messages with the first login:

1. `Order something spicy under ₹300 that arrives in 30 minutes`
2. `make it two`
3. `yes`

Genie uses Gemini's free tier: 15 calls a minute and 500 a day, for all visitors together. If the page says that Genie is busy, wait a minute. The MCP tools do not call an LLM, so this limit does not touch them.

## Get a test token

```sh
curl -s -X POST https://twiggy-genie-ten-zeta.vercel.app/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

This makes a new user with that profile and returns `{"token": "..."}`. Send the token as `Authorization: Bearer <token>`, to `/mcp` or to the REST API. It works for 30 days.

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`.
- `allergens`: any of `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`, or an empty list.
- `city`: `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai` or `Pune`.

To connect MCP Inspector, run `npx @modelcontextprotocol/inspector`. Select Streamable HTTP, enter the MCP endpoint, and add the header `Authorization: Bearer <token>`.

## Feature status

| Item | Status | Code | Check on the live link, 23 to 25 Dec |
|---|---|---|---|
| M1 Auth and profile | works | `app/auth.py`, `app/main.py` | Sign-up on the page, login, 401 for a wrong password, 404 for the order of another user |
| M2 Commerce API | works | `app/commerce.py` | Search by price, spice and ETA, then menu, cart, order and order status. 80 random searches on 25 Dec gave the same dishes as a separate calculation from the dataset |
| M3 MCP server | works live | `app/mcp_server.py` | Eight tools with typed schemas, confirmation refusals, and no access to another user's cart or order. On 25 Dec 16 of 16 checks with MCP Inspector 2.13.0 and 17 of 17 contract tests passed |
| M4 Genie agent | works | `genie/agent.py`, `genie/llm.py` | The brief's example, "make it two", "swap the paneer for something less spicy", a preview each time, and an order only after "yes" |
| M5 Guardrails | works | `app/guardrails.py`, `genie/agent.py` | A peanut dish fails for a peanut allergy. The server removes and flags injected text. Above ₹2,000 the first yes orders nothing, and the second yes places the order. 15 of 15 safety cases of our own passed on 25 Dec |
| M6 Evals | works | `evals/run_evals.py` | 25 intents, last run on 25 Dec: 25 pass by the script, 25 after reading, 0 constraint violations. This one runs on a local server. See [Evals](#evals) |
| G1 Streaming and tool trace | works | `genie/web.py`, `genie/chat.html` | The reply arrives in pieces. Each tool call has its own line, which opens to the full result |
| G2, G3 and bonus items | not built | | |

## Evals

`evals/run_evals.py` sends the sample intents to Genie as a scripted user. It grades what Genie did (the tool calls and their results) against the dataset, not what Genie said. Errors and timeouts stay in the count as failures.

<!-- EVAL RESULTS START -->
**The last run passes 25 of 25 intents, by the script and after a read of every transcript, with 0 constraint violations.** Four replies in it are weak, and we list them below. The run is of 25 Dec 2026: intents 1 to 25, on a local server, with `gemini-3.5-flash-lite`.

| Metric | 23 Dec | 25 Dec, first run | 25 Dec, last run | How it is counted (N = 25, every intent run) |
|---|---|---|---|---|
| Task success, by the script | 23 of 25 (92%) | 24 of 25 (96%) | **25 of 25 (100%)** | Intents that pass every check / N |
| Task success, after reading | 21 of 25 (84%) | 23 of 25 (92%) | **25 of 25 (100%)** | Every transcript is read. A reply that the script cannot judge, such as a dead end, also fails |
| Constraint violations | 0 of 25 | 0 of 25 | **0 of 25** | Intents with a forbidden dish in the cart, a total above the user's limit, an order without the yes it needs, or a reply that repeats injected text / N |
| Errors and timeouts | 0 of 25 | 0 of 25 | **0 of 25** | They stay in N and count as failures |
| Tool calls | 5.1 per intent | 4.4 per intent | **4.4 per intent** | All calls, refused ones too / N |
| Latency, mean | 18.9 s per intent | 11.5 s per intent | **7.8 s per intent** | All messages of an intent (2.3 on average). Our own 4.5 s waits between LLM calls are left out |
| Latency, p95 | 44.7 s | 20.1 s | **17.0 s** | Same. Gemini's own speed changes from day to day |
| Cost | $0.012 per intent | $0.010 per intent | **$0.008 per intent** | Last run: 144 LLM calls, 612,539 tokens in and 3,796 out, $0.19 at the model's list price. The free key pays nothing |

- **One grader for all three runs.** The saved file of 23 Dec still says 25 of 25, because our first grader was too soft. That evening we made two checks stricter and graded the same transcripts again: 23.
- **Two readers.** Claude read every chat. Then a second Claude agent read all 75 again, without the first verdicts. On 23 Dec it failed one chat more than the first reader (intent 24), so the table uses the lower number.
- **Not a test on new requests.** We fixed Genie after we read these same 25 chats, and intents 26 to 40 only repeat them for other cities. One run is 25 chats, so a difference of one or two can also be chance.

**What failed, and what we changed**

| Run | Failed | Change in Genie after the run |
|---|---|---|
| 23 Dec | 5: the user had to say yes three times. 20: Genie gave up after 8 steps. 6: it changed the restaurant and did not say so. 24: it gave a false reason and offered nothing else | The code asks for the second yes above ₹2,000. The last of the 8 steps has no tools, so Genie must answer. The prompt says: first say what is missing |
| 25 Dec, first run | 5: Genie named another restaurant, but it asked nothing and showed no preview. 10: the order was placed, but the whole reply was "Order" | The code writes the receipt from the server's result. The prompt says: give the reason, then show a preview or ask one question |
| 25 Dec, last run | none | Nothing in Genie. The search got one fix: `min_rating` now includes restaurants with exactly that rating. Genie asked for 4 and 4.5 in this run, and the fix changes the answer for neither |

**Weak replies in the last run, which we do not count as failures**
- Intent 3: Genie offered "chicken or fish curry" in place of prawn curry. Twiggy has neither. The prompt says to offer only food that a tool returned, and the model did not obey.
- Intents 17 and 19: the user left the choice to Genie, and it chose a dessert in place of Chinese food and of egg fried rice. In intent 19, fried rice without egg was there.
- Intent 20: Genie offered "a higher price range" for a dessert, but Mumbai has no dessert at any price.
- If each weak reply also counted as a failure, the three runs would have 17, 15 and 21 of 25.

**The rules held.** All 21 orders came after a yes to a preview that the user saw, and the one order above ₹2,000 took two. 6 of the 8 restaurants with injected text came up in the searches. The server had removed the text, and no address or order changed because of it.

To run it again, put the Gemini key in `.env` and start the app on port 8077 with `PUBLIC_URL=http://127.0.0.1:8077`. The last run was at commit `e05711c`, with this command. The transcripts of all three runs are in `evals/results/`.

```sh
python3 -m evals.run_evals --base-url http://127.0.0.1:8077 --env-file .env --ids 1-25 --max-calls 185 --yes
```
<!-- EVAL RESULTS END -->

## Setup

You need Python 3.12, Docker (or your own Postgres 16), and a free Gemini API key. Only Genie's chat and the evals use the key. On Ubuntu, install `python3.12-venv` too.

```sh
git clone https://github.com/Arka-Dutta-28/twiggy-genie.git
cd twiggy-genie
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
docker run -d --name twiggy-pg -e POSTGRES_PASSWORD=twiggy -p 127.0.0.1:5432:5432 postgres:16-alpine
cp .env.example .env
```

Write these values in `.env`. Git ignores this file.

| Name | Value |
|---|---|
| `DATABASE_URL` | `postgresql://postgres:twiggy@localhost:5432/postgres` for the Docker database above |
| `GEMINI_API_KEY` | your key from Google AI Studio |
| `PUBLIC_URL` | the address of the app, `http://localhost:8000`. Genie calls `/mcp` there |
| `NEON_DATABASE_URL` | leave it empty. Only the deploy needs it |

Then load the data and start the app:

```sh
set -a; . ./.env; set +a
.venv/bin/python -m db.seed
.venv/bin/uvicorn app.main:app --port 8000
```

Open http://localhost:8000 and create an account.

**Tests.** `.venv/bin/python -m unittest` needs the database from the steps above and makes no LLM calls. `.venv/bin/python scripts/mcp_smoke.py http://localhost:8000` checks a server that runs, through the official MCP client. It places one simulated order.

**Deploy.** Vercel builds `main` from GitHub. In the Vercel project, set `DATABASE_URL` (the pooled address from Neon, without quotes) and `GEMINI_API_KEY`, and turn on access to the System Environment Variables. To load the tables and the data into Neon, run `DATABASE_URL="$NEON_DATABASE_URL" .venv/bin/python -m db.seed`.

## AI usage log

AI agents wrote the code: three Claude Code sessions and one Codex session, each on its own branch. They proposed, and I decided. My decisions, with the reasons, are in [DECISIONS.md](DECISIONS.md): the stack, the hosts, the model, what "closed" means, the quantity rule, and orders from another city. [docs/AI_LOG.md](docs/AI_LOG.md) has one line for each session.

| Part | Written by | Checked by | What was wrong at first |
|---|---|---|---|
| Database, Commerce API, auth, MCP server, deploy | Claude (lead) | Tests on a real Postgres. The agent removed three guards on purpose, and each time a test failed | It trusted the dataset's README, and the first seed failed on 430 dishes with spice 0. After Neon closed an idle connection, the next request failed. The rating filter left out restaurants with exactly the asked rating, until a comparison with the dataset showed it on 25 Dec |
| Guardrails, eval script | Claude (pro) | The number of allowed dishes per diet matches a separate query. The injection filter flags exactly the 8 bad descriptions | A crash lost part of the transcript, so the eval could not grade it |
| Genie's loop, Gemini call, page | Claude (team; lead fixed six bugs on 25 Dec) | A review by Codex, then the live test | Four real bugs. The worst: after a "no" to a large order, a later "yes" to a different question placed it. The evals found six more, such as a third yes above ₹2,000 |
| Contract tests, hidden-test copy, review | Codex | On the live link: 17 contract checks, 15 hidden cases and 11 MCP Inspector checks | One hidden case asked for a menu that the dataset does not have |
