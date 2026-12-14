# ADR 0008: Anomaly detection is rule-based; the LLM explains and investigates but never decides

- **Status:** proposed (2026-12-13)
- **Context documents:** [agent-graph-v1.md](../architecture/agent-graph-v1.md) §2.7 (rule registry), §4 (evaluation), §5 (F1, F2); [state-of-the-art.md](../literature/state-of-the-art.md) R1, R5

## Context
The agent must flag anomalies in about 40k one-minute samples per patient-week, with:
- evidence for every flag (FR-8);
- severity the LLM can't override (FR-5);
- no diagnosis (rule 2).

Evidence available to us:
- **Literature:** [1] reports that an LLM orchestrating validated signal-processing tools reduced heart-rate estimation error by about 68% compared with GPT-4o computing directly. [2] warns that LLM confidence is poorly calibrated, which undermines confidence-based escalation.
- **Our runs:** in M1, Gemini *did* read 2,016 raw rows correctly on easy cases, but took over 1 minute per call and produced an unsupported number. In M2, self-reflection *added* errors.

## Options
1. **Rules only** (deterministic thresholds per flag type, with personal baselines).
2. **LLM detects:** give the LLM summaries or raw data and ask it to list anomalies.
3. **Hybrid, LLM can veto or add:** rules propose, the LLM confirms, rejects or adds.
4. **Rules detect, the LLM explains and investigates (chosen):** rules decide everything that's flagged and its severity; the LLM writes narrative, may request drill-down data, and proposes observations and questions citing existing ids.

| Criterion | 1 | 2 | 3 | **4** |
|---|---|---|---|---|
| Every flag explainable (rule id + threshold + evidence) | ✅ | ❌ | 🟠 | ✅ |
| Hard rules can't be suppressed (R5) | ✅ | ❌ | ❌ (veto) | ✅ |
| Deterministic, testable offline | ✅ | ❌ | 🟠 | ✅ (detection part) |
| Cost and latency | ✅ none | ❌ large prompts | 🟠 | ✅ ≤ 8 small calls |
| Handles patterns we didn't foresee | ❌ | ✅ possibly | ✅ possibly | ❌ (the LLM may *mention* them as observations, not flags) |
| Readable report | ❌ | ✅ | ✅ | ✅ |

## Decision
**Option 4.** All flags come from a rule registry with ids and documented thresholds. These are illustrative until the professor approves them. The LLM:
- **can't** create, remove or change the severity of an anomaly, and can't change the attention level (checked by the guardrail);
- **can** write the narrative, request up to 4 read-only drill-down tools, and propose cross-domain *observations* and questions that cite existing ids.

## Consequences
- **Positive:**
  - safe, auditable and testable;
  - complete reports even with the LLM off;
  - matches R1 and R5 and the literature's "LLM as coordinator, validated modules for numbers".
- **Negative:**
  - detection quality is capped by our rules; unforeseen patterns aren't flagged;
  - the "AI" part is less visible (critical review F2), and its value must be measured (ablation C, human rating);
  - circular evaluation risk (F1).
- **Revisit when:** clinicians supply validated criteria; or the held-out evaluation shows systematic misses that an LLM could plausibly catch. Then we'd consider an LLM-proposed *candidate* list that still needs a rule or a human to confirm.
