# Sample face prompts v2 (face-05 and face-06 remade)

**Status: approved by the owner, 2026-11-24 (ADR 0013).** Face prompts make the sample faces; they are not edit prompts (see `GLOSSARY.md`).

face-05 and face-06 are remade with the same short, free prompts as the training faces (`docs/training-face-prompts.md`), with five trait phrases instead of two. face-02 is not remade and stays on the old template (`docs/face-prompt-template.md`). The old face-05 and face-06 are archived (ADR 0013). The new faces are not made or registered yet: the registry, the tests that read `docs/face-prompt-template.md`, and the archive step move to v2 in a later spec. The new face-05 must be registered before LoRA tuning starts.

## Why short and free

This is the same reason as for the training faces. Real before/after photos are not uniform studio portraits. The P-01 and P-03 edit LoRAs were trained on everyday-style training faces, so testing them on faces in the same style is fairer. The prompt fixes only:
- the five face traits, because fit is decided from them;
- that the eyes and lips can be seen;
- the clinical 90° profile wording.

Everything else (light, clothing, hair, framing, camera) is left to ChatGPT, apart from one scene hint per face.

## Front prompt

The training-face front prompt, word for word, with `{TRAITS}` in place of "Smooth single eyelids (monolids) with no crease, and thin lips."

```text
Create image: A realistic everyday photo of a fictional Korean-appearing {PERSON}, facing the camera, {SCENE}. {TRAITS}. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

## Profile prompt

Upload the saved front PNG in a new chat with this prompt. It is the training-face profile prompt, word for word, with `{P_TRAITS}` in place of "same smooth single eyelid (monolid) with no crease, same thin lips".

```text
Create image: The same person as in the uploaded photo, in the same place, now photographed from the side: a true 90-degree side profile, like a standard clinical lateral (profile) photograph, facing the right edge of the image. Only the right eye is visible, and the nose, lips and chin are outlined against the background. Same face, {P_TRAITS}, mouth closed, eye open, nothing covering the eye or lips. Square image. Fictional person, not based on any real individual.
```

## Trait phrases

Pick one column per trait, as in the face's row below.
- `{TRAITS}` joins the five front phrases in this order: eyelid, nose, jaw, skin, lips. Separate them with commas, put "and" before the last one, and start with a capital letter.
- `{P_TRAITS}` joins the profile phrases the same way, with "same" before each one and no "and".

| Trait | Fits, front | Fits, profile | Already has, front | Already has, profile |
|---|---|---|---|---|
| Eyelid | smooth single eyelids (monolids) with no crease | smooth single eyelid (monolid) with no crease | natural double eyelids with a crease | natural double eyelid with a crease |
| Nose | a low, flat nose bridge | low, flat nose bridge | a high, straight nose bridge | high, straight nose bridge |
| Jaw | a broad, square jaw | broad, square jaw | a slim, V-shaped jaw | slim, V-shaped jaw |
| Skin | forehead lines and visible pores | forehead lines and visible pores | smooth skin | smooth skin |
| Lips | thin lips | thin lips | full lips | full lips |

## The two faces

| File | `{PERSON}` | `{SCENE}` | Already has | Fits |
|---|---|---|---|---|
| face-05 | woman in her mid 40s | at home by a window in daylight | — | all five (tuning face) |
| face-06 | man in his early-to-mid 20s, clean-shaven | on a university campus on a clear day | smooth skin | eyelid, nose, jaw, lips |

"clean-shaven" stays in face-06's row because a beard would hide the jaw and lips. The scenes are not used by any training face.

Filled, face-05 front reads:

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 40s, facing the camera, at home by a window in daylight. Smooth single eyelids (monolids) with no crease, a low, flat nose bridge, a broad, square jaw, forehead lines and visible pores, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

and face-05 profile:

```text
Create image: The same person as in the uploaded photo, in the same place, now photographed from the side: a true 90-degree side profile, like a standard clinical lateral (profile) photograph, facing the right edge of the image. Only the right eye is visible, and the nose, lips and chin are outlined against the background. Same face, same smooth single eyelid (monolid) with no crease, same low, flat nose bridge, same broad, square jaw, same forehead lines and visible pores, same thin lips, mouth closed, eye open, nothing covering the eye or lips. Square image. Fictional person, not based on any real individual.
```

## How to generate

Use the steps in "How to generate" in `docs/face-prompt-template.md`. That includes a new chat per face and per profile, the follow-up fix lines for the profile, and recording the exact prompt, every follow-up and the date. There are three differences:

- **Check:**
  - **Needed:**
    - every trait in the face's row is visible;
    - the forehead and jaw are not hidden by hair or a hand, because nothing in the prompt fixes this;
    - one face, an adult, and like no real person you know of;
    - the profile is a true side view facing the right edge, and is the same person.
  - **Free:** the scene and the rest of the photo.
- **Landmark detection must pass in both views.** Rated faces need landmarks, unlike training faces: the simulator draws the region outline from them, colour matching and the outside-change measure use them, and Method A warps them. If detection fails, regenerate in a new chat. After about three failed tries, change only that face's `{SCENE}` to a plainer one (e.g. "against a plain wall") and record the change in this doc and the registry.
- **Save as** `sim/data/faces/face-05.png` and `sim/data/faces/face-05-90.png` (the same for face-06), only after the old images are archived (ADR 0013). They are git-ignored like every image.

If a trait is wrong, fix it in the same chat with a short follow-up (e.g. "same photo, but the nose bridge must be low and flat"), as with the old template.
