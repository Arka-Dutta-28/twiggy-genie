# AI usage log

| Date | Agent | Task | Accepted | Rejected or fixed by hand |
|---|---|---|---|---|
| 2026-12-21 | team (Claude, Team) | T6 Genie loop on a stub | agent loop with results fed back and the step cap after the loop; `ask_user` tool with a one-question limit in code; `place_order` yes gate in code; stub of the eight tools; 12 unittest tests | gate checked by switching it off (4 of 5 gate tests fail); no LLM adapter or UI yet (wait D2 and lead's app) |
| 2026-12-22 | team (Claude, Team) | T6 second yes, Gemini adapter, walkthrough | second yes above ₹2,000 with `confirm_large_order` set only by code; stdlib Gemini adapter with retry and token meter; Genie section of WALKTHROUGH.md | test caught the rupee sign escaped as `\u20b9`, fixed with `ensure_ascii=False`; Gemini endpoint and model checked in Google's docs, not from memory; mutation checks on both gates |
