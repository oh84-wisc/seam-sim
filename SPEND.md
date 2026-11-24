# Spend log

Every paid API call or service, approved by the owner first (CLAUDE.md, "Paid APIs and cost").

| Date | Provider | What | Purpose | Approved | Amount | Status |
|---|---|---|---|---|---|---|
| 2026-11-20 | Google Colab | Pro+, one month (500-600 compute units, expire after 90 days) | Four edit LoRAs (P-01 and P-03 on klein 4B and 9B) on Colab, pipeline check first; estimate ~75-390 units, stop at about 400 units (ADR 0008) | Owner, 2026-11-20 | USD 53.99 (USD 49.99 + USD 4.00 tax, paid) | Purchased 2026-11-23 (600 units shown in Colab: 100 + 500); cancel after training (track units with `lora_runs status`) |
| 2026-11-20 | Anthropic API | Claude Haiku 5.5 ($0.10 in / $0.50 out per million tokens under 100K prompt tokens; 5x above) | Chat agent v1: safety check, agent turns, citation check, ~25-case eval x 3 runs (ADR 0009, 0012) | Owner, 2026-11-20 | estimate USD 10-20, cap USD 30 (enforced by a local usage log) | Key in `.env`. Spent USD 3.86 so far (usage log): sources token count USD 0.00; four real chat sessions 2026-11-23/24 USD 0.64; citation-check probe USD 0.001; eval 2026-11-24: small run USD 0.02, full run 1 USD 1.27, re-run of 14 cases USD 0.72, full run 2 USD 1.20 |
| 2026-11-22 | OpenAI | ChatGPT Plus, one month (image limits not published; free plan reported at about 2-3 images per day) | Training faces and pairs for the P-01 and P-03 edit LoRAs: 50 before images (25 faces x 2 views) + 100 after edits, about 200-230 generations with retries (ADR 0003, `docs/training-face-prompts.md`) | Owner, 2026-11-22 | KRW 29,000 (paid) | Purchased 2026-11-22; cancel before renewal |
