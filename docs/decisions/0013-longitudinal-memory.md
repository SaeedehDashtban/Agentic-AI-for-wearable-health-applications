# ADR 0013: Long-term memory holds only clinician-reviewed weeks, and is read by code

- **Status:** proposed (2026-12-14), awaiting the student's and professor's approval. Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.2. Changes design v1 §1.6 ("no history beyond 7 days"), subject to professor question Q2.

> **Amendment (2026-12-14, approved by the student; see [knowledge-base.md](../architecture/knowledge-base.md) §3, §6):**
> - **SQLite stays the system of record.** At `finalize`, each accepted week is *also* turned into code-generated history records (one per anomaly, per data-quality issue, and one for the weekly metrics) and upserted into that patient's Chroma collection, `patient_history__<id>`. This makes earlier weeks **retrievable as text** for the same patient's runs.
> - The collection is derived: it can always be rebuilt from SQLite. Retention (12 weeks) and patient deletion apply to both.
> - **Unchanged:** only accepted weeks are stored; no LLM narrative is stored; reviewer comments are never indexed and never sent to the LLM; detection does not use memory.
> - The professor question Q2 is extended accordingly.
>
> **Implementation note (2026-12-14):** implemented in `src/agent/memory.py` (SQLite) and `src/knowledge/history.py` (index, retriever, finalize hook, backfill). Each week stores `review_source` (`clinician` | `simulated`), because the 4 bootstrap weeks per synthetic patient were accepted by a **simulated** reviewer, not a clinician. This is labelled in every record. The D-9 tool and report integration remain week-10 work.

## Context
The AWS guidance says agents need "short and long term memory" (p. 14). The literature lists persistent memory as a pattern (B4). It also warns about memory inference and poisoning (state-of-the-art §8).

We already have short-term memory: the per-run state checkpoint. What clinicians lack is context such as "is this week different from previous weeks?".

## Options
1. **Store every run's output**, including the LLM narrative. Unreviewed and possibly wrong text would then feed later runs.
2. **Store only reviewed weeks, as structured data:** metrics, anomaly types, review decision. Read through a read-only tool.
3. **Use memory for detection baselines.** Clinically attractive, but it changes detection, breaks comparability with P1, and adds a feedback loop.

**Store:** SQLite (stdlib) vs Chroma (unneeded: lookups are by key, not by similarity) vs JSON files (no queries).

## Decision
**Option 2**, using SQLite `data/memory/memory.db`.
- **Writes:** only `agent.review finalize` writes, for decisions `accepted` / `accepted_with_edits`. Rejected weeks are never stored.
- **Reads:** D-9 `get_prior_weeks(patient_id, before_week, n ≤ 4)`, called by code in `load_patient_week`, with same-patient scope enforced by policy (ADR 0015).
- **Reviewer comments** are stored for display but never put in a prompt.
- **Report:** shows prior-week values next to this week's.
- **Detection:** unchanged, with baselines from this week only. Option 3 is deferred.
- **Retention:** 12 weeks (`policy.toml`).
- **Test data:** a 28-day synthetic cohort.

## Consequences
- **Positive:**
  - only human-approved facts persist, which limits memory poisoning;
  - no free text reaches the LLM from memory;
  - detection metrics stay comparable;
  - the store is a plain file, easy to inspect and delete.
- **Negative:**
  - the system now has one write path (to its own store, not Technohealth, so rule 3 holds);
  - memory is empty until weeks are reviewed, so value only shows on the longitudinal cohort;
  - SQLite is single-writer, which is fine for one local user.
- **AWS mapping:** Amazon Bedrock AgentCore memory; Amazon DynamoDB (guidance pp. 23–24).
