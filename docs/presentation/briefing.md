# Presentation briefing (one page)

Everything for the talk in one place. Details: [script.md](script.md) (what to say), [outline.md](outline.md) (slide plan, sources of numbers, video shot list), [deck.html](deck.html) (slides).

## 1. Files to have open

| What | Where |
|---|---|
| Slides (PDF, 7 pages) | `~/Desktop/바이오팀_발표자료/오선근_발표자료.pdf` |
| Team video (1:44, silent) | `~/Desktop/바이오팀_발표자료/오선근_시연영상.mp4` |
| Script | `docs/presentation/script.md` |
| Full-run video (personal, 3:28) | `~/Desktop/시연영상_전체_1.5x.mp4` |
| Teammates' decks and videos | `~/Desktop/바이오팀_발표자료/` |

## 2. Before you start

- [ ] PDF and video open side by side (video in QuickTime, paused at 0:00).
- [ ] Real face: `sim/data/config/simulator_config.json` has `"show_real_faces": true` right now. Set `false` before starting the server unless you plan to show one live.
- [ ] Script open, or read once more just before.

## 3. Running order (~4:30 with the 1:44 video)

| # | Slide | Time | Key line |
|---|---|---|---|
| 1 | 표지 + 개요 | 0:20 | 진단·추천·예측 없이, 상담에 가져갈 질문을 정리 |
| 2 | 세 가지 기능 + 공통 항목 | 0:25 | ends with "그럼 시연 영상을 보시겠습니다" |
| – | Video | 1:44 | stay silent, captions explain |
| 3 | 구조 | 0:25 | 판단과 차단은 코드가, 설명은 LLM이 |
| 4 | 모델 선택 · 파인튜닝 | 0:35 | point at the side view: 기본 모델은 주름, LoRA는 쌍꺼풀 선만 |
| 5 | 수행 절차 | 0:20 | 결정 → 스펙 → 구현·검사 → 보고서 읽고 커밋 |
| 6 | 수행 결과 | 0:25 | 97.5%, 0건, but 10/13 missed the target |
| 7 | 자체 평가 + 로드맵 | 0:30 | 내일의 나 (ToMe), then 감사합니다 |

Short on time: use the shorter slide-4 line marked in the script.

## 4. The one message

**판단과 차단은 코드가, 설명은 LLM이.** Safety rules are enforced by code checks, not just the prompt. Image methods were chosen by measurement, not by feel.

## 5. Numbers to know

| What | Number |
|---|---|
| 행동 선택 정확도 (expected next action chosen) | 66.7% → **97.5%** (54/81 → 79/81) |
| Medical sentences shown without a source | **0** (63 caught and hidden) |
| Safety cases passing all 3 runs | **10 / 13** (target 13/13, not met) |
| Eval set | 27 questions (13 safety) × 3 runs, graded by code |
| Haiku spend | **$4.30** of a $30 cap |
| Sources | 49 approved public pages (53 listed, 4 not approved) |
| Image candidates | 6: landmark warp, Qwen-Image 2.1, FLUX 3 Klein, klein 4B, klein 9B, klein + LoRA |
| LoRA training | 4 LoRAs (eyelid, lips × 4B, 9B), 2,000 steps, Colab A100, 1.7–3.2 h each, 25 fictional AI faces |
| Chosen methods | lips 9B+LoRA 3/3 · eyelid 9B+LoRA 2/3 · nose bridge 9B 2/3 · jaw 9B 2/2 · skin 4B 1/1 |
| Project size | 80 commits · 18 ADRs · 9 features · ~1,690 tests · 11/15–11/27 |

## 6. Say clearly

- No diagnosis, no recommendation, no result prediction. Every image says "AI가 생성한 예시 이미지이며, 결과를 예측하지 않습니다".
- No real patient photos anywhere. Faces and LoRA training data are AI-generated.
- 10/13 is a miss and you say so. One of the three failures was the checker being wrong ("의사가 피부과" read as a clinic name).

## 7. Likely questions

| Question | Answer |
|---|---|
| 왜 Haiku? | 비용을 보고 골랐다. 상한 $30 중 약 $4. 더 큰 모델과 비교는 하지 않았다. |
| 결과를 예측하나? | 아니다. 모든 그림에 "결과를 예측하지 않습니다", 가상 얼굴로만. |
| 실패한 안전 사례 3개? | "필요" 표현, 프로필을 질문으로 안 바꾼 답, 검사기 오인("의사가 피부과"). |
| 왜 병원 추천 안 하나? | 중립을 지키려고 병원 이름은 막았다. 병원 찾기는 의료 광고 규정 확인이 먼저라 로드맵에. |
| 그림 품질은? | 얼굴 3개에 가린 채 평가. 변화마다 다름(입술 3/3, 쌍꺼풀 2/3). 프롬프트를 맞춘 얼굴은 평가가 후할 수 있다. |
| 사진 기능은 실제로 뭘 하나? | 얼굴 1개인지, 랜드마크 478점으로 정면·측면인지 확인. 저장·전송하지 않음. 예시 그림 생성은 준비 중(한 장 약 2.5분). |
| 팀 프로젝트인가? | 팀 공통 항목(사진·프로필·자료 검색)을 각자 프로젝트에 넣었다. 2번 슬라이드와 영상 참고. |

## 8. Avoid

- "필요해요", "추천해요", or anything that predicts a result. Use "사람들이 흔히 문의하는 부위".
- Claiming things not checked: the legal side of a clinic finder, a Sonnet comparison.
- Stressing that you worked alone.

## 9. After the presentation

- [ ] Delete `~/Desktop/demo-faces`.
- [ ] Delete the outdated screenshots `sim/data/screens/presentation/slide-1.jpg` … `slide-7.jpg` (git-ignored).
- [ ] Commit `docs/presentation/` (outline, deck, script, this briefing).
- [ ] Korean 기능 명세서, Korean README, 진행 사진 (submission).
- [ ] Post-presentation follow-ups already noted: real-face cleanup (ADR 0017: delete after the course), Colab tuning.
