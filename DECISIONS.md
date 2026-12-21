# Decisions ("We chose X because Y"). Feeds ARCHITECTURE.md trade-offs and the walkthrough.

## Open (Arka decides)
- D1 Stack. Lead's starting proposal: one TypeScript Next.js app on Vercel (web app, Commerce API and `/mcp` in one deploy, no sleep on the free tier), Neon Postgres, the official MCP TypeScript SDK, Vercel AI SDK for Genie, Gemini or Groq free tier for the LLM. The alternative is Python FastAPI, which Arka knows better, but free Python hosts tend to sleep, and a cold start can fail the hidden tests. Lead checks current library docs (context7) before building on either.
- D2 LLM provider and the cost cap for evals.
