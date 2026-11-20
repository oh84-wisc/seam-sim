# Spend log

Every paid API call or service, approved by the owner first (CLAUDE.md, "Paid APIs and cost").

| Date | Provider | What | Purpose | Approved | Amount | Status |
|---|---|---|---|---|---|---|
| 2026-11-20 | Google Colab | Pro+, one month (500-600 compute units, expire after 90 days) | FLUX.2 klein 9B as-is run, edit-LoRA training (up to 2 visible changes), LoRA illustration runs; estimate ~75-150 units (ADR 0008) | Owner, 2026-11-20 | about USD 49.99 (third-party figure; confirm at sign-up) | Approved, not yet purchased |
| 2026-11-20 | Anthropic API | Claude Haiku 5.5 ($0.10 in / $0.50 out per million tokens under 100K prompt tokens; 5x above) | Chat agent v1: safety check, agent turns, citation check, ~25-case eval x 3 runs (ADR 0009, 0012) | Owner, 2026-11-20 | estimate USD 10-20, cap USD 30 (enforced by a local usage log) | Approved, key not yet in `.env` |
