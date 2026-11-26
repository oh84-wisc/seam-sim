# Roadmap (ROUGH DRAFT)

> **Draft, 2026-11-25.** Ideas only, not decisions. Nothing here is a spec, an ADR or a promise of scope. It will change after the owner's presentation planning. The current project's scope stays as written in its specs.

## Where the project is now

A Korean-first plastic-surgery information agent for people before a consultation:
- sourced Q&A with citations, with "I don't know" and handoff to a professional when sources do not cover a question;
- consult notes for a real consultation;
- a face-illustration simulator with labelled AI illustrations ("not a prediction").

Name: 심심 (Seam-Sim) · 성형 정보 도우미 (ADR 0018, 2026-11-26). ToMe below stays the name of the bigger vision; 심심 would be its procedure-information part.

## Vision: 내일의 나 / Tomorrow's Me (ToMe)

A bigger self-care service, where today's project becomes one small part.

| Part | What it covers | Status |
|---|---|---|
| Habits | Workouts, meal prep, sleep, own progress over time | Idea |
| Weight | Weight goals and tracking | Idea, needs its own safety rules |
| Procedure information | Today's project: sourced answers, consult notes, labelled illustrations, handoff | Built |

The name fits the habit parts best: there, tomorrow really does depend on what the user does.

**How today's project fits.** ToMe is about informed choices about yourself. Some are habits you build (workouts, meals); some are big decisions you want to understand first (a procedure). Today's project is the second kind: it helps people understand what a procedure involves and what kind of change it makes before they talk to a professional. The simulator explains; it is not a motivation or goal feature.

## Safety guardrails to keep

- Never promise or predict results, and never pressure toward a procedure (today's rules stay).
- Procedure information is reached when the user asks. It is never pushed as a "next step".
- Minors and people in distress about their appearance get the neutral, supportive path, as today.
- Weight features need their own rules, e.g. no weight-loss or calorie targets for minors, and a handoff to professional help on eating-disorder signals.

## Open questions

1. How the procedure part is reached from the main service, and how clearly it is separated from goals and progress tracking.
2. ~~Whether the project name changes before or only after the bigger scope exists.~~ Settled 2026-11-26: today's app is 심심 (Seam-Sim); ToMe stays the umbrella name (ADR 0018).

## Ideas not built (roadmap candidates)

Collected 2026-11-26 from `docs/open-questions.md` and the specs' out-of-scope lists. The owner's rule: if an idea costs too much work for what it adds, it stays here as a roadmap item for the presentation instead of being built.

| Idea | What it is | Why it is not built (yet) | Rough work if built |
|---|---|---|---|
| Clinic finder tab | Plastic-surgery clinics near the user on a map | HIRA's 병원정보서비스 API (data.go.kr 15001698) looks usable: free, KOGL Type 1 (credit the source), XML, filters by 진료과목 (`dgsbjtCd`) and by location (`xPos`, `yPos`, `radius`). But it clashes with the rule "never name or rank clinics", medical-advertising law (의료법 제56조) is unverified, and a map needs a map provider key. Response fields, the 성형외과 code and daily limits are not on the page (UNVERIFIED). | A rule change and legal check first, then about 1 grill + 1 build run, plus a service key and a map key from the owner |
| Popular-procedures tab | Which procedures are common, with "not encouragement" wording | No licensed public statistics found yet; HIRA claims likely exclude cosmetic procedures | Research first; small build if data exists |
| General / expert modes | Simpler or more detailed answers | Deferred after the simulator | Prompt and UI work, 1 grill + 1 run |
| Evidence-strength dots | Show how strong each cited source is | Deferred; needs a rating rule per source | 1 grill + 1 run |
| Recovery-timeline tab | Typical recovery stages, sourced | Deferred; needs sourced content per procedure | 1 grill + 1 run, plus source research |
| Compare / cost-factor tab | Compare procedures and what drives cost | Deferred; cost talk is close to advertising | 1 grill + 1 run, plus a rule check |
| Mixed methods across views | Front from one method, profile from another | Unclear if better; each chosen method keeps one clear claim (ADR 0001) | Summary rule change + re-rating |
| Consistency LoRAs (ADR 0008) | Downloaded add-on LoRAs that keep the rest of the face unchanged (dx8152 for 9B, lrzjason for 4B) | Stacking them on the edit LoRAs mixes two effects and doubles tuning | Tuning sweeps on Colab and the Mac; possible after the presentation (Colab Pro+ kept) |
| Own-photo upload | Apply changes to the user's own photo | Highest risk: privacy, the Kontext license ban on biometric processing. Tested only on two consented real faces run ahead of time for the presentation (ADR 0017) | Large; privacy and license work first |
| Own-photo upload tab (working version) | Turn the "내 사진으로 보기 [준비 중]" card (ADR 0017) into a working upload: front photo required, side photo optional, checked, then illustrations made on this Mac | Each face takes about 8 min with local models (measured 2026-11-27: one front-only face, 3 illustrations, about 2.5 min each), too slow to wait for in the app; needs a job queue, storage and deletion rules | 1 grill + 1-2 runs, after the privacy work above |
| Photo at sign-up | Optional photo (upload or camera) linked to the account at sign-up, used by the simulator and the chat agent | Today photos are never linked to accounts or sent to any API (ADR 0017); chat-agent use would send a face to an API | Rule change and privacy check first, then 1 grill + 1 run |
| Face-area-clear check | Retake hint when a hand, hair or an object covers part of the face | MediaPipe still guesses landmarks under a hand; needs a hand or occlusion detector (UNVERIFIED) | Small research + 1 run |
| Face builder: reliable live builds | The face builder (ADR 0015, 0016) is built and tested on fakes, but the first live build on 2026-11-27 made 9 front photos (USD 0.19) and none passed, so no face came out. Next: a front fix line for "not facing the camera" (the agent reused the profile line "turn fully to 90 degrees", which turned later fronts sideways), a code guard so profile fix lines are never used on a front, and a look at how strict the jaw check is ("broad square jaw" failed three times) | Found the morning of the presentation; no time to fix and re-test. The front-only 3% frontal limit stays, since the illustration methods were tuned on faces within it | Small: 1 run (fix line + guard + tests), then 1-2 live builds of about USD 0.2-0.5 each |
