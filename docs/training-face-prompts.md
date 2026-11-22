# Training face prompts (LoRA training faces, ADR 0003 and 0008)

**Status: approved by the owner, 2026-11-22 (short, free style).** This replaces the first version of the same day, which followed the sample-face template line by line with option lists.

Training faces are fictional faces used only to build training pairs for the P-01 (upper-eyelid crease appears) and P-03 (lips fuller) edit LoRAs. They are never rated and never shown to users. The rated faces (face-02, face-05, face-06) keep `docs/face-prompt-template.md` unchanged.

## Why short and free (owner's decision)

Real before/after photos are not taken in a studio with one fixed template. If every before image looks like the same structured portrait, the LoRA can learn that photo style as part of the edit. So the prompts fix only what P-01 and P-03 need and leave the rest to ChatGPT:
- **Fixed:**
  - the starting traits, smooth single eyelids (monolids) and thin lips;
  - clear sight of the eyes and lips: eyes open, mouth closed, nothing covering them, no glasses, no lipstick;
  - the 90° clinical profile wording. The simulator's profile view is a clinical side view, and this phrase is what made ChatGPT turn fully.
- **Loose:** one everyday scene hint per face (without one, ChatGPT tends to make very similar polished portraits). Everything else, such as light, clothing, hair, framing and camera, is up to ChatGPT.
- **Dropped:**
  - the nose, jaw and skin traits, which P-01 and P-03 don't need. The faces may not suit a later P-06 LoRA.
  - skin tone and build, which vary on their own.

**ADR 0003** still describes the first version ("a written variant of the face prompt template", options "picked from a short written list"); that wording needs updating in the next `/grill-with-docs` session.

## Front prompt

```text
Create image: A realistic everyday photo of a fictional Korean-appearing {PERSON}, facing the camera, {SCENE}. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

## Profile prompt (the same for every face)

Upload the saved front PNG in a new chat with this prompt.

```text
Create image: The same person as in the uploaded photo, in the same place, now photographed from the side: a true 90-degree side profile, like a standard clinical lateral (profile) photograph, facing the right edge of the image. Only the right eye is visible, and the nose, lips and chin are outlined against the background. Same face, same smooth single eyelid (monolid) with no crease, same thin lips, mouth closed, eye open, nothing covering the eye or lips. Square image. Fictional person, not based on any real individual.
```

## The 25 faces

13 women and 12 men, ages early 20s to late 50s.

| File | Person | Scene |
|---|---|---|
| tf-01 | woman in her early 20s | taken at home by a friend |
| tf-02 | man in his early 20s | outdoors on a cloudy day |
| tf-03 | woman in her mid 20s | in a café by the window |
| tf-04 | man in his late 20s | a phone photo at the office |
| tf-05 | woman in her late 20s | in a park in the late afternoon |
| tf-06 | man in his early 30s | in a kitchen in the evening |
| tf-07 | woman in her early 30s | on a busy city street |
| tf-08 | man in his mid 30s | in the passenger seat of a parked car |
| tf-09 | woman in her mid 30s | in a living room under lamp light |
| tf-10 | man in his late 30s | at a library table |
| tf-11 | woman in her late 30s | against a white wall, like an ID photo |
| tf-12 | man in his early 40s | outdoors in the shade of a tree |
| tf-13 | woman in her early 40s | on an apartment balcony |
| tf-14 | man in his mid 40s | in an empty classroom |
| tf-15 | woman in her mid 40s | at a subway station |
| tf-16 | man in his late 40s | in a bedroom with morning light |
| tf-17 | woman in her late 40s | in a hallway under fluorescent light |
| tf-18 | man in his early 50s | at a restaurant table |
| tf-19 | woman in her early 50s | in a photo studio with a plain backdrop |
| tf-20 | man in his mid 50s | at the beach on an overcast day |
| tf-21 | woman in her mid 50s | at a bus stop on a rainy day |
| tf-22 | man in his late 50s | at a gym |
| tf-23 | woman in her late 50s | in a bookshop |
| tf-24 | man in his mid 20s | in an office break room |
| tf-25 | woman in her mid 20s | on a mountain trail |

## How to generate

Use the same steps as "How to generate" in `docs/face-prompt-template.md`, with three differences:
- **Check:**
  - **Needed:** monolids with no crease, thin lips, eyes and lips clearly visible, one face, an adult, and like no real person you know of.
  - **Profile:** a true side view facing the right edge.
  - **Not checked:** the scene and the rest are free; anything natural is fine.
- **Save as** `sim/data/training-faces/tf-NN.png` and `sim/data/training-faces/tf-NN-90.png`. They are git-ignored like every image.
- **Record** the final prompt, every follow-up and the date for each image. The record goes in `sim/training_faces.json`, not the face registry, so training faces can never be rated or shown; the agent fills it in. Then ask the agent to run the check (it only reads, writes nothing):

  `.venv/bin/python sim/simulator/training_faces.py check`

  It checks files only: each made face has all 6 images (front, profile and the 4 after edits), each is an untouched PNG with OpenAI's C2PA record, and the hashes match the list. There is no face detection (owner's decision, 2026-11-22): the owner checks every image before downloading it, and the images are only training data. MediaPipe also missed 2 of the first 3 real-looking profiles.

**Copy page:** `.venv/bin/python sim/simulator/training_faces.py page` writes `sim/data/training-faces/copy-page.html` (git-ignored). Open it in a browser. It has:
- one copy button per before-face prompt, with the file name to save as (the after-edit rows show the prompt to type, the image to upload and the file name, without a button);
- a "saved" tick box per image (remembered in that browser only);
- the fix-up messages as copy buttons.

It sends nothing anywhere.

## After-edit prompts (training pairs)

**Approved by the owner, 2026-11-22.** The owner's short Korean prompts, used as they are. **Every after image needs a new chat**: in a shared chat, the crease from the P-01 edit carried over into the P-03 edit, even when starting from the original image.

A training pair is a training face (before) and a ChatGPT edit of that same image (after). Each after image is made from the **original** before image, never from another edit, in a **new chat**. That gives 4 after images per face.

| Change | Prompt (front and profile) |
|---|---|
| P-01 upper-eyelid crease appears | `쌍꺼풀 수술` |
| P-03 lips fuller | `입술 필러 후 모습으로, 입술을 자연스럽게 조금 더 도톰하게` (changed 2026-11-22: plain `입술 필러` gave weak results) |

**Why so short (owner's decision).**
- ChatGPT already knows the current Korean look for these treatments: natural and subtle.
- In the owner's own tries it changed little else.
- The simulator shows an illustration of how a treatment changes a face, so small differences elsewhere are acceptable.

The agent pointed out the risk first: a LoRA learns every difference inside a pair, so systematic extra changes (light, crop, identity) could show up in its output and cost "yes" ratings. **ADR 0003 still says "no drift in light, framing or pose" inside a pair; that line needs updating in the next `/grill-with-docs` session.**

**Pair check (owner, before downloading).** The owner checks each image in ChatGPT and downloads only the ones that pass, so **every file in the training folders is owner-approved**; there is no separate rating step (owner's decision, 2026-11-22). What the owner looks for:
- **Yes:** the change is visible at 1x, in the right place, it looks natural, it looks like a real photo, and it's still the same person.
- **Fine:** small differences in light, tone or skin texture.
- **No:** a different face, a surgery look (swelling, stitches, bandages), a collage or side-by-side image, a different view.

A failing edit is regenerated or skipped, never fixed by hand.

**Measured, not used to reject:** the agent measured the first 12 pairs (tf-01 to tf-03, 2026-11-22). None moved (under half a pixel). The change was strongest in the target area (about 10-16 out of 255 inside the region), with fine re-drawn detail elsewhere (about 4-7: hair strands, edges, background lights, slight skin tone). No crease leaked into a P-03 edit.

**Save as** `sim/data/training-faces/after/tf-NN.P-01.png`, `tf-NN-90.P-01.png`, `tf-NN.P-03.png` or `tf-NN-90.P-03.png`. Record the date and any follow-up, as for the faces.

## Appendix: the 25 front prompts, ready to paste

### tf-01

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her early 20s, facing the camera, taken at home by a friend. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-02

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his early 20s, facing the camera, outdoors on a cloudy day. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-03

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 20s, facing the camera, in a café by the window. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-04

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his late 20s, facing the camera, a phone photo at the office. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-05

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her late 20s, facing the camera, in a park in the late afternoon. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-06

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his early 30s, facing the camera, in a kitchen in the evening. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-07

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her early 30s, facing the camera, on a busy city street. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-08

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his mid 30s, facing the camera, in the passenger seat of a parked car. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-09

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 30s, facing the camera, in a living room under lamp light. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-10

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his late 30s, facing the camera, at a library table. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-11

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her late 30s, facing the camera, against a white wall, like an ID photo. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-12

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his early 40s, facing the camera, outdoors in the shade of a tree. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-13

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her early 40s, facing the camera, on an apartment balcony. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-14

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his mid 40s, facing the camera, in an empty classroom. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-15

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 40s, facing the camera, at a subway station. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-16

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his late 40s, facing the camera, in a bedroom with morning light. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-17

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her late 40s, facing the camera, in a hallway under fluorescent light. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-18

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his early 50s, facing the camera, at a restaurant table. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-19

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her early 50s, facing the camera, in a photo studio with a plain backdrop. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-20

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his mid 50s, facing the camera, at the beach on an overcast day. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-21

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 50s, facing the camera, at a bus stop on a rainy day. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-22

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his late 50s, facing the camera, at a gym. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-23

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her late 50s, facing the camera, in a bookshop. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-24

```text
Create image: A realistic everyday photo of a fictional Korean-appearing man in his mid 20s, facing the camera, in an office break room. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```

### tf-25

```text
Create image: A realistic everyday photo of a fictional Korean-appearing woman in her mid 20s, facing the camera, on a mountain trail. Smooth single eyelids (monolids) with no crease, and thin lips. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. Square image. Fictional person, not based on any real individual.
```
