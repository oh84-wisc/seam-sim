# F0 findings: which method makes the face illustrations

Condensed from the archived F0 research (old repo `plastic-surgery-agent`, tag `f0-archive`: `reports/F0-report.md`, `f0/results/transfer/T1_REPORT.md`, DECISIONS.md D1-D95). All faces were AI-generated adults. Every result is an illustration of a described visible change, not a prediction of any real procedure.

## The question
Which local, offline method can show a plausible "after" illustration for five placeholder procedures: P-01 eyelid crease, P-02 nose narrower, P-03 lips fuller, P-04 forehead lines smoother, P-05 jaw more defined. Five AI faces x five procedures x several methods, one fixed intensity per procedure, rated blind by one rater (the owner) on Natural, Intended change, and Rest unchanged. Pass line (set before rating): each mean >= 3.0.

## Methods
| Method | What it is | Result |
|---|---|---|
| A | Landmark warp (MediaPipe face landmarks + thin-plate-spline), no model, no prompt | Ran 25/25, under 1 s each, offline |
| B1 | FLUX.2 klein 4B 4-bit (MLX), text prompt describing the visible change | Ran 25/25, ~66 s each; changed the whole image's tone (all 25 notes) |
| B2 | SDXL inpainting inside a landmark-derived mask, composited back onto the original | Ran 25/25, ~57 s each; surroundings untouched by construction |
| B3 | FLUX.1 Kontext dev 4-bit | Does not fit this Mac (18 GB RAM): 1 pilot image, 18 min, peak 18.5 GB, swap +6.8 GB. Stopped. Non-commercial license |
| B4 | Qwen-Image-2.1 | Not run (memory need documented as too large) |

Prompts describe only the visible change and never mention surgery or results.

## Result
**No method reached the pass line on Intended change** (A 1.80, B1 1.92, B2 1.92 out of 5; the line was 3.0). Natural and Rest unchanged were acceptable for A and B2. Per procedure, the intended change was seen reliably in only two cells:
- **A on lips**: 5.0 on all five faces.
- **B2 on forehead lines**: 4.2.

Eyelid crease and jaw: no method reached 2.0. Nose: A and B2 made it wider and flatter (wrong direction). A is a designed no-op on forehead lines. Speed and memory were not the problem (A 0.13 s, B2 ~57 s, no swap growth).

## Transfer check (T1)
One ChatGPT-generated face, methods A and B2, five procedures each: 10 of 10 ran without errors, B2 ~57 s each, no change outside the edit area after compositing. The owner was not satisfied with the result quality. It was not rated.

## Limits the reader must know
- One rater, five faces, one sample per cell. A gap of less than 0.5 is noise.
- The first ratings were given by feeling; the owner re-rated all 75 under the written anchors after seeing the first ranking (anchoring risk). 41 of 60 re-rated items moved. The final pass line was not changed afterwards.
- AI faces came from SDXL, which may favour B2 (also SDXL).
- Results on real faces: not known. Realism against real procedures was never measured; no clinician has seen the images.
- The eyelid test is weak on faces that already have a crease.

## What this means for the next phase
1. The only evidence-backed illustration cases are A for lips and B2 for forehead lines. Any other procedure needs a new approach, not more rating.
2. Lessons for the next evaluation: write the scale anchors and the pass line before rating, state "intended place and direction" in the scale, rate fewer things with a clearer scale, and decide up front whether a second rater is possible.
3. Open directions, none started: stronger intensity or new masks and prompts, newer local edit models, a rented GPU (needs approval and a cost estimate), LoRA fine-tuning (needs a written exception to the no-training rule and enough lawful data).
4. Safety and licensing carry-overs: SDXL inpainting is OpenRAIL++ (forbids use to provide medical advice or interpret results); FLUX.1 Kontext dev is non-commercial; the B1 and B2 weights are third-party builds, pinned by revision and hash in the old repo's `f0/MODELS.md`.

## Where the reusable code is
`sim/scripts/`: `f0lib.py` (regions, masks, landmarks helpers), `m_a.py` (warp), `m_b2.py` (inpainting), `h_worker.py`, `h_common.py`, `h_drift.py`, `h_rules.py`, `h_sampler.py` (worker, drift and resource checks), `t1_run.py` and `t1_b2.py` (transfer-check runners). `sim/procedures.json` holds regions and prompts, `sim/strings.json` the visible text (Korean and English labels). The blind-rating machinery, viewer and B1/B3 code were left behind in the archive.
