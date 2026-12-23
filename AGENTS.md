# Twiggy Genie (India AI Open, Round 2): rules for every agent

Four agents share this repo: three Claude Code sessions (accounts Course, Team, Pro) and Codex. **Arka decides; agents propose.** Arka is the only entrant: the work is his, and he must explain every line in a 20-minute AI walkthrough. Deadline **Sun 27 Dec 2026, 11:59 PM IST**; we aim to submit by **Sat 26 Dec, 10 PM**.

Read `BRIEF.md` (verbatim, never edit), then `PLAN.md`, `TASKS.md`, `DECISIONS.md`.

## Who does what
| Agent | Account | Folder, branch | Does |
|---|---|---|---|
| `lead` | Course (`.envrc` here) | `twiggy-genie`, `main` | heavy lifting: data model, Commerce API, MCP server, deploy. Owns PLAN, DECISIONS, ARCHITECTURE.md; the only one who merges to `main` |
| `team` | Team | `../twiggy-team`, `agent/team` | Genie agent: the tool loop, multi-turn edits, ask-versus-act, cart preview and "yes" gate, streaming UI |
| `pro` | Pro | `../twiggy-pro`, `agent/pro` | guardrails module (allergen, diet, ₹2,000 re-ask, injection) and the M6 eval script over the 40 intents |
| `codex` | Codex | `../twiggy-codex`, `agent/codex` | review and tests: unit tests from the brief (not from the code), a hidden-test copy (15 tasks: allergen, budget, injection traps) run against the live `/mcp`, MCP Inspector check |

Take a row in `TASKS.md`: put your name in Owner, work only in your own worktree and branch, set Status, add a merge note when done. Never edit another agent's worktree.

## New rules (Arka, 23 Dec). They come first, until the live link passes everything in `BRIEF.md`
1. **Brief first.** Build only what these need: M1 to M6, the tool contract, the Genie page (streaming chat, visible tool calls, live cart panel) and the submission checklist. Before each change, name the item it serves. If it serves none, write it under "Later" in `TASKS.md` and move on. No G2, G3 or bonus work yet.
2. **Least code that passes.** Reuse what the repo has, then the standard library, then a package already in `requirements.txt`. No new package, framework, build step, helper or option unless an item in rule 1 fails without it. Before you write "ready to merge", delete unused code and tell Arka the lines added and removed.
3. **Never cut these to save lines**: login and input checks, the confirmation id, the allergen, diet and ₹2,000 checks, and the tests that prove them.

The model and its call limits are D12 in `DECISIONS.md`.

## Standing rules
1. **Contract exactly as the brief says**: `/mcp` (Streamable HTTP, bearer token per user), the eight tool names, `POST /api/eval/token` and its JSON shape. A test fails on any rename.
2. **Safety lives in code, not in the prompt**: the confirmation id (issued by `preview_order`, single use, expiring, bound to user and cart contents), allergen and diet checks, the ₹2,000 re-ask, treating restaurant text as data. The prompt may repeat them; the code must enforce them.
3. **Commits**: small, clear messages, on every day from 21 to 27 Dec (they read the history). No squash or history rewrite. Commit and push only with Arka's yes; one yes covers the session's commits on that task.
4. **No secrets** in code, commits, logs, TASKS or chat: keys live in `.env` (ignored) and in the host's settings. `.env.example` lists names only. Never paste a key; Arka types keys himself.
5. **Accounts, sign-ups, deploy targets, paid tiers and API keys are Arka's.** Free tiers only; state any cost before using it. LLM calls in evals cost money or quota: say how many before a run.
6. **Honest numbers**: every eval number comes from a script in this repo, with the command and the commit. Report failures; never tune on the hidden-test copy.
7. **Arka must explain every part.** Write `docs/EXPLAIN.md` as you go: per file, what it does, why this way, what breaks it, where AI wrote it and how it was checked. Keep it plain (Arka's voice: point first, short sentences).
8. **AI usage log**: append one line per session to `docs/AI_LOG.md` (date, agent, task, what was accepted, what was rejected or fixed by hand). The README needs it, and the walkthrough asks where AI helped.
9. Keep every session's transcript until results (11 Jan).
10. No personal data from Arka's other work in this repo. Round 1 notes live in `../twiggy-genie-private/` (never commit them).
