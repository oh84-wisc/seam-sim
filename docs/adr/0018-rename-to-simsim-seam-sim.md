---
status: accepted (2026-11-26)
---

# Rename the app to 심심 (Seam-Sim), with 성형 정보 도우미 as its subtitle

The comparison-modes spec kept the title 성형 정보 도우미; ToMe (Tomorrow's Me) was parked in `docs/roadmap.md` as the name of a bigger self-care vision. For the ~4-minute presentation the owner wants a name people remember. We decided (owner, 2026-11-26) to call the app **심심 (Seam-Sim)**, always written with the subtitle **성형 정보 도우미**, because 심심하다 alone reads as "bored". The name carries two meanings: a seam is the stitch line of a procedure, and the 이음선 between the original and the illustration that the user drags in 나눠 보기; sim is the simulator. The "stitch" meaning is only explained in the README and the talk, never in the app, since not every treatment is surgery and it must not suggest "improving" a face. The talk explains the name with no joke on 심심하다.

## Where it appears
The app's title, page title, header and login/sign-up header ("심심 (Seam-Sim)" with "성형 정보 도우미" below), the favicon, the README title and the presentation. Not renamed: the repo folder, code and package names, file names, and earlier specs, reports and ADRs. The chat agent's prompt does not use the name.

## Logo
Logo J: two lines crossing like a running stitch, one solid and one dashed, drawn as a small inline SVG in theme colours (works in dark mode). The owner picked it as "the least bad" of 14 sketches; it is one small file and may be swapped later. No face, scalpel or before/after picture.

## Considered options
- **Keep 성형 정보 도우미.** Rejected: hard to remember in a short talk.
- **ToMe.** Kept as the umbrella name for the bigger self-care vision in the roadmap, inside which 심심 would be the procedure-information part.
- **심심 alone, or SeamSim in one word.** Rejected: without the subtitle it reads as "bored"; the hyphen keeps seam and sim readable.
