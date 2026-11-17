# Face prompt template (ChatGPT sample faces)

Face prompts make the sample faces. They are not edit prompts (see `GLOSSARY.md`). One template, with six slots: fill `{PERSON}` and pick one line per trait slot. A "fits" line gives the face the trait a visible change starts from. An "already has" line means that treatment does not fit this face.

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

## How to generate

1. Start a **new ChatGPT chat for each face**, so it does not reuse the previous person.
2. Check the result against its row: every trait line visible, hair off the face, one frontal face, looks like an adult and like no real person you know of.
3. If a trait is wrong, regenerate in the same chat (e.g. "same photo, but the nose bridge must be low and flat"). If it still fails after about three tries, start a new chat.
4. Save as `sim/data/faces/<file>.png` (git-ignored). Record the exact final prompt, any follow-up messages and the date; they go into the face registry.
