---
status: superseded by ADR-0012
---

# The agent loop uses the Anthropic SDK Tool Runner, as an exception to "avoid high-level abstractions"

CLAUDE.md asks to avoid high-level abstractions, so that the owner can read and explain all the code. For the agent loop we chose the Anthropic Python SDK's Tool Runner, a thin helper that runs the model→tool→model cycle. The alternative was a hand-written loop, which would match the rule. Both perform the same, since time and cost come from model and image calls. The Tool Runner saves writing retries and loop plumbing, and its per-turn hooks still allow logging every decision for evaluation and blocking actions that need approval. The exception covers the agent loop only. The UI stays free of `useEffect`.

## Considered options
- Hand-written loop over the SDK: fully visible, roughly 100-150 lines. The fallback if the Tool Runner gets in the way.
- Claude Agent SDK: built-in bash and file tools that this agent must not have.
- LangGraph: an extra framework to learn in four weeks.

## Consequences
- CLAUDE.md needs a one-line stated exception before the agent loop is built.
- Stop rule: a final answer, or 8 tool calls per turn.
