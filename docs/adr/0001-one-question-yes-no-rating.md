# One yes/no/not-sure question per illustration, with a fixed meaning

In F0 the owner rated every image on three 1-5 scales, and "Intended change" was read differently at different times: 41 of 60 re-rated items moved. We replace the scales with one question per illustration, "'{visible change}' 예시로 쓸 수 있나요?", answered yes / no / not sure, with an optional note. "Yes" has a fixed meaning that is written down before any rating, and it is never reinterpreted.

**Yes** requires all four:
1. the visible change can be seen at **1x Side-by-side** (seeing it only with Blink or zoom is a no);
2. it is in the stated region, in the stated direction (e.g. a nose that came out wider for "nose narrower" is a no);
3. nothing outside the region looks changed (other features, whole-face tone);
4. the image looks like a real photo (smeared skin, odd teeth or a plastic look is a no).

If any one condition fails, the answer is **no**. If the owner cannot tell one of them, the answer is **not sure**.

The viewer shows only the question line and the three buttons, plus one short hint line restating the rule, so rating stays fast.

## Consequences
- Rating is **per image**: one sample face, one visible change, one method, always next to its own original.
- **Not sure counts as no** in every summary, and is also reported as its own count.
- **Pass line** (fixed before rating): at least 80% of the cell's illustrations, over all faces tried for that cell, are rated yes. There is no minimum number of faces; the summary always shows the face count next to the yes rate (e.g. "2/2" vs "5/5") so the amount of evidence stays visible. Only cells that pass are shown to users. (Amended 2026-11-16: the earlier "at least 5 sample faces" minimum was dropped by the owner.)
- Rating is **blind**: method and file names are hidden and the order is shuffled, with the seed saved in the ratings file. Method names appear only in the summary.
- **One illustration per face per cell**, from a saved seed, with one retry only if the drift check fails. No best-of-N picking, so the yes rate reflects what users would get. (Added 2026-11-17.)
- **Prompts are frozen before rating.** Each method's edit prompt per visible change is tuned on one practice face that is never rated or shown, and frozen when the owner has looked at the practice results and approves. Changing it later makes a new method version that is rated fresh. (Added 2026-11-17.)
- No F0 result carries over: every cell is rated fresh on the new ChatGPT sample faces under this rule. (Amended 2026-11-16: the visible change "forehead lines smoother" is retired; "lips fuller" is re-tested with the new method list.)
- Ratings are saved locally (e.g. `results/ratings.json`). They are git-ignored, and the git hook blocks them from being committed.

## Considered options
- Keep F0's three scales with better anchors. Rejected: slower, and anchors did not stop drift.
- Rate only "intended change" and leave naturalness and outside changes to automatic checks. Rejected: the owner judged that an image that looks fake, or changes other features, cannot be shown to a user, so it is a no.
- Count not sure as excluded. Rejected: it can make a cell look better than it is.
