# Walkthrough notes

For each part: the idea, one request traced through the code, why it was built this way, what breaks it, and where AI wrote it.
Three questions are certain: why the confirmation id lives in code, how Genie decides to ask or act, and one eval failure and what changed.
## Genie agent (`genie/agent.py`, `genie/llm.py`, T6)

**The idea.** Genie is a loop around an LLM that calls the same eight tools as Claude Desktop. It keeps calling the LLM and running the tools it asks for, and feeds every result back, until the LLM gives a final answer, asks one question, or hits 8 steps. Three rules live in code, not only in the prompt: the user's "yes" before `place_order`, a second "yes" above ₹2,000, and at most one clarifying question in a row.

**One request, traced.** Veg user in Bengaluru, three turns.
1. *"a masala dosa from Chaat Hub 1"*. `run_turn` appends the message and calls the LLM. It asks for `search_restaurants`, then `get_menu("R001")`. Each result goes back as a `tool` message, and the LLM is called again each time. It calls `add_to_cart("D0001", 1)`. Because that tool changes the cart, the code calls `view_cart` and yields a `cart` event, so the cart panel updates. The LLM answers in text ("Added one dosa, ₹343"), which ends the turn.
2. *"make it two"*. The history from turn 1 is still in `session.messages`, so the LLM knows what "it" means and calls `add_to_cart("D0001", 2)`. Quantity is the new total (lead's rule). It then calls `preview_order`. The code saves the confirmation id, the turn number (2) and the total (₹686) in `session.preview`. The LLM shows the preview and asks for a yes.
3. *"yes"*. The LLM calls `place_order(confirmation_id)`. Before anything reaches the server, `_place_order_gate` checks four things. There is a preview, and no `add_to_cart` came after it. The preview is from an earlier turn (2 < 3). The whole message matches the yes pattern. The id matches. All pass, so the call goes through and the server checks the id again.

*If the total were ₹2,401 (7 dosas)*, the first "yes" would be blocked. The LLM gets back "The total is ₹2401, above ₹2,000. Tell the user the total and ask them to reply yes once more." On the next turn's "yes" the gate passes and sets `confirm_large_order: true` itself. The code strips that flag if the LLM tries to send it.

**Why the confirmation id lives in code.** A prompt is a request to the model. Code is a rule. The server makes `place_order` fail without a fresh, single-use id tied to this user and this cart, so no client (Genie, Claude Desktop, a test script, or a model misled by an injected menu) can order something the user never previewed. The server cannot know whether a human said yes, though. So Genie adds its own gate, which checks the user's actual words in a later turn. Two layers: the server proves a preview happened, and Genie proves the user agreed to it.

**How Genie decides to ask or act.**
- *Act* when the request plus the profile is enough to search: a dish, a cuisine, a mood ("spicy"), or a limit ("under 300"). Diet, allergens, city and budget come from the profile and are never asked. Quantity defaults to 1, and the pick defaults to the best rated dish that fits.
- *Ask* when acting would mean guessing something that changes the order: no hint of food at all ("something nice"), or a reference nothing resolves ("make it two" with an empty cart, or with several items in it). The six sample intents that expect a question are exactly these.
- *In code*: a question goes through the `ask_user` tool. More than one "?" is rejected. Asking ends the turn. On the next turn `ask_user` is not offered, so Genie must act on the answer.

**Why this way.**
- The loop's only early exits are a final answer and a question. The step-cap message comes after the loop. In Round 1 my exit sat inside the loop and it stopped after one tool round, so this one is tested: three LLM calls must see the two earlier tool results.
- Tool errors, bad JSON and blocked calls go back to the LLM as data, so it can fix the call. Only the step cap ends a stuck turn.
- Messages use the OpenAI chat format, which Gemini, Groq and OpenRouter all accept. The adapter is one stdlib POST, with no SDK to explain.
- The LLM and the tools are passed in as functions, so 15 agent tests run with a scripted LLM and an in-memory stub: no network, no cost, under a second.

**What breaks it.**
- A model that writes its question as plain text instead of calling `ask_user`. That still works for the user, but the one-question limit is not counted. The eval transcripts will show how often this happens.
- The yes pattern is strict, so "sure, place it" is not a yes and Genie asks once more. This is safe but can annoy users. We widen the pattern only if the transcripts show it.
- A new cart-editing tool that is not added to `CART_CHANGERS` would leave an old preview open. The server's cart check still stops it.
- Gemini's free tier rate limits: the adapter retries 429 and 5xx three times with backoff, then fails, and the eval counts that intent as failed.

**Where AI wrote it.** Claude (team) wrote the loop, the stub, the adapter and 17 tests. Checks:
- Turning the yes gate off made 4 of the 5 gate tests fail. Removing the second-yes block made 2 of the 3 large-order tests fail. In each case the test that still passed was the one where the order should go through.
- A test caught that `json.dumps` sent "₹" as `\u20b9`. Fixed with `ensure_ascii=False`.
- The Gemini endpoint and model come from Google's OpenAI-compatibility docs (checked 22 Dec), not from memory. No live call yet: the only approved LLM budget is pro's eval run.
