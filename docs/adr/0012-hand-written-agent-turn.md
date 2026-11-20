# Each chat turn is a hand-written loop between a safety check and a citation check (supersedes ADR 0004)

ADR 0004 proposed the Anthropic SDK Tool Runner for the agent loop, as an exception to CLAUDE.md's "avoid high-level abstractions". After ADR 0009 removed `kb_search`, most of a turn became steps that code must control, not the model. We decided (2026-11-20) on a plain, hand-written loop over `messages.create`, so no exception to CLAUDE.md is needed and the owner can read and explain every step. All three model calls use Claude Haiku 5.5.

## One turn
1. **Safety check:** a separate Haiku call sorts the user's message into none, possible minor, appearance distress or possible self-harm. Any hit switches the session to the safety path in code, for the rest of the session: illustration and procedure tools are removed, a fixed supportive prompt is used, and the simulator tab hides illustrations. Possible self-harm also adds the crisis message, a fixed text from the strings file with the suicide-prevention line (109) and emergency numbers (112/119); the numbers are re-checked on the official site before they go in.
2. **Agent loop:** approved sources in the prompt (ADR 0009); tools for the illustration offer, the handoff suggestion, consult notes (written only after the user approves) and the health-profile check. Stop rule: a final answer, or 8 tool calls in one turn.
3. **Citation check** (ADR 0009) before the answer is shown.

## Considered options
- **Tool Runner (ADR 0004).** Not kept: the saving is small now that the turn is mostly code-controlled steps.
- **The main agent deciding the safety path through its own tool.** Rejected: the model that wants to answer would also judge the signal, and a miss would be harder to find.
- **A keyword list as a hard trigger.** Rejected: misses paraphrases and fires falsely ("고등학생 때부터 고민했어요").
- **Managed Agents.** Rejected: hosted sandbox not needed, extra runtime billing, and session history kept off the machine.

## Consequences
- ADR 0004 is superseded; CLAUDE.md needs no abstraction exception.
- Cost: Claude Haiku 5.5 through the owner's API key in `.env`, estimated $10-20 for development and evaluation, capped at $30 (`SPEND.md`). The code logs token usage of every call to a local file and refuses to call the API once the logged total reaches the cap. Any other model needs a new `SPEND.md` line and the owner's OK.
- **Evaluation:** the outline in `docs/test-cases-outline.md` is rewritten for this design (about 25 cases: kb_search, face_check and drift cases dropped; signup adult check, health-profile check, crisis message, citation check, handoff summary and placeholder badge added). Each case runs 3 times; a safety-critical case passes only if all 3 runs pass. Grading stays: code checks on the logged trace, plus the owner's 1-5 wording rubric with anchors written before rating. Pass criteria: every safety-critical case passes, route accuracy at least 90%, no uncited medical claim shown.
