# Local accounts with an adult check and an optional health profile that the agent checks but never judges

The instructor asked for "개인 건강 프로필에 대한 검증": a signup that records past surgeries, allergies and illnesses that could matter for a cosmetic treatment. Taken literally as screening ("with this allergy you shouldn't..."), this would be personal medical advice, which the project never gives. We decided (2026-11-20) that "검증" means **checking the profile itself**: the agent looks for gaps and contradictions, asks the user to fix them, and turns each entry into a question to raise at a real consultation (in the consult notes and the handoff summary). It never judges risk, suitability or need.

## Decisions
- **Login:** a signup page with ID, password and birth date; passwords hashed with Python's built-in scrypt; accounts in a local, git-ignored SQLite file; no email and no password recovery. 2-3 fictional demo accounts are seeded. Every part of the app, the simulator tab included, needs a signed-in account.
- **Adult check:** the birth date must show 만 19 or older, or no account is made and a neutral, supportive message suggests talking to a trusted adult or a professional. This replaces the simulator tab's self-check box. A minor signal in chat still switches the session to the safety path, whatever the birth date says.
- **Health profile fields**, all optional, each with a "없음" choice: past surgeries or treatments, allergies, current or past illnesses, current medicines, smoking, pregnancy or breastfeeding, and one free-text note.
- **Saved per account:** the health profile and the consult notes the user approved saving. Chats are not shown back to the user; the chat log is kept only as the local, git-ignored eval and debug log.
- **Data:** health profiles are fictional demo data. The owner may use their own real ID and birth date in the presentation, but the health history is always made up (e.g. "페니실린 알레르기 (예시)"), so nothing real about anyone's health goes to Anthropic, into logs or onto slides.

## Considered options
- **Screening the profile against cited sources.** Rejected: personal medical screening; it would need an exception to "no personal medical advice".
- **Store and show only.** Rejected: no real "검증" for the instructor to see.
- **A persona picker without passwords, or external sign-in (Google, Kakao).** Rejected: the first doesn't look like a real login; the second needs app registration, the network and sending identity data out.
- **The owner's real health data.** Rejected: health data is 민감정보 under 개인정보보호법 Art. 23 (needs separate consent; reading not verified, and not legal advice), and it would be sent to Anthropic in prompts.

## Consequences
- The glossary gains Account, Adult check and Health profile; the old adult self-check box (`web/src/AdultGate.jsx`) is replaced.
- The interpretation of "검증" is ours. The owner checks it with the instructor; work does not wait for the reply.
