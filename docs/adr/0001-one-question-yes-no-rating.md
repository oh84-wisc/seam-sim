# One yes/no/not-sure question per illustration, with a fixed meaning

In F0 the owner rated every image on three 1-5 scales, and "Intended change" was read differently at different times: 41 of 60 re-rated items moved. We replace the scales with one question per illustration, "'{visible change}' 예시로 쓸 수 있나요?", answered yes / no / not sure, with an optional note. "Yes" has a fixed meaning that is written down before any rating, and it is never reinterpreted.

**Yes** requires all four:
1. the visible change can be seen at **1x Side-by-side** in at least one view (front or profile; seeing it only with Blink or zoom is a no);
2. in every view, it is in the stated region, in the stated direction (e.g. a nose that came out wider for "nose narrower" is a no);
3. in every view, no other feature visibly changes shape, size or colour; small whole-photo differences in tone, lighting or skin texture are fine, as in real before-and-after photos (amended 2026-11-20 with ADR 0007; was "nothing outside the region looks changed (other features, whole-face tone)");
4. every image looks like a real photo (smeared skin, odd teeth or a plastic look is a no).

(Amended 2026-11-18: each cell now makes a front and a profile illustration, and the user can see both with the view switcher, so one rating covers both views. A change only has to show in one view, because some changes, like nose height, cannot show from the front; but a broken image in either view would reach the user, so conditions 2 to 4 apply to every view. See ADR 0006.)

If any one condition fails, the answer is **no**. If the owner cannot tell one of them, the answer is **not sure**.

The viewer shows only the question line and the three buttons, plus one short hint line restating the rule, so rating stays fast.

## Consequences
- Rating is **per sample face and cell**: the front and profile illustrations of one visible change by one method, each next to its own original. The optional note says why. (Amended 2026-11-18; was per image.)
- **Not sure counts as no** in every summary, and is also reported as its own count.
- **Pass line** (fixed before rating): the cell has a final-round rating on every rated sample face its treatment fits, and every one is yes. Not sure, a drift-failed image and a missing rating all keep the cell from passing. There is no minimum number of faces; the summary always shows the face count (e.g. "3/3" vs "1/1") so the amount of evidence stays visible. Only cells that pass are shown to users. (Amended 2026-11-16: the earlier "at least 5 sample faces" minimum was dropped by the owner. Amended 2026-11-18 on the instructor's feedback: every face yes replaces "at least 80%"; with three rated faces, 80% would already mean every face. The owner may revisit this.)
  **Superseded 2026-11-20 (owner, before any final rating):** the pass line is now per face. An illustration passes on a face when its final-round rating is yes; not sure and a missing rating do not pass. Each visible change uses one **chosen method**: the frozen cell with the most passing faces (ties go to the lower mean generation time, both views together, then the cell list order). Users see the chosen method's passing illustrations only; on the other faces that change fits, it shows as unavailable with a neutral reason, and the count (e.g. 2/3) is always shown. A no-rated image never reaches a user. Reason: the instructor advised showing the near-best results, and an all-faces-or-none rule would hide yes-rated illustrations along with the failed one. Different visible changes may still use different methods; mixing methods across faces within one change was rejected, so each chosen method keeps a clear claim ("this method does this change on these faces").
- Rating is **blind**: method and file names are hidden and the order is shuffled, with the seed saved in the ratings file. Method names appear only in the summary.
- **One illustration per face, view and cell**, from a saved seed, with one retry only if the drift check fails. No best-of-N picking, so the ratings reflect what users would get. (Added 2026-11-17; per view since 2026-11-18. Since 2026-11-20 the drift retry applies to method A only; AI methods get one attempt per view, see ADR 0007.)
- **New methods from ADR 0008** (FLUX.2 klein 9B as it is, klein 9B with an edit LoRA, klein 4B with an edit LoRA) are new cells and follow this flow unchanged; a LoRA's strength is frozen together with the cell's edit prompts. Training faces (ADR 0003) are never rated. (Added 2026-11-20.)
- **Prompts are frozen before the final round.** Each cell has a front and a profile edit prompt, versioned together. They are improved in tuning rounds: normal blind rating rounds on face-05 (all five treatments fit it), using the notes. The owner freezes a cell when the tuning results are good enough; only frozen cells go into the batch and the final round, which rates every rated face the cell fits, face-05 included. Tuning ratings never count toward the pass line. Changing either prompt after freezing makes a new cell version that is rated fresh. (Added 2026-11-17 with a separate practice face that was never rated; amended 2026-11-18: the practice face and practice step are removed on the instructor's feedback, so tuning happens on a rated face. Face-05's final ratings may be a little optimistic because it was tuned on; the pass line still needs face-02 and face-06 to be yes where they fit.)
- No F0 result carries over: every cell is rated fresh on the new ChatGPT sample faces under this rule. (Amended 2026-11-16: the visible change "forehead lines smoother" is retired; "lips fuller" is re-tested with the new method list.)
- Ratings are saved locally (e.g. `results/ratings.json`). They are git-ignored, and the git hook blocks them from being committed.

## Considered options
- Keep F0's three scales with better anchors. Rejected: slower, and anchors did not stop drift.
- Rate only "intended change" and leave naturalness and outside changes to automatic checks. Rejected: the owner judged that an image that looks fake, or changes other features, cannot be shown to a user, so it is a no.
- Count not sure as excluded. Rejected: it can make a cell look better than it is.
