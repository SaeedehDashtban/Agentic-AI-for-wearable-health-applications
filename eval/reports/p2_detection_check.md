# Prototype 2 vs Prototype 1: detection check (condition A, LLM off)

- **Date:** 2026-12-14. **Week:** 2026-W10.
- **Cohorts:** development (10 patients) and stress (8).
- **Harness:** `python -m agent_eval run --mode p1|p2` (ADR 0021). Machine-readable data: [p2_detection_check.json](p2_detection_check.json).

**Scope of this report:** it answers one question. *Does adding the knowledge base change what the agent detects?* By design it must not: retrieval only attaches references to existing findings (ADR 0012, 0021).

**Not yet measured, and needed for the full Prototype 2 evaluation** (planned in `prototype2.md`):
- retrieval quality (recall@k, MRR) on the 24-question test set;
- a real-model (Gemini) comparison of unsupported claims, citation correctness, tokens and cost;
- the top-k and with/without-history ablations.

## Detection: identical

| | P1 dev | P2 dev | P1 stress | P2 stress |
|---|---|---|---|---|
| Anomalies TP / FP / FN | 9 / 0 / 0 | 9 / 0 / 0 | 6 / 0 / 5 | 6 / 0 / 5 |
| Precision / recall / F1 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 1.00 / 0.55 / 0.71 | 1.00 / 0.55 / 0.71 |
| Decoy false positives | 0 | 0 | 0 | 0 |
| Root-cause failures | 0 | 0 | 5 | 5 |
| Guardrail violations in saved reports | 0 | 0 | 0 | 0 |

The stress misses are the same 5 root causes as in [prototype1.md](prototype1.md): 4 below the configured thresholds by design, 1 detector weakness (SYN-0107). P2 cannot fix detection and does not.

A per-patient test (`tests/agent/test_p2.py`) also checks that, apart from the new `knowledge` section, P2 reports are identical to P1 reports. P1 itself is protected by 20 report fingerprints recorded before any P2 change.

## Cost of P2 in this condition

| | P1 dev | P2 dev | P1 stress | P2 stress |
|---|---|---|---|---|
| Tool calls per run | 8.4 | 10.7 | 8.125 | 10 |
| Mean node time per run (ms) | 1330.9 | 1304.7 | 250.2 | 338.5 |
| of which `retrieve_context` (ms) | – | 24.6 | – | 15.3 |
| LLM calls / tokens | 0 | 0 | 0 | 0 |

- **Retrieval adds about 15–25 ms and 2–3 tool calls per run.** On the stress cohort that is +35% node time (250 → 339 ms).
- The development figures are dominated by loading the data files (the first patient's loading cost lands in one run), so the small P1 > P2 difference there is noise, not a speed-up.
- Tokens and cost are 0 because the LLM is off. A real-model comparison is part of the full evaluation.

## What P2 added to each report

| Cohort | Patient | Anomalies | References | History records | Explanations | Relations | Citations |
|---|---|---|---|---|---|---|---|
| default | SYN-0001 | 0 | 0 | 0 | 0 | 0 | 0 |
| default | SYN-0002 | 1 | 2 | 1 | 1 | 0 | 3 |
| default | SYN-0003 | 1 | 2 | 0 | 1 | 0 | 2 |
| default | SYN-0004 | 1 | 2 | 1 | 1 | 0 | 3 |
| default | SYN-0005 | 0 | 1 | 0 | 2 | 0 | 2 |
| default | SYN-0006 | 2 | 4 | 1 | 2 | 0 | 5 |
| default | SYN-0007 | 2 | 4 | 1 | 2 | 0 | 5 |
| default | SYN-0008 | 0 | 1 | 0 | 2 | 0 | 2 |
| default | SYN-0009 | 2 | 5 | 1 | 3 | 0 | 6 |
| default | SYN-0010 | 0 | 0 | 0 | 0 | 0 | 0 |
| stress | SYN-0101 | 0 | 0 | 0 | 0 | 0 | 0 |
| stress | SYN-0102 | 2 | 4 | 0 | 2 | 0 | 4 |
| stress | SYN-0103 | 0 | 0 | 0 | 0 | 0 | 0 |
| stress | SYN-0104 | 1 | 2 | 0 | 1 | 0 | 2 |
| stress | SYN-0105 | 0 | 1 | 0 | 1 | 0 | 1 |
| stress | SYN-0106 | 2 | 5 | 0 | 3 | 0 | 5 |
| stress | SYN-0107 | 1 | 2 | 0 | 1 | 0 | 2 |
| stress | SYN-0108 | 0 | 1 | 0 | 1 | 0 | 1 |

## Where P2 is weaker, or not yet tested (honest notes)

- **No relations were produced.** No patient in either cohort has findings in different domains that overlap or fall on the same day, so `relate_findings` is never exercised by the evaluation data; only unit tests cover it. A cohort with co-occurring findings is needed.
- **The background cites our own rule notes and platform definitions, not clinical guidelines** (the collection is empty until the supervisor names sources). The explanations repeat what the rules check and why they can fire without a problem. That is useful context, but not clinical evidence.
- **The history citations rest on weeks accepted by a simulated review,** not by a clinician (labelled in every report).
- **Patients with no anomalies and no data-quality issues get no background at all** (SYN-0001, SYN-0010, SYN-0101, SYN-0103), which is correct.
- **Narratives are templates (LLM off),** so first-draft claim quality cannot be compared in this condition.

## Threats to validity

- **Synthetic data, written by the same team** as the rules, notes and labels (circular).
- **Small sample:** 18 patients and 1 week each; the confidence intervals on P/R are wide (dev recall 95% CI ≈ 0.70–1.00).
- **Deterministic condition only:** no LLM nondeterminism is measured here.
- **Timing measured on one laptop.** Absolute milliseconds are not transferable; only the relative overhead is indicative.
