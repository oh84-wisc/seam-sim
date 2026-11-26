---
status: accepted (2026-11-26)
---

# Consented real faces for the presentation, and an optional profile view

Until now every face was AI-generated (CLAUDE.md data rules, GLOSSARY, ADR 0003), and every face had a front and a profile view (ADR 0006). For the presentation on 2026-11-27 the owner wants two real faces in the simulator: the instructor, who approved use of his face in the app and in the presentation, and the owner. The instructor's photo is front only, with glasses. We decided (owner, 2026-11-26):

1. **A real face is a photo of a real adult who agreed to its use.** Any consenting adult may be one. Consent is the owner's word; nothing is recorded. Use is for the presentation only.
2. **Protections, the same for every real face:** the photo stays on this Mac, git-ignored, never committed; it is never sent to any API (no Haiku auto-check, no GPT Image, no Colab), so only methods that run on this Mac are used; it is never used for LoRA training or in the face builder; it is linked to no account, health profile or consult notes; it is deleted after the course (the registry entry may be kept as text only, archived).
3. **Only the chosen method runs.** For each visible change that fits a real face (traits confirmed by the owner from the image, as for sample faces), only that change's chosen method runs. The owner rates the result in a separate round of its own, with the same question and meaning as ADR 0001. A yes is shown; anything else shows as unavailable. Real-face ratings never count toward the pass line or the choice of chosen method, so the sample-face evidence (e.g. 2/3) does not move. If the owner does not like a result, they may pick other frozen cells and ask for more runs.
4. **No special cases for hard traits.** Glasses (P-01) and a change that mainly shows from the side on a front-only face (P-06) are run and rated like anything else; the rating decides.
5. **Shown only when switched on.** A setting in the git-ignored local config, off by default, shows real faces in the face picker for the presentation. When on, any signed-in account on this Mac sees them; the safety path still hides them like every illustration. Committed defaults never show real faces.
6. **Labelled as real.** In the picker a real face is "실제 인물 1", "실제 인물 2" (ids `real-01`, `real-02`), never a name, with the badge "실제 사진 · 본인 동의", a new safety text. Every illustration keeps "AI-generated illustration, not a prediction". Texts that say the original is AI-generated are not used for a real face.
7. **The profile view is optional for any face.** A face may have a front view only. Faces and pipelines that already make both views (sample faces, training faces, the face builder) keep doing so. On a front-only face the 측면 button is shown disabled with a short note. "Every view" in the yes rating (ADR 0001) means every view the face has: on a front-only face the change must be visible at 1x in the front, and conditions 2 to 4 hold in the front.

## Upload placeholder
The planned own-photo upload is shown, not built: the last card in the face picker, "내 사진으로 보기" with a "준비 중" badge. It has two slots, 정면 (required) and 측면 (optional), each taking an uploaded file or a camera photo. The photo is checked on this Mac only, with the existing face-input check (one face, facing front, a true side view facing the right edge), kept in memory only, never saved or sent anywhere, and then either a retake hint or the line that the photo is fine but making illustrations (about `{minutes}` min per face, filled from tonight's measured run time) is not built yet. It is hidden on the safety path. Approved wording (strings file): card "내 사진으로 보기 [준비 중]"; intro "사진이 알맞은지만 확인해요. 저장·전송하지 않아요."; pass "알맞은 사진이에요. 예시 그림 만들기(약 {minutes}분)는 준비 중이에요."; retake hints "얼굴이 보이지 않아요. 얼굴 전체가 보이게 찍어 주세요." / "얼굴이 하나만 보이게 찍어 주세요." / "카메라를 정면으로 바라봐 주세요." / "고개를 옆으로 돌려 옆모습이 보이게 찍어 주세요." / "얼굴이 사진 오른쪽을 향하도록 찍어 주세요."

## Considered options
- **Only the two named people, with consent fields or a signed form.** Not chosen: the owner wants the rule to work for any consenting adult and takes responsibility for consent.
- **Run all frozen cells and let real faces vote.** Rejected: slower tonight, and the demo's chosen methods could shift the night before the presentation.
- **Skip P-06 on front-only faces / mark glasses as not fitting.** Rejected: one rule for every change is simpler; the rating already catches a change that cannot be seen.
- **A placeholder that never accepts a file.** Rejected: the owner wants to show a live check on stage. A hand or hair check ("keep the face area clear") was also rejected for tonight: MediaPipe still guesses landmarks under a hand, so it needs new untested work.
- **Linking a real face to an account now.** Deferred to the roadmap (optional photo at sign-up, by upload or camera, used by the simulator and the chat agent).

## Consequences
- ADR 0003 (no real patient photos, synthetic-only LoRA) is unchanged; real faces are never training data. ADR 0006 and ADR 0001 are amended for the optional profile view. ADR 0016's "not own-photo upload" stays true: the face builder never takes a photo.
- UNVERIFIED (not legal advice): a face photo is personal information under Korea's PIPA, and face landmarks may count as biometric data. Kept local, consented, presentation-only and deleted after the course, the risk is low, but this was not checked against PIPC guidance.
- Code that assumes two views (intake refuses a face without a profile, batch makes both, the backend sends both, the review page shows two pairs) changes to handle a front-only face.
