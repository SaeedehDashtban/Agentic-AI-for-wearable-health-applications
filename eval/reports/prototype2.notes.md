## 5. Interpretation (hand-written, 2026-12-15)

### Status of this report

| Part | Status |
|---|---|
| Retrieval on the test set | ✅ complete (31 questions) |
| End to end, LLM off (condition A), P1 vs P2 + ablations | ✅ complete (6 configurations × 18 patients = 108 runs) |
| End to end with Gemini (condition B), P1 vs P2 | ⏳ **5 of 10 runs** (P1 done; P2 pending). Stopped by the Gemini free-tier daily quota (`429 RESOURCE_EXHAUSTED`) |
| Repeatability with Gemini (SYN-0009, 2 more runs per mode) | ⏳ not started (same reason) |

The scope of the Gemini part was reduced twice because of the quota. It now covers the **5 development patients where P2 has something to add**: findings to explain *and* an earlier week to cite (SYN-0002, -0004, -0006, -0007, -0009). Each is run in both modes, so P1 and P2 are compared on the same patients. SYN-0009 gets 2 more runs per mode for repeatability. That's about 9 more runs, roughly 30 Gemini calls. Patients without findings or history were left out: P2 adds nothing there, so they would cost calls for little information. The cost is a smaller sample, and it excludes "quiet" weeks. The runner now saves every finished run and resumes after a quota stop. To continue on a later day:

```bash
python -m agent_eval compare --part B && python -m agent_eval compare --part repeats
python -m agent_eval compare --render
```

**Until part B is complete, this report contains no real-model P1-vs-P2 comparison.** The P1 Gemini rows in §2 must not be compared against P2 numbers from condition A.

### Retrieval (§1)

- **The right document is found:** recall@5 = 1.00 and MRR = 0.93 over 26 answerable questions; shared-collection recall@1 = 0.90, history recall@1 = 0.83 and recall@3 = 1.00.
- **The only miss at k = 3** (S11, "why does the report lower the confidence of a flag?") is a generic question whose answer is spread over four rule notes: each note mentions confidence in one sentence of a "what the report shows" section.
- **History misses at k = 1 are summaries ranked above the anomaly record of the same week** (e.g. H6). That is arguably correct: the summary also names the finding. Our gold label is strict.
- **The two checks pass:** a week rejected by the (simulated) reviewer is never retrieved, and the isolation question returns only the run's own patient.
- **A score threshold would be fragile.** Answerable first-relevant scores range 0.65–0.86; out-of-scope top hits score 0.47–0.64. A cut-off at the highest dev out-of-scope score (0.641) would keep every answerable question here, but the margin is **0.01**. One more out-of-scope question, or a different model, could flip it. We have **not** set `min_score`. In the agent, the rule-id filter does the job that a threshold would otherwise have to do.

### End to end without an LLM (§3)

- **Detection is identical in every configuration** (dev F1 1.00; stress F1 0.71 with the same 5 misses; 0 decoy false positives). This is by design: retrieval runs after detection and can only attach references.
- **Every P2 citation resolves to a passage retrieved in that run and is relevant** to the finding it explains (100% / 100%, 43 citations over 18 reports). With the LLM off these are template sentences, so 100% shows that the *retrieval and citation plumbing* is correct, not that a model cites well.
- **Cost:** about 2 more tool calls per run (8.3 → 10.4). Wall time is within noise (0.90 → 0.93 s); retrieval itself takes about 15–25 ms.

### Ablations (§3)

- **Top-k:**
  - references per report grow only from 2.1 (k = 2) to 3.0 (k = 3), 3.4 (k = 5) and 3.6 (k = 10);
  - **the rule filter limits each anomaly to its own rule note** (3–4 chunks), so k beyond 3 adds almost nothing;
  - while the clinical-guidelines collection is empty, k mainly matters for relation background, and no relation occurred.
- **Without history:** the 5 history citations on the development cohort disappear and each anomaly saves one tool call; nothing else changes.
- **Recommendation:** keep k = 2–3. Revisit when unfiltered collections (guidelines) are populated.

### Gemini, P1 only, partial (§2)

- *(Figures for all 9 P1 runs finished before the scope was reduced; the tables in §2 show only the 5 in-scope patients.)*
- **Every narrative was a real Gemini narrative:** 9 of 9 runs, no template fallback.
- **2 of 9 first drafts** (SYN-0005, SYN-0006) had one guardrail issue each, 3.9 per 100 sentences. Both were fixed on the second attempt, and **0 issues remain in the saved reports**. This is the M2 external-feedback loop working with a real model.
- **Cost:** about 7,100 prompt and 950 output tokens per run; about 54 s per run, almost all of it waiting for Gemini (free-tier spacing and occasional `429` retries).

### Where P2 is worse, or not (yet) better

1. **Slower and longer prompts.** P2 always does more work: 2–3 tool calls, retrieval, a references block in the prompt. With a real model the prompt will be larger. *Not yet measured with Gemini.*
2. **More text means more chances for a draft to fail the guardrail:** every background sentence must cite, and its numbers must come from the source. We expect a higher first-draft issue rate than P1. *Not yet measured.*
3. **The background explains our own rules, not clinical knowledge.** Until the supervisor chooses guideline sources, P2's citations tell a clinician *why a rule fired and when it can be wrong*. That is useful for trust, but it isn't medical evidence.
4. **No cross-domain relations occurred in either cohort,** so `relate_findings` is untested on evaluation data. A cohort with co-occurring findings is needed.
5. **History rests on simulated reviews.** Patients with history get one more citation, but no clinician ever accepted those weeks.
6. **P2 cannot fix detection.** Stress recall stays 0.55 (4 misses by design, 1 detector weakness, SYN-0107). Grounding is not a substitute for better rules.

### Threats to validity

- **Synthetic, circular data:** the same team wrote the generator, labels, rules, knowledge notes and retrieval questions. The 100% citation relevance and the high recall are partly by construction. Real data and clinician-chosen sources are needed to know more.
- **Small sample:** 18 patients × 1 week; 26 answerable retrieval questions; the Gemini comparison covers only 5 patients with findings and history (not the quiet weeks). The confidence intervals are wide (e.g. dev recall 95% CI ≈ 0.70–1.00).
- **LLM nondeterminism:** the Gemini rows are single runs at temperature 0.2. The repeats that would estimate variance are still to run. Model updates on Google's side can change results over time.
- **Free-tier artefacts:** latency includes rate-limit waits, and quota stops are not part of the system's behaviour. The runner excludes quota-stopped runs instead of counting them as fallbacks.
- **One embedding model, one corpus version:** results are for `bge-small-en-v1.5` (quantized ONNX) and the seed corpus at the locked versions in `meta.corpus_versions`. A different model or the future guideline corpus may behave differently.
- **Timing on one laptop:** only relative differences are meaningful.
