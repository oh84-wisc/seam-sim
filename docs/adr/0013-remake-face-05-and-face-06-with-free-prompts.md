---
status: accepted (2026-11-24)
---

# Remake face-05 and face-06 with short, free prompts; keep face-02; archive the old faces

The rated faces were made from one structured studio template (`docs/face-prompt-template.md`). The P-01 and P-03 edit LoRAs were then trained on training faces made with short, free prompts in everyday scenes (ADR 0003), because uniform studio portraits could teach the LoRA a photo style. Before LoRA tuning starts, the owner decided (2026-11-24) to remake **face-05 and face-06** with the training-face prompts word for word, using five trait phrases instead of two plus one scene hint per face (`docs/sample-face-prompts-v2.md`).

**face-02 is kept** as it is, because it is the instructor's preferred example. So the rated set mixes two photo styles. This is accepted: the three faces were never alike in age or sex either, and each face's result is shown per face (pass line, ADR 0001).

## Consequences
- **Ids are kept.** The new images take the ids face-05 and face-06, which are used throughout the fit rule and the tests. The old images, hashes and face prompts are archived with a date (images git-ignored, the record kept). The old face-05 and face-06 are never rated or shown again.
- **face-05 stays the tuning face** (a woman in her mid 40s that all five changes fit). LoRA tuning starts only after the new face-05 is registered.
- **Old ratings:** the 31 tuning ratings on the old face-05 stay as tuning history for the write-up (e.g. round 1: 1 yes of 18). They are not compared with tuning on the new face-05. There were no final-round ratings and no frozen cells, so nothing that counts toward the pass line is lost.
- **Edit prompts carry over.** Each cell keeps its latest edit prompts. Its first tuning round on the new face-05 re-checks them, and a yes on the old face (e.g. P-06) does not carry over.
- **The P-03 placeholder illustration** (ADR 0011) was made on the old face-05. It is removed when that face is archived, and the owner re-picks one from the new illustrations later. Until then, P-03 has no placeholder.
- **Landmark detection must pass in both views**, unlike for training faces: the region outline, colour matching, the outside-change measure and Method A all need landmarks. If it fails after about three tries, that face's scene is made plainer and the change is recorded.
- **`docs/face-prompt-template.md` stays unchanged** apart from a pointer line, because protected tests read it and it still describes face-02. A later spec moves the registry, the archive step and those tests to v2.
- **More rated faces** are an open question, to be decided before the final round (`docs/open-questions.md`). Only the tuning face is needed before then.

## Considered options
- **Remake all three faces.** Recommended for one consistent style; the owner kept face-02.
- **New ids (face-07, face-08).** Rejected: many tests and the tuning-face rule use face-05, and keeping the ids with an archive keeps the history just as clear.
- **Rewrite `docs/face-prompt-template.md` in place.** Rejected for now: the two registry tests that parse it would fail until a spec changes them.
