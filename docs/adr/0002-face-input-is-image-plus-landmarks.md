# The simulator takes "a face image plus its landmarks" as input

The first feature runs only on prepared sample faces. Later ideas, a face builder and the user's own photo, would feed faces from other places. We decided that the simulator's input is always one face image together with its landmarks (the face input), and that every source has to produce that form before the simulator sees it. This keeps the simulator identical whichever source is used. It costs little now, and it means later sources only add a front step (generation plus checks, or upload plus checks) rather than a second simulator.

## Consequences
- Face checks (exactly one frontal face, landmarks found) belong to the step that creates the face input, not to the methods.
- Adding the face builder or own-photo upload does not change the methods or the rating. Own-photo upload still needs its own privacy decision first (see `docs/open-questions.md`).
- (Added 2026-11-18) A sample face has one face input per view: a front image and a 90-degree profile image, each with its own landmarks. The face check checks the expected view (frontal for the front image; a side view facing the right edge for the profile image) instead of always "frontal". Later face sources have to produce both views too (see ADR 0006).
