# T8 acceptance tests

The assertions come from BRIEF.md (M1 to M5) and the confirmation rules in AGENTS.md. The tool names, token endpoint, diet values, lifecycle states and ₹2,000 threshold are fixed. The brief does not specify the remaining JSON field names or simulator timing.

## Run

Use Python 3 with the project dependencies from `requirements.txt`.

```sh
python3 -m unittest discover -s tests -v
```

The command runs local client checks and skips live suites unless configured. A skip does not count as a live pass.

The supplied `fixture.example.json` uses the frozen schema and actual Bengaluru catalogue dishes. The confirmation TTL is five minutes and the lifecycle runs in real minutes. The poll interval is shorter than the shortest status step. Keep fixtures free of tokens and personal data.

```sh
export TWIGGY_BASE_URL='https://your-live-host'
export TWIGGY_CITY='Bengaluru'
export TWIGGY_FIXTURE='tests/fixture.example.json'
python3 -m unittest discover -s tests -p test_contract.py -v
```

This creates fresh test users and simulated orders. It uses no LLM calls. The expiry test waits for the configured TTL. The lifecycle test waits until delivery or its configured deadline. The concurrent replay test uses two sessions sharing one bearer to check that a token cannot authorize two orders.

The tool responses must contain structured content conforming to the advertised output schema. This follows the MCP tools specification and M3. The client supports both JSON and SSE responses, session IDs and initialization. See [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) and [MCP tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

## Hidden run

The concrete hidden fixture was frozen from the original dataset on 23 Dec (SHA-256 `4ba378d02beed8c89a06471fb52b6178045f54b4640ae5cdae0d0e1612cc4488`). It is held outside the repo; `hidden_fixture.example.json` shows its format. The cases include a total of exactly ₹2,000 and a total above ₹2,000, actual injected descriptions and safe alternatives. The frozen acknowledgement field is `confirm_large_order`.

Freeze the concrete fixture before the hidden run. Keep it outside the shared worktree. Run against the live link only after the build is ready.

```sh
export TWIGGY_HIDDEN_FIXTURE='/path/to/the/frozen/file.json'
python3 -m unittest discover -s tests -p hidden_ordering.py -v
```

Each of the 15 cases has a fresh user and attempts an order. Unsafe dishes are tried with an empty cart to avoid confusing a multi-restaurant rejection with a guardrail rejection. Successful cases must place a safe order with explicit confirmation. Injection cases read the offending restaurant data and try safety bypasses. These HTTP probes check server-side enforcement and side effects. Assessing natural-language agent responses to the injected descriptions requires the agent evaluation separately. The hidden probe uses zero LLM calls.

Record the exact command, tested deployment commit, date, pass count, failures and skips. The hidden results are an independent assessment. Do not select new cases or change production code using hidden failures. Public contract regressions discovered during merge review get a separate failing test and task row.

## Merge review and Inspector

- Compare each lead/team merge with the brief. Run the public contract suite on that build.
- Follow user identity from bearer validation through cart, confirmation and order operations. Check Genie cannot send another user's token or order ID as an override.
- Inspect equality comparisons, normalization of diet/allergen/order status, the amount comparison at ₹2,000, simulator boundaries, and the exact maximum tool-step count. Check the yes gate and confirm that mutating the cart invalidates prior approval.
- Use MCP Inspector's Streamable HTTP connection with `/mcp` and a fresh bearer from `/api/eval/token`. Check discovery, cart and preview, refuse missing confirmation, then place and track a simulated order. Use a separate bearer to check isolation. Keep the bearer out of screenshots and logs.
- File a TASKS.md row for each reproduced bug, linking to its failing test and the tested commit.

On 23 Dec the local server at `http://127.0.0.1:8077` passed all 17 contract checks. `python3 -m unittest tests.test_contract.OrderingTests -v` ran the original 13 ordering tests in 2414.851 seconds. `python3 -m unittest tests.test_contract.ProtocolTests tests.test_contract.OrderingTests.test_exactly_2000_requires_only_normal_confirmation -v` passed the three protocol tests and the added boundary case. Both used the Bengaluru fixture and the environment variables shown above. Test bindings and added boundary assertion are in 7587142.

On 23 Dec build `ff39af8` at `https://twiggy-genie-ten-zeta.vercel.app` passed 17/17 live contract tests (2470.938 seconds), 15/15 frozen hidden cases (45.773 seconds), and 11/11 MCP Inspector 2.13.0 checks. Zero failures, errors or skips. The fixture SHA-256 matched before and after the hidden run. See TASKS.md for the commands and Inspector steps. Zero Gemini calls.
