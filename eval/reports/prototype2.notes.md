## 5. Interpretation (hand-written, 2026-12-15; Gemini part 2026-12-16)

### Status of this report

| Part | Status |
|---|---|
| Retrieval on the test set | ✅ complete (31 questions) |
| End to end, LLM off (condition A), P1 vs P2 + ablations | ✅ complete (6 configurations × 18 patients = 108 runs) |
| End to end with Gemini (condition B), P1 vs P2 | ✅ complete: 10 of 10 runs, **all real Gemini narratives** (no template fallback in the tables) |
| Repeatability with Gemini (SYN-0009, 2 more runs per mode) | ✅ complete: 4 of 4 runs, all real Gemini narratives |

**Scope.** The Gemini part covers the **5 development patients where P2 has something to add**: findings to explain *and* an earlier week to cite (SYN-0002, -0004, -0006, -0007, -0009). Each is run in both modes, so P1 and P2 are compared on the same patients; SYN-0009 has 2 more runs per mode. Quiet weeks were left out to save free-tier calls, so the sample is small and excludes them.

**How the Gemini part was run (2026-12-14 to 12-16).** The model and settings were the same throughout (`gemini-3.6-flash`, temperature 0.2, no model fallback):
1. **12-14:** the free-tier daily quota (`429 RESOURCE_EXHAUSTED`) stopped the first attempt after about 12 runs. The scope was reduced and the runner made resumable.
2. **12-15:** 3 P2 runs fell back to the template after repeated `503` (Gemini overloaded). They were **discarded and rerun**, not counted.
3. **12-16:** the rerun fell back again 5 times. The cause was the laptop sleeping mid-request (wall clock 54–273 min against 1–3 min measured), which dropped the connection (`RemoteProtocolError`), and the wrapper did not retry connection errors. This led to a **fix** (`src/agent/llm.py` now retries dropped connections; ADR 0011 amendment). Those runs were discarded too, and later runs were kept awake with `caffeinate`. The free-tier quota then ran out again.
4. **12-16 evening:** the last 5 runs (P2 SYN-0006 and the 4 repeats) ran on the **paid tier**: same model and settings, higher rate limits. All other runs used the free tier.

Every row in §2 and §4 is a real Gemini run. Detection, text quality, citations and tokens are comparable across days and tiers; **wall time is not** (see below).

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

### End to end with Gemini (§2, §4)

Per-run figures from `prototype2_runs/B.json` and `repeats.json`; thinking tokens from each run's `trace/llm_calls.jsonl`.

| 5 paired patients, 1 run each | P1 | P2 |
|---|---|---|
| Anomaly P / R / F1, decoy false positives | 1 / 1 / 1, 0 | 1 / 1 / 1, 0 |
| First drafts with a guardrail issue | 1 of 5 (SYN-0006; 1 issue in 36 sentences, fixed on the 2nd attempt) | 0 of 5 (0 in 57 sentences) |
| Issues in saved reports | 0 | 0 |
| Citations (resolved / relevant) | – | 22 (100% / 100%), 3.4 references and 1 earlier week per report |
| Prompt tokens per run (mean) | 9,398 | 12,026 (+28%) |
| Output tokens per run, excluding thinking | 1,351 | 1,485 (+10%) |
| Thinking tokens per run (billed as output) | ≈ 9,150 | ≈ 8,830 |
| LLM calls per run | 3.8 | 4.2 |

- **Detection is identical,** as with the LLM off: the model never decides a flag.
- **Draft quality.** We expected P2 to fail the guardrail more often: more text, every background sentence must cite, and its numbers must come from the source. It didn't. 0 of 7 P2 drafts had an issue (5 paired + 2 repeats), against 1 of 7 for P1. With 7 drafts each, **this is no evidence that P2 writes better**, only that the stricter P2 rules did not cause extra retries. Over all 11 P1 Gemini drafts (9 part-B runs, including 4 patients outside the paired set, plus 2 repeats), 2 needed one retry (SYN-0005, SYN-0006).
- **Citations with a real model.** With the LLM off, 100% citation correctness only showed that the plumbing works. Here **Gemini wrote the background**, and every one of its 22 citations still points to a passage retrieved in that run and is relevant to the finding it explains. Each report also cites the patient's earlier week. This is the strongest evidence that the citation rules hold with a real model, but it is 5 reports, on our own corpus.
- **Cost.** P2 prompts are about 28% longer (the references block); output grows about 10%. Thinking tokens, which dominate billed output, don't differ meaningfully. At the [Gemini pricing page](https://ai.google.dev/gemini-api/docs/pricing) rates seen on 2026-12-16 ($0.75 / $3.75 per 1M input / output tokens, introductory, until 2026-12-31), a run costs roughly **$0.04 (P1) to $0.05 (P2)**; at the standard $1.50 / $7.50, about $0.08–0.10. These are estimates from token counts, not billed amounts.
- **Latency: the §2 means are not comparable.** P1's 5 runs ran on one free-tier day (55–82 s). P2's runs spread over three days with heavy `429`/`503` retries (SYN-0002 took 425 s), plus one paid-tier run. "LLM ms" includes retry back-off and the 6 s call spacing, so it is confounded the same way. The like-for-like comparison is the SYN-0009 repeats, run back to back on the paid tier: **P1 74 / 61 s, P2 70 / 81 s**, so no measurable difference within run-to-run noise. Without an LLM, retrieval adds about 15–25 ms (§3). The chart `figures/p2_cost_b.svg` therefore shows prompt tokens over the 5 patients but wall time only from the same-session repeats (P1 67 s, P2 75 s, mean of 2 each). With 2 runs per mode and a spread of 61–81 s, that 8 s gap is within run-to-run noise.

### Repeatability on SYN-0009 (§4)

3 runs per mode (the part-B run plus 2 repeats):
- **Flags:** identical in all 6 runs (rule-based).
- **Draft issues:** 0 in all 6 first drafts.
- **Prompt tokens:** very stable, P1 8,670–8,840 and P2 13,615–13,659 (the prompt is built from the same data).
- **Output and length:** output tokens 1,375–1,575 (P1) and 1,715–1,818 (P2); narrative length 9–10 sentences (P1) and 15–16 (P2).
- **Thinking tokens** vary most: 8,564–11,215 (P1) and 8,595–10,326 (P2), about ±15%. Cost per run therefore varies by roughly that much.
- **Wording differs between runs** (temperature 0.2). The guardrail checks every version against the same evidence, so the variation is in phrasing, not in facts that reach the clinician. Three runs give a range, not a variance estimate.

### Where P2 is worse, or not (yet) better

1. **Longer prompts and more work.** P2 always does more: about 2–4 more tool calls, retrieval, and a references block that makes Gemini prompts about 28% longer. Run time with Gemini showed no measurable difference in the like-for-like repeats. The cost difference is about a cent per run.
2. **More text that must pass the guardrail.** P2 reports are longer (15–16 against 9–10 sentences on SYN-0009), and every background sentence must cite. In 7 Gemini drafts this caused no extra retries, but the sample is too small to rule out a higher failure rate on other patients.
3. **The background explains our own rules, not clinical knowledge.** Until the supervisor chooses guideline sources, P2's citations tell a clinician *why a rule fired and when it can be wrong*. That is useful for trust, but it isn't medical evidence.
4. **No cross-domain relations occurred in either cohort,** so `relate_findings` is untested on evaluation data. A cohort with co-occurring findings is needed.
5. **History rests on simulated reviews.** Patients with history get one more citation, but no clinician ever accepted those weeks.
6. **P2 cannot fix detection.** Stress recall stays 0.55 (4 misses by design, 1 detector weakness, SYN-0107). Grounding is not a substitute for better rules.

### Threats to validity

- **Synthetic, circular data:** the same team wrote the generator, labels, rules, knowledge notes and retrieval questions. The 100% citation relevance and the high recall are partly by construction. Real data and clinician-chosen sources are needed to know more.
- **Small sample:** 18 patients × 1 week; 26 answerable retrieval questions; the Gemini comparison covers only 5 patients with findings and history (not the quiet weeks) and 14 runs in total. The confidence intervals are wide (e.g. dev recall 95% CI ≈ 0.70–1.00).
- **LLM nondeterminism:** the part-B rows are single runs at temperature 0.2. Repeats exist for one patient only (3 per mode). Model updates on Google's side can change results over time, even under the same model name.
- **Free-tier artefacts and mixed tiers:** latency includes rate-limit waits and retries, and the runs span three days and two tiers. Quota stops and fallbacks caused by overload or a sleeping laptop were discarded and rerun, not counted. So the tables show the system with a working model, not its availability on the free tier.
- **One embedding model, one corpus version:** results are for `bge-small-en-v1.5` (quantized ONNX) and the seed corpus at the locked versions in `meta.corpus_versions`. A different model or the future guideline corpus may behave differently.
- **Timing on one laptop:** only relative differences are meaningful.
