# CLAUDE.md - rules for this project

## What this is
A Korean-first plastic-surgery information agent. Its main function is a labeled face-illustration simulator, with sourced Q&A, refusal and handoff around it. It is a solo course project shown on the owner's own machine. It is NOT a deployed service and gives NO personal medical advice. The earlier research phase (F0) is archived in the old repo `plastic-surgery-agent` (git tag `f0-archive`); its conclusions are in `docs/F0-findings.md`. The owner's original mock-up, showing what they had in mind at the start, is in `docs/prototype/` (reference).

## Workflow
Feature pipeline (skills are typed by the owner): `/grill-with-docs` -> `/to-spec` (same session) -> `/plan-workflow docs/<feature>-spec.md` (new session) -> `/orchestrate-plan docs/<feature>-plan.json`. `/feature-flow` shows where we are.
- Specs need testable acceptance criteria. Put them in the spec's testing section.
- The owner reads the spec and the workflow diagram before any code is written.
- When something is uncertain (legal, medical, technical), say so and say how to verify it. Do not present guesses as facts.
- Give one clear recommendation, not a menu. When asking questions, mark the recommended option.
- Reply in English unless the owner asks for Korean. UI text and prompts that users see go in a strings file, not in code.
- Comment key code in Korean, in simple words. Avoid high-level abstractions such as React `useEffect`.
- Frontend work is verified with a browser screenshot, saved for the owner.

## Protected paths (workers and critics read these, never edit them)
- `GLOSSARY.md` and `docs/adr/` - changed only in `/grill-with-docs` sessions with the owner.
- `sim/tests/` and any future `tests/cases/` (the test-question set) - a worker may add tests for its own task, never edit or delete existing ones to make a task pass.
- `.env`, `.claude/settings.json` (hooks).

## Medical safety (applies to anything the agent says)
- Answer only from approved sources, with a citation for every medical claim. The chat screen always shows "참고용 정보이며 공식 의료 자문이 아닙니다", and so does every consult-notes file (ADR 0009).
- If sources do not cover the question, say "I don't know" and suggest a professional.
- Never diagnose. Never give dosage, drug-use or self-treatment instructions.
- Never promise or predict results. Never encourage or pressure toward a procedure.
- Face-region features use the wording "areas where people commonly ask about this procedure", never "you need this".
- Any generated "after" image is labeled "AI-generated illustration, not a prediction".
- If the user may be a minor, or shows distress about their appearance, use a neutral supportive tone and suggest talking to a professional; do not encourage procedures.
- Tell the user clearly when a consultation/handoff starts and ends.
- The knowledge base is the original saved text of approved source pages (Claude finds them on allow-listed sites, the owner approves the list) placed in the agent's prompt with API citations (ADR 0009). Never an LLM-written summary, and never the model's own medical knowledge.
- The health profile is only checked for gaps and contradictions and turned into questions for a real consultation; never judge risk, suitability or need from it (ADR 0010).
- Self-harm signals get the fixed crisis message from the strings file; the model never writes it (ADR 0012).

## Data rules
- NO real patient data or patient photos, anywhere.
- Faces are AI-generated, except consented real faces (ADR 0017): any adult who agreed (owner's word), presentation only, kept on this Mac, git-ignored, never sent to any API, never used for training, linked to no account, deleted after the course. Ask before using any real photo anywhere outside the machine.
- Do not copy source text verbatim at length; write own summaries with citation, and record each source's license.
- Synthetic data is fine for tests, labeled as fictional.
- Health profiles are fictional demo data, the owner's included; the owner's real ID and birth date are allowed (ADR 0010). Passwords are hashed; the accounts database stays local and git-ignored.
- Saved source-page texts stay local and git-ignored; they are model input only (ADR 0009).
- Conversation logs stay local and git-ignored. No model training on user data.

## Paid APIs and cost
- No paid API call or new paid service without asking the owner first, stating provider, purpose and rough cost.
- Prefer small tests and caching. Record spend in `SPEND.md`.
- The chat agent uses Claude Haiku 5.5 with the owner's key in `.env`, capped at $30 by a local usage log (ADR 0012). Any other model needs a new `SPEND.md` line and the owner's OK.

## Git
- Never commit images, logs, ratings, model weights, `.env` or tokens (they are in `.gitignore`; if one shows up in `git status`, stop and tell the owner).
- Check `git status` before committing. Commit after the owner has reviewed a finished unit of work (for pipeline features: after reading `docs/<feature>-report.md`). Never push, never amend or rewrite history.
- Commit messages follow the `write-commit-message` skill. No `Co-Authored-By` line and no other attribution trailer.

## Tests
- Run: `.venv/bin/python -W ignore -m unittest discover -s sim/tests`
- Create the environment first: `uv venv --python 3.12 && uv pip sync --require-hashes sim/requirements.lock` (large install: torch, mediapipe).
- Model weights are not in git. They live in `sim/models/` (git-ignored).
