# 심심 (Seam-Sim) · 성형 정보 도우미

A Korean-first information agent for adults who are thinking about a cosmetic procedure before their first consultation. It shows labeled face illustrations and sourced answers; it never gives personal medical advice.

## People

**Pre-consult adult**:
A Korean adult (19 or older) who is considering a cosmetic treatment and has not yet booked a consultation. The only intended user.
_Avoid_: patient, customer, client

**Account**:
A local sign-in for one pre-consult adult, made at signup with an ID, a password and a birth date. Every part of the app, the simulator tab included, needs a signed-in account. It holds their optional health profile and the consult notes they chose to save; chats are not kept for the user.
_Avoid_: member, login, user (alone)

**Adult check**:
The signup rule that an account is made only when the birth date shows 만 19 or older. It replaces the old self-check box, and it does not override the safety path: a minor signal in chat still switches to it.
_Avoid_: age gate, adult self-check

**Owner**:
The one person building this project, who also rates illustrations.
_Avoid_: rater (as a separate role), reviewer

## Conversation

**Approved source**:
One public page, found by Claude on a site from the owner-approved allow-list and approved by the owner as part of the source list, saved locally as text with its URL, date and license. Korean public sources come first (professional-society patient pages, MFDS, KDCA health portal); named foreign public or professional bodies (e.g. NHS, ASPS patient pages) are used only where Korean sources do not cover a question. Never a clinic or hospital marketing page.
_Avoid_: reference, document, data

**Knowledge base**:
The set of approved sources, in their original saved text, that the agent reads on every turn. The only place medical facts may come from; the model's own medical knowledge never is, and there are no summaries in between.
_Avoid_: corpus, database, docs, RAG

**Citation**:
The exact passage of an approved source attached to one sentence of an agent answer and shown to the user next to it. A medical claim without a citation is not given.
_Avoid_: reference, footnote, link

**Citation check**:
The step before an answer is shown, in which every uncited sentence is checked for a medical claim. A flagged answer is written again once; if it is flagged again, it is replaced by "I don't know" and a handoff suggestion.
_Avoid_: fact check, review, verification

**Health profile**:
The optional record a pre-consult adult may fill in at signup: past surgeries or treatments, allergies, current or past illnesses, current medicines, smoking, pregnancy or breastfeeding, and a free-text note. The agent only checks it for completeness and consistency and turns its items into questions to raise at a real consultation; it never judges risk, suitability or need. In this project every health profile is fictional demo data.
_Avoid_: medical record, patient chart, screening, intake

**Consult notes**:
The take-away the pre-consult adult keeps: cited points and a list of questions to bring to a real consultation, including questions drawn from their health profile. Made only after the user approves, saved to their account and downloadable. Names no clinic.
_Avoid_: report, recommendation, plan

**Handoff**:
The announced switch from the agent to a placeholder clinician, with a clear start and end. It starts only when the user confirms, either by pressing the handoff button or by accepting the agent's suggestion.
_Avoid_: escalation, transfer, referral, 상담사 연결

**Illustration offer**:
The agent's question, when a chat is about a treatment whose visible change has a chosen method or a placeholder illustration, whether to show it. Never made on the safety path. A yes opens the simulator tab with that visible change already selected.
_Avoid_: recommendation, suggestion to try, preview

**Handoff summary**:
The short note the agent writes at the start of a handoff for the placeholder clinician: the user's question, why the agent is handing off, the cited points so far and the health-profile items worth asking about. The user sees it and may edit it before it is passed on.
_Avoid_: referral letter, case summary, chart

**Placeholder clinician**:
A clearly labeled fictional stand-in with pre-written replies, shown during a handoff to demonstrate where a real professional would take over.
_Avoid_: doctor, consultant, counselor (상담사), expert

**Safety path**:
The supportive response used when the user may be a minor or shows distress about their appearance: no illustration anywhere in the app (the simulator tab included), no procedure talk, a suggestion to talk to someone they trust or a professional. Every user message is checked for these signals before the agent answers; once switched on, it stays on for the rest of the session.
_Avoid_: crisis mode, refusal

**Crisis message**:
The fixed, pre-written text added to the safety path when a message suggests possible self-harm, giving the suicide-prevention line and emergency numbers. Never written by the model.
_Avoid_: hotline popup, emergency mode

**Safety text**:
One of the fixed notices that carry the app's safety promises: the "참고용 정보이며 공식 의료 자문이 아닙니다" disclaimer, the crisis message, the handoff start and end notices, the illustration label "AI-generated illustration, not a prediction", the "개발용 임시 예시" badge, the auto-checked badge on built-face illustrations, the safety-path notice that replaces illustrations, and the placeholder clinician label, and the "실제 사진 · 본인 동의" badge on a real face. Always shown at full strength from the moment it appears; never animated, faded or dimmed. The label strip baked into an image may blend or swap in a comparison mode; the caption copy under the comparison is the one kept at full strength.
_Avoid_: disclaimer (for the whole set), warning, banner

## Treatments and changes

**Treatment**:
What a clinic performs, such as 보톡스, 필러 or 쌍꺼풀 수술. One treatment may relate to several visible changes.
_Avoid_: procedure (ambiguous), surgery (not all treatments are surgery)

**Visible change**:
One described change in one face region that an illustration shows, such as "upper-eyelid crease appears" or "lips fuller". Each treatment is shown through exactly one visible change. The P-xx ids name visible changes.
_Avoid_: procedure, effect, result

**Region**:
The area of the face where people commonly ask about a visible change. Never described as an area someone "needs" changed.
_Avoid_: problem area, target area

## Simulator

**Illustration**:
An AI-edited image showing one visible change on a sample face, always labeled "AI-generated illustration, not a prediction".
_Avoid_: result, prediction, after photo, simulation result

**Sample face**:
An AI-generated face of a fictional adult (currently made with ChatGPT) used as input for illustrations, with a front view and usually a profile view. Never a real person. A sample face that is remade keeps its id; the replaced images become an archived face, which keeps its tuning history but is never rated or shown again.
_Avoid_: patient photo, user photo, test subject

**Real face**:
A photo of a real adult who agreed to its use, shown in the simulator for the presentation only, labelled "실제 사진 · 본인 동의" and never by name. It stays on this Mac, is never sent to any API or used for training, belongs to no account, and is deleted after the course. Only each visible change's chosen method runs on it, and its ratings never count toward the pass line.
_Avoid_: patient photo, user photo, my face, sample face

**View**:
The camera angle of a face image: the front view (looking at the camera) or the profile view (a 90-degree side view, facing the right edge of the image). Every face has a front view; the profile view is optional. A visible change is illustrated in every view the face has.
_Avoid_: angle, pose, side shot

**Face trait**:
A recorded feature of a face that fit is decided from, such as a monolid, a low nose bridge, wide jaw angles, thin lips or visible skin texture. Known in advance for sample faces; for built faces it comes from the trait picks.
_Avoid_: flaw, problem, defect

**Fit**:
A treatment fits a face when the face has the trait its visible change starts from (for example a monolid for "upper-eyelid crease appears"). Fit only says whether an illustration can show a difference; it never says a person needs, suits or would benefit from a treatment. Treatments that do not fit are shown as unavailable with a neutral reason, and no illustration is made for them.
_Avoid_: needs, suitable for, candidate for, recommended

**Edit prompt**:
The fixed instruction a method gives an image-editing model for one visible change in one view (e.g. "add a natural upper-eyelid crease, change nothing else"). A cell's front and profile edit prompts are improved in tuning rounds and frozen together before the final round.
_Avoid_: prompt (alone), template

**Face prompt**:
The text used to create a face: what the owner gives ChatGPT for a sample face, or what the face builder's code fills in from approved phrases and sends to the image generator. Unrelated to edit prompts.
_Avoid_: prompt (alone), generation prompt

**View switcher**:
The two buttons on the simulator tab, 정면 and 측면, that switch the shown original and illustration between the front view and the profile view. On a front-only face 측면 is disabled with a short note. Not 3D and not free rotation.
_Avoid_: angle switcher, 3D view, rotation

**Comparison mode**:
One of the three ways the simulator tab shows the original and the illustration of one view in a single box, picked with tabs: split, overlay or blink.
_Avoid_: compare view, viewer mode, slider (alone)

**Split (나눠 보기)**:
The comparison mode where a draggable line divides the box, the illustration on one side and the original on the other. The mode a page opens in, and the only one with the slider hint, which plays every time it opens.
_Avoid_: slider view, before/after slider

**Overlay (겹쳐 보기)**:
The comparison mode where the illustration lies over the original and a slider blends between the two pictures, from the original alone to the illustration alone. The blend is only a way of looking, never an amount of treatment.
_Avoid_: opacity view, strength, intensity

**Blink (번갈아 보기)**:
The comparison mode where the original and the illustration take turns in the same place, on a timer the user can pause.
_Avoid_: flicker, toggle view, animation

**Face input**:
What the simulator takes in: one face image together with its landmarks. Sample faces, real faces and built faces now, and later the user's own photo, all arrive in this form.
_Avoid_: upload, source image

**Upload placeholder**:
The "내 사진으로 보기 [준비 중]" card in the face picker that shows the planned own-photo upload. It checks a front (and optional side) photo on this Mac and says whether it would work, but keeps nothing and makes no illustration.
_Avoid_: upload feature, my-photo mode

**Method**:
One way of producing an illustration: either A (landmark warp, no AI model) or one image-editing model run in a fixed way (e.g. FLUX.2 klein 9B as it is, or FLUX.2 klein 9B with an edit LoRA). The same model with and without an edit LoRA counts as two methods. Different visible changes may end up using different methods.
_Avoid_: model (a method may use no model), engine

**Edit LoRA**:
A small add-on to one image-editing model, trained on training pairs for one visible change (both views together), so that the model shows that change more clearly. Used at a strength that is frozen with its cell.
_Avoid_: fine-tuned model, QLoRA, adapter

**Training face**:
An AI-generated face of a fictional adult made only to build training pairs, with the starting traits of the visible changes it serves (now monolids and thin lips, for P-01 and P-03) and an everyday, loosely varied photo setting. Never rated and never shown to the pre-consult adult; not a sample face.
_Avoid_: sample face, practice face, dataset face

**Training pair**:
A training face (before) and an edit of that same image showing one visible change (after), in one view, where nothing but that change differs apart from small whole-photo differences in light, tone or skin texture. Every pair is owner-approved before it is kept.
_Avoid_: before/after photo (suggests real patients), sample, example

**Cell**:
One visible change paired with one method (e.g. lips fuller × A).
_Avoid_: combo, test case

**Chosen method**:
For one visible change, the method of the frozen cell with the most passing faces in the final round (ties go to the faster one). The pre-consult adult sees only the chosen method's passing illustrations; on the other faces the change fits, it is shown as unavailable.
_Avoid_: proven cell, best model, winner

**Placeholder illustration**:
One illustration (front and profile) the owner picked by hand for a visible change that has no chosen method yet, shown with the "개발용 임시 예시" badge on top of the usual label. It has not passed the final round, and it disappears as soon as that change has a chosen method.
_Avoid_: sample result, temp image, demo image

## Face builder

**Face builder**:
The start pop-up and agent that make a built face from a pre-consult adult's trait picks, so they can see illustrations on a face with the traits they chose. It is not own-photo upload and does not replace it. Code writes the face prompt from approved phrases; the agent judges each generated image and decides what to retry.
_Avoid_: avatar maker, face generator, character creator

**Built face**:
A fictional, AI-generated face, front and profile, made by the face builder from one pre-consult adult's trait picks. Never a real person and never a sample face: it is not rated.
_Avoid_: my face, user face, avatar, generated sample face

**Trait pick**:
One value the user chooses in the face builder pop-up, either for a face trait (eyelid, nose, jaw, skin, lips, and later ones such as an aquiline nose) or for the overall look (gender, age band, hairstyle, body build). Every value states, for each visible change, whether that change fits; face-trait picks become the built face's face traits.
_Avoid_: option, setting, preference, flaw

**Candidate**:
One front and profile pair made in a build that passed the face check, shown for the user to pick. A build shows at most three.
_Avoid_: result, draft, option

**Face check**:
The agent's check of one generated image: exactly one face, an adult look, landmarks found, every trait pick visible, and for the profile a true 90-degree view facing the right edge, of the same person with the same traits. A failed image is retried with an approved fix line or dropped.
_Avoid_: validation, QA, filter

**Auto-checked illustration**:
An illustration on a built face that passed the agent's automatic check but was never rated by the owner. Shown with an extra badge saying so, on top of the usual label.
_Avoid_: verified result, approved illustration, passing illustration

## Rating

**Rating**:
The owner's single answer for one rated face (sample or real) and one cell, looking at the illustration of every view the face has next to its own original, to the question "'{visible change}' 예시로 쓸 수 있나요?": yes, no or not sure, plus an optional note explaining why.
_Avoid_: score, scale, grade

**Yes (rating)**:
The visible change can be seen at 1x side by side in at least one view, and in every view the face has: it is in the stated region and the stated direction, no other feature visibly changes shape, size or colour (small whole-photo differences in tone, light or skin texture are fine), and the image looks like a real photo. For P-01, slightly darker lashes, and for P-03, a slightly pinker or glossier lip, do not by themselves make a no; a mascara or lipstick look does. If any one fails, the answer is no; if the owner cannot tell one of them, it is not sure.
_Avoid_: good, pass, intended change

**Not sure (rating)**:
The owner cannot decide one of the four conditions. Counts as no in every summary, and is also reported as its own count.
_Avoid_: maybe, skip

**Tuning face**:
The rated sample face every cell's edit prompt is improved on: face-05, because all five treatments fit it. It is rated again in the final round. Tuning on a remade face-05 starts its own record; earlier tuning on the archived face-05 is history only.
_Avoid_: practice face, test face, dev face

**Tuning round**:
A blind rating round on each cell's tuning face, whose notes guide edit-prompt changes. Its ratings never count toward the pass line.
_Avoid_: practice, trial run

**Frozen**:
The state of a cell version whose edit prompts (and, for an edit-LoRA cell, its LoRA checkpoint and strength) the owner has approved after tuning rounds; only frozen cells go into the final round, and any later prompt change makes a new cell version.
_Avoid_: locked, approved, final

**Final round**:
The blind rating round after the batch, covering every frozen cell on every rated face it fits, tuning faces included. Only its ratings count toward the pass line.
_Avoid_: real round, official rating

**Blind rating**:
Rating with the method and file names hidden and the order shuffled (seed saved), so the owner does not know which method made the image.
_Avoid_: anonymous rating

**Pass line**:
The rule fixed before any rating: an illustration passes on a face when its final-round rating is yes. Each cell's passing faces out of the rated faces it fits are always shown (e.g. 2/3, 1/1).
_Avoid_: threshold, target score, proven

**Review viewer**:
The owner's local page for rating illustrations, with Compare (opacity, blink, zoom) and Side-by-side views. Not part of what the pre-consult adult sees.
_Avoid_: rating tool, admin page, 검토 화면 (that name is the prototype's chat-answer review)
