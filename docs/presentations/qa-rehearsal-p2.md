# Q&A rehearsal: Prototype 2 and evaluation (10 questions)

**Use:** practise each answer aloud in 30–45 seconds. "Evidence" says where to point if asked for proof. "Don't overclaim" is the trap to avoid.

Status of the evidence (2026-12-14):
- the retrieval evaluation and the LLM-off P1-vs-P2 comparison are complete;
- the Gemini P1-vs-P2 comparison is still running, scheduled to finish on 15 Dec. Update Q3 and Q9 after it does.

---

### Q1. "Detection F1 is the same in P1 and P2. So what did Prototype 2 actually improve?"

**Why they ask:** to test whether P2 has a measurable benefit or is just complexity.

**Answer:** "P2 wasn't designed to change detection. Retrieval runs after the rules and can only attach references, so identical F1 is a *safety* result: a test checks it per patient. What P2 adds is traceability. Every flagged item now carries background that says what the rule checks and why it can fire without a real problem, plus the patient's earlier reviewed weeks. Every background sentence cites its source, and the guardrail enforces that. What I haven't measured is whether clinicians find this useful: that needs a user study."

**Evidence:** `eval/reports/p2_detection_check.md` (identical P/R/F1); `prototype2.md` §3 (100% of citations resolve and are relevant); `test_p2.py` (per-patient identity test).

**Don't overclaim:** don't say P2 "improves clinical decisions". It's untested with clinicians.

---

### Q2. "100% citation relevance and recall@5 = 1.0: isn't that too good? Did you grade your own homework?"

**Why they ask:** circularity.

**Answer:** "Partly, yes, and I say so in the report. We wrote the rule notes, the questions and the gold labels. And in the agent, retrieval is filtered by rule id, so relevance is close to guaranteed. Two things limit the circularity. The 31-question test set was written before any run and split into dev and test. And the metric I'd defend is the plumbing: every citation resolves to a passage retrieved in that same run. The real test is clinician-chosen guidelines, which aren't in the corpus yet."

**Evidence:** `eval/kb/retrieval_set.json` (written first); `prototype2.notes.md` "Retrieval" and "Threats to validity".

**Don't overclaim:** these numbers are not evidence of clinical retrieval quality.

---

### Q3. "How do you know the LLM didn't invent guideline content?"

**Why they ask:** hallucination is the core risk of RAG.

**Answer:** "The model can write anything, but the guardrail decides what reaches a clinician:
- every sentence of an explanation must cite a passage retrieved in that run;
- numbers in a cited sentence must appear in that passage;
- elsewhere, guideline-style wording or copied guideline text without a citation is rejected;
- rejected drafts get structured feedback; after three tries a template with extractive, cited sentences replaces them.

During evaluation a test found a real hole: 'fact, citation, then an uncited claim' was treated as one cited sentence. That's fixed, with a regression test.

With Gemini writing the background for five patients, all 22 citations it produced pointed to a passage retrieved in that run and fitted the finding, and no P2 draft needed a retry. The remaining weakness: a paraphrased claim with no guideline wording can slip through outside the explanations."

**Evidence:** `src/agent/report/knowledge.py`; ADR 0021; `test_uncited_sentence_after_a_cited_one_is_caught`; `prototype2.md` §2 (22 Gemini citations, 100% resolved and relevant).

**Don't overclaim:** "detected heuristically", not "prevented". 22 citations in 5 reports, on our own corpus, is not proof for clinical guidelines.

---

### Q4. "Why not let the LLM decide what to retrieve? Isn't that the agentic part?"

**Why they ask:** a design-choice challenge.

**Answer:** "I chose control over flexibility. Queries are built by code from the anomaly's type and rule id. That makes retrieval deterministic and testable. It means an LLM can't be steered by text into fetching something else. And the patient scope never comes from the model: the history tool has no patient argument at all. The agentic behaviour lives in `investigate`, where the LLM chooses signal windows with a bounded tool budget. Letting it search the knowledge base is a deliberate stretch option, not built."

**Evidence:** ADR 0012 (options), ADR 0021 (tools granted to code nodes only).

**Don't overclaim:** this costs flexibility. Unusual questions a rule-based query wouldn't ask aren't retrieved.

---

### Q5. "What happens when retrieval returns something irrelevant, or there is no good answer?"

**Why they ask:** robustness.

**Answer:** "This is an open weakness. The embedding model gives high scores to everything: answerable questions score 0.65 to 0.86, and out-of-scope ones like 'what dose of beta blocker' still score up to 0.64. A cut-off at 0.64 would separate them on our test set, but the margin is one hundredth, so I haven't set one. In the agent, the rule filter means an explanation can only cite its own rule's note. If the knowledge base is missing or stale, P2 still produces the report, says references are unavailable, and logs the technical reason."

**Evidence:** `prototype2.md` §1 (score ranges, threshold analysis); `test_p2_without_knowledge_base_still_reports`.

**Don't overclaim:** don't claim the system "knows when it doesn't know".

---

### Q6. "Can patient A's history ever end up in patient B's report?"

**Why they ask:** privacy, the highest-stakes question.

**Answer:** "Four layers:
1. each patient has a physical collection of their own;
2. the history tool has no patient-id argument, so the patient comes from the run configuration;
3. the retriever always adds a patient filter that callers can't override;
4. every returned record is re-checked, and a foreign record aborts the lookup and is logged.

The test queries every ordered pair of our 10 patients (90 pairs) with the other patient's own record text, the best possible match. I also ran a mutation test: with isolation removed, the tests fail. The honest caveat is that this is enforced in code, not by the database. Row-level security in pgvector is the upgrade path."

**Evidence:** `knowledge-base.md` §6; `test_kb_history.py`; ADR 0020; professor question Q8.

**Don't overclaim:** "tested", not "guaranteed".

---

### Q7. "Your history weeks were 'accepted' by a simulated reviewer. Doesn't that make the history meaningless?"

**Why they ask:** validity of the memory feature.

**Answer:** "It makes the *content* synthetic, not the mechanism. No clinician exists in this project, so I backfilled four earlier weeks per patient by running the agent and accepting them with a reviewer called `simulated-review`. Every history record and every report citation says 'simulated review'. What the mechanism shows is real:
- only accepted weeks are stored, enforced in code and by a database constraint;
- a deliberately rejected week is never stored or retrieved, which the test set checks;
- reviewer comments never reach the LLM.

In deployment, only clinician-accepted weeks would enter history."

**Evidence:** `src/agent/memory.py`; retrieval check H7; the README limitations.

**Don't overclaim:** history recall numbers say nothing about real longitudinal patterns.

---

### Q8. "Stress-cohort recall is 0.55. Why didn't you fix it?"

**Why they ask:** evaluation integrity.

**Answer:** "Four of the five misses are thresholds working as configured: the events sit just below them, like a 25-minute episode against a 30-minute rule, or 1 missed dose against 2. One is a real detector weakness: a noisy 35-minute episode with a 3-minute dip below 130 bpm. I could make recall 1.0 by moving thresholds, but that would be tuning the rules to the test, written by the same person. Thresholds are a clinical decision, so they're open questions for my supervisor. P2 can't fix detection either, by design."

**Evidence:** `eval/reports/prototype1.md` error analysis; `p2_detection_check.md`; PROGRESS open questions.

**Don't overclaim:** don't call the 4 by-design misses "correct". They're unresolved clinical questions.

---

### Q9. "How reliable is your evaluation with a real LLM?"

**Why they ask:** LLM nondeterminism and sample size.

**Answer:** "It's the smallest part of the evaluation, and I'll be specific. Gemini, pinned model, temperature 0.2, on the 5 patients where P2 has something to cite, each in both modes, plus 3 runs per mode on one patient.
- Detection was identical in every run, because rules decide.
- P2 first drafts: 0 of 5 with a guardrail issue; P1: 1 of 5, fixed on the retry. Zero issues reached a saved report.
- All 22 Gemini citations resolved and were relevant.
- Across the repeats, flags never changed and no draft needed a retry. Prompt tokens were stable within about 1%; the model's thinking tokens varied by about 15%; the wording varied.

It took three days: quota stops, a Google overload, and my laptop sleeping mid-request. Every run that fell back to the template for those reasons was discarded and rerun, so all 14 runs are real model narratives. Fourteen runs are enough to show the pipeline works with a real model, not to estimate error rates. And Google can change the model behind the same name."

**Evidence:** `prototype2.md` §2 and §4; `prototype2.notes.md` "Status of this report" and "End to end with Gemini"; ADR 0011 amendment (connection-retry fix).

**Don't overclaim:**
- Don't say P2 writes better drafts: 0 of 5 against 1 of 5 is not a difference.
- Don't quote the 68 s vs 184 s means; they're confounded by free-tier retries on different days.

---

### Q10. "What does P2 cost, and would this scale to a whole clinic?"

**Why they ask:** practicality.

**Answer:** "Without an LLM, P2 adds two to four tool calls and 15 to 25 milliseconds of retrieval per patient-week. With Gemini, P2 prompts are about 28% longer, 12,000 against 9,400 tokens, and output barely changes. At the list prices on Google's pricing page in December 2026, that's roughly four to five cents per patient-week, so about one cent more for P2. Run time was the same under the same conditions, about a minute per week, almost all of it waiting for the model. For a clinic: the weekly batch is easy to parallelise across patients. What has to change is isolation, which should be enforced by the database, a reviewer interface instead of a CLI, and deployment. The architecture maps onto AWS (Bedrock Knowledge Bases, AgentCore Gateway and observability) behind the interfaces we already have."

**Evidence:** `p2_detection_check.md` (LLM-off cost); `prototype2.md` §2 and `prototype2.notes.md` (tokens, price estimate with link and date); `aws-gap-analysis.md`; deck slide 14.

**Don't overclaim:** the dollar figures are estimates from token counts and a dated price list, not a bill. No throughput numbers were measured.

---

## Quick reference: numbers to know by heart

| Number | Where |
|---|---|
| Dev F1 1.00, stress F1 0.71 (recall 0.55), 0 decoy false positives, in both P1 and P2 | `p2_detection_check.md` |
| 4 of the 5 stress misses by design, 1 detector weakness (SYN-0107) | `prototype1.md` |
| Recall@5 1.00, MRR 0.93, recall@1 0.885 (26 answerable questions) | `prototype2.md` §1 |
| Out-of-scope top score 0.64 vs lowest answerable 0.65 (margin 0.01) | `prototype2.md` §1 |
| P2 citations 100% resolve, 100% relevant (43 citations, LLM off) | `prototype2.md` §3 |
| +2 tool calls per run (8.3 → 10.4); retrieval 15–25 ms | `p2_detection_check.md` |
| Isolation: 90 ordered patient pairs + tampering + mutation test | `test_kb_history.py` |
| Gemini, 5 paired patients: first drafts with an issue P1 1/5, P2 0/5; 0 final issues | `prototype2.md` §2 |
| Gemini citations: 22, 100% resolved, 100% relevant; 1 earlier week cited per P2 report | `prototype2.md` §2 |
| Gemini prompt tokens per run: P1 9.4k, P2 12.0k (+28%); thinking ≈ 9k both | `prototype2.notes.md` |
| ≈ $0.04 (P1) / $0.05 (P2) per run at Dec-2026 introductory list prices (estimate) | `prototype2.notes.md` |
| SYN-0009 ×3 per mode: flags identical, 0 draft issues, same-session time P1 74/61 s, P2 70/81 s | `prototype2.md` §4 |
