# Two fixed views with a switcher, not 3D

The instructor asked for a way to see the nose from the side, because a front photo cannot show nose height. We decided that every sample face has two fixed images, a front view and a 90-degree profile view made from the front image, and that every visible change is illustrated in both. The simulator tab switches between them with two buttons (정면 / 측면). We did not build a 3D face or free rotation: it is research-level work, the result looks less like a photo, and it is too heavy for the 18 GB Mac. A profile image made by ChatGPT from the front image was tested on face-02 on 2026-11-18: it looked like the same person, and MediaPipe found the face and the nose landmarks.

## Considered options
- A 3D head model or free rotation. Rejected for the reasons above.
- An angle slider (0 to 90 degrees) over the two images. Rejected: only two real angles exist, a cross-fade shows two ghosted faces, and it clashes with the before/after slider.
- The profile view only for the nose. Rejected by the owner: every change is shown in both views, and one rating covers both (ADR 0001).

## Consequences
- Each cell has two edit prompts (front and profile), tuned, frozen and versioned together.
- Profile regions are built from the landmarks found on the visible side, widened toward the background so that a change in the face's outline (a higher nose bridge, fuller lips) stays inside the region.
- Method A (landmark warp) is tried on profile views too; whether it works there is not known yet.
- Twice the illustrations per round, so tuning and final rounds take about twice as long.

(Amended 2026-11-26 with ADR 0017: the profile view is optional for any face. It exists to make some changes easier to see, such as a higher nose bridge, and was never meant as a requirement. Faces and pipelines that already make both views keep doing so; on a front-only face the 측면 button is shown disabled with a short note.)
