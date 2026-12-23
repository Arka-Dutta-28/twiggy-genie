# Plan (lead owns this file)

Status 21 Dec: stack is Python (D1). Dataset in `data/`. Lead proposes hosting, database and LLM (D2, D3) before building.

## Order of work (mandatory items first: they only count if they work live)
| Day | Target |
|---|---|
| Mon 21 | Stack chosen, dataset in, schema and seed, repo public, first deploy of an empty app (proves hosting) |
| Tue 22 | Commerce API (M2) with ETA and simulator; auth and profile (M1); `/api/eval/token` |
| Wed 23 | MCP server (M3), confirmation id flow; checked in MCP Inspector against the live URL |
| Thu 24 | Genie agent (M4) on the same tools; guardrails (M5) in code |
| Fri 25 | Eval script (M6) on 25+ intents, results in README; hidden-test copy; fix the worst failure and write it up |
| Sat 26 | G1 to G3 if time; README, ARCHITECTURE.md; incognito check; **submit by 10 PM** |
| Sun 27 | Buffer only. Walkthrough prep with Arka (docs/EXPLAIN.md) |

Arka is at ICPC volunteering on 22 and 23 Dec (full days): agents work, Arka reviews in the evenings.

## Design notes to settle early (lead, write each in DECISIONS.md)
- Order simulator without a background worker: status derived from `placed_at` and fixed step times, so it survives serverless sleep.
- Confirmation id: random, stored with user id, a hash of the cart lines and total, expiry (for example 5 minutes), single use. `place_order` rejects missing, expired, used, other user's, or cart changed since preview.
- ETA = prep time + travel time from distance (haversine between restaurant and user location, fixed speed); same function for filters and display.
- Guardrails as one module called by the tools themselves (so Claude Desktop users get them too), not only by Genie.
- Restaurant descriptions returned to the LLM inside a clearly marked data field; never concatenated into instructions.
