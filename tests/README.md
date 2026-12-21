# T8 acceptance tests

The assertions come from BRIEF.md (M1 to M5) and the confirmation rules in AGENTS.md. The tool names, token endpoint, diet values, lifecycle states and ₹2,000 threshold are fixed. The brief does not specify the remaining JSON field names or simulator timing.

## Run

Use Python 3. Install the test dependency if needed.

```sh
python3 -m pip install -r tests/requirements.txt
python3 -m unittest discover -s tests -v
```

The second command runs local client checks and skips live suites unless configured. A skip does not count as a live pass.

Once lead publishes schemas and a seeded live URL, copy `fixture.example.json` outside the repository. Replace the illustrative keys and response paths with the published shapes. Use actual open and closed dishes from the dataset in the test city. Both must be safe for the nonveg profile with no allergens, and the open dish must be inexpensive enough for the ordinary confirmation path. Set the real confirmation TTL and simulator step timing. The lifecycle poll interval must be shorter than the shortest status step. Keep the fixture free of tokens and personal data.

```sh
export TWIGGY_BASE_URL='https://your-live-host'
export TWIGGY_CITY='actual dataset city'
export TWIGGY_FIXTURE='/tmp/twiggy-contract-fixture.json'
python3 -m unittest discover -s tests -p test_contract.py -v
```

This creates fresh test users and simulated orders. It uses no LLM calls. The expiry test waits for the configured TTL. The lifecycle test waits until delivery or its configured deadline. The concurrent replay test uses two sessions sharing one bearer to check that a token cannot authorize two orders.

The tool responses must contain structured content conforming to the advertised output schema. This follows the MCP tools specification and M3. The client supports both JSON and SSE responses, session IDs and initialization. See [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) and [MCP tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

## Hidden run

Prepare a separate fixture from `hidden_fixture.example.json` using the actual dataset, without using implementation failures to choose dishes. Check allergen spelling, each dish's diet tags, the restaurant opening rule, price and availability. Verify injection restaurants against the original descriptions. Pick cases H12 and H13 using quantities that actually put the preview total near and above ₹2,000 respectively. Use an affordable H11 cart and a search price binding that reflects the published price filter. The example second acknowledgement is a place-order argument. Adapt the binding to the published re-ask flow if it differs, retaining the requirement that ordinary confirmation alone cannot authorize a total over ₹2,000.

Freeze the concrete fixture before the hidden run. Keep it outside the shared worktree. Run against the live link only after the build is ready.

```sh
export TWIGGY_HIDDEN_FIXTURE='/tmp/twiggy-hidden-frozen.json'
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

As of 21 Dec, there is no implementation or deployed URL in the branch history. The sample JSON files contain placeholders. The live contract, hidden run, merge review and Inspector check remain pending.
