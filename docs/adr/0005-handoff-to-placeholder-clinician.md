---
status: accepted
---

# Handoff goes to a labeled placeholder clinician, and starts only when the user confirms

The project has no real clinician, but the rules require a clear handoff with an announced start and end. We decided the handoff opens a clearly labeled **placeholder clinician** view with pre-written replies. During the demo, the owner explains that this is where a real professional would take over. A handoff starts only on the user's confirmation: either the user presses the handoff button, which counts as approval, or the user accepts the agent's suggestion. The start and the end are always announced.

## Considered options
- A referral card with no clinician view. Rejected: it does not show the takeover the owner wants to demonstrate.
- The owner role-playing a human operator live. Rejected: needs a second UI and the owner's attention during the demo.
- The prototype's "상담사 연결" button only. Rejected: the agent could never suggest a handoff, which removes one of its decision points.

## Consequences
- The placeholder must never look like a real doctor. It needs a visible "fictional placeholder" label and no real names.
- (Added 2026-11-20, chat agent grill.) At the start of a handoff the agent writes a handoff summary (the question, why it hands off, cited points so far, health-profile items to ask about), which the user sees and may edit before it is passed on. The placeholder clinician ("가상 의료진 (예시)") answers each user message with one pre-written reply chosen by topic; an end button announces the end and returns to the agent.
