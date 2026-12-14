# ADR 0021: Retrieval as restricted tools, cited background, guardrail on uncited claims, and --mode p1|p2

- **Status:** accepted by the student (2026-12-14). It implements [architecture-v2.md](../architecture/architecture-v2.md) §3 and [knowledge-base.md](../architecture/knowledge-base.md) §1, §5 and §6, and builds on ADRs 0012, 0013, 0015 and 0016.

## Context
Prototype 2 must ground the report in the knowledge base. The constraints, from earlier decisions:
1. retrieval must never change a flag, severity or number (ADR 0008, 0012);
2. tools are least-privilege, read-only and allowlisted (CLAUDE.md rule 3, ADR 0015);
3. a patient's history is only reachable in that patient's run (knowledge-base §6);
4. every guideline-based statement is traceable to its source;
5. Prototype 1 must stay runnable and unchanged, for comparison.

The `clinical_guidelines` collection is still empty (professor question Q1). The graph had no "cross-domain reasoning" step.

## Decision
1. **Two restricted, read-only tools** (`src/agent/tools/knowledge_tools.py`):
   - `search_guidelines(query, k, collections, rule_id?)` searches the shared collections: `clinical_guidelines`, `agent_rules` and `platform_docs`. Each result is labelled with its collection, so the report shows honestly when it cites our rule notes rather than clinical guidelines.
   - `get_patient_history(query, k, record_types?, rule_id?)` returns the patient's earlier accepted weeks through `HistoryRetriever`.
     - Its input schema **has no `patient_id`** and forbids extra fields.
     - The patient and week come from the week that code loaded (built from `RunConfig`).
     - Only weeks before the run's week are returned.

   Both tools are granted **only to the code nodes** `retrieve_context` and `relate_findings`, each with a budget. The LLM in `investigate` keeps its single tool. Every call is audited (ids and scores, never passage text).
2. **Two code nodes in P2**, after detection and `investigate`, before `assemble_report`:
   - `relate_findings` (cross-domain reasoning) pairs findings from different domains (or an anomaly and a data-quality issue) that **overlap in time or fall on the same day**. The pairing is a fact computed from timestamps, with no causal claim, capped at 5. It then retrieves background for each pair.
   - `retrieve_context` (anomaly explanation) retrieves, per anomaly, its rule note (`rule_id` filter), clinical guidelines when that collection is non-empty, and the patient's earlier weeks with the same rule; and, per data-quality issue, its rule note.
3. **Report schema 2.0** adds one optional section, `knowledge`: status, references, history, `explanations` (per anomaly and data-quality issue) and `relations`.
   - **Citations** are written as ids (`[kb:agent_rules/r-med-01@1#2]`, `[hist:SYN-0009/2026-W08/a1]`). The Markdown renders them as **`[source, section]`** (e.g. `[Missed medication (rule R-MED-01), Why it can fire without a missed dose]`) or `[Patient history, 2026-W08]`.
   - With the LLM off, and in the fallback, explanations quote the first sentence of each retrieved passage with its citation (extractive). Earlier weeks accepted by the simulated review are labelled as such.
4. **Guardrail** (narrative issues, so they feed the existing retry, then fallback, loop):
   - `kb_citations`: every cited id was retrieved in this run, and `hist:` ids belong to this patient.
   - `uncited_claim`: every explanation sentence must cite. A relation sentence must name its finding ids or cite. In the summary, findings, questions and relations, an uncited sentence is rejected when it uses guideline language ("according to", "guideline", "is defined as", "typically", "normal range", ...) or repeats retrieved guideline text (an 8-word overlap). Wording that code itself generates from this week's data is exempt, because rule notes describe the same situations.
   - `kb_numbers`: numbers in a cited sentence must appear in the cited source(s) or in the report's facts.
5. **Modes:**
   - `[agent] mode = "p1"` stays the **default** until the week-10 evaluation; choose P2 with `--mode p2`, `AGENT_MODE`, or `agent_eval run --mode p2`.
   - P1 is protected by **20 report fingerprints** (10 patients × LLM off / simulated LLM) recorded before any P2 change, and checked in CI.
   - Prompt versions are pinned: P1 uses `write_narrative@v1`, P2 uses `@v2` (a template's default would otherwise be its highest version).
6. **No knowledge base, no failure:** if the index is missing or stale, or the model cannot load, P2 continues without references. The report says "References unavailable: <reason>", and the CLI warns.

## Consequences
- **Positive:**
  - detection is identical in P1 and P2 (per-patient test; and the evaluation gives the same P/R/F1 on the dev and stress cohorts);
  - every background sentence is traceable to a passage, and the guardrail enforces it;
  - the patient scope cannot be supplied by the model;
  - P1 remains reproducible for comparison.
- **Negative:**
  - "guideline claim" is detected heuristically (markers and text overlap), so a paraphrased uncited claim without markers can pass. Explanations, where background belongs, are held to the strict every-sentence rule;
  - while `clinical_guidelines` is empty, the citations point to our own rule notes and platform definitions, which explain *our* rules, not clinical knowledge;
  - there is no score cut-off yet (`min_score = 0`, provisional): rule-tagged retrieval keeps explanations relevant, but relation background can be weak until calibration (week 9);
  - reports grow with the `knowledge` section (P2 only).
- **AWS mapping:** the restricted tools behind a registry match the tools-gateway pattern (guidance pp. 30–33). Citations implement "source attribution" (p. 36). Guardrails validate outputs (p. 28).
