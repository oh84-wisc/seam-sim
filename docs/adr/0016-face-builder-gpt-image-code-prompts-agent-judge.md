---
status: accepted (2026-11-26)
---

# Face builder: code-filled prompts, GPT Image 2.5, and an agent that judges and retries

The face builder lets a pre-consult adult pick traits and see illustrations on a face with those traits. It is not own-photo upload and does not replace it. Open questions were the image API, template vs LLM prompts, how the profile view is made, and the check-and-retry rules. We decided (2026-11-26):

1. **Prompts are filled by code, not written by an LLM.** Each trait pick maps to one owner-approved short phrase, and code drops the phrases into the short, loose training-face prompt (`docs/training-face-prompts.md`, `docs/sample-face-prompts-v2.md`) with an everyday scene from an approved list, a different scene per candidate. This keeps the loose photo style of the training faces (it comes from keeping the prompt short), and the same picks give the same prompt, so it can be tested. Retries add one fix line from an approved list.
2. **The agent judges; it does not write.** A hand-written loop (as in ADR 0012) with Claude Haiku 5.5 vision runs the face check on each image and picks the next step: retry the front with a fix line, remake only the profile, drop the candidate, or show it. It also runs the illustration auto-check (ADR 0015). Every decision is logged.
3. **Images come from OpenAI GPT Image 2.5 (medium quality)** through the API, the same family as ChatGPT, which made every sample and training face. The **profile view is an edit of each passing front** with the training-face profile prompt (traits as "same ...", the clinical lateral wording of ADR 0006), so only full front + profile pairs are shown.
4. **Budget per build:** aim for 3 candidates; at most 12 images and 2 retries per image; stop at 3 passing pairs or 12 images and show whatever passed. If none passed, a neutral message suggests changing a pick.

## Trait picks
Gender, age band (20s to 70+), hairstyle, body build, and face traits: the five fit traits (eyelid, nose, jaw, skin, lips) plus extra values such as an aquiline nose or slight asymmetry. Every value states, for each visible change, whether it fits, so new visible changes can be added later. Any hairstyle is allowed; a value that may spoil illustrations (e.g. bangs over the forehead) shows a note when picked. The face check needs landmarks found in both views, not every region uncovered.

## Face check (one image)
Exactly one face; an adult look; landmarks found; every trait pick visible; for the profile, a true 90-degree view facing the right edge, of the same person with the same traits.

## Considered options
- **Haiku writes the prompt** (from the picks, or only the scene). Rejected: prompts vary between runs and are not pre-approved, and the owner judged an agent in the writing step adds nothing that code cannot do. The agent's judgment is in the checking.
- **Fixed code pipeline with one judge call.** Rejected: barely an agent; the retry choice is where judgment is needed.
- **Local FLUX.2 klein 9B for generation.** Not chosen: free, but about 2+ min per image (about 15 min per build) and trait control and the 90-degree turn are untested.
- **Profile only for the picked front, or both views in one image.** Rejected: the user would pick without seeing the side view and a pick could fail afterwards; the single-image crop is untested.

## Consequences
- **Cost:** a new `SPEND.md` line, OpenAI GPT Image 2.5, capped at USD 20 by a local usage log (no call once the logged total reaches it), 5 builds per account per day; about USD 0.5 per build at most (third-party prices, re-check on OpenAI's page). A 1-build smoke test comes first. Haiku judge calls count toward the existing USD 30 cap (ADR 0012). Needs a new OpenAI key in `.env`. gpt-image-1.5 and mini retire on 2026-12-01 (third-party tracker), so only 2.5 is used.
- **Storage:** the picked built face (both views, picks, prompts, check log, and its illustrations) is saved to the account, locally and git-ignored, with a delete button. Unpicked candidates are deleted when the build ends. Prompts carry no user data.
- **Entry:** an optional pop-up the first time the simulator tab opens, then a button in the face picker; the saved built face appears next to the sample faces. Hidden on the safety path.
- **Eval:** about 10 fixed trait mixes, one build each (about USD 5): first-try and after-retry pass rates, builds with at least one candidate, images, cost and time per build. Once, offline, before the presentation, the owner marks each candidate's picks as visible or not and blind-rates the auto-checked illustrations, so judge-owner agreement can be reported. Nothing waits for the owner in the demo.
- **Known limit:** there is no automatic check that a built face does not resemble a real person; the prompt says "fictional", as for every face.
- UNVERIFIED until built: how reliably GPT Image 2.5 follows the trait phrases and turns the head to 90 degrees through the API, and how well Haiku 5.5 judges traits from images.

(Note 2026-11-26: consented real faces (ADR 0017) never go through the face builder or any API; the face builder still never takes a photo.)
