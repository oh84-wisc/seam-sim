---
status: proposed
---

# No real before/after patient photos, even for fine-tuning; LoRA uses synthetic pairs only

The owner wanted to fine-tune an edit model (LoRA) on before/after procedure photos to get stronger illustrations. Clinic before/after photos are real patient photos. They are banned by the project's data rules, and they are probably sensitive health information under Korea's PIPA, since they carry no training consent. They may also be under copyright. We decided that any LoRA experiment trains only on **synthetic pairs**: AI-generated sample faces, edited by hand or by an existing method, and labeled fictional. This was chosen over searching for a licensed, consented dataset, which could not be secured within week 1.

## Consequences
- A LoRA trained this way can only learn what the synthetic pairs show, so it may not beat the existing methods.
- Training on this Mac (M3 Pro, 18 GB) is slow. A rented GPU is a new paid service and needs the owner's approval with a cost estimate first.
- The legal reading above is not legal advice. Verify it with the instructor or the PIPC guidance before any real-photo use is ever reconsidered.

## How the synthetic pairs are made (added 2026-11-20, with ADR 0008)
- **Training faces:** 25 new fictional faces made in ChatGPT, front and 90° profile, from a written "training face" variant of the face prompt template. The trait lines stay "fits all five" so every face serves every visible change, and `{PERSON}` varies (sex, age 20s-50s, skin tone). Across faces, lighting, background, clothing, hair style (face still uncovered) and camera distance are each picked from a short written list, and the pose drifts slightly (up to about 5°), as if a photographer aimed for consistent photos and could not quite manage it. The rated faces (face-02, face-05, face-06) keep the current template unchanged and are never used for training. The variant's exact wording is approved by the owner before use.
- **Training pairs:** the "after" image is a ChatGPT edit of the same "before" image. Inside a pair only the visible change differs; no drift in light, framing or pose, because the LoRA would learn to add it. About 50 pairs (25 faces × 2 views) per visible change. The owner checks every pair (yes/no) before training; rejected pairs are dropped.
- **OpenAI terms:** OpenAI's terms forbid using output "to develop models that compete with OpenAI". A small, non-public course LoRA is probably not that, but the term is undefined, so this is a grey zone (not legal advice; checked via a third-party copy on 2026-11-20 because openai.com refused automated access). The owner reads the live terms and mentions it to the instructor. The LoRAs stay on the owner's machine and Colab and are never published.
- Training-face images, pairs and LoRA files are git-ignored like all images and weights; each face's prompt and date are recorded.
- The rented GPU is Google Colab Pro+, approved 2026-11-20 (ADR 0008).
