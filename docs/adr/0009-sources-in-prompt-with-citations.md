# The agent answers from approved source pages placed in its prompt, with API citations; no knowledge-base summaries, no RAG

Until now the plan was a knowledge base of 30-50 owner-written summaries searched by a `kb_search` tool (RAG). The owner first proposed that Claude draft the summaries for the owner to review, then asked whether the agent could simply answer from the model's own knowledge, which is easier but leaves no way to show where a claim came from. We decided (2026-11-20) to drop both the summaries and the search: Claude finds about 25-40 public pages on allow-listed sites and saves their text, the owner approves the page list once, and the saved text of every page goes into Claude Haiku 5.5's prompt on every turn with the Messages API **Citations** feature turned on. The API then attaches the exact source passage to each cited sentence, which the UI shows. This keeps "every medical claim has a citation" and "I don't know when the sources don't cover it" testable, removes LLM-written medical summaries entirely (the sources are the original text), and needs no search code. RAG is no longer one of the project's extension techniques.

## Rules
- **Allow-list:** Korean public sources first (professional-society patient pages, MFDS, KDCA health portal). Named foreign public or professional bodies (e.g. NHS, ASPS patient pages) only where Korean sources do not cover a question; each site is approved by the owner once. Never clinic or hospital marketing pages.
- **Coverage:** the five simulator treatments (쌍꺼풀, 코 성형, 안면윤곽, 울쎄라·써마지, 입술 필러), 보톡스, and general pages (consultation rights, checking a clinic's licence, complaints and damage relief). Anything else gets "I don't know" and a handoff suggestion.
- **Size:** all sources together stay under 100K prompt tokens, measured with token counting, because Haiku 5.5's price is five times higher above that ($0.10 → $0.50 per million input tokens; cached 2026-11-03 skill table, re-check on Anthropic's pricing page).
- **Each saved page** records URL, title, date read and license (e.g. the KOGL/공공누리 type). A page whose terms forbid this use is not approved. The saved texts stay local and git-ignored; they are model input only. What the user sees is the agent's own wording plus the short cited passages.
- **Citation check:** before an answer is shown, a second Haiku call reads only the uncited sentences and flags any medical claim. A flagged answer is written again once; if it is flagged again, it is replaced by "I don't know" and a handoff suggestion. Every check is logged for the eval.
- **Notice:** an always-visible line under the chat, "참고용 정보이며 공식 의료 자문이 아닙니다" (reference only, not official medical advice), and the same notice at the top of every consult-notes file. Answers themselves carry citations, not the notice.

## Considered options
- **Claude drafts summaries, the owner reviews every sentence (the first proposal).** Dropped: a summary layer adds review work and an LLM rewrite between the source and the answer, and the Citations feature makes it unnecessary.
- **Model knowledge plus guardrails.** Rejected: no real citations, Haiku's errors can't be spotted from the answer, and "I don't know" would be the model's own guess.
- **Model knowledge plus a fixed list of "더 알아보기" links.** Rejected: links are further reading, not evidence for each sentence.
- **Live web search restricted to the allow-list.** Rejected: unreviewed pages at answer time, a per-search fee, a found page may not support the sentence, and the demo would need the network.

## Consequences
- CLAUDE.md "Medical safety" and "Data rules" change: the knowledge base is approved source pages in their original text, never an LLM-written summary and never the model's own medical knowledge; saved source texts are git-ignored.
- `kb_search`, the reworded-search retry (outline case R02) and the open "kb_search method" question are gone.
- Unverified until built: how well Haiku 5.5 cites Korean text, and the real token size of the chosen pages.
