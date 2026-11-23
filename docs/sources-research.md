# Source research (T5): candidate pages for the approved sources

Date read: 2026-11-22 (first run, 25 candidates) and 2026-11-23 (second run, 28 more candidates; see "Second run" below). Research by Claude, reading public web pages only (no paid API, no account, no form, no file downloads). ADR 0009 rules apply. All 53 candidates in `sim/source_list.json` have `approved: false`. The owner decides.

**Owner decision (2026-11-23):** the owner's instructor said this course demo (local only, never published, shown in class) may use pages whose terms allow only personal / non-commercial use or ask for prior consultation. So pages that the first run excluded *only* for that licence reason may now be candidates. Each such entry's `license` gives the site's actual terms followed by "; owner decision 2026-11-23: course demo, local only, instructor approved". Pages excluded for other reasons (clinic marketing, blogs, news, dosage, PDF-only) stay excluded.

The saved texts are in `sim/data/agent/sources/<id>.txt`. They are git-ignored, local only, and used only as model input. Each one is the page's own text with menus, footers, attachment widgets, view counters and image placeholders removed. Nothing is summarised or reworded. The law entries hold one article each, cut from the law's full-text page. Each text's `text_sha256` is the SHA-256 of the saved file's bytes (T4 rule).

## Allow-list as used

| Site (domain) | Publisher | License basis | Terms page |
|---|---|---|---|
| www.mfds.go.kr | 식품의약품안전처 (MFDS) | 저작권법 제24조의2: works a state agency makes and publishes can be used freely, with the source named (제37조). **Uncertain:** the MFDS policy also asks that people contact the department before using pages *without* a 공공누리 mark, and the three MFDS pages have no mark. | https://www.mfds.go.kr/wpge/m_34/de010803l001.do |
| health.kdca.go.kr | 질병관리청 국가건강정보포털 (KDCA) | 공공누리 제4유형 (출처표시 + 상업적 이용금지 + 변경금지), marked on the page | https://www.kogl.or.kr/info/licenseType4.do |
| www.kca.go.kr | 한국소비자원 (KCA) | Each press release says it may be used freely under "공공누리 제0유형(공공저작물의 자유이용)", with the source named. **Uncertain:** "제0유형" is not one of the standard 공공누리 types 1-4. | https://www.kca.go.kr/home/sub.do?menukey=4111 |
| www.law.go.kr | 법제처 국가법령정보센터 | Statute text. 저작권법 제7조 제1호 says laws are not protected works. | (statutory) |
| www.nhs.uk | NHS (UK) | Open Government Licence v3.0, under NHS website terms s.3. Attribution is required. **Condition:** s.3.6 asks that reused copies be refreshed at least every 7 days. | https://www.nhs.uk/our-policies/terms-and-conditions/ |
| www.fda.gov | U.S. FDA | Public domain: "Unless otherwise noted, the contents of the FDA website ... are not copyrighted" | https://www.fda.gov/about-fda/about-website/website-policies |
| impfood.mfds.go.kr | 식품의약품안전처 (MFDS press-release mirror) | Same as www.mfds.go.kr (no 공공누리 mark on the page) + owner decision 2026-11-23 | (MFDS policy above) |
| www.plasticsurgery.org | American Society of Plastic Surgeons (ASPS) | Terms: "personal noncommercial use"; copying or reproduction otherwise needs ASPS's express written consent; ASPS must be acknowledged as source. Allowed here **only** by the owner decision 2026-11-23. | https://www.plasticsurgery.org/terms-and-conditions |
| www.aad.org | American Academy of Dermatology (AAD) | Terms: a single copy for personal, noncommercial use, with the AAD copyright notice kept (the saved text keeps the page's own notice at the end); other reproduction needs written permission. Allowed **only** by the owner decision 2026-11-23. | https://www.aad.org/terms-use |
| www.k-medi.or.kr | 한국의료분쟁조정중재원 | Copyright policy: material the agency owns is free to use under 저작권법 제24조의2 and is marked 공공누리 제1유형; unmarked material needs prior consultation. The saved pages are unmarked. Allowed **only** by the owner decision 2026-11-23. | https://www.k-medi.or.kr/web/lay1/S1T16C108/contents.do |
| www.kca.go.kr (피해예방주의보 board, menukey=4005) | 한국소비자원 | These board posts have no 공공누리 mark; KCA policy asks for prior consultation for unmarked material. Allowed **only** by the owner decision 2026-11-23. | https://www.kca.go.kr/home/sub.do?menukey=4111 |
| www.easylaw.go.kr | 법제처 찾기쉬운 생활법령정보 | Copyright policy: 생활법령 is open to everyone and free to use, including commercial use, with the source (법제처) named; third-party works inside follow their own owners' policies. No owner decision needed. | Copyright pop-up on every easylaw page ("저작권정책") |

No clinic, hospital, blog, news, advertising or community page is used. Foreign sites (NHS, FDA, ASPS, AAD) are used only where no acceptable Korean page was found for that question. ASPS and AAD are professional societies, not clinics; their pages link to their own "find a surgeon/dermatologist" directories, which were not saved.

## Candidates per topic

Token counts are estimates (see below).

| id | Publisher | Topics | Est. tokens |
|---|---|---|---|
| mfds-filler-guide | MFDS | lip_filler | 447 |
| mfds-filler-safety-letter | MFDS | lip_filler | 395 |
| mfds-device-consumer-safety | MFDS | general | 336 |
| kdca-ptosis | KDCA | double_eyelid | 5,553 |
| kca-2015-eye-nose-asymmetry | KCA | double_eyelid, rhinoplasty, contouring, general | 956 |
| kca-2014-surgery-dissatisfaction | KCA | general, double_eyelid, rhinoplasty | 1,745 |
| kca-2016-petit-injections | KCA | botox, lip_filler, general | 959 |
| kca-2014-skin-procedures | KCA | general | 1,005 |
| kca-2019-prepaid-fees | KCA | general | 1,492 |
| kca-2015-dispute-mediation | KCA | general | 958 |
| kca-2009-surgery-side-effects | KCA | double_eyelid, rhinoplasty, contouring, general | 2,527 |
| law-medical-act-5-license | 국가법령정보센터 | general (licence) | 657 |
| law-medical-act-21-records | 국가법령정보센터 | general (complaints: records) | 3,109 |
| law-medical-act-24-2-explanation | 국가법령정보센터 | general (consultation rights) | 657 |
| law-medical-act-27-unlicensed | 국가법령정보센터 | general (licence) | 778 |
| law-medical-act-45-fees | 국가법령정보센터 | general (consultation: fees) | 305 |
| law-medical-act-77-specialist | 국가법령정보센터 | general (licence: 전문의) | 452 |
| law-dispute-act-27-mediation | 국가법령정보센터 | general (damage relief) | 1,837 |
| law-consumer-act-55-relief | 국가법령정보센터 | general (damage relief) | 428 |
| nhs-eyelid-surgery | NHS | double_eyelid | 1,659 |
| nhs-nose-reshaping-rhinoplasty | NHS | rhinoplasty | 1,757 |
| nhs-before-you-have-a-cosmetic-procedure | NHS | general | 715 |
| nhs-choosing-who-will-do-your-procedure | NHS | general, lip_filler, botox | 1,638 |
| nhs-cosmetic-procedure-right-for-me | NHS | general | 1,005 |
| fda-dermal-filler-dos-donts | FDA | lip_filler, botox | 2,318 |

Coverage by spec row:

- **쌍꺼풀 수술:** what it is, how it is done, recovery and risks come from `nhs-eyelid-surgery`. Note that this is upper blepharoplasty, not the Asian double-eyelid crease operation; no acceptable page describes 매몰법 or 절개법. Korean complaint data (asymmetry, scars) and questions to ask come from the KCA pages. `kdca-ptosis` is about medical eyelid droop and is only partly relevant; see the notes below.
- **코 성형:** `nhs-nose-reshaping-rhinoplasty` covers what it is, how it is done, recovery and risks. KCA pages give complaint data and questions to ask.
- **안면윤곽:** **partial gap.** Only KCA complaint statistics are available (kca-2015, kca-2009). No acceptable source covers what it is, how it is done or recovery.
- **울쎄라·써마지 (HIFU / RF):** **gap.** No acceptable page was found; see the gaps section.
- **입술 필러:** mfds-filler-guide and mfds-filler-safety-letter (Korean), kca-2016-petit-injections, and fda-dermal-filler-dos-donts (which names lips). NHS "choosing who" also applies.
- **보톡스:** kca-2016-petit-injections (Korean complaint data: eyelid droop, facial palsy) and fda-dermal-filler-dos-donts (what it is, side effects). There is no Korean page explaining what it is or how it is done.
- **General:** consultation rights (의료법 제24조의2, 제45조, KCA advice, NHS before/right-for-me), checking a clinic's licence (의료법 제5조, 제27조, 제77조, KCA advice to check 전문의, MFDS device check), and complaints and damage relief (의료법 제21조, 의료분쟁조정법 제27조, 소비자기본법 제55조, KCA mediation and prepaid-fee releases with the 1372 contact).

## Second run (2026-11-23): new candidates

28 new entries, all `approved: false`, `date_read` 2026-11-23. The first 25 entries are unchanged.

| id | Publisher | Topics | Est. tokens | Licence basis |
|---|---|---|---|---|
| mfds-skin-ultrasound-safety | MFDS (의료기기 안전사용 정보방) | ultherapy_thermage | 223 | 저작권법 제24조의2, no 공공누리 mark + owner decision |
| mfds-botulinum-safe-use-2016 | MFDS press release (impfood.mfds.go.kr mirror) | botox | 1,254 | 저작권법 제24조의2, no 공공누리 mark + owner decision |
| aad-firm-sagging-skin | AAD | ultherapy_thermage | 2,081 | AAD personal/noncommercial terms + owner decision |
| fda-rf-microneedling-safety | FDA safety communication (2025-10-15) | ultherapy_thermage | 1,361 | public domain |
| asps-botox | ASPS | botox | 315 | ASPS personal/noncommercial terms + owner decision |
| asps-botox-procedure | ASPS | botox | 286 | same |
| asps-botox-safety | ASPS | botox | 222 | same |
| asps-botox-recovery | ASPS | botox | 157 | same |
| asps-botox-consultation | ASPS | botox, general | 272 | same |
| asps-chin-surgery | ASPS | contouring | 758 | same |
| asps-chin-surgery-procedure | ASPS | contouring | 272 | same |
| asps-chin-surgery-safety | ASPS | contouring | 368 | same |
| asps-chin-surgery-recovery | ASPS | contouring | 410 | same |
| asps-facial-implants | ASPS | contouring | 395 | same |
| asps-facial-implants-procedure | ASPS | contouring | 346 | same |
| asps-facial-implants-safety | ASPS | contouring | 319 | same |
| kmedi-mediation-intro | 한국의료분쟁조정중재원 | general | 1,988 | k-medi policy (unmarked: prior consultation) + owner decision |
| kmedi-mediation-procedure | 한국의료분쟁조정중재원 | general | 377 | same |
| kmedi-counseling | 한국의료분쟁조정중재원 | general | 398 | same |
| kmedi-faq | 한국의료분쟁조정중재원 (FAQ page 1 of 3, 20 Q&As) | general | 5,547 | same |
| kca-2022-beauty-contract-cancel | KCA 피해예방주의보 (2022-06-16) | general | 950 | KCA policy (unmarked: prior consultation) + owner decision |
| kca-2021-beauty-damage-ads | KCA 피해예방주의보 (2021-06-01) | general, double_eyelid, rhinoplasty | 1,545 | same |
| kca-2009-surgery-prevention-tips | KCA 피해예방주의보 (2009-07-30) | general, double_eyelid, rhinoplasty, contouring | 2,316 | same |
| easylaw-dispute-overview | 법제처 찾기쉬운 생활법령 (의료분쟁) | general | 2,784 | easylaw: free use incl. commercial, name 법제처 |
| easylaw-dispute-records | 법제처 찾기쉬운 생활법령 | general | 1,400 | same |
| easylaw-dispute-counseling | 법제처 찾기쉬운 생활법령 | general | 973 | same |
| easylaw-dispute-kca-relief | 법제처 찾기쉬운 생활법령 | general | 1,344 | same |
| easylaw-dispute-kca-mediation | 법제처 찾기쉬운 생활법령 | general | 1,114 | same |

New coverage per spec row:

- **울쎄라·써마지 (HIFU / RF):** gap now partly filled. `mfds-skin-ultrasound-safety` (Korean, short: what a skin-treatment medical ultrasound device is, must be done by a 의료인 in a 의료기관, temporary swelling/redness, avoid alcohol and sauna that day). `aad-firm-sagging-skin` explains non-invasive ultrasound and radiofrequency tightening (how it works, what to expect, side effects, who is a candidate). `fda-rf-microneedling-safety` gives the FDA's reported serious complications (burns, scarring, fat loss, nerve damage) for RF microneedling; note this is RF *microneedling*, not the non-invasive monopolar RF device (써마지) itself.
- **안면윤곽:** partly filled with ASPS chin surgery (implant or bone reduction; genioplasty; steps, risks, recovery) and facial implants (chin, jaw, cheek implants). These are not the Korean 사각턱·광대 축소 bone operations; the closest Korean material is still KCA complaint data, plus the new KCA 2009 case of nerve damage after 하악각 축소.
- **보톡스:** Korean explanation now exists: `mfds-botulinum-safe-use-2016` (what it is, approved uses, must be prescribed by a doctor, side effects incl. toxin spread and eyelid droop, report to 한국의약품안전관리원). ASPS pages add what it is, how it is done, risks and recovery.
- **General (complaints and damage relief):** k-medi pages (mediation procedure, counselling contacts, FAQ incl. time limits of 10 years / 3 years), easylaw 의료분쟁 pages (ways to resolve a dispute, getting a copy of the medical records, KCA relief and mediation), and three more KCA advisories (contract cancellation and refunds, illegal-advertising warning, 2009 prevention tips with cases).
- **쌍꺼풀 / 코 / 입술 필러:** no new procedure pages (NHS and MFDS already cover them); KCA 2021 and 2009 add Korean complaint data.

## Gaps

Updated after the second run (2026-11-23).

- **울쎄라·써마지:** no Korean page on non-invasive RF (써마지-type) devices. The MFDS ultrasound page is very short; its fuller leaflet ("피부시술에 사용되는 의료용초음파 안전사용-리플렛(최종).pdf", 2017) is a PDF attachment on the same page and was not downloaded. If the owner allows that one download, its text could be added.
- **안면윤곽:** no acceptable page (Korean or foreign) on 사각턱 (mandibular angle) or 광대 (zygoma) reduction. ASPS chin surgery and facial implants are the nearest. NHS has no jaw or cheekbone reduction page.
- **쌍꺼풀 (Asian double-eyelid crease, 매몰법/절개법):** still none. ASPS eyelid-surgery pages were checked: like NHS, they cover blepharoplasty, not crease creation, so they were not added.
- **Licence check, Korean "how to look it up" page:** none. Only the law articles and KCA advice cover it.
- **Recent refund rule change:** the 공정거래위원회 July 2026 review of 피부과·성형외과 선납진료 terms was found only in news articles and a KDI attachment; the ftc.go.kr original was not checked. A later run could look for it.

## Excluded pages and reasons

Updated after the second run. Pages from the first run's list that the owner decision now allows (ASPS, k-medi, KCA 피해예방주의보 board) are no longer here, except the items below that stay out for other reasons.

- **대한성형외과학회 (plasticsurgery.or.kr):** still no patient-information pages (only member and society pages). The `cosmeticsurgery.pdf` link was not downloaded.
- **대한피부과학회 (derma.or.kr):** checked; the public part has society, member and event pages and a list of member clinics, but no patient-information pages. Nothing to add.
- **대한안면성형재건외과학회:** no official site found by search, and guessed domains did not resolve. Not checked further.
- **보건복지부, 건강보험심사평가원, 국민권익위원회:** searched for cosmetic-procedure patient pages; only news articles came up. HIRA's 비급여 pages are per-clinic price lookups and do not explain procedures. Nothing to add.
- **ASDS "Non-invasive Skin Tightening Treatments" (asds.net):** useful on HIFU/RF risks, but it tells patients to avoid blood-thinning drugs for two weeks before treatment. That is drug-use instruction, which the agent must never give, and the sentence cannot be cut out without editing the original text. Excluded.
- **ASPS candidate/results/questions subpages:** the botox "candidates" page is promotional ("one of the quickest and safest remedies"), and "results" predicts outcomes; "questions" is US-specific (American Board, Medicare). Not added. ASPS cheek augmentation (augmentation, the opposite of Korean 광대 축소) and ASPS eyelid surgery / rhinoplasty (repeat NHS) were also not added.
- **KCA 피해예방주의보 posts not added:** 2019-05-30 선납진료비 (repeats `kca-2019-prepaid-fees`), 2013-12-31 (부산·울산·경남 regional data), 2013-03-27 and 2011-07-12 (deposit refunds, covered by newer pages), 2011-12-26 (content only in a PDF that names clinics).
- **KCA 2022 and 2021 "미용·성형 의료서비스" full releases:** the PDF/HWP attachments were not downloaded; the board posts' own body text was saved instead.
- **공정거래위원회 2015-12-11 성형수술 피해주의보 (korea.kr briefing):** a spoken-briefing transcript with unclear Q&A parts, 2015 data, and covered by KCA pages. Not added.
- **KCA 2025 hand-held beauty-device survey:** about home devices, not clinic HIFU/RF procedures. Not added.
- **MFDS 보툴리눔주사제 안전사용 정보 (m_227 boards) and the leaflet PDFs:** content is only in PDF attachments. Not downloaded.
- **nedrug.mfds.go.kr botulinum toxin product labels:** prescriber labels with dosing instructions. Still excluded (dosage rule).
- **FDA Botox Medication Guide (fda.gov/media/77359):** manufacturer-written medication guide with dose information, and a PDF. Still excluded (dosage rule).
- **KDCA 보툴리눔독소증:** about botulism as an illness, not cosmetic use. Off-topic.
- **MFDS 의료용레이저 안전사용 안내서:** about skin lasers, not in the coverage table.
- **NHS botox and dermal-filler pages:** old URLs return 404. NHS "Cosmetic surgery abroad" is UK-specific.
- **FDA "Dermal Fillers (Soft Tissue Fillers)":** largely repeats the Do's and Don'ts page.
- **News, blogs, clinic pages** found in searches (e.g. medigatenews, kormedi, gangnamunni, clinic sites): excluded by rule.

## Fetch notes (honest record)

- fda.gov blocks command-line fetching (Akamai "abuse detection"). The FDA page was read in the built-in browser. Its text was copied into the file and checked against the browser text: after collapsing whitespace, the SHA-256 is the same (8,109 characters).
- law.go.kr loads article text with JavaScript. The text came from the full-text endpoint `lsInfoR.do` for the same law and effective date. Each entry's URL is the article's public address.
- All other pages were fetched as HTML and turned into text with a simple HTML-to-text pass. The cut points are kept in a throwaway scratch script, not in the repo.
- Second run: the FDA RF microneedling page was read in the built-in browser and checked the same way (whitespace-collapsed SHA-256 matches the browser text, 4,762 characters, after removing a hidden "Safety Communications" label). easylaw.go.kr loads each section's text in an iframe; the text came from that iframe's own HTML (`/CSA/template/hwp/csm/1700/<section>/parsed/content.view.html`), and each entry's URL is the section's public page. KCA board posts were found with the board's own GET search (`searchKeyword=성형`), not a form. The k-medi FAQ text drops the "닫힘" toggle labels. The AAD text keeps the page's copyright notice at the end, as AAD's terms require.

## Token estimate

- Formula (**estimate**): Hangul syllables × 1 + other characters (Latin, digits, spaces, punctuation) ÷ 3.5, rounded up per page.
- Estimated total: **63,463 tokens** for all 53 candidates (first run 33,688 + second run 29,775). This is under the 95,000 limit, so no page needs to be dropped for size. The biggest new page is `kmedi-faq` (about 5.5K).
- The real count is the owner's `agent.sources` run (Anthropic token counting). Document-block overhead is not in the estimate.

## Things the owner should decide (uncertain)

1. **NHS 7-day refresh (OGL terms s.3.6):** a saved local copy is not refreshed weekly. For a local, non-deployed course demo this is probably low risk, but it does not strictly meet the terms. Either accept it, re-save the NHS pages before the demo, or leave the 5 NHS pages unapproved. The NHS pages are also UK-specific: costs in £ and UK registers (CQC, GMC). The agent could cite them for a Korean licence question.
2. **MFDS pages without a 공공누리 mark:** use is allowed by 저작권법 제24조의2, but the MFDS policy asks for prior contact. The owner decision 2026-11-23 covers this for the course demo. First run: 3 pages, about 1,200 tokens; second run adds 2 more (about 1,500 tokens).
3. **KCA "제0유형":** the page itself says it can be used freely. This looks safe, but the type is not a standard one.
4. **KDCA 제4유형 "변경금지" (no changes):** we save the text unchanged, and citations show exact passages. The agent's own reworded answers are probably not a "changed work", but this is a legal judgement that has not been verified.
5. **kdca-ptosis:** recommended to leave unapproved unless the owner wants it. It is mostly about medical and children's ptosis, not cosmetic 쌍꺼풀 surgery, and it is the largest page (about 5.5K tokens).
6. **Age of KCA data:** the releases date from 2009 to 2019, so the figures are old. The advice in them (check the 전문의, ask for explanation, keep records) still applies.
7. **Law text:** current as of the effective date in each text's first line (의료법 시행 2026-11-12, 의료분쟁조정법 2025-06-21, 소비자기본법 2026-09-11).
8. **Owner-decision pages (ASPS, AAD, k-medi, KCA board, the two new MFDS pages):** usable only under the instructor's OK for this local course demo. If the project is ever shown outside class or published, these pages need the publisher's permission or must be dropped. Not verified with the publishers.
9. **Result and promotional wording in ASPS/AAD texts:** ASPS and AAD pages say things like "results can last 2 to 3 years" or "help with one's confidence and self-esteem". The agent must not repeat these as promises or encouragement. ASPS botox "procedure" mentions the typical *number of injections* for an area (not units or a dose); this is not dosage, but the owner may prefer to leave `asps-botox-procedure` unapproved. AAD mentions retinoid creams in passing (not an instruction).
10. **mfds-botulinum-safe-use-2016:** it says "권장 사용량과 횟수를 초과하지 않아야" and "투여 간격을 지켜야" as general warnings, with no numbers. This is not dosage, but it is advice aimed at use of a prescription drug; approve only if the owner agrees. It is a 2016 release (product count "16개 품목" is out of date).
11. **US-specific text:** ASPS, AAD and FDA pages mention US boards, FDA 510(k) and MedWatch. The agent should not present these as Korean procedures; Korean reporting goes through MFDS / 한국의약품안전관리원 / KCA 1372.
12. **easylaw and k-medi overlap:** they repeat much of the law articles and each other (e.g. 의료분쟁 해결 방법). Approving all of them is fine for size, but the owner may approve only one set.

## How the owner approves

1. Open `sim/source_list.json` and set `"approved": true` on each page you accept. Leave the others `false`.
2. From `sim/`, run `../.venv/bin/python -m agent.sources`. It needs the `.env` key. It makes one token-count call, which is free and logged in the usage log. It checks every approved text's hash and that the real total is under the limit, then writes `sim/data/agent/sources_check.json`.
3. If a saved text is ever changed or re-saved, its `text_sha256` must be updated and the check run again.
