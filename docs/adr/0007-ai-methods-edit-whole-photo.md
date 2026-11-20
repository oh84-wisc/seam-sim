# AI methods edit the whole photo; change outside the region is measured, not failed

Tuning round 1 (2026-11-19, face-05, 1 yes out of 18) showed seams as the most common fault: the AI output was pasted back only inside a tight region, so a moved outline (nose bridge, jaw) was cut off at the region edge and the old outline stayed outside it. A comparison test on FLUX2K4 showed that a looser, softer mask and no mask at all both remove the seams; no mask gave whole, natural outlines but also small whole-photo side effects (tone, skin texture) and sometimes a changed nearby feature (a bigger nose tip). The owner decided (paused no-mask interview, 2026-11-19; recorded in the 2026-11-20 direction session) that every AI method edits the whole photo, because real before-and-after photos also differ a little in tone and light. Method A (landmark warp) is unchanged.

1. Every AI method (FLUX3K, FLUX2K4, QWEN21, and every later one, including FLUX.2 klein 9B and the edit-LoRA methods of ADR 0008) edits the whole photo, with no paste-back. QWEN21 no longer gets the mask as input.
2. For AI methods, the change outside the region is measured and recorded, but it never fails an image or triggers a retry, so AI methods get one attempt per view. Method A keeps the strict check and its one retry.
3. Colour matching stays: it is measured on everything outside the region and applied to the whole output.
4. ADR 0001 condition 3 is amended: small whole-photo differences are fine; another feature visibly changing shape, size or colour is a no.
5. F0 decision D73 stays: no surgery or procedure names in edit prompts (and in edit-LoRA captions); any other wording is allowed, and wording is also used to reduce side effects.

## Consequences
- For AI methods the owner's rating (condition 3) is now the only guard against side effects; the measured outside change is shown in the review viewer and the report as evidence, not as a gate.
- Round-1 ratings were made under the old pipeline. No cell was frozen, so no version number changes: a re-run simply adds a new tuning record (its notes say `whole_photo: true`) and is rated fresh; round-1 ratings never count toward the pass line.
- Implemented 2026-11-20: a per-method `whole_photo` setting in `methods.json` (on for QWEN21, FLUX3K, FLUX2K4 and FLUX2K9; QWEN21's `native_mask` is now false), the runner path in `sim/simulator/runner.py`, colour matching on everything outside the region (`compose.match_colour(..., all_outside=True)`), tests in `sim/tests/test_whole_photo.py`.
