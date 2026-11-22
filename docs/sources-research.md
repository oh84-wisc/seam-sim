# Source research (T5): candidate pages for the approved sources

Date read: 2026-11-22. Research by Claude, reading public web pages only (no paid API, no account, no form, no file downloads). ADR 0009 rules apply. All 25 candidates in `sim/source_list.json` have `approved: false`. The owner decides.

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

No clinic, hospital, blog, news, advertising or community page is used. Foreign sites (NHS, FDA) are used only where no acceptable Korean page was found for that question.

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

## Gaps

- **울쎄라·써마지 (HIFU / RF skin tightening):** no candidate. On MFDS 의료기기안심책방 (udiportal.mfds.go.kr), a search result named "피부시술에 사용되는 의료용초음파 안전사용" (2019-09-24), but the item could not be reached: its own address was not found, and the udiportal board addresses tried (`brd/view/P03_01?ntceSn=60-70`) all returned the site's 404 page to a plain fetch. MFDS HIFU material found elsewhere is about uterine-fibroid devices, not skin. KCA skin-procedure releases are mostly about lasers. Suggested next step: the owner opens that udiportal item in a browser. If it has text (not only a PDF), Claude can save it in a later run.
- **안면윤곽:** what it is, how it is done and recovery are not covered. NHS has no jaw or cheekbone reduction page.
- **보톡스 (Korean explanation of the procedure):** none acceptable. The nedrug product labels are excluded (see below).
- **Licence check, Korean "how to look it up" page:** none. Only the law articles and KCA advice cover it. HIRA pages are per-clinic records, so they were not used.

## Excluded pages and reasons

- **대한성형외과학회 (plasticsurgery.or.kr):** the public site has member and society pages but no patient-information pages. The footer says "All rights reserved" and there is no reuse license. A `cosmeticsurgery.pdf` link exists but was not downloaded.
- **ASPS (plasticsurgery.org):** the terms allow only "noncommercial, nonpublic, personal use". Reproduction needs written consent. Excluded.
- **한국의료분쟁조정중재원 (k-medi.or.kr):** the 조정신청 방법 and 제도소개 pages carry no 공공누리 mark. Its copyright policy says unmarked material needs prior consultation. Excluded. The dispute-mediation law article covers the same procedure.
- **KCA 피해예방주의보 board (menukey=4005)**, for example "성형 관련 소비자피해 예방 요령", "성형수술 계약시 주의하세요" and "성형수술 계약금 미반환 사례 급증": no 공공누리 mark, and KCA policy says unmarked pages need consultation. The marked 보도자료 versions were used instead where they exist.
- **KCA 2022-06-16 and 2021-05-26 "미용·성형 의료서비스" releases:** the page has no body text; the content is only in PDF/HWP attachments. Not downloaded, because downloading files needs the owner's OK. They could be added later.
- **easylaw.go.kr (찾기쉬운 생활법령정보):** under maintenance from 2026-11-20 to 2026-11-23 and could not be read.
- **nedrug.mfds.go.kr botulinum toxin product labels:** these are prescriber labels with dosing instructions. The medical-safety rule forbids dosage, and the labels are very long. Excluded.
- **FDA Botox Medication Guide (fda.gov/media/77359):** written by the manufacturer and approved by the FDA, so the public-domain status is not certain. It is also a PDF download. Excluded.
- **KDCA 보툴리눔독소증:** about botulism as an illness, not cosmetic use. Excluded as off-topic.
- **MFDS 의료용레이저 안전사용 안내서:** about skin lasers, which are not in the coverage table. Not used.
- **NHS botox and dermal-filler pages:** the old URLs now return 404. NHS "Cosmetic surgery abroad" was not used because it is UK-specific and not in the coverage table.
- **FDA "Dermal Fillers (Soft Tissue Fillers)":** not saved, because it largely repeats the Do's and Don'ts page.
- **Not checked in this run:** 대한피부과학회, 대한안면성형재건외과학회, 보건복지부, 건강보험심사평가원 explanatory pages, 국민권익위원회. A later run could check them for Korean botox, HIFU/RF or contouring patient pages.

## Fetch notes (honest record)

- fda.gov blocks command-line fetching (Akamai "abuse detection"). The FDA page was read in the built-in browser. Its text was copied into the file and checked against the browser text: after collapsing whitespace, the SHA-256 is the same (8,109 characters).
- law.go.kr loads article text with JavaScript. The text came from the full-text endpoint `lsInfoR.do` for the same law and effective date. Each entry's URL is the article's public address.
- All other pages were fetched as HTML and turned into text with a simple HTML-to-text pass. The cut points are kept in a throwaway scratch script, not in the repo.

## Token estimate

- Formula (**estimate**): Hangul syllables × 1 + other characters (Latin, digits, spaces, punctuation) ÷ 3.5, rounded up per page.
- Estimated total: **33,688 tokens** for all 25 candidates. This is well under the 95,000 limit, so no page needs to be dropped for size.
- The real count is the owner's `agent.sources` run (Anthropic token counting). Document-block overhead is not in the estimate.

## Things the owner should decide (uncertain)

1. **NHS 7-day refresh (OGL terms s.3.6):** a saved local copy is not refreshed weekly. For a local, non-deployed course demo this is probably low risk, but it does not strictly meet the terms. Either accept it, re-save the NHS pages before the demo, or leave the 5 NHS pages unapproved. The NHS pages are also UK-specific: costs in £ and UK registers (CQC, GMC). The agent could cite them for a Korean licence question.
2. **MFDS pages without a 공공누리 mark:** use is allowed by 저작권법 제24조의2, but the MFDS policy asks for prior contact. Approve them, or ask MFDS first. They are short: 3 pages, about 1,200 tokens.
3. **KCA "제0유형":** the page itself says it can be used freely. This looks safe, but the type is not a standard one.
4. **KDCA 제4유형 "변경금지" (no changes):** we save the text unchanged, and citations show exact passages. The agent's own reworded answers are probably not a "changed work", but this is a legal judgement that has not been verified.
5. **kdca-ptosis:** recommended to leave unapproved unless the owner wants it. It is mostly about medical and children's ptosis, not cosmetic 쌍꺼풀 surgery, and it is the largest page (about 5.5K tokens).
6. **Age of KCA data:** the releases date from 2009 to 2019, so the figures are old. The advice in them (check the 전문의, ask for explanation, keep records) still applies.
7. **Law text:** current as of the effective date in each text's first line (의료법 시행 2026-11-12, 의료분쟁조정법 2025-06-21, 소비자기본법 2026-09-11).

## How the owner approves

1. Open `sim/source_list.json` and set `"approved": true` on each page you accept. Leave the others `false`.
2. From `sim/`, run `../.venv/bin/python -m agent.sources`. It needs the `.env` key. It makes one token-count call, which is free and logged in the usage log. It checks every approved text's hash and that the real total is under the limit, then writes `sim/data/agent/sources_check.json`.
3. If a saved text is ever changed or re-saved, its `text_sha256` must be updated and the check run again.
