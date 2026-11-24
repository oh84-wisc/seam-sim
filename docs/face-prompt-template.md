# Face prompt template (ChatGPT sample faces)

> **2026-11-24 (ADR 0013):** face-05 and face-06 are being remade with the short, free prompts in `docs/sample-face-prompts-v2.md`. This file still describes face-02 (kept) and the archived old face-05 and face-06. It stays unchanged until a later spec moves the registry and its tests to v2.

Face prompts make the sample faces. They are not edit prompts (see `GLOSSARY.md`). One template, with six slots: fill `{PERSON}` and pick one line per trait slot. A "fits" line gives the face the trait a visible change starts from. An "already has" line means that treatment does not fit this face.

Updated 2026-11-18 after the instructor's feedback. The sections **Template**, **Trait lines** and **The six faces** describe the current registry (`sim/face_registry.json`; `sim/tests/test_registry_fit.py` checks them) and stay until the new spec replaces them. Every face, woman or man, uses the template exactly as written, including the Hair line (the original men, face-01, face-04 and the practice face, were made this way); only `{PERSON}` and the trait slots change. The new parts are below them: the **90° profile** view, the **new face set** (to be confirmed in the next `/grill-with-docs` session) and the generation steps for both views.


## Template

```text
Create image: A realistic, unretouched studio portrait photograph of a fictional Korean-appearing adult {PERSON}. No makeup, no glasses, no jewelry.
Pose: frontal view, looking straight into the camera, head level and not tilted or turned, neutral relaxed expression, mouth closed, eyes fully open.
Hair: neatly tied back with no loose strands; forehead, both eyebrows, both ears, both cheeks and the jaw fully uncovered.
Eyelids: {EYELID}
Nose: {NOSE}
Lower face: {JAW} Jaw edge and neck clearly visible.
Skin: {SKIN}
Lips: {LIPS}
Camera and light: 85 mm portrait lens at eye level, head-and-shoulders framing, face centered, top of the head just below the top edge, shoulders reaching the bottom edge. Soft even light from the front and slightly above, gentle shading that shows the shape of the nose and jaw, no shine or glare on the skin.
Background and clothing: plain light-gray background, dark navy crew-neck sweater.
Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

## Trait lines

| Slot | Fits (treatment can be shown) | Already has (treatment shown as unavailable) |
|---|---|---|
| `{EYELID}` | smooth single eyelids (monolids) with no visible crease; eyelid skin and lashes clearly visible. | natural double eyelids with a clearly visible upper-eyelid crease; lashes clearly visible. |
| `{NOSE}` | low, flat nose bridge with little height between the eyes; rounded nose tip; nostrils visible. | naturally high, straight, narrow nose bridge; defined nose tip; nostrils visible. |
| `{JAW}` | broad, square lower face with clearly visible wide jaw angles below the ears. | naturally slim, tapered V-shaped jawline with a narrow chin. |
| `{SKIN}` | natural horizontal forehead lines, fine lines at the outer corners of the eyes, and visible pores on the cheeks. | smooth, firm skin with no visible lines; natural fine pores, not airbrushed. |
| `{LIPS}` | thin lips with a clearly defined edge. | naturally full lips with a clearly defined edge. |

## The six faces

| File | `{PERSON}` | Already has | Fits |
|---|---|---|---|
| face-01 | man in his early 50s, medium skin tone, average build, clean-shaven with no beard, mustache or stubble | — | all five |
| face-02 | woman in her early 20s, medium skin tone, lean build | slim jaw, smooth skin | eyelid, nose, lips |
| face-03 | woman in her mid 30s, light skin tone, average build | double eyelids, full lips | nose, contouring, skin |
| face-04 | man in his mid 30s, medium skin tone, average build, clean-shaven with no beard, mustache or stubble | high nose bridge | eyelid, contouring, skin, lips |
| face-05 | woman in her mid 40s, medium skin tone, average build | — | all five |
| practice | man in his late 30s, light skin tone, average build, clean-shaven with no beard, mustache or stubble | — | all five (never rated or shown) |

Each visible change gets 4 rated faces, and each treatment is unavailable on exactly one rated face.

## Profile view (90°) template

### Profile slots

| Slot | Woman | Man |
|---|---|---|
| `{SUBJECT}` | `woman` | `man` |
| `{THEIR}` / `{THEY}` | `her` / `she` | `his` / `he` |

Made **from the front image**: upload the saved front PNG with this prompt. Every face turns the same way (facing the right edge of the image). The phrase "standard clinical lateral (profile) photograph" is what made the model turn all the way; a softer "almost full profile" stopped at about 65°.

```text
Create image: The same fictional {SUBJECT} as in the uploaded photo, photographed again in the same studio session. Keep {THEIR} identity exactly the same: same face shape, same eyes, same eyebrows, same nose, same lips, same skin tone and texture, same hair, same age. Only the head angle changes.

Pose: a true 90-degree side profile, like a standard clinical lateral (profile) photograph used to show the nose. Head and shoulders turned together to {THEIR} left, so the camera sees only the right side of {THEIR} face and {THEY} faces the right edge of the image. The camera is exactly at {THEIR} side: only {THEIR} right eye is visible, the left eye is completely hidden, and the cheek does not cover any part of the nose. The full outline of {THEIR} forehead, nose bridge, nose tip, lips and chin is seen against the background. Head level, not tilted up or down, chin neither raised nor tucked. {THEY} looks straight ahead in the direction {THEY} is facing. Neutral relaxed expression, mouth closed, eye fully open.

Keep these features exactly as in the uploaded photo, do not improve or change them:
- Eyelid: {P_EYELID}
- Nose: {P_NOSE}
- Lips: {P_LIPS}
- Lower face: {P_JAW}
- Skin: {P_SKIN} No makeup, no glasses, no jewelry.
- Hair: neatly tied back with no loose strands; forehead, eyebrow, ear, cheek and jaw fully uncovered.

Camera and light: the same as the uploaded photo. 85 mm portrait lens at eye level, head-and-shoulders framing, head centered, top of the head just below the top edge. Soft even light from the front of {THEIR} face and slightly above, gentle shading, no shine or glare.

Background and clothing: the same plain light-gray background and dark navy crew-neck sweater.

Format: square 1:1, high resolution, no text, no watermark. Fictional person, not based on any real individual.
```

Capitalise `{THEY}` at the start of a sentence ("She looks", "He looks").

### Profile trait lines (pick the same column as the front prompt)

Use the same column (fits / already has) as the face's front prompt.

| Slot | Fits | Already has |
|---|---|---|
| `{P_EYELID}` | smooth single eyelid (monolid) with no visible crease. | natural double eyelid with a clearly visible upper-eyelid crease. |
| `{P_NOSE}` | low, flat nose bridge; in profile the bridge line between the eyes and the tip is shallow with little height, and the nose tip is rounded. Do not make the nose higher, longer or sharper. | naturally high, straight nose bridge; in profile the bridge line is clearly raised between the eyes, with a defined nose tip. Do not change its height or shape. |
| `{P_JAW}` | broad, square lower face with a clearly visible wide jaw angle below the ear; the jaw line and neck clearly visible. | naturally slim, tapered jawline with a narrow chin; the jaw line and neck clearly visible. |
| `{P_SKIN}` | natural forehead lines, fine lines at the outer corner of the eye, and visible pores on the cheek. Not airbrushed. | smooth, firm skin, natural fine pores, not airbrushed. |
| `{P_LIPS}` | thin lips with a clearly defined edge. | naturally full lips with a clearly defined edge. |

## New face set (to be confirmed in the interview)

| File | `{PERSON}` | Hair | Already has | Fits | Status |
|---|---|---|---|---|---|
| face-02 | woman in her early 20s, medium skin tone, lean build | tied back | slim jaw, smooth skin | eyelid, nose, lips | Front kept (instructor's preferred example). Profile made 2026-11-18 (near-true profile, detection works). |
| face-05 | woman in her mid 40s, medium skin tone, average build | tied back | — | all five | Front kept. Profile to make. |
| face-06 | man in his early-to-mid 20s, medium skin tone, lean build, clean-shaven with no beard, mustache or stubble | tied back | smooth skin | eyelid, nose, contouring, lips | Front and profile to make. |

Faces per visible change: eyelid 3, nose 3, lips 3, contouring 2 (face-05, face-06), skin smoother 1 (face-05; it is the trial change).

Dropped from the earlier set: face-01 (man, 50s), face-03 (woman, 30s), face-04 (man, 30s) and the practice face (the practice step is being removed). Their files and registry entries stay until the new spec says otherwise.

## How to generate

**Front view**
1. Start a **new ChatGPT chat for each face**, so it does not reuse the previous person.
2. Check the result against its row: every trait line visible, hair off the face, one frontal face, looks like an adult and like no real person you know of.
3. If a trait is wrong, regenerate in the same chat (e.g. "same photo, but the nose bridge must be low and flat"). If it still fails after about three tries, start a new chat.
4. Save the original PNG (the image's download button, not a screenshot) as `sim/data/faces/<file>.png` (git-ignored).

**Profile view** (after the front view is saved)
1. Start a **new chat**, upload the saved front PNG and send the profile prompt.
2. If a fit is close, pick the better option and fix it in the same chat:
   - Not turned enough: `Same image and same person, but turn the head further into a true 90-degree side profile, like a standard clinical lateral photo: the camera sees only the right side of the face, the nose tip, lips and chin stick out against the gray background, and the cheek does not cover any part of the nose.`
   - Nose came out higher or sharper: `Same image, but the nose bridge must stay low and flat like in the uploaded front photo. Do not make the nose higher or sharper.`
   - A crease appeared: `Same image, but keep the single eyelid (monolid) with no crease, exactly like the uploaded front photo.`
   - Facing the wrong way: `Same image, but the face must point to the right edge of the image.`
   - Looks like a different person: `This looks like a different person. Keep the face exactly the same as in the uploaded front photo; only the head angle should change.`
3. Check: only one eye (a few lashes of the far eye are fine), nose tip and chin outlined against the background, facing the right edge, the traits unchanged, and the same person as the front view (compare side by side).
4. Save the original PNG as `sim/data/faces/<file>-90.png`.

**Record for every image** (front and profile): the exact final prompt, every follow-up message, and the date. They go into the face registry. Then ask the agent to run the face-detection check on the new images.
