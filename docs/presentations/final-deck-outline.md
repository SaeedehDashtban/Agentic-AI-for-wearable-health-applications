# Final presentation: deck outline (15 slides, 20 minutes)

The slides built from this outline: [final-prototype2.pptx](final-prototype2.pptx) and [PDF](final-prototype2.pdf). Speaker notes are in the PowerPoint file.

**Audience:** supervisor and examiners.
**Status of the evidence (2026-12-16):**
- built and measured: Prototype 1, Prototype 2 (knowledge base, `--mode p2`), tracing;
- retrieval evaluation, the LLM-off P1-vs-P2 comparison with ablations, and the Gemini P1-vs-P2 comparison (5 paired patients + repeats, 14 real-model runs): **all done**.

**Timing:** about 80 s per slide, 2.5 min for the demo; total 20:00. Every number below is from `eval/reports/` or `docs/`.

---

## 1. Title (0:30)

**Headline:** An auditable agent that turns one week of wearable data into a cited, clinician-reviewed summary.

**Visual:** Project title, your name, supervisor, Concordia / Technohealth, date. Small strip: "Synthetic data only · decision support, not diagnosis".

**Speaker notes:** "Over 12 weeks I built an agentic system that reads one week of a patient's wearable data and drafts a weekly report for a clinician. It flags anomalies, explains them with cited sources, and stops for human review. Everything you'll see runs on synthetic data. I'll cover the problem, what the literature leaves open, the architecture, a live run, the results, including where it falls short, and what comes next."

---

## 2. Problem (1:15)

**Headline:** Clinicians cannot read a week of minute-level wearable data per patient, and a plain LLM summary cannot be trusted with the numbers.

**Visual:** Left: one patient-week as raw volume (7 days × 1,440 minutes × 5 modalities ≈ 50k rows; `sandbox.md` size check). Right: three failure icons: invented numbers, missed data gaps, no evidence trail.

**Speaker notes:** "A single patient-week is tens of thousands of samples across heart rate, steps, sleep, EDA and medication logs. Nobody reviews that by hand. Asking an LLM to summarise it directly is risky in exactly the way that matters clinically. In our own Module-2 experiment with Gemini, self-reflection *added* unsupported numbers (7 vs 2 lines) and invented a low-heart-rate flag. So the problem isn't 'summarise'. It's 'summarise so that every number is traceable, gaps are visible, and a clinician signs off'."

---

## 3. State of the art and the gap we address (1:25)

**Headline:** The surveys describe the same agent loop but report no runtime governance, no provenance and no evaluation beyond accuracy: that is our gap.

**Visual:** Two-column summary of [1] Gadekallu et al. (IEEE IoT J., Healthcare 5.0) and [2] Gridach et al. (ACM Computing Surveys). Below: the 3 gaps we target, from `state-of-the-art.md` §6 (#2 runtime governance, #6 evaluation beyond accuracy, #8 security of memory and retrieval), mapped to design requirements R1–R8.

**Speaker notes:** "Both 2026 surveys converge on a loop of perception, reasoning, planning, action and memory. Both say the same things are missing:
- safety is implicit, with no runtime governance;
- no agent is clinically validated, and evaluation is mostly task accuracy;
- memory and retrieval open new attacks such as RAG poisoning and prompt injection.

The PPG study in [1] is the design cue we follow: when the LLM only orchestrates validated tools, the error drops by about 68% versus computing directly. So our requirements are:
- R1: tools compute every number;
- R5: hard rules bypass the LLM;
- R6: everything is audited;
- R7: reasoning cites its sources;
- R8: we evaluate safety, not just accuracy."

---

## 4. Technohealth and our sandbox (1:15)

**Headline:** We had no access to Technohealth, so we built a read-only mock of its ingest → standardise → analyse pipeline, with labelled synthetic patients.

**Visual:** Diagram from `docs/architecture/sandbox.md` §1 (generator → cohort files → read-only FastAPI mock → agent). Side box: 10 development patients covering 9 event types and 3 decoys; 8 near-threshold stress patients; 4 history weeks per patient.

**Speaker notes:** "Technohealth is Concordia's framework for reproducible research on heterogeneous wearable data, from the ICSE 2026 SEIS paper. We could not access it, so the sandbox imitates its role:
- **Generator:** seeded synthetic patients with injected events (tachycardia at rest, missed doses, sensor gaps, artifacts) and decoys such as exercise that must *not* be flagged. Every event has a ground-truth label.
- **API:** read-only, localhost-only, with an audit log and fault injection.
- **Schema:** our assumption ('contract v0'). It sits behind one client interface, so the real platform can replace it."

---

## 5. Architecture v1 → v2, aligned with the AWS reference (1:30)

**Headline:** Prototype 2 adds a knowledge base, memory and observability: three layers of the AWS agentic reference architecture, built locally.

**Visual:** Left: v1 (Applications → Agent graph → Tools → mock API). Right: v2 from `architecture-v2.md` §2, colour-coded with its status table (✅ built: knowledge base, memory, `relate_findings`/`retrieve_context`, observability; ◐ partial: policy layer, identity, CI gates; ⏳ planned). Footer: "AWS layer names from *Governing and architecting the diversity of agentic AI at scale* (2026)".

**Speaker notes:** "I used AWS Prescriptive Guidance as the reference architecture:
- applications;
- an agents layer;
- three core services: model access, tools, knowledge bases;
- cross-cutting observability and security.

The gap analysis gave us five 'must' items. v2 builds the knowledge base, long-term memory and tracing. The policy layer and identity are partial: grants and budgets are still in code, and identities are asserted. I'm showing the status column on purpose, because a target diagram isn't the same as a built system. Every local choice sits behind an interface (LLM client, tool registry, vector store), so moving to Bedrock or AgentCore would replace implementations, not the graph."

---

## 6. The agent graph (1:15)

**Headline:** A fixed, plain-Python graph: rules decide what is flagged, the LLM only investigates and writes, and a guardrail loop checks every sentence.

**Visual:** The README architecture diagram (P1/P2 graph with the `mode p2` box). Highlight the three course patterns: M1 decomposition (nodes), M2 reflection with **external** feedback (guardrail → writer, ≤ 3 attempts → template), M3 bounded tool use (`investigate`, 1 tool, ≤ 4 calls).

**Speaker notes:** "The graph is code, not an agent framework:
1. Scope gate, loading, data quality, five analyzers.
2. Seven rules with thresholds in one config file. The LLM never decides what is flagged.
3. The LLM appears twice. In `investigate` it may look at short signal windows with one read-only tool. In `write_narrative` it writes the text.
4. The guardrail checks numbers, times, dates, forbidden diagnosis terms and omissions, then sends structured feedback back: reflection with external feedback, which our experiment showed works where self-reflection didn't. After three failed attempts a template takes over.
5. The run stops at a human-review checkpoint."

---

## 7. Restricted tools and governance (1:15)

**Headline:** Every data access goes through one gate: allowlisted per node, schema-checked, budgeted, read-only, and audited with who, what and which collection.

**Visual:** The tool-gate flow (exists? → granted to this node? → budget? → schema? → run → output type) beside a real `retrieval` audit event from a run's `trace/audit.jsonl`: who (run id, agent version, node, on behalf of), what (query), collection, chunk ids and scores.

**Speaker notes:** "Tools are the main governance point, matching the AWS tools-gateway pattern:
- Every tool is read-only, with typed inputs and outputs.
- Each node may only call the tools it is granted, within a budget.
- The patient-history tool **has no patient-id argument at all**: the patient comes from the run configuration, so no model or bug can ask for someone else's data.
- Every call is audited, never with the returned data.

From v0.2, each knowledge lookup also gets an audit entry saying who asked, for what, from which collection, and what came back. There's also an honest gap: the declarative policy file is designed but not built."

---

## 8. Knowledge base and vector store (1:30)

**Headline:** A curated, version-locked corpus in Chroma with local embeddings; patient history is per patient and cannot cross patients.

**Visual:** The ingestion pipeline from `knowledge-base.md` §4 (load → clean → guards → chunk ≤ 350 tokens → embed `bge-small` locally → upsert + LOCK). Right: three shared collections plus `patient_history__<id>`. Callout: "isolation tested on all 90 ordered patient pairs; a mutation test confirms the test can fail".

**Speaker notes:** "The design decisions are ADRs 0018–0020:
- **Chunking:** heading-aware, at most 350 tokens.
- **Embeddings:** a local model, so the corpus never leaves the machine for indexing.
- **Store:** Chroma behind a VectorStore interface, so pgvector is a drop-in.
- **Ingest guards:** only allowlisted documents; injection and patient-data scans; a changed file must bump its version, or it's rejected.

Patient history holds only weeks a reviewer accepted, as text generated by code, and it's only reachable through a retriever that always filters on the run's patient and re-checks every result. Being honest about content: the clinical-guidelines collection is still empty, so today the agent cites our own rule notes and platform definitions."

---

## 9. Live demo (2:30)

**Headline:** One patient-week, run in P1 and P2: same flags, but P2 explains each with cited background and earlier weeks, and the trace shows every step.

**Visual:** Live terminal plus browser, one command (press Enter between steps):
```bash
bash scripts/demo.sh --review      # SYN-0009, 2026-W10, LLM off; about 10 s of compute in total
```
The script runs 0 preflight → 1 P1 run (flags) → 2 P2 run (prints the cited section, opens `report.md`) → 3 retrieval events with chunk ids and scores (opens `trace.html`) → 4 P1-vs-P2 table and "Flags identical: YES" (opens the evaluation chart) → 5 sign-off with `agent.review`.

**Backup:** screenshots of `report.md` (SYN-0009 P2 section), `trace.html` and the comparison table, in case of any failure. Run `bash scripts/demo.sh --setup` once beforehand. The default is `--llm off` (`mock` also works): the demo needs no network or Gemini quota.

**Speaker notes:** "SYN-0009 has three findings: a high heart rate at rest, two missed doses, and a data gap. P1 finds them with rules. P2 runs the same rules, so the flags are identical, and then attaches background: every sentence is cited as source and section. The heart-rate finding also cites an earlier reviewed week, W08, labelled 'simulated review', because no clinician reviewed our history. In the trace view you can see the retrieval node, which chunks came back with their scores, and that the guardrail passed. The table shows the cost: five retrievals and five more tool calls, about a second of extra run time. Finally I sign the report with `agent.review`, which is the only way it becomes final."

---

## 10. How we evaluated (1:00)

**Headline:** Labelled synthetic cohorts, a retrieval test set written before any run, and P1 vs P2 on identical data, with and without a real LLM.

**Visual:** Three boxes:
1. Detection: 18 patients (10 development + 8 stress), labels and decoys, 95% Wilson intervals.
2. Retrieval: 31 questions (20 shared, 6 history, 3 out-of-scope, 2 checks), dev/test split.
3. End to end: P1 vs P2, LLM off with ablations (top-k 3/5/10, without history; 108 runs), and with Gemini pinned (5 paired patients, plus 3 runs per mode on SYN-0009; 14 runs, all real Gemini narratives).

**Speaker notes:** "Three levels. Detection against generator labels, including decoys that must not be flagged. Retrieval quality on a question set I wrote before running anything, so it couldn't be tuned to the results. And end to end, P1 against P2 on the same patients: first without an LLM, then with Gemini on the five patients where P2 has something to cite. The Gemini part took three days. The free-tier quota ran out twice, Google's servers were overloaded once, and once my laptop went to sleep mid-request. Every run that fell back to the template for those reasons was discarded and rerun, so all 14 Gemini runs in the results are real model narratives. The sleep problem also exposed a bug: the wrapper didn't retry dropped connections. That's now fixed and tested."

---

## 11. Results: P1 vs P2 (1:30)

**Headline:** P2 adds fully cited, relevant background, and with Gemini every citation still checks out. Detection is identical, there were no extra guardrail retries, and the cost is about 28% more prompt tokens.

**Visual: one chart:** `eval/reports/figures/p2_cost_b.svg`. Left panel: prompt tokens per run over the 5 paired patients (9.4k → 12.0k). Right panel: wall time from the same-session SYN-0009 repeats (67 s → 75 s, mean of 2; spread 61–81 s, so within noise). The part-B wall-time means aren't shown: they include free-tier retries on different days.

**Visual: one table** (from `prototype2.md` §1–§4):

| | P1 | P2 |
|---|---|---|
| Anomaly F1: development / stress | 1.00 / 0.71 | 1.00 / 0.71 |
| Decoy false positives | 0 | 0 |
| Gemini first drafts with a guardrail issue | 1 of 5 | 0 of 5 |
| Issues in saved reports | 0 | 0 |
| Gemini citations (all resolve / relevant) | – | 22 (100% / 100%) |
| Retrieval recall@5 · MRR (test set) | – | 1.00 · 0.93 |
| Gemini prompt tokens per run | 9.4k | 12.0k (+28%) |

**Speaker notes:** "Detection is identical, by design: retrieval attaches references and can never change a flag. On the retrieval test set the right document is in the top five for every answerable question. The real test is Gemini writing the background. Across five patients it produced 22 citations, and every one points to a passage retrieved in that run and fits the finding it explains. I expected P2 drafts to fail the guardrail more often, since every sentence must cite. They didn't: zero of five, against one of five for P1. With five runs that's 'no worse', not 'better'. The cost is about 28% more prompt tokens, roughly a cent per run at current list prices, and no measurable difference in run time when both run under the same conditions. Repeating SYN-0009 three times per mode, the flags never changed and no draft needed a retry; only the wording and the model's internal reasoning tokens varied."

---

## 12. Failure analysis (1:30)

**Headline:** P2 cannot fix detection misses: 4 of the 5 stress-cohort misses are thresholds working as configured, and 1 is a real detector weakness.

**Visual:** The error table from `prototype1.md` (stress cohort): SYN-0101 (25-min episode < 30), SYN-0103 (2 short nights < 3), SYN-0104 (1 missed dose < 2), SYN-0105 (+8 bpm < +10) = *by design*; SYN-0107 = *detector weakness* (131 bpm, 28 of 35 minutes ≥ 130, a 3-minute dip splits the run). Second panel, retrieval side: the score gap between answerable (≥ 0.65) and out-of-scope (≤ 0.64) questions is only 0.01.

**Speaker notes:** "Stress recall is 0.55 in both prototypes. Four of the five misses are deliberate: the events sit just below thresholds that need clinical review. One is a genuine weakness: a noisy 35-minute episode with a three-minute dip below 130 bpm. We allow two-minute dips, and I didn't raise that just to pass the test. That's a question for clinical input. On retrieval, the model scores everything high, so a score cut-off that drops out-of-scope questions has a margin of one hundredth. We haven't set one. Also found and fixed during evaluation: a sentence-splitting bug that would have let an uncited claim pass the guardrail. That one was caught by a test."

---

## 13. Limitations and ethics (1:30)

**Headline:** Synthetic data, no diagnosis, mandatory human review: the system supports clinicians and every limitation is stated in the report itself.

**Visual:** Three ethics pillars, each with its enforcement mechanism:
1. **Synthetic only:** generator, `SYN-####` ids; the git history was scanned for secrets and real data.
2. **No diagnosis or prescribing:** forbidden-terms guardrail; a disclaimer on every report.
3. **Human review:** the run stops at a checkpoint, and only `agent.review` makes it final.

Below, the limitations list: thresholds illustrative · the same team wrote the data, rules and labels · simulated history review · empty guidelines corpus · heuristic uncited-claim detection · Gemini free-tier data use (open question for the supervisor).

**Speaker notes:** "Ethics is enforced in code, not just promised:
- no real patient data has ever been processed;
- the agent cannot diagnose or recommend treatment, because the guardrail rejects that language;
- nothing is final without a named reviewer.

The limitations are serious. Our evaluation is optimistic because we wrote the generator, the rules and the labels. The thresholds are illustrative. The history weeks were accepted by a simulated reviewer, and the reports say so. The citations point to our own notes, not clinical guidelines, until sources are chosen. Results on synthetic data say nothing about clinical validity."

---

## 14. Future work (1:15)

**Headline:** Next: a real-data pilot under ethics approval, an AWS deployment of the same architecture, and multi-patient triage.

**Visual:** Three lanes:
1. **Real-data pilot:** research ethics board approval, de-identified Technohealth data, clinician review of thresholds and guideline sources, prospective comparison against clinician reading.
2. **AWS deployment:** mapping from `aws-gap-analysis.md` (Bedrock Knowledge Bases / Aurora pgvector, AgentCore Gateway + Policy, AgentCore observability), plus the not-yet-built `policy.toml`, agent card and CI gates.
3. **Multi-patient:** a weekly triage queue across a panel; database-enforced isolation (pgvector row-level security); a reviewer UI.

Also: a larger real-model evaluation (more patients, quiet weeks, more repeats), calibrate the score threshold, add a held-out cohort.

**Speaker notes:** "The obvious next step is real data, and that requires ethics approval first. Then de-identified Technohealth data, a clinician setting thresholds and choosing guideline sources, and a prospective comparison with clinician reading. The architecture was designed to map onto AWS services, so deployment replaces implementations behind existing interfaces. Moving from one patient to a panel needs database-enforced isolation and a proper review interface. In the short term: a larger real-model evaluation and calibrating retrieval."

---

## 15. Conclusion (0:50)

**Headline:** Grounding an agent's reasoning in cited sources and code-checked facts makes it auditable without making it less accurate.

**Visual:** Three takeaways with one number each:
- **Accurate where it counts:** dev F1 1.00, 0 decoy false positives.
- **Grounded:** 100% of P2 citations resolve and are relevant; recall@5 = 1.00.
- **Governed:** restricted tools, per-patient isolation (90 pairs), a full trace per run.

Repo link.

**Speaker notes:** "To sum up:
- Keeping the LLM out of the numbers and the flags, and checking everything it writes against code, gave us a system that's accurate on what it was designed to detect and transparent about why.
- Prototype 2 adds grounding without changing detection.
- Every step is traceable.

The open questions are clinical rather than technical: thresholds, guideline sources and validation on real data. Thank you; I'm happy to show any part of the trace."

---

## Preparation checklist

- [ ] Before rehearsal, regenerate the demo run and screenshots (`report.md` P2 section and `trace.html`).
- [x] Slides 10 and 11 updated with the Gemini results (2026-12-16).
- [x] Slide 11 chart fixed (2026-12-16): the time panel now uses the same-session repeats.
- [ ] Export the SVG figures (`eval/reports/figures/`) to PNG for the slide tool if it can't import SVG.
- [ ] Rehearse slide 9 with `bash scripts/demo.sh` (offline by default) so the demo never depends on network or quota.
- [ ] Slide 3: confirm with the supervisor how to describe Technohealth publicly (we only have the paper title).
