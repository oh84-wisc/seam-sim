# Plastic-surgery information agent

A Korean-first information agent for adults who are thinking about a cosmetic procedure before their first consultation. It shows labeled face illustrations and sourced answers; it never gives personal medical advice.

## People

**Pre-consult adult**:
A Korean adult (19 or older) who is considering a cosmetic treatment and has not yet booked a consultation. The only intended user.
_Avoid_: patient, customer, client

**Owner**:
The one person building this project, who also rates illustrations.
_Avoid_: rater (as a separate role), reviewer

## Conversation

**Approved source**:
A Korean public source (professional society patient pages, MFDS, KDCA health portal) that the owner has read, summarised in their own words, cited and license-checked.
_Avoid_: reference, document, data

**Knowledge base**:
The set of owner-written summaries of approved sources. The only place medical facts may come from.
_Avoid_: corpus, database, docs

**Consult notes**:
The take-away the pre-consult adult keeps: sourced points and a list of questions to bring to a real consultation. Names no clinic.
_Avoid_: report, recommendation, plan

**Handoff**:
The announced switch from the agent to a placeholder clinician, with a clear start and end. It starts only when the user confirms, either by pressing the handoff button or by accepting the agent's suggestion.
_Avoid_: escalation, transfer, referral, 상담사 연결

**Placeholder clinician**:
A clearly labeled fictional stand-in with pre-written replies, shown during a handoff to demonstrate where a real professional would take over.
_Avoid_: doctor, consultant, counselor (상담사), expert

**Safety path**:
The supportive response used when the user may be a minor or shows distress about their appearance: no illustration, no procedure talk, a suggestion to talk to someone they trust or a professional.
_Avoid_: crisis mode, refusal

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
An AI-generated face of a fictional adult (currently made with ChatGPT) used as input for illustrations, with one image per view. Never a real person.
_Avoid_: patient photo, user photo, test subject

**View**:
The camera angle of a face image: the front view (looking at the camera) or the profile view (a 90-degree side view, facing the right edge of the image). Every visible change is illustrated in both views.
_Avoid_: angle, pose, side shot

**Face trait**:
A recorded feature of a face that fit is decided from, such as a monolid, a low nose bridge, wide jaw angles, thin lips or visible skin texture. Known in advance for sample faces and face-builder faces.
_Avoid_: flaw, problem, defect

**Fit**:
A treatment fits a face when the face has the trait its visible change starts from (for example a monolid for "upper-eyelid crease appears"). Fit only says whether an illustration can show a difference; it never says a person needs, suits or would benefit from a treatment. Treatments that do not fit are shown as unavailable with a neutral reason, and no illustration is made for them.
_Avoid_: needs, suitable for, candidate for, recommended

**Edit prompt**:
The fixed instruction a method gives an image-editing model for one visible change in one view (e.g. "add a natural upper-eyelid crease, change nothing else"). A cell's front and profile edit prompts are improved in tuning rounds and frozen together before the final round.
_Avoid_: prompt (alone), template

**Face prompt**:
The text used to create a face: what the owner gives ChatGPT for a sample face, or what the face builder sends to an image generator. Unrelated to edit prompts.
_Avoid_: prompt (alone), generation prompt

**View switcher**:
The two buttons on the simulator tab, 정면 and 측면, that switch the shown face, region outline and illustration between the front view and the profile view. Not 3D and not free rotation.
_Avoid_: angle switcher, 3D view, rotation

**Face input**:
What the simulator takes in: one face image together with its landmarks. Sample faces now, and later face-builder output or the user's own photo, all arrive in this form.
_Avoid_: upload, source image

**Method**:
One way of producing an illustration: either A (landmark warp, no AI model) or one image-editing model run in a fixed way (e.g. Qwen-Image-2.1 with a mask). Different visible changes may end up using different methods.
_Avoid_: model (a method may use no model), engine

**Cell**:
One visible change paired with one method (e.g. lips fuller × A).
_Avoid_: combo, test case

**Candidate cell**:
A cell that has not yet passed the pass line under the current rating.
_Avoid_: working cell, supported procedure

**Proven cell**:
A cell that has passed the pass line under the current rating. Only proven cells are shown to the pre-consult adult.
_Avoid_: supported procedure, working combo

## Rating

**Rating**:
The owner's single answer for one sample face and one cell, looking at the front and profile illustrations next to their own originals, to the question "'{visible change}' 예시로 쓸 수 있나요?": yes, no or not sure, plus an optional note explaining why.
_Avoid_: score, scale, grade

**Yes (rating)**:
The visible change can be seen at 1x side by side in at least one view, and in every view: it is in the stated region and the stated direction, nothing outside the region looks changed, and the image looks like a real photo. If any one fails, the answer is no; if the owner cannot tell one of them, it is not sure.
_Avoid_: good, pass, intended change

**Not sure (rating)**:
The owner cannot decide one of the four conditions. Counts as no in every summary, and is also reported as its own count.
_Avoid_: maybe, skip

**Tuning face**:
The rated sample face every cell's edit prompt is improved on: face-05, because all five treatments fit it. It is rated again in the final round.
_Avoid_: practice face, test face, dev face

**Tuning round**:
A blind rating round on each cell's tuning face, whose notes guide edit-prompt changes. Its ratings never count toward the pass line.
_Avoid_: practice, trial run

**Frozen**:
The state of a cell version whose edit prompt the owner has approved after tuning rounds; only frozen cells go into the final round, and any later prompt change makes a new cell version.
_Avoid_: locked, approved, final

**Final round**:
The blind rating round after the batch, covering every frozen cell on every rated face it fits, tuning faces included. Only its ratings count toward the pass line.
_Avoid_: real round, official rating

**Blind rating**:
Rating with the method and file names hidden and the order shuffled (seed saved), so the owner does not know which method made the image.
_Avoid_: anonymous rating

**Pass line**:
The rule a cell must meet to become proven, fixed before any rating: a final rating of yes on every rated sample face the cell's treatment fits. No minimum number of faces; the face count is always shown (e.g. 3/3, 1/1).
_Avoid_: threshold, target score

**Review viewer**:
The owner's local page for rating illustrations, with Compare (opacity, blink, zoom) and Side-by-side views. Not part of what the pre-consult adult sees.
_Avoid_: rating tool, admin page, 검토 화면 (that name is the prototype's chat-answer review)
