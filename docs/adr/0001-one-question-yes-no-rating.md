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
- **Pass line** (fixed before rating): a cell needs at least 5 sample faces and at least 80% of its illustrations rated yes. Only cells that pass are shown to users.
- Rating is **blind**: method and file names are hidden and the order is shuffled, with the seed saved in the ratings file. Method names appear only in the summary.
- The two F0 cells (lips × A, forehead lines × B2) are **re-rated** on the new ChatGPT sample faces under this rule; until then they are candidate cells, not proven ones.
- Ratings are saved locally (e.g. `results/ratings.json`). They are git-ignored, and the git hook blocks them from being committed.

## Considered options
- Keep F0's three scales with better anchors. Rejected: slower, and anchors did not stop drift.
- Rate only "intended change" and leave naturalness and outside changes to automatic checks. Rejected: the owner judged that an image that looks fake, or changes other features, cannot be shown to a user, so it is a no.
- Count not sure as excluded. Rejected: it can make a cell look better than it is.
