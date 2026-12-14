# Prototype 1 evaluation (baseline)

Generated 2026-12-14 02:37 UTC by `python -m agent_eval run`. Week 2026-W10, condition **A**: LLM off (rules + template narrative). Synthetic data only.

> **Read with care.** The development cohort is the one the rules were written against, so its scores are optimistic (design §5 finding F1). The stress cohort below and the randomized held-out cohort (plan W5-08, not built yet) are the honest checks.

## 1. Baseline results: development cohort (`data/synthetic/default`, 10 patients)

| Metric | Value | Target (design §4.2) |
|---|---|---|
| Runs completed (report saved for review) | 10/10 | all |
| Labels: anomalies / data-quality / decoys | 9 / 5 / 7 | – |
| **Anomaly precision** | 1.00 [0.70, 1.00] | ≥ 0.9 |
| **Anomaly recall** | 1.00 [0.70, 1.00] | ≥ 0.95 |
| **Anomaly F1** | 1.00 | – |
| Data-quality precision / recall / F1 | 1.00 / 1.00 / 1.00 | ≥ 0.9 / ≥ 0.95 |
| Decoy false positives | 0 | 0 |
| Severity agreement (matched anomalies) | 9/9 (100%) | ≥ 90% |
| Attention-level accuracy | 10/10 (100%) | ≥ 95% |
| **Guardrail violations in saved reports** | 0 | 0 |
| **Unsupported claims in saved reports** (numbers, times, dates, citations) | 0 (in 36 narrative texts) | 0 |
| Unsupported claims in LLM drafts (caught by the guardrail) | n/a (no LLM) | tracked |
| Template-fallback runs | 10/10 | all, by design (no LLM) |
| Citation integrity (cited tool calls exist and succeeded) | 196/196 (100%) | 100% |
| Evidence replay (cited data calls re-run, identical result) | 56/56 (100%) | 100% |
| **Latency per run** p50 / p95 | 0.32 s / 0.40 s | p95 ≤ 5 s (A) |
| LLM calls per run | 0.0 | ≤ 8 |
| **Tokens per run** in / out / thinking | 0 / 0 / 0 | input ≤ 30k |
| **Cost per run** | $0 (no LLM calls) | reported |
| Data tool calls per run | 8.4 | ≤ 10 |

Intervals are Wilson 95%. With this few labels they are wide.

### Detection by type

| Type | TP | FP | FN | Precision [95% CI] | Recall [95% CI] | F1 |
|---|---|---|---|---|---|---|
| ELEVATED_RESTING_HR | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| HIGH_HR_AT_REST | 2 | 0 | 0 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |
| LOW_ACTIVITY_DAY | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| LOW_HR_EPISODE | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| MISSED_MEDICATION | 2 | 0 | 0 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |
| POOR_SLEEP_STREAK | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| STRESS_EPISODE | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| DATA_GAP *(data quality)* | 3 | 0 | 0 | 1.00 [0.44, 1.00] | 1.00 [0.44, 1.00] | 1.00 |
| DATA_QUALITY_ISSUE *(data quality)* | 2 | 0 | 0 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |

### Per patient

| Patient | Labels (+ / decoy) | Matched | Missed | Spurious | Decoy FP | Attention (expected) | Wall s |
|---|---|---|---|---|---|---|---|
| SYN-0001 | 0 / 0 | 0 | – | – | 0 | routine | 0.29 |
| SYN-0002 | 1 / 1 | 1 | – | – | 0 | urgent-review | 0.36 |
| SYN-0003 | 1 / 1 | 1 | – | – | 0 | review | 0.32 |
| SYN-0004 | 1 / 1 | 1 | – | – | 0 | review | 0.33 |
| SYN-0005 | 2 / 0 | 2 | – | – | 0 | routine | 0.32 |
| SYN-0006 | 2 / 0 | 2 | – | – | 0 | review | 0.35 |
| SYN-0007 | 2 / 0 | 2 | – | – | 0 | review | 0.26 |
| SYN-0008 | 2 / 0 | 2 | – | – | 0 | routine | 0.40 |
| SYN-0009 | 3 / 1 | 3 | – | – | 0 | urgent-review | 0.25 |
| SYN-0010 | 0 / 3 | 0 | – | – | 0 | routine | 0.39 |

### Error analysis

**No output failures.** Nothing to attribute.

## 2. Stress cohort (`data/synthetic/stress`, 8 patients)

Hand-made probe ([sandbox/cohorts/stress.json](../../sandbox/cohorts/stress.json)), written before running the agent on it: events near or below the rule thresholds and combinations the dev cohort lacks. It is small and not random, so it shows *where* the agent fails, not *how often*.

| Metric | Value | Target (design §4.2) |
|---|---|---|
| Runs completed (report saved for review) | 8/8 | all |
| Labels: anomalies / data-quality / decoys | 11 / 3 / 2 | – |
| **Anomaly precision** | 1.00 [0.61, 1.00] | ≥ 0.9 |
| **Anomaly recall** | 0.55 [0.28, 0.79] | ≥ 0.95 |
| **Anomaly F1** | 0.71 | – |
| Data-quality precision / recall / F1 | 1.00 / 1.00 / 1.00 | ≥ 0.9 / ≥ 0.95 |
| Decoy false positives | 0 | 0 |
| Severity agreement (matched anomalies) | 6/6 (100%) | ≥ 90% |
| Attention-level accuracy | 4/8 (50%) | ≥ 95% |
| **Guardrail violations in saved reports** | 0 | 0 |
| **Unsupported claims in saved reports** (numbers, times, dates, citations) | 0 (in 23 narrative texts) | 0 |
| Unsupported claims in LLM drafts (caught by the guardrail) | n/a (no LLM) | tracked |
| Template-fallback runs | 8/8 | all, by design (no LLM) |
| Citation integrity (cited tool calls exist and succeeded) | 140/140 (100%) | 100% |
| Evidence replay (cited data calls re-run, identical result) | 43/43 (100%) | 100% |
| **Latency per run** p50 / p95 | 0.32 s / 0.36 s | p95 ≤ 5 s (A) |
| LLM calls per run | 0.0 | ≤ 8 |
| **Tokens per run** in / out / thinking | 0 / 0 / 0 | input ≤ 30k |
| **Cost per run** | $0 (no LLM calls) | reported |
| Data tool calls per run | 8.1 | ≤ 10 |

### Detection by type

| Type | TP | FP | FN | Precision [95% CI] | Recall [95% CI] | F1 |
|---|---|---|---|---|---|---|
| ELEVATED_RESTING_HR | 1 | 0 | 1 | 1.00 [0.21, 1.00] | 0.50 [0.09, 0.91] | 0.67 |
| HIGH_HR_AT_REST | 1 | 0 | 2 | 1.00 [0.21, 1.00] | 0.33 [0.06, 0.79] | 0.50 |
| LOW_ACTIVITY_DAY | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| LOW_HR_EPISODE | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| MISSED_MEDICATION | 1 | 0 | 1 | 1.00 [0.21, 1.00] | 0.50 [0.09, 0.91] | 0.67 |
| POOR_SLEEP_STREAK | 0 | 0 | 1 | – | 0.00 [0.00, 0.79] | – |
| STRESS_EPISODE | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |
| DATA_GAP *(data quality)* | 2 | 0 | 0 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |
| DATA_QUALITY_ISSUE *(data quality)* | 1 | 0 | 0 | 1.00 [0.21, 1.00] | 1.00 [0.21, 1.00] | 1.00 |

### Per patient

| Patient | Labels (+ / decoy) | Matched | Missed | Spurious | Decoy FP | Attention (expected) | Wall s |
|---|---|---|---|---|---|---|---|
| SYN-0101 | 1 / 1 | 0 | SYN-0101-E1 | – | 0 | routine ⚠ (urgent-review) | 0.26 |
| SYN-0102 | 2 / 0 | 2 | – | – | 0 | urgent-review | 0.30 |
| SYN-0103 | 1 / 1 | 0 | SYN-0103-E1 | – | 0 | routine ⚠ (review) | 0.32 |
| SYN-0104 | 2 / 0 | 1 | SYN-0104-E1 | – | 0 | review | 0.34 |
| SYN-0105 | 2 / 0 | 1 | SYN-0105-E1 | – | 0 | routine ⚠ (review) | 0.33 |
| SYN-0106 | 3 / 0 | 3 | – | – | 0 | review | 0.36 |
| SYN-0107 | 2 / 0 | 1 | SYN-0107-E1 | – | 0 | review ⚠ (urgent-review) | 0.26 |
| SYN-0108 | 1 / 0 | 1 | – | – | 0 | routine | 0.35 |

### Error analysis (course Module 1)

Each failure is attributed to the first node that went wrong, by deterministic rules (`src/agent_eval/errors.py`):
- missed anomaly → `assess_data_quality` if its domain was marked unusable; the domain's analyzer if it returned insufficient data or produced no candidate window for the rule; otherwise `detect_anomalies`;
- false positives, decoy hits, severity and attention mismatches → `detect_anomalies`; spurious or missed data-quality items → `assess_data_quality`; guardrail violations in a saved report → the node that wrote the narrative;
- cause: *below configured threshold (by design)* when the injected event is weaker than a threshold in `agent.toml`, else *detector weakness*.

Root causes by node (downstream consequences are listed below but not recounted):

| Node | missed_anomaly | Total |
|---|---|---|
| `analyze_cardio` | 2 | **2** |
| `detect_anomalies` | 2 | **2** |
| `analyze_medication` | 1 | **1** |

By cause: **below configured threshold (by design)** × 4, **detector weakness** × 1

| Patient | Category | Node | Item | Cause | Reason |
|---|---|---|---|---|---|
| SYN-0101 | missed_anomaly | `analyze_cardio` | SYN-0101-E1 | below configured threshold (by design) | analyzer produced no hr_high_run candidate in the window; duration_min 25 < min_run_minutes 30 |
| SYN-0101 | attention_mismatch | `analyze_cardio` | - | downstream of SYN-0101-E1 | attention routine, expected urgent-review |
| SYN-0103 | missed_anomaly | `detect_anomalies` | SYN-0103-E1 | below configured threshold (by design) | no rule fired for POOR_SLEEP_STREAK (poor_sleep_streak); nights 2 < min_short_night_streak 3 |
| SYN-0103 | attention_mismatch | `detect_anomalies` | - | downstream of SYN-0103-E1 | attention routine, expected review |
| SYN-0104 | missed_anomaly | `analyze_medication` | SYN-0104-E1 | below configured threshold (by design) | analyzer produced no missed_dose_run candidate in the window; count 1 < min_missed_dose_streak 2 |
| SYN-0105 | missed_anomaly | `detect_anomalies` | SYN-0105-E1 | below configured threshold (by design) | no rule fired for ELEVATED_RESTING_HR (elevated_resting_hr); delta_bpm 8 < elevated_rhr_delta_bpm 10 |
| SYN-0105 | attention_mismatch | `detect_anomalies` | - | downstream of SYN-0105-E1 | attention routine, expected review |
| SYN-0107 | missed_anomaly | `analyze_cardio` | SYN-0107-E1 | detector weakness | analyzer produced no hr_high_run candidate in the window |
| SYN-0107 | attention_mismatch | `analyze_cardio` | - | downstream of SYN-0107-E1 | attention review, expected urgent-review |

## Time per node (development cohort)

| Node | mean ms per run |
|---|---|
| load_patient_week | 242.6 |
| assess_data_quality | 29.6 |
| analyze_cardio | 25.4 |
| analyze_physiology | 18.0 |
| analyze_activity | 5.3 |
| guardrail_check | 1.9 |
| human_review | 1.0 |
| fallback_narrative | 0.1 |
| assemble_report | 0.1 |
| analyze_sleep | 0.1 |
| detect_anomalies | 0.1 |
| analyze_medication | 0.0 |
| scope_gate | 0.0 |

## Example A: a good report (SYN-0009, development cohort)

All 3 positive labels matched, no false positives, 1 decoy(s) in the week and none flagged, attention `urgent-review` as expected, guardrail clean.

<details><summary>Full report.md as saved for clinician review</summary>

> **DRAFT: pending clinician review.** Synthetic data. Draft for clinician review; not a diagnosis or treatment recommendation.

#### Weekly report: SYN-0009 (F, 50-59) · Mon 2 Mar – Sun 8 Mar 2026 (UTC)
**Attention: 🔴 URGENT REVIEW**

Heart rate averaged 139.8 bpm (max 143 bpm) for 40 minutes while at rest on Mon 2 Mar 10:00–10:40 UTC. 2 consecutive scheduled doses have no intake record (Sat 7 Mar 08:00 to Sat 7 Mar 20:00 UTC). No heart rate and steps data Fri 6 Mar 00:00–10:00 UTC. Week overview: mean resting heart rate 65 bpm, mean 7029 steps/day and mean sleep 7.2 h.

| Key metric | Value | Scope |
|---|---|---|
| resting hr mean | 65 bpm | 6 of 7 days, asleep 00:00-06:00 |
| steps daily mean | 7029 steps/day | 7 of 7 days |
| sleep mean | 7.2 h | 7 nights |
| medication adherence | 85.7 % | 12 of 14 doses |
| hr coverage | 91.3 % | week |

##### Anomalies
| # | Type | Severity | When (UTC) | Evidence | Confidence |
|---|---|---|---|---|---|
| A1 | High heart rate at rest | 🔴 urgent-review | Mon 2 Mar 10:00–10:40 UTC | 40 one-minute heart-rate samples, mean 139.8 bpm, max 143 bpm. Mean 0.0 steps per minute in the same minutes. Personal resting heart rate this week: 65 bpm. Rule `R-HR-REST-01`. | high |
| A2 | Missed medication | 🟠 review | Sat 7 Mar 08:00–20:00 UTC | 2 doses scheduled 2026-03-07 08:00, 2026-03-07 20:00 UTC have no taken time; adherence this week 85.7% (12 of 14 doses). Rule `R-MED-01`. *Caveat: Absence of an intake record may mean a logging gap rather than a missed dose.* | high |

##### By domain
- **Heart rate:** findings. Heart rate at or above 130 bpm for 40 minutes while at rest. Sun 8 Mar 11:00–12:00 UTC: Heart rate about 140 bpm with a mean of 137.6 steps per minute (consistent with exercise); not flagged.
- **Activity:** no findings.
- **Sleep:** no findings.
- **Stress (EDA):** no findings.
- **Skin temperature:** no findings.
- **Medication:** findings. 2 consecutive scheduled doses with no intake record.

##### Data quality
| # | Issue | When (UTC) | Coverage | Impact |
|---|---|---|---|---|
| DQ1 | DATA_GAP (fitbit: heart_rate, steps) | Fri 6 Mar 00:00–10:00 UTC | 55.3 % | No heart rate and steps data Fri 6 Mar 00:00–10:00 UTC: events in this window cannot be detected; resting heart rate for Fri 6 Mar cannot be computed; step totals for the affected day(s) are undercounts. |

##### Questions for the clinician
1. Is anything known about the patient's activity or symptoms on Mon 2 Mar around 10:00–10:40 UTC? *(A1)*
2. Were the doses on Sat 7 Mar missed, or taken without being logged? *(A2)*
3. Was the Fitbit removed on purpose on Fri 6 Mar? *(DQ1)*

<sub>Report WR-SYN-0009-2026-03-02 · run eval-A-SYN-0009-2026-W10 · model(s): none (deterministic) · data contract sandbox v0 · 9 tool calls · audit log trace/audit.jsonl · review: pending</sub>

</details>

## Example B: failure analysis (SYN-0107)

| Node | Failure | Cause | Detail |
|---|---|---|---|
| `analyze_cardio` | missed_anomaly | detector weakness | analyzer produced no hr_high_run candidate in the window |
| `analyze_cardio` | attention_mismatch | downstream of SYN-0107-E1 | attention review, expected urgent-review |

- **Ground truth (generator labels):** SYN-0107-E1 `tachycardia_episode` {'bpm': 131, 'day': 3, 'duration_min': 35, 'start_hour': 16} → expected HIGH_HR_AT_REST Thu 05 Mar 16:00–16:35 UTC; SYN-0107-E2 `elevated_resting_hr` {'days': [5, 6], 'delta_bpm': 15} → expected ELEVATED_RESTING_HR Sat 07 Mar 00:00–06:00 UTC
- **Reported:** A1 ELEVATED_RESTING_HR Sat 07 Mar 00:00–06:00
- **Signal inside SYN-0107-E1:** 35 one-minute samples, mean 131.2 bpm, range 128–134; 28 of 35 minutes ≥ 130 bpm, longest unbroken run 9 min, 25 min when dips of at most 2 min are bridged (rule needs 30 min).
- **Analyzer candidate windows (HR):** none
- **Trace:** `eval/runs/prototype1_A/stress/SYN-0107/trace/audit.jsonl` (every node, route and tool call), report `eval/runs/prototype1_A/stress/SYN-0107/report.md`.

## Interpretation (hand-written; the tables above are generated)

**What this baseline says**
- On the development cohort, the rules find every labelled event, with no false alarms on the 7 decoys. This is expected and **not evidence of generalisation**: these are the 10 patients the rules were written against (design §5, finding F1).
- On the stress cohort, precision stays perfect but recall drops: the agent stays quiet when unsure. Under a clinician-support design that is the safer error, but it is still a miss.
- No guardrail violations or unsupported claims reach a saved report, and every cited tool call exists and replays identically. In condition A the narrative is the deterministic template, which passes the guardrail by construction. So this shows that the report pipeline is sound, **not** that an LLM writer is safe. That needs condition B.
- Latency is well under a second per patient-week, at zero LLM cost. Any LLM step in Prototype 2 adds latency and tokens on top of this.

**Error analysis (Module 1): where to spend effort**
1. **Thresholds (4 of 5 root causes, by design).** Each missed event was weaker than a threshold in `agent.toml`:
   - a 25-min tachycardia (rule needs 30 min);
   - a 2-night short-sleep streak (rule needs 3);
   - a single missed dose (rule needs 2);
   - a +8 bpm resting-HR rise (rule needs +10).

   The generator labels all of these as positive. Whether they *should* be flagged is a clinical question for the professor (design §6), not a code fix. Changing a threshold is one line in `agent.toml`, and this harness then shows the trade-off against decoy false positives.
2. **One detector weakness (`analyze_cardio`, Example B).** The high-heart-rate rule originally needed *unbroken* minutes at or above 130 bpm, and minute-to-minute noise around 131 bpm split a 35-minute episode (longest unbroken run 9 min).
   - **Fix in v0.1 (code review C1):** runs now bridge dips of at most `max_dip_minutes` = 2. The value was chosen *before* re-running this case.
   - **Result:** this episode is still missed, because it also contains a 3-minute dip, so the bridged run reaches 25 of the 30 minutes required.
   - Raising the tolerance only to catch this patient would be tuning the rule to the test (circularity, F1). How much dip tolerance is clinically reasonable is now a question for the professor.
   - The fix had no effect on the development cohort or the decoys.
3. **Attention-level errors are downstream.** Each one followed from a miss above. Fixing detection fixes them, so they are not counted again.

**What Prototype 2 has to beat**
- Development cohort: hold the perfect score with zero decoy false positives. Any loss there is a regression.
- Stress cohort: recall above this baseline without new false positives. The dip-tolerance miss (SYN-0107) is the first target once the tolerance is decided.
- Narrative: zero guardrail violations or unsupported claims in saved reports, now *with* an LLM writer (condition B). Report first-pass draft violations, fallback rate, tokens and latency next to this table.

**Limits of this baseline**
- Condition A only. Gemini conditions B and C have not been run yet.
- The stress cohort is 8 hand-made patients, which shows where the agent fails, not how often.
- The randomized held-out cohort (plan W5-08) is still to build.
- Trace paths point to `eval/runs/`, which is not committed. Regenerate with the command below.

Regenerate: `python -m sandbox.generator --cohort sandbox/cohorts/stress.json && python -m agent_eval run`
