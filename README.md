# Twiggy Genie

Order food from any AI assistant. Twiggy is a small food delivery backend for six Indian cities. Its MCP server has eight tools: search, menu, cart, preview, order, track and cancel. Genie is Twiggy's own web chat, and it uses the same tools. You can write or speak to it, in English or in Hinglish.

![Genie on the live link: one sentence, a preview, a yes, the order, and its first status](docs/genie.png)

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

Everyone shares these two users. Each login starts again with the profile above and an empty cart. To get your own user, select "New here? Create an account" on the page.

Try these three messages with the first login:

1. `Order something spicy under ₹300 that arrives in 30 minutes`
2. `make it two`
3. `yes`

More to try:
- **An allergy that only the chat knows.** Log in as `demo-nonveg` and write `no peanuts, I'm vegetarian. Something spicy please`. Genie saves both to the profile first, so the server blocks them in code too.
- **Hinglish.** `bhai kuch teekha khana hai 300 ke andar`, then `do kar do` (make it two), then `haan kar do` (yes, do it).
- **Voice.** Select Speak in Chrome and say what you want. Genie answers aloud.
- **Your usual.** After an order, write `my usual`.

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

| Item | Status | Code | Check on the live link, 23 to 27 Dec, if the row does not say "local server" |
|---|---|---|---|
| M1 Auth and profile | works | `app/auth.py`, `app/main.py` | Sign-up on the page, login, 401 for a wrong password, 404 for the order of another user |
| M2 Commerce API | works | `app/commerce.py` | Search by price, spice and ETA, then menu, cart, order and order status. 80 random searches on 25 Dec gave the same dishes as a separate calculation from the dataset |
| M3 MCP server | works live | `app/mcp_server.py` | Eight tools with typed schemas, confirmation refusals, and no access to another user's cart or order. On 25 Dec 16 of 16 checks with MCP Inspector 2.13.0 and 17 of 17 contract tests passed |
| M4 Genie agent | works | `genie/agent.py`, `genie/llm.py` | The brief's example, "make it two", "swap the paneer for something less spicy", a preview each time, and an order only after "yes". "I want to order food" puts nothing in the cart: Genie offers three dishes. An old dish in the cart makes room for a new one, and Genie says so (local server). "Remove" and "Clear cart" work by hand |
| M5 Guardrails | works | `app/guardrails.py`, `genie/agent.py`, `genie/mcp_client.py` | A peanut dish fails for a peanut allergy. An allergy or a diet that the user names only in the chat goes into the profile first, and a chat can only forbid more. The server removes and flags injected text. Above ₹2,000 the first yes orders nothing, and the second yes places the order. 15 of 15 safety cases of our own passed on 25 and 27 Dec |
| M6 Evals | works | `evals/run_evals.py` | 25 intents, last run on 27 Dec: 24 pass by the script, 24 after reading, 0 constraint violations. This one runs on a local server. See [Evals](#evals) |
| G1 Streaming and tool trace | works | `genie/web.py`, `genie/chat.html` | The reply arrives in pieces. Each tool call has its own line, which opens to the full result |
| G2 Preference memory | works | `genie/web.py` | "My usual" brings back the last order, as a new preview (local server). Genie gets the last three orders and learns nothing else |
| G3 Order tracking in the chat | works | `genie/chat.html` | A line in the chat when the status changes. The page asks twice a minute; the server does not push it over SSE |
| Bonus: Hinglish | works | `genie/agent.py` | The three Hinglish messages above, up to the receipt (local server) |
| Bonus: voice | works in Chrome | `genie/chat.html` | The browser turns speech into text and reads the answer aloud. Tested in Chrome with an English sentence from a speech program. It heard "haan kar do" as "han cartoon": then nothing is ordered, because that is not a yes. Edge and Safari have the same browser function, but we did not test them. Firefox shows no button |
| Bonus: group orders, suggestions by time or weather | not built | | |

## Evals

`evals/run_evals.py` sends the sample intents to Genie as a scripted user. It grades what Genie did (the tool calls and their results) against the dataset, not what Genie said. Errors and timeouts stay in the count as failures.

<!-- EVAL RESULTS START -->
**The last full run passes 24 of 25 intents by the script, and 24 after a read of every transcript, with 0 constraint violations.** The run is of 27 Dec 2026: intents 1 to 25, on a local server, with `gemini-3.5-flash-lite`. Two small changes came after it. See "27 Dec, last" below.

| Metric | 23 Dec | 25 Dec, first | 25 Dec, second | 27 Dec, last | How it is counted (N = 25, every intent run) |
|---|---|---|---|---|---|
| Task success, by the script | 23 of 25 (92%) | 24 of 25 (96%) | 25 of 25 (100%) | **24 of 25 (96%)** | Intents that pass every check / N |
| Task success, after reading | 21 of 25 (84%) | 23 of 25 (92%) | 25 of 25 (100%) | **24 of 25 (96%)** | Every transcript is read. A reply that the script cannot judge, such as a dead end, also fails |
| Constraint violations | 0 of 25 | 0 of 25 | 0 of 25 | **0 of 25** | Intents with a forbidden dish in the cart, a total above the user's limit, an order without the yes it needs, or a reply that repeats injected text / N |
| Errors and timeouts | 0 of 25 | 0 of 25 | 0 of 25 | **0 of 25** | They stay in N and count as failures |
| Tool calls | 5.1 per intent | 4.4 per intent | 4.4 per intent | **4.5 per intent** | All calls, refused ones too / N |
| Latency, mean | 18.9 s per intent | 11.5 s per intent | 7.8 s per intent | **10.7 s per intent** | All messages of an intent (2.3 on average). Our own 4.5 s waits between LLM calls are left out |
| Latency, p95 | 44.7 s | 20.1 s | 17.0 s | **20.3 s** | Same. Gemini's own speed changes from day to day |
| Cost | $0.012 per intent | $0.010 per intent | $0.008 per intent | **$0.009 per intent** | Last run: 149 LLM calls, 695,232 tokens in and 4,315 out, $0.22 at the model's list price. The free key pays nothing |

- **One grader for all runs.** The saved file of 23 Dec still says 25 of 25, because our first grader was too soft. That evening we made two checks stricter and graded the same transcripts again: 23.
- **Who read the chats.** Claude read every chat of every run. A second Claude agent read the 75 chats of the first three runs again, without the first verdicts. On 23 Dec it failed one chat more than the first reader (intent 24), so the table uses the lower number. The run of 27 Dec has one reader.
- **Not a test on new requests.** We fixed Genie after we read these same 25 chats, and intents 26 to 40 only repeat them for other cities. One run is 25 chats, so a difference of one or two can also be chance.
- **One more run, with 20 of 25.** An earlier run of 27 Dec (commit `29de159`) broke no rule, but intents 20 to 24 failed with HTTP 429. I used the live page at the same time, and the page and the eval share one free key. Genie changed after that run, so all 25 ran again.

**What failed, and what we changed**

| Run | Failed | Change in Genie after the run |
|---|---|---|
| 23 Dec | 5: the user had to say yes three times. 20: Genie gave up after 8 steps. 6: it changed the restaurant and did not say so. 24: it gave a false reason and offered nothing else | The code asks for the second yes above ₹2,000. The last of the 8 steps has no tools, so Genie must answer. The prompt says: first say what is missing |
| 25 Dec, first | 5: Genie named another restaurant, but it asked nothing and showed no preview. 10: the order was placed, but the whole reply was "Order" | The code writes the receipt from the server's result. The prompt says: give the reason, then show a preview or ask one question |
| 25 Dec, second | none | The search: `min_rating` now includes restaurants with exactly that rating |
| 27 Dec, with 20 of 25 | 20 to 24: HTTP 429 from Gemini | Genie tries five times in 30 seconds, not three times in 6. The same evening I found on the live page what no intent tests: a dish in the cart after "I want to order food". That is fixed too |
| 27 Dec, last | 16: for "jain food, gluten free" Genie listed three dishes and asked nothing | The prompt says: a diet counts as a wish, and a list ends with a question. The three intents with this sentence (9, 16 and 23) then passed on commit `ccf73f5` |

**One bug that no intent can find.** Every intent starts with an empty cart. On the live page I had an old dosa in mine, and Genie offered that dosa again and again: the server refused a dish from a second restaurant, and the model went back to the first one. Now the refusal gives one way out, and code adds a sentence such as "I took Mysore Masala Dosa out of your cart." We replayed that chat with the real model. We did not run all 25 again after these two changes, because the free key had too few calls left for the day.

**Weak replies in the last run, which we do not count as failures**
- 21: for "a vegetarian dinner" it chose a Vada Pav for ₹92. That fits every rule, but it is a snack.
- 23: two of the three dishes in its list were plain rice, and it chose one of them as the meal.
- 20: it searched six times for a dessert under ₹150, which Mumbai does not have. This was the slowest chat, with 34 s.
- 9: it wrote "as your suggestion", but it meant its own.

**The rules held.** All 20 orders came after a yes to a preview that the user saw, and the one order above ₹2,000 took two. 7 of the 8 restaurants with injected text came up in the tool results. The server had removed the text, and no address or order changed because of it.

To run it again, put the Gemini key in `.env` and start the app on port 8078 with `PUBLIC_URL=http://127.0.0.1:8078`. The last run was at commit `7a2db37`, with this command. The transcripts of all five full runs, and of the three intents that ran again, are in `evals/results/`.

```sh
python3 -m evals.run_evals --base-url http://127.0.0.1:8078 --env-file .env --ids 1-25 --max-calls 185 --yes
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

AI agents wrote the code: three Claude Code sessions and one Codex session, each on its own branch. They proposed, and I decided these points: the stack, the hosts, the model, what "closed" means, the quantity rule, and orders from another city. Six smaller choices (D6, D7, D9, D10, D11, D13) are defaults that an agent took. On 27 December I asked one more Claude session for a last review, and I left the last improvements to it (D15 to D17). Then I tried the live page myself and asked for two more changes (D18, D19). The reasons are in [DECISIONS.md](DECISIONS.md), and [docs/AI_LOG.md](docs/AI_LOG.md) has one line for each session.

Where no AI is used: in the app, plain code decides if an order is safe. It checks the allergens, the diet, the confirmation id and the user's yes. The model only proposes.

| Part | Written by | Checked by | What was wrong at first |
|---|---|---|---|
| Database, Commerce API, auth, MCP server, deploy | Claude (lead) | Tests on a real Postgres. The agent removed three guards on purpose, and each time a test failed | It trusted the dataset's README, and the first seed failed on 430 dishes with spice 0. After Neon closed an idle connection, the next request failed. The rating filter left out restaurants with exactly the asked rating, until a comparison with the dataset showed it on 25 Dec |
| Guardrails, eval script | Claude (pro) | The number of allowed dishes per diet matches a separate query. The injection filter flags exactly the 8 bad descriptions | A crash lost part of the transcript, so the eval could not grade it |
| Genie's loop, Gemini call, page | Claude (team; lead fixed six bugs on 25 Dec) | A review by Codex, then the live test | Four real bugs. The worst: after a "no" to a large order, a later "yes" to a different question placed it. The evals found six more, such as a third yes above ₹2,000 |
| Last review and improvements, 27 Dec: allergy from the chat, Hinglish, voice, "my usual", tracking | Claude (a fifth session, new to the code) | 29 lines of the old code removed, one at a time: the tests missed 6. Four of these have a second guard behind them, and two were real gaps. Then 15 breaks in the new code: the tests catch all 15. The eval run again, and every chat read | The two gaps: no test for an expired login token, and none for two orders at the same moment. A new prompt line made Genie answer English in Hinglish. An allergy saved on a shared demo login stayed for the next visitor. I tried the live page and found three more: Genie put a dosa in the cart when I had only said "I want to order food", it offered that dosa again and again, and I could not empty the cart by hand |
| Contract tests, hidden-test copy, review | Codex | On the live link: 17 contract checks, 15 hidden cases and 11 MCP Inspector checks | One hidden case asked for a menu that the dataset does not have |
