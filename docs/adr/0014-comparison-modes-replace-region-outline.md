# Comparison modes replace the region outline picture on the simulator tab

The simulator tab showed two pictures: the original with the region outline drawn on it, and the drag slider. The outline picture repeated the original and drew attention to a marked "spot" on the face. The owner wants the comparison itself to carry the page. We decided (2026-11-26) to drop the outline picture from the simulator tab. In its place there is one wide comparison box with three comparison modes, picked by tabs: 나눠 보기 (the existing drag split, the mode a page opens in, with the existing one-time hint), 겹쳐 보기 (opacity overlay) and 번갈아 보기 (blink, its own mode). The region is still named, as text only, in the "areas where people commonly ask about this procedure" wording.

## Considered options
- **Keep the outline next to the modes (two columns).** Rejected: the original would be shown twice, and the comparison box would stay small.
- **Overlay starting at 50 or 100.** Rejected for 0 (original only): the user starts from the face as it is and blends toward the illustration. Because a slider that goes "up" from the original reads like turning up an amount, it carries a note that the blend is not a treatment amount, and its ends are named 원본 / 예시 그림, with no number.
- **Blink as a toggle inside the overlay mode.** Rejected: it is its own mode. It swaps every 500 ms (well under the WCAG three-flashes-per-second limit), can be paused, and starts paused under reduced motion.
- **Remove outlines everywhere.** Rejected: only the simulator tab and its /api/sim responses lose them. The pipeline's overlay images and the review route stay for the owner's own region checks.

## Consequences
- In 겹쳐 보기 and 번갈아 보기 the label strips baked into the two images blend or swap. This is a deliberate narrowing of the Safety text rule: the "AI-generated illustration, not a prediction" caption under the box (and the placeholder badge) stays at full strength in every mode, so the label is always readable.
- Existing tests that pin the outline on the simulator tab and in /api/sim responses are changed on purpose by this feature (owner-approved). The review-route outline tests stay.

(Amended 2026-11-26, owner, commit 654fe71: the slider hint in 나눠 보기 is no longer one-time. It plays every time 나눠 보기 opens: after a 0.6 s pause the line sweeps 50 -> 15 -> 85 -> 50.)
