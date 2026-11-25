# Roadmap (ROUGH DRAFT)

> **Draft, 2026-11-25.** Ideas only, not decisions. Nothing here is a spec, an ADR or a promise of scope. It will change after the owner's presentation planning. The current project's scope stays as written in its specs.

## Where the project is now

A Korean-first plastic-surgery information agent for people before a consultation:
- sourced Q&A with citations, with "I don't know" and handoff to a professional when sources do not cover a question;
- consult notes for a real consultation;
- a face-illustration simulator with labelled AI illustrations ("not a prediction").

Working title: 성형 정보 도우미 (kept for now).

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
2. Whether the project name changes before or only after the bigger scope exists.
