# How each part works (for the walkthrough)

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
