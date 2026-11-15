# Region landmark lists and area bounds - PROPOSAL (S1), for approval at the S2 gate

Not yet seen on any face: MediaPipe's landmark model is not downloaded, so nothing here is checked against a real overlay. Index groups come from the installed MediaPipe 1.2.2 (`FaceLandmarksConnections`); the **order** of points inside each polygon and the choice of brow rows are my reading of the mesh and must be confirmed on overlays. Indices refer to the 478-point Face Landmarker output. "Left/right" are as MediaPipe names them (image-left eye = MediaPipe "right eye", indices 33...).

Shared: `W` = distance between landmarks 234 and 454. Regions have no dilation of their own (spec 5, 7.3). Area bounds are % of the 1024 x 1024 image and are **estimates**: a frontal face filling about 40% of the frame width gives W near 410 px, face-oval area near 18% of the image; each bound below is a guessed share of that. They are meant to catch an empty or runaway mask, not to be precise. I will re-derive them from the first real masks and ask you to approve the final numbers.

| Procedure | Form | Landmark indices | min_area_pct | max_area_pct |
|---|---|---|---|---|
| P-01 eyelid crease | two polygons (one per eye): upper-lid line, then back along the lower edge of the brow | image-left eye: `33,246,161,160,159,158,157,173,133` then `55,65,52,53,46`; image-right eye: `263,466,388,387,386,385,384,398,362` then `285,295,282,283,276` | 0.2 | 1.5 |
| P-02 nose | convex hull of the nose group | `1,2,4,5,6,19,45,48,64,94,97,98,115,168,195,197,220,275,278,294,326,327,344,440` | 0.5 | 2.5 |
| P-03 lips | one polygon, outer lip loop (inner mouth included, so teeth never show for a closed mouth) | `61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146` | 0.3 | 1.2 |
| P-04 forehead lines | one polygon: upper face-oval arc plus upper brow edges | `21,54,103,67,109,10,338,297,332,284,251` then `300,293,334,296,336` then `107,66,105,63,70` | 1.0 | 4.5 |
| P-05 jawline | band along the lower face oval, drawn **inward** (face side only), width 0.12 x W; never beyond the oval, so no neck or hair | polyline `93,132,58,172,136,150,149,176,148,152,377,400,378,379,365,397,288,361,323` | 0.8 | 3.5 |

Points to check on the overlays (S2):
1. P-01: that `46,53,52,65,55` / `276,283,282,295,285` are the **lower** brow rows (eyes would otherwise be cut off); frames of glasses on F-04 (expected finding).
2. P-02: the hull of the nose group may include part of the nostril wings and a little cheek; if it reaches the lips or eyes, trim.
3. P-04: hair covering the upper forehead (landmark 10 sits near the hairline); regions never extend over hair by design, so a fringe shrinks the area and may fail `min_area_pct`.
4. P-05: AC-K2 also allows P-05 to extend 25% below the face bounding box; this band stays on the oval, so it should not need that.
5. These are **placeholder regions for placeholder procedures** (pending uncle, Q8), and wording in the viewer stays "areas where people commonly ask about this procedure".
