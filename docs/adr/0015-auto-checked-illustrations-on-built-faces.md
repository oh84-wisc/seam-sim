---
status: accepted (2026-11-26)
---

# Built faces show auto-checked illustrations with their own badge (narrows ADR 0001)

ADR 0001 says an illustration reaches a pre-consult adult only after the owner rates it yes in the final round. A built face (from the face builder, ADR 0016) is new each time and has no rated cells, so under that rule it could never show an illustration, which removes the point of the builder. We decided (2026-11-26) that on a built face only, an illustration made with the visible change's **chosen method** may be shown when it passes the agent's automatic check, with an extra badge saying it was auto-checked and not rated, on top of the usual "AI-generated illustration, not a prediction" label. Sample faces keep ADR 0001 unchanged.

## Rules
- **Method:** only the chosen method of each visible change. A visible change with no chosen method has no illustration on built faces (placeholder illustrations, ADR 0011, are for sample faces only).
- **Auto-check:** Haiku 5.5 vision gets the original and the illustration for both views and answers the four yes conditions of ADR 0001 (visible at 1x in at least one view; right region and direction in every view; no other feature visibly changes; looks like a real photo), and the landmarks must be found on the output. A fail gets one retry with a new seed; a second fail shows that treatment as unavailable on this face with a neutral reason. A failed illustration is never shown.
- **When:** after the user picks a candidate, every fitting treatment joins a background queue on the local worker, one at a time; opening a treatment moves it to the front. Each treatment shows its state (making, ready, unavailable on this face). Finished illustrations are saved with the built face.
- **Fit:** decided from the built face's trait picks, as for sample faces. Picks the user was warned about (e.g. bangs over the forehead) are still attempted; the auto-check decides.
- **Safety path:** no built face and no illustration, as everywhere.

## Considered options
- **Owner rates first.** Rejected: keeps ADR 0001 strict, but every build would wait on the owner, which does not work for a user or a live demo.
- **No illustrations on built faces.** Rejected: the builder would only make faces.
- **Technical checks only (landmarks, outside change).** Rejected: they cannot tell whether the change is there or goes the right way.
- **Show failed illustrations with a "may be distorted" note.** Rejected by the owner: every shown image must still look like a real photo.

## Consequences
- The glossary gains **Auto-checked illustration**. The badge is a new safety text, shown at full strength like the others; its wording goes in the strings file.
- The judge's agreement with the owner is measured once, offline, before the presentation: the owner blind-rates the auto-checked illustrations from the eval builds (ADR 0016). Nothing waits for the owner in normal use.
- Time on the Mac: about 140 s per view, so about 5 min per treatment (up to 10 with the retry) and about 25-50 min for all fitting treatments of one face.
