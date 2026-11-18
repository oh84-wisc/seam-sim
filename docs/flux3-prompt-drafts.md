# FLUX 3 edit prompts: caption-style drafts (v2)

Drafted 2026-11-17 for the owner to review. **Not in `sim/cells.json` yet.**

## Why

The edit prompts for the FLUX3K cells (v1) are short instructions copied from F0, such as "Make the lips visibly fuller ... and change nothing else in the photo." mflux's FLUX 3 notes (`mflux/models/flux3/README.md` in the installed package) recommend a different style for edits: describe the target image as a complete caption of the reference, with the edit folded in. These drafts follow that style. Whether they work better is UNVERIFIED until practice runs on the practice face.

All five drafts share the same opening, so the only difference between them is the change itself. The opening is generic ("the same adult as in the reference image"), because one prompt must work for every sample face.

## Why they are not in cells.json yet

Two protected tests check the committed cell list:
- `sim/tests/test_config_strings.py` `test_cells_rules` requires every cell to be version 1.
- `sim/tests/test_summary_ratings.py` `test_from_root_reads_only` expects exactly 23 cells.

Adding v2 entries would break both, and existing tests may only be changed with the owner's OK. There are two ways forward:
1. **Edit v1 in place (recommended).** The cells are not frozen yet, so the prompt can be changed without a new version (`simulator.cells.change_prompt`). Practise v1 first to have a baseline, then switch the prompt and practise again. Both tests keep passing. Note that both practice runs are then recorded under version 1.
2. **Add v2 entries.** This keeps both prompts side by side in `cells.json`, but the owner must first allow the two tests to be updated.

## Drafts

| Cell | Draft v2 edit prompt (common opening shortened to "…") |
|---|---|
| P-01.FLUX3K | … now with natural double eyelids: a clearly visible, softly defined upper-eyelid crease on both eyes. |
| P-03.FLUX3K | … now with visibly fuller upper and lower lips with a clearly defined edge, mouth closed. |
| P-06.FLUX3K | … now with a visibly higher, straighter nose bridge between the eyes; the nose tip and nostrils are unchanged. |
| P-07.FLUX3K | … now with visibly narrower jaw angles below the ears and a slimmer lower face; the chin, cheekbones and neck are unchanged. |
| P-08.FLUX3K | … now with smoother skin on the forehead and cheeks: softer fine lines and natural fine pores, not airbrushed. |

Common opening, used word for word at the start of each prompt:

> A realistic, unretouched studio portrait photograph of the same adult as in the reference image: frontal view, neutral relaxed expression, identical face shape, features, hair, skin tone, clothing, plain light-gray background and soft even lighting,

Full text of one example (P-03.FLUX3K):

> A realistic, unretouched studio portrait photograph of the same adult as in the reference image: frontal view, neutral relaxed expression, identical face shape, features, hair, skin tone, clothing, plain light-gray background and soft even lighting, now with visibly fuller upper and lower lips with a clearly defined edge, mouth closed.
