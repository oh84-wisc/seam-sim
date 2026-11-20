# Owner-picked placeholder illustrations, badged "개발용 임시 예시", until a visible change has a chosen method

No cell has passed a final round yet, and the image work of ADR 0008 is paused, so no visible change has a chosen method. Without one, the chat agent's illustration offer would never fire and the simulator tab would be empty, so the agent could not be built or demonstrated. We decided (2026-11-20) that for each visible change the owner picks one existing illustration (any method, any round, front and profile) in a small list file. It is shown with the normal "AI-generated illustration, not a prediction" label plus a "개발용 임시 예시" badge, and the agent treats that change as illustratable. As soon as the change has a chosen method, its passing illustrations replace the placeholder automatically and the badge disappears.

## Considered options
- **Best-rated illustration picked by code.** Rejected: 17 of 18 round-1 ratings were no, so the picks would often be distorted images.
- **Only illustrations rated yes.** Rejected: today that is one change (P-08, FLUX3K), so the demo would show almost nothing.

## Consequences
- This is a deliberate exception to "the pre-consult adult sees only passing illustrations" (glossary, Chosen method). It holds only while the badge is shown.
- Placeholder illustrations follow every other rule: fit, region wording, labels, and never on the safety path.
