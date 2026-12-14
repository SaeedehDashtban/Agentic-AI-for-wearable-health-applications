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
