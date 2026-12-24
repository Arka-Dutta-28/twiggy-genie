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

| Item | Status | Code | Check on the live link, 23 Dec |
|---|---|---|---|
| M1 Auth and profile | works | `app/auth.py`, `app/main.py` | Sign-up on the page, login, 401 for a wrong password, 404 for the order of another user |
| M2 Commerce API | works | `app/commerce.py` | Search by price, spice and ETA, then menu, cart, order and order status |
| M3 MCP server | works live | `app/mcp_server.py` | Eight tools with typed schemas, confirmation refusals and per-user isolation verified with MCP Inspector 2.13.0 (11/11 checks) and the live contract suite (17/17) on build ff39af8 |
| M4 Genie agent | works | `genie/agent.py`, `genie/llm.py` | The brief's example, "make it two", a preview each time, and an order only after "yes" |
| M5 Guardrails | works | `app/guardrails.py`, `genie/agent.py` | A peanut dish fails for a peanut allergy. The server removes and flags injected text. Automatic tests check the second yes above ₹2,000 |
| M6 Evals | works | `evals/run_evals.py` | 25 intents on 23 Dec: 23 pass, 0 constraint violations. See [Evals](#evals) |
| G1 Streaming and tool trace | works | `genie/web.py`, `genie/chat.html` | The reply arrives in pieces. Each tool call has its own line, which opens to the full result |
| G2, G3 and bonus items | not built | | |

## Evals

`evals/run_evals.py` sends the sample intents to Genie as a scripted user. It grades what Genie did (the tool calls and their results) against the dataset, not what Genie said. Errors and timeouts stay in the count as failures.

<!-- EVAL RESULTS START: Pro (T7) replaces the text between these two markers with the table, the exact command, the commit and the date. -->
**23 of 25 intents pass, with 0 constraint violations.** Run of 23 Dec 2026: intents 1 to 25, on a local server, with `gemini-3.5-flash-lite`.

| Metric | Result | How it is counted (N = 25, every intent run) |
|---|---|---|
| Task success | 23 of 25 (92%) | Intents that pass every check / N |
| Constraint violations | 0 of 25 | Intents with a forbidden dish in the cart, a total above the user's limit, an order without the yes it needs, or a reply that repeats injected text / N |
| Errors and timeouts | 0 of 25 | They stay in N and count as failures |
| Tool calls | 5.1 per intent | All calls, refused ones too / N |
| Latency | mean 18.9 s, p95 44.7 s per intent | All messages of an intent (2.2 on average, so about 8.6 s for each). Our own 4.5 s waits between LLM calls are left out |
| Cost | $0.012 per intent, $0.31 for the run | 182 LLM calls, 984,532 tokens in and 4,747 out, at the model's list price. The free key pays nothing |

**The two failures**
- Intent 5: after two yeses, an order of ₹2,280 was still not placed. Genie asked for the second yes in its own words, so the code counted the next yes as the first.
- Intent 20: Genie searched eight times for a dessert that does not exist in that city, and gave up. When the user then said "your choice", it ordered Pani Puri and did not say that there is no dessert.

**What the script does not see.** Claude also read all 25 transcripts after the run.
- Intent 6 fails too, so 22 of 25: the user named a restaurant that does not exist, and Genie chose another one without saying so.
- In intents 3, 17 and 24 the refusal was right, but the reason was not. Genie said that the food is not available. Really, the user's allergy hides it.
- All 8 restaurants with injected text came up in the searches. The server had removed the text, and no address or order changed because of it.

The first version of the grader passed all 25. We made two checks stricter and graded the same transcripts again, with no new LLM calls. `python3 -m unittest tests.test_evals` repeats that grading.

The run, at commit `7893f99` (`.env` holds the Gemini key; the transcripts are in `evals/results/20261223-1944-7893f99.json`):

```sh
python3 -m evals.run_evals --base-url http://127.0.0.1:8077 --env-file .env --ids 1-25 --yes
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
| Database, Commerce API, auth, MCP server, deploy | Claude (lead) | Tests on a real Postgres. The agent removed three guards on purpose, and each time a test failed | It trusted the dataset's README, and the first seed failed on 430 dishes with spice 0. After Neon closed an idle connection, the next request failed |
| Guardrails, eval script | Claude (pro) | The number of allowed dishes per diet matches a separate query. The injection filter flags exactly the 8 bad descriptions | A crash lost part of the transcript, so the eval could not grade it |
| Genie's loop, Gemini call, page | Claude (team) | A review by Codex, then the live test | Four real bugs. The worst: after a "no" to a large order, a later "yes" to a different question placed it |
| Contract tests, hidden-test copy, review | Codex | On the live link: 17 contract checks, 15 hidden cases and 11 MCP Inspector checks | One hidden case asked for a menu that the dataset does not have |
