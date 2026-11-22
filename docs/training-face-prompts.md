# Training face prompts (LoRA training faces, ADR 0003 and 0008)

**Status: approved by the owner, 2026-11-22** (ADR 0003: the owner approves the exact wording before any training face is made).

Training faces are fictional faces used only to build training pairs for the P-01 (upper-eyelid crease appears) and P-03 (lips fuller) edit LoRAs. They are never rated and never shown to users. The rated faces (face-02, face-05, face-06) keep `docs/face-prompt-template.md` unchanged.

## What changes from the sample-face template

All the trait lines stay word for word as the "fits" column in `docs/face-prompt-template.md`, so each face can serve every visible change. Only these lines change:

| Line | Sample-face template | Training-face variant |
|---|---|---|
| First line | "...unretouched **studio** portrait photograph..." | "studio" removed, because some backgrounds are rooms |
| Pose | always frontal, head level | one of the 5 pose options below (up to a few degrees of drift) |
| Hair | "neatly tied back with no loose strands" | one of 3 styles per sex + "no fringe or bangs, no loose strands"; the uncovered-face clause is unchanged |
| Camera and light | one fixed framing and light | "85 mm portrait lens at eye level" kept; then one framing option and one light option |
| Background and clothing | light-gray, navy sweater | one background option and one clothing option |

Across the 25 faces the picks follow a fixed pattern, so every two options (for example one light with one background) appear together exactly once. There is no randomness, so a re-run gives the same list.

## Front template

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult {PERSON}. No makeup, no glasses, no jewelry.
Pose: {POSE}, neutral relaxed expression, mouth closed, eyes fully open.
Hair: {HAIR}, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, {FRAME} {LIGHT}
Background and clothing: {BG}, {CLOTH}.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

## Options

**Pose** (`{their}` = her / his)
- P1: frontal view, looking straight into the camera, head level and not tilted or turned (the sample-face pose)
- P2: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to {their} left
- P3: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to {their} right
- P4: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side
- P5: frontal view, looking into the camera, chin very slightly raised (a few degrees)

**Light**
- L1: Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin. (sample-face light)
- L2: Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
- L3: Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
- L4: Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
- L5: Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.

**Framing**
- F1: head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. (sample-face framing)
- F2: slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge.
- F3: slightly wider framing, head, shoulders and upper chest, face centered, some space above the head.
- F4: head-and-shoulders framing, face slightly left of center, top of the head just below the top edge.
- F5: head-and-shoulders framing, face slightly right of center, top of the head just below the top edge.

**Background**: B1 plain light-gray background (sample-face background) · B2 plain off-white wall · B3 plain light beige wall · B4 plain muted blue-gray backdrop · B5 softly blurred, out-of-focus indoor room

**Clothing**: C1 dark navy crew-neck sweater (sample-face clothing) · C2 plain white crew-neck T-shirt · C3 light-gray crew-neck sweatshirt · C4 olive-green crew-neck sweater · C5 light-blue collared shirt, top button open

**Hair** (taken in turn)
- Women: tied back in a low ponytail · pulled up in a neat bun · chin-length bob tucked behind both ears
- Men: short, neatly cut, combed back off the forehead · short, neatly cut, combed to one side off the forehead · very short cropped hair

## The 25 faces

13 women and 12 men, ages early 20s to late 50s, light, medium and tan skin tones. All men add "clean-shaven with no beard, mustache or stubble", as in the sample faces.

| File | Person | Hair | Pose | Light | Framing | Background | Clothing |
|---|---|---|---|---|---|---|---|
| tf-01 | woman in her early 20s, light skin tone | tied back in a low ponytail | P1 | L1 | F1 | B1 | C1 |
| tf-02 | man in his early 20s, medium skin tone | short, neatly cut, combed back off the forehead | P2 | L2 | F2 | B1 | C2 |
| tf-03 | woman in her mid 20s, tan skin tone | pulled up in a neat bun | P3 | L3 | F3 | B1 | C3 |
| tf-04 | man in his late 20s, light skin tone | short, neatly cut, combed to one side off the forehead | P4 | L4 | F4 | B1 | C4 |
| tf-05 | woman in her late 20s, medium skin tone | chin-length bob tucked behind both ears | P5 | L5 | F5 | B1 | C5 |
| tf-06 | man in his early 30s, tan skin tone | very short cropped hair | P4 | L1 | F3 | B2 | C2 |
| tf-07 | woman in her early 30s, light skin tone | tied back in a low ponytail | P5 | L2 | F4 | B2 | C3 |
| tf-08 | man in his mid 30s, medium skin tone | short, neatly cut, combed back off the forehead | P1 | L3 | F5 | B2 | C4 |
| tf-09 | woman in her mid 30s, medium skin tone | pulled up in a neat bun | P2 | L4 | F1 | B2 | C5 |
| tf-10 | man in his late 30s, light skin tone | short, neatly cut, combed to one side off the forehead | P3 | L5 | F2 | B2 | C1 |
| tf-11 | woman in her late 30s, tan skin tone | chin-length bob tucked behind both ears | P2 | L1 | F5 | B3 | C3 |
| tf-12 | man in his early 40s, medium skin tone | very short cropped hair | P3 | L2 | F1 | B3 | C4 |
| tf-13 | woman in her early 40s, light skin tone | tied back in a low ponytail | P4 | L3 | F2 | B3 | C5 |
| tf-14 | man in his mid 40s, tan skin tone | short, neatly cut, combed back off the forehead | P5 | L4 | F3 | B3 | C1 |
| tf-15 | woman in her mid 40s, medium skin tone | pulled up in a neat bun | P1 | L5 | F4 | B3 | C2 |
| tf-16 | man in his late 40s, light skin tone | short, neatly cut, combed to one side off the forehead | P5 | L1 | F2 | B4 | C4 |
| tf-17 | woman in her late 40s, medium skin tone | chin-length bob tucked behind both ears | P1 | L2 | F3 | B4 | C5 |
| tf-18 | man in his early 50s, medium skin tone | very short cropped hair | P2 | L3 | F4 | B4 | C1 |
| tf-19 | woman in her early 50s, tan skin tone | tied back in a low ponytail | P3 | L4 | F5 | B4 | C2 |
| tf-20 | man in his mid 50s, light skin tone | short, neatly cut, combed back off the forehead | P4 | L5 | F1 | B4 | C3 |
| tf-21 | woman in her mid 50s, light skin tone | pulled up in a neat bun | P3 | L1 | F4 | B5 | C5 |
| tf-22 | man in his late 50s, tan skin tone | short, neatly cut, combed to one side off the forehead | P4 | L2 | F5 | B5 | C1 |
| tf-23 | woman in her late 50s, medium skin tone | chin-length bob tucked behind both ears | P5 | L3 | F1 | B5 | C2 |
| tf-24 | man in his mid 20s, tan skin tone | very short cropped hair | P1 | L4 | F2 | B5 | C3 |
| tf-25 | woman in her mid 20s, medium skin tone | tied back in a low ponytail | P2 | L5 | F3 | B5 | C4 |

## Profile template (training-face variant)

This is the sample-face profile prompt with only three changes:
- Hair says "the same as in the uploaded photo".
- Light says "the same as in the uploaded photo".
- Background and clothing say "the same as in the uploaded photo".

The pose wording stays word for word, because "standard clinical lateral (profile) photograph" is what made the model turn all the way. The profile gets its drift from ChatGPT's own small differences, not from the prompt.

```text
Create image: The same fictional {SUBJECT} as in the uploaded photo, photographed again in the same session. Keep {THEIR} identity exactly the same: same face shape, same eyes, same eyebrows, same nose, same lips, same skin tone and texture, same hair, same age. Only the head angle changes.

Pose: a true 90-degree side profile, like a standard clinical lateral (profile) photograph used to show the nose. Head and shoulders turned together to {THEIR} left, so the camera sees only the right side of {THEIR} face and {THEY} faces the right edge of the image. The camera is exactly at {THEIR} side: only {THEIR} right eye is visible, the left eye is completely hidden, and the cheek does not cover any part of the nose. The full outline of {THEIR} forehead, nose bridge, nose tip, lips and chin is seen against the background. Head level, not tilted up or down, chin neither raised nor tucked. {THEY} looks straight ahead in the direction {THEY} is facing. Neutral relaxed expression, mouth closed, eye fully open.

Keep these features exactly as in the uploaded photo, do not improve or change them:
- Eyelid: smooth single eyelid (monolid) with no visible crease.
- Nose: low, flat nose bridge; in profile the bridge line between the eyes and the tip is shallow with little height, and the nose tip is rounded. Do not make the nose higher, longer or sharper.
- Lips: thin lips with a clearly defined edge.
- Lower face: broad, square lower face with a clearly visible wide jaw angle below the ear; the jaw line and neck clearly visible.
- Skin: natural forehead lines, fine lines at the outer corner of the eye, and visible pores on the cheek. Not airbrushed. No makeup, no glasses, no jewelry.
- Hair: the same as in the uploaded photo; forehead, eyebrow, ear, cheek and jaw fully uncovered.

Camera and light: the same as the uploaded photo. 85 mm portrait lens at eye level, the same framing and the same light as in the uploaded photo, no shine or glare.

Background and clothing: the same background and clothing as in the uploaded photo.

Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

`{SUBJECT}`, `{THEIR}`, `{THEY}` are filled as in `docs/face-prompt-template.md` (woman / her / she, man / his / he; capitalise `{THEY}` at the start of a sentence).

## How to generate

Use the same steps as "How to generate" in `docs/face-prompt-template.md`, with three differences:
- **Check:** every trait line is visible (monolids, low flat bridge, wide jaw, forehead and eye lines, thin lips) and the eyes and lips are clearly lit and uncovered. The listed light, framing and background should show, but a near miss is fine; that variety is the point. Reject a face only if a trait is wrong, the face is covered, or the turn or tilt is clearly more than a few degrees.
- **Save as** `sim/data/training-faces/tf-NN.png` and `sim/data/training-faces/tf-NN-90.png`. They are git-ignored like every image.
- **Record** the final prompt, every follow-up and the date for each image, as for the sample faces. The record goes in `sim/training_faces.json`, not the face registry, so training faces can never be rated or shown; the agent fills it in. Then ask the agent to run the check (it only reads, writes nothing):

  `.venv/bin/python sim/simulator/training_faces.py check`

  It runs the sample-face detection and view check, and checks only the P-01 and P-03 regions. A front view turned past the sample-face limit is reported as a note, not a problem, because training faces may drift a few degrees.

**Copy page:** `.venv/bin/python sim/simulator/training_faces.py page` writes `sim/data/training-faces/copy-page.html` (git-ignored). Open it in a browser. It has one copy button per prompt, the file name to save as, a "saved" tick box per image (remembered in that browser only) and the fix-up messages as copy buttons. It sends nothing anywhere.

## Appendix: the 25 front prompts, ready to paste

### tf-01

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her early 20s, light skin tone, lean build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: tied back in a low ponytail, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: plain light-gray background, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-02

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his early 20s, medium skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to his left, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed back off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge. Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light-gray background, plain white crew-neck T-shirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-03

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her mid 20s, tan skin tone, average build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her right, neutral relaxed expression, mouth closed, eyes fully open.
Hair: pulled up in a neat bun, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly wider framing, head, shoulders and upper chest, face centered, some space above the head. Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
Background and clothing: plain light-gray background, light-gray crew-neck sweatshirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-04

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his late 20s, light skin tone, lean build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed to one side off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly left of center, top of the head just below the top edge. Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light-gray background, olive-green crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-05

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her late 20s, medium skin tone, average build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, chin very slightly raised (a few degrees), neutral relaxed expression, mouth closed, eyes fully open.
Hair: chin-length bob tucked behind both ears, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly right of center, top of the head just below the top edge. Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light-gray background, light-blue collared shirt, top button open.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-06

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his early 30s, tan skin tone, stocky build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side, neutral relaxed expression, mouth closed, eyes fully open.
Hair: very short cropped hair, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly wider framing, head, shoulders and upper chest, face centered, some space above the head. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: plain off-white wall, plain white crew-neck T-shirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-07

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her early 30s, light skin tone, average build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, chin very slightly raised (a few degrees), neutral relaxed expression, mouth closed, eyes fully open.
Hair: tied back in a low ponytail, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly left of center, top of the head just below the top edge. Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain off-white wall, light-gray crew-neck sweatshirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-08

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his mid 30s, medium skin tone, lean build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed back off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly right of center, top of the head just below the top edge. Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
Background and clothing: plain off-white wall, olive-green crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-09

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her mid 30s, medium skin tone, slightly heavy build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her left, neutral relaxed expression, mouth closed, eyes fully open.
Hair: pulled up in a neat bun, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain off-white wall, light-blue collared shirt, top button open.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-10

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his late 30s, light skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to his right, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed to one side off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge. Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain off-white wall, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-11

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her late 30s, tan skin tone, lean build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her left, neutral relaxed expression, mouth closed, eyes fully open.
Hair: chin-length bob tucked behind both ears, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly right of center, top of the head just below the top edge. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: plain light beige wall, light-gray crew-neck sweatshirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-12

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his early 40s, medium skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to his right, neutral relaxed expression, mouth closed, eyes fully open.
Hair: very short cropped hair, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light beige wall, olive-green crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-13

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her early 40s, light skin tone, average build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side, neutral relaxed expression, mouth closed, eyes fully open.
Hair: tied back in a low ponytail, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge. Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
Background and clothing: plain light beige wall, light-blue collared shirt, top button open.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-14

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his mid 40s, tan skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, chin very slightly raised (a few degrees), neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed back off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly wider framing, head, shoulders and upper chest, face centered, some space above the head. Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light beige wall, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-15

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her mid 40s, medium skin tone, lean build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: pulled up in a neat bun, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly left of center, top of the head just below the top edge. Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain light beige wall, plain white crew-neck T-shirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-16

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his late 40s, light skin tone, stocky build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, chin very slightly raised (a few degrees), neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed to one side off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: plain muted blue-gray backdrop, olive-green crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-17

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her late 40s, medium skin tone, average build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: chin-length bob tucked behind both ears, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly wider framing, head, shoulders and upper chest, face centered, some space above the head. Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain muted blue-gray backdrop, light-blue collared shirt, top button open.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-18

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his early 50s, medium skin tone, lean build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to his left, neutral relaxed expression, mouth closed, eyes fully open.
Hair: very short cropped hair, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly left of center, top of the head just below the top edge. Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
Background and clothing: plain muted blue-gray backdrop, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-19

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her early 50s, tan skin tone, average build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her right, neutral relaxed expression, mouth closed, eyes fully open.
Hair: tied back in a low ponytail, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly right of center, top of the head just below the top edge. Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain muted blue-gray backdrop, plain white crew-neck T-shirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-20

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his mid 50s, light skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed back off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: plain muted blue-gray backdrop, light-gray crew-neck sweatshirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-21

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her mid 50s, light skin tone, slightly heavy build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her right, neutral relaxed expression, mouth closed, eyes fully open.
Hair: pulled up in a neat bun, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly left of center, top of the head just below the top edge. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: softly blurred, out-of-focus indoor room, light-blue collared shirt, top button open.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-22

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his late 50s, tan skin tone, average build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, head tilted very slightly (a few degrees) to one side, neutral relaxed expression, mouth closed, eyes fully open.
Hair: short, neatly cut, combed to one side off the forehead, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face slightly right of center, top of the head just below the top edge. Warm daylight from a window to one side, softer shadow on the other side of the face, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: softly blurred, out-of-focus indoor room, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-23

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her late 50s, medium skin tone, average build. No makeup, no glasses, no jewelry.
Pose: frontal view, looking into the camera, chin very slightly raised (a few degrees), neutral relaxed expression, mouth closed, eyes fully open.
Hair: chin-length bob tucked behind both ears, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Cool, flat overcast daylight, low contrast, the whole face clearly lit, no shine or glare on the skin.
Background and clothing: softly blurred, out-of-focus indoor room, plain white crew-neck T-shirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-24

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult man in his mid 20s, tan skin tone, lean build, clean-shaven with no beard, mustache or stubble. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: very short cropped hair, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly closer framing, head, neck and the top of the shoulders, face centered, top of the head just below the top edge. Slightly harder light from the upper side with deeper shadows under the nose and jaw, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: softly blurred, out-of-focus indoor room, light-gray crew-neck sweatshirt.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

### tf-25

```text
Create image: A realistic, unretouched portrait photograph of a fictional Korean-appearing adult woman in her mid 20s, medium skin tone, lean build. No makeup, no glasses, no jewelry.
Pose: almost frontal view, looking into the camera, head turned very slightly (a few degrees) to her left, neutral relaxed expression, mouth closed, eyes fully open.
Hair: tied back in a low ponytail, no fringe or bangs, no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible.
Nose: low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible.
Lower face: broad, square lower face with clearly visible wide jaw angles below the ears. Jaw edge and neck clearly visible.
Skin: natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks.
Lips: thin lips with a clearly defined edge.
Camera and light: 85 mm portrait lens at eye level, slightly wider framing, head, shoulders and upper chest, face centered, some space above the head. Warm indoor room light, a little dimmer than a studio, the whole face still clearly lit, no shine or glare on the skin.
Background and clothing: softly blurred, out-of-focus indoor room, olive-green crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

