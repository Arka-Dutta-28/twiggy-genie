# Decisions ("We chose X because Y"). Feeds ARCHITECTURE.md trade-offs and the walkthrough.

## Made
- D1 (Arka, 21 Dec): **Python.** Backend, Commerce API, MCP server and Genie in Python (FastAPI + the official MCP Python SDK). Reason: Arka knows Python best and must explain every line in the walkthrough. Hosting is lead's to propose, with one condition: the live link must answer the hidden tests without a long cold start (free hosts that sleep put that at risk; say how the choice avoids it). Lead checks current docs (context7) for the MCP Python SDK's Streamable HTTP server and bearer auth on the chosen host before building.
- Dataset: `data/` holds the six files of `twiggy_genie_v1.zip` unchanged (zip sha256 c05d33d4…5ce5c68f, downloaded 21 Dec). Ids stay as they are (their tests call R001, D0001). The data differs from its README in two places (checked 22 Dec): `spice_level` runs 0 to 5, with 430 dishes at 0 (not spicy), and `price_band` runs 1 to 3.

- D2 (Arka, 22 Dec): **Gemini free tier** for Genie and evals. Cap: one eval run of 25 intents (about 150 LLM calls); any more waits for Arka. The eval reports cost as tokens times Gemini's paid list price; the money actually spent is ₹0.
- D4 (Arka, 22 Dec): **`add_to_cart` quantity is the new total for that line; 0 removes it.** Frozen with the tool contract in ARCHITECTURE.md at 12:50 on 22 Dec (the target was noon). Team's stub already works this way.

## Taken by default (lead, 22 Dec; Arka may reverse any)
- D5 **Closed means `is_open: false` only.** `open_hours` is shown, not enforced. Why: the dataset README names only `is_open`, and their tests run at hours we don't know. If we enforced hours, a test at 1 AM that adds D0001 (R001, open 10:00 to 23:00) would fail.
- D6 **One restaurant per cart.** Adding a dish from a second restaurant is refused, and the message names the lines to remove. Why: one order comes from one kitchen with one ETA, and a silent cart wipe would lose the user's choices.
- D7 **The user's location is their city's centre** (fixed coordinates for the six cities; no address lookup). Restaurants sit 1 to 12 km from these centres (median about 7 km). Travel speed is 20 km/h, so travel takes 4 to 36 minutes.
- D8 **Ordering from another city is not blocked**; search shows only the user's city, and the ETA shows the distance. Why: the brief's own example (`add_to_cart` with D0001) does not say which city the test user is in, and a block would fail that test.
- D9 **Order status runs in real minutes** (lifecycle in ARCHITECTURE.md). Codex's live lifecycle test therefore waits about 40 minutes. Unit tests check the status function with a fixed clock.
- D10 **Refusals are tool errors** (`isError: true` with one sentence). Why: the SDK turns a raised `ToolError` into exactly that, and Codex's client already reads it as a rejection.
- D11 **Plain SQL with psycopg 3, no ORM.** Why: Arka can explain every query in the walkthrough. Until D3 is settled, it runs on a local Postgres 16; the same SQL runs on Neon.

## Open (Arka decides)
- D3 Hosting and database. Lead proposes Vercel Hobby (no sleep; a cold start is a Python boot, not Render's one-minute wake-up) and Neon Free Postgres (wakes by itself; Render's free Postgres is deleted after 30 days, before 31 Jan). Both ₹0. Arka creates the accounts. Risk: Vercel Hobby gives 4 active-CPU hours a month, and a breached limit locks the feature for 30 days, so eval and test runs go to a local server.
