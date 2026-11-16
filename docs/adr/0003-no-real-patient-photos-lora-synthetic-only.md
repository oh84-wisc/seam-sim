---
status: proposed
---

# No real before/after patient photos, even for fine-tuning; LoRA uses synthetic pairs only

The owner wanted to fine-tune an edit model (LoRA) on before/after procedure photos to get stronger illustrations. Clinic before/after photos are real patient photos. They are banned by the project's data rules, and they are probably sensitive health information under Korea's PIPA, since they carry no training consent. They may also be under copyright. We decided that any LoRA experiment trains only on **synthetic pairs**: AI-generated sample faces, edited by hand or by an existing method, and labeled fictional. This was chosen over searching for a licensed, consented dataset, which could not be secured within week 1.

## Consequences
- A LoRA trained this way can only learn what the synthetic pairs show, so it may not beat the existing methods.
- Training on this Mac (M3 Pro, 18 GB) is slow. A rented GPU is a new paid service and needs the owner's approval with a cost estimate first.
- The legal reading above is not legal advice. Verify it with the instructor or the PIPC guidance before any real-photo use is ever reconsidered.
