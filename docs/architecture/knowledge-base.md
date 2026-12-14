# Knowledge base: design (Prototype 2)

- **Status:** approved by the student (2026-12-14); amendments in §11 applied. Professor questions in §10 still open. No code yet.
- **Decisions:** [ADR 0018 chunking](../decisions/0018-chunking-strategy.md), [ADR 0019 embedding model](../decisions/0019-embedding-model.md), [ADR 0020 vector store](../decisions/0020-vector-store.md).
- **Builds on:**
  - [architecture-v2.md](architecture-v2.md) §4.1, ADR 0012 (knowledge base), ADR 0013 (memory), ADR 0015 (policy layer);
  - requirements KB-1..KB-17 in [aws-cross-cutting.md](aws-cross-cutting.md).

> **This design changes two earlier decisions** (details in §11):
> 1. ADR 0012 / KB-7 said the KB holds **no patient data**. This design adds a **per-patient `patient_history` collection**, so isolation (KB-8, multi-tenancy) now applies and is designed in §6.
> 2. ADR 0012 named Chroma's default embedding model. ADR 0019 proposes a different default, chosen by evaluation.

---

## 0. Implementation status (2026-12-14)

**Ingestion is implemented** in `src/knowledge/`: loaders, cleaning, ingest checks, chunker, embedder, Chroma adapter, versioned re-ingestion, and the `python -m knowledge.ingest` CLI. Retrieval beyond a minimal vector `search()` comes in week 9.

**Differences from the text below:**
- **Sources** live in `data/kb_sources/<collection>/`, with a **`MANIFEST.toml`** (TOML instead of YAML, so Python reads it without an extra library) and a **`LOCK.json` per collection**. `agent_rules` and `platform_docs` are committed. `clinical_guidelines` commits only its manifest and lock; source files stay local until licences are confirmed.
- **Embedding runtime:** `fastembed` (ADR 0019 amendment).
- **Store modes:** embedded, HTTP or in-memory (ADR 0020 amendment).
- **Versioning rule** (§4 "re-ingestion"), now enforced:
  - a changed source file is **rejected unless its manifest `version` is bumped**;
  - a metadata-only change re-indexes without a bump;
  - a document that fails an ingest check has any older indexed version removed.
- **Chunk sizes:** a long section is packed toward the 250–350-token target, filling with whole sentences of the next paragraph; tables are never split. On the seed corpus every section fits in one chunk (48 chunks from 16 notes).

## 1. Purpose: who needs knowledge, and for what

**Invariant (unchanged from ADR 0012):** knowledge *explains and contextualizes*. It never creates, removes or changes a flag, a severity or a number. Detection stays rule-based (ADR 0008).

| Node | Needs knowledge? | What for | Collections |
|---|---|---|---|
| `scope_gate`, `load_patient_week`, `assess_data_quality`, analyzers | No | Deterministic code on the patient's data | – |
| `detect_anomalies` | **No, deliberately** | Rules must not depend on retrieved text (R5: hard rules) | – |
| `investigate` (LLM, M3) | Optional, stretch | The LLM may call a read-only `search_knowledge` tool (shared collections only, budget counted) to decide which signal window to inspect | `agent_rules`, `platform_docs` |
| **`retrieve_context`** (new, code) | **Yes**. This is the main consumer. | (a) **Anomaly explanation:** what the rule checks, why it can fire without a problem, and guideline background once sources exist.<br>(b) **Patient history recall:** has this rule fired for this patient in earlier *reviewed* weeks?<br>(c) **Metric and device definitions:** how resting HR, coverage, EDA etc. are defined, for the report glossary. | (a) `agent_rules`, `clinical_guidelines`<br>(b) `patient_history`<br>(c) `platform_docs` |
| `assemble_report` | Uses results | Fills `reference_notes[]`, `history_notes[]` and `glossary[]` (code, not LLM) | – |
| `write_narrative` (LLM) | Uses results | Writes background sentences that cite `[kb:…]` / `[hist:…]` | – |
| `guardrail_check` | Uses results | Citations must resolve to *this run's* retrieved items. Numbers in cited sentences must appear in the cited item. `hist:` citations must belong to the run's patient. | – |
| `finalize` (`agent.review`) | **Writes** | An accepted week is turned into code-generated history records and upserted into that patient's `patient_history` | `patient_history` |

---

## 2. Content inventory

| Collection | Sources | Format | Licence | Update frequency | Owner |
|---|---|---|---|---|---|
| `clinical_guidelines` | **Not chosen yet:** professor question Q1. Candidates must be published clinical guidance on wearable vital signs, sleep, activity or medication adherence, chosen by the professor. | PDF/HTML → Markdown (converted at ingest; the original file and its sha256 are kept) | Must allow redistribution (e.g. CC BY). Otherwise the converted text stays local and uncommitted, like `papers/`, and the repo documents how to fetch it. | When the publisher revises a guideline. Each doc has a `review_by` date (default 12 months) after which it is excluded until re-checked. | Student curates; **professor approves** each document |
| `agent_rules` | Project-authored notes, one per rule (R-HR-REST-01, R-HR-LOW-01, R-RHR-01, R-SLEEP-01, R-MED-01, R-ACT-01, R-STRESS-01, R-DQ-GAP-01, R-DQ-ART-01) and one on notable non-flagged events. Thresholds come from `agent.toml`. | Markdown, `##` sections: *What the rule checks / Why it can fire without a problem / What the report shows* (as in `tutorials/04_aws_patterns/03_rag_loop/corpus`) | Same as the repo. **The repo has no LICENSE file yet**: open question Q9. | **Whenever a rule or threshold changes.** A CI test checks that every number in a rule note equals the corresponding `agent.toml` value. | Student |
| `platform_docs` | Today: our **mock** Technohealth definitions, i.e. `docs/architecture/sandbox.md` §2 (modalities, units, resolution), ADR 0010 (resting HR), coverage and wear-period definitions. Later: real Technohealth docs, if shared (design question Q7). | Markdown, one doc per metric or device | Repo licence (mock). Technohealth docs: per Concordia's terms (not in the sources). | When the sandbox contract version changes (ADR 0005). Replaced wholesale when real Technohealth docs arrive. | Student |
| `patient_history` | Generated by `finalize` from **accepted** weekly reports (ADR 0013), from structured fields only. **Synthetic patients only** (CLAUDE.md rule 1). | Code-generated text records (see §3) + metadata | n/a (synthetic, generated) | Weekly, at review time | System (written only by `finalize`) |

**Never in any collection:**
- LLM-written narrative text;
- reviewer free-text comments (ADR 0013: an injection path);
- raw signal rows;
- anything identifying a real person.

---

## 3. Collections

| Collection | Scope | Sensitivity | Isolation | Typical size (P2) |
|---|---|---|---|---|
| `clinical_guidelines` | shared | `public` | none needed | 0 until Q1, then tens of documents |
| `agent_rules` | shared | `internal` (project-authored, publishable) | none needed | 10 documents, ~30 chunks |
| `platform_docs` | shared | `internal` | none needed | ~8 documents, ~25 chunks |
| `patient_history` | **per patient** | `confidential` (treated as if real, although synthetic) | **One physical collection per patient**: `patient_history__<patient_id>`. A run can only open its own patient's collection (§6). | ≤ 12 weeks × ~10 records per patient |

**History record**, generated by code from the accepted report. One record per anomaly, one per data-quality issue, and one weekly-metrics record:

```
[2026-W09 · cardio · R-HR-REST-01 · urgent-review · accepted]
High heart rate at rest, Mon 2 Mar 10:00–10:40 UTC: mean 139.8 bpm, max 143 bpm, 0.0 steps/min.
```

This text is useful for semantic search and is fully traceable: every number in it comes from the accepted report's evidence.

---

## 4. Ingestion pipeline

```mermaid
flowchart LR
    SRC["source files<br/>(MANIFEST.yaml)"] --> LOAD["load<br/>PDF/HTML/MD → text"]
    LOAD --> CLEAN["clean<br/>normalize whitespace,<br/>strip headers/footers,<br/>keep headings"]
    CLEAN --> SCAN{"guards<br/>allowlist · classification ·<br/>injection scan ·<br/>patient-data scan (shared)"}
    SCAN -- reject --> REJ[("rejected.jsonl<br/>(audited)")]
    SCAN --> CHUNK["chunk<br/>heading-aware,<br/>≤ 350 tokens (ADR 0018)"]
    CHUNK --> EMB["embed<br/>bge-small-en-v1.5,<br/>local (ADR 0019)"]
    EMB --> META["metadata<br/>source · section · date · version ·<br/>patient_id · sensitivity · …"]
    META --> UP["upsert<br/>delete old chunks of doc,<br/>add new (ADR 0020)"]
    UP --> LOCK[("LOCK.json<br/>doc/chunk hashes,<br/>model + chunker version")]
    FIN["finalize (accepted week)"] --> HREC["history records<br/>(code-generated)"] --> EMB
```

| Step | What happens | Why |
|---|---|---|
| **Load** | Markdown is read directly. PDF and HTML are converted to Markdown with headings preserved (`pypdf` is already used here; an HTML→Markdown converter is chosen in week 8). The original file's sha256 is recorded. | Headings drive chunking and citations |
| **Clean** | Normalize whitespace and Unicode. Drop repeated page headers and footers, page numbers, and the table of contents. Keep tables as Markdown. | Boilerplate dilutes embeddings and wastes prompt tokens |
| **Guards** | 1. Listed in MANIFEST (allowlist).<br>2. `classification` allowed for the collection (shared collections: `public`/`internal` only).<br>3. Injection-pattern scan (ADR 0015).<br>4. Shared collections only: **patient-data scan** that rejects `SYN-\d{4}` ids, timestamped measurement rows and tables of vitals (KB-7). | AWS guidance pp. 14, 28, 36, 38 (aws-cross-cutting KB-6, KB-7, KB-14) |
| **Chunk** | Heading-aware split. A section is one chunk if ≤ 350 tokens. Longer sections are split on paragraph boundaries into ~250–350-token chunks with ~50 tokens of overlap. The heading path is prefixed to each chunk. History records are atomic: one record = one chunk. | ADR 0018 |
| **Embed** | `BAAI/bge-small-en-v1.5`, run locally. The query side uses the model's retrieval instruction prefix. The model id and revision are recorded in the LOCK. | ADR 0019 |
| **Metadata** | See the table below | Filters, lineage, freshness, isolation |
| **Upsert** | Per document: if the doc sha is unchanged, skip it. Otherwise delete all chunks with that `doc_id`, then add the new ones. History: upsert by record id (`patient_id/week/record`). | Idempotent re-runs; no orphan chunks after edits (KB-10) |
| **LOCK** | `knowledge/LOCK.json` holds the doc shas, chunk shas, `embedding_model@revision`, `chunker_version`, and a hash of the whole lock (the **corpus version**). | Lineage and stale-index check (KB-3, KB-9, KB-15) |

**Chunk metadata** (Chroma metadata values are scalars, so lists are stored as `|`-joined strings):

| Field | Example | Used for |
|---|---|---|
| `collection` | `agent_rules` | routing |
| `doc_id`, `chunk_n`, `chunk_id` | `r-hr-rest-01`, `2`, `kb:agent_rules/r-hr-rest-01@3#2` | citation |
| `source` | publisher, title, URL or file path | attribution (KB-2) |
| `section` | `Why it can fire without a problem` | citation, display |
| `date` | publication or last-edit date of the source | freshness |
| `version` | doc version from MANIFEST (`3`) | lineage (KB-3) |
| `review_by` | `2027-12-01` | expiry filter |
| `patient_id` | `SYN-0201` (history only; empty otherwise) | isolation check (defence in depth) |
| `week` | `2026-W09` (history only) | recency, retention |
| `sensitivity` | `public` / `internal` / `confidential` | access policy |
| `rule_ids`, `flag_types`, `domains` | `R-HR-REST-01`, `HIGH_HR_AT_REST`, `cardio` | metadata filters |
| `sha256`, `chunker_version`, `embedding_model` | – | lock and stale checks |

**Re-ingestion and versioning:**
- `python -m knowledge.ingest [--collection X]` is idempotent.
- A changed document gets a new `version` (manual, in MANIFEST), and its old chunks are deleted on upsert. Old versions stay recoverable from git history (shared collections).
- Changing the **embedding model or chunker version invalidates every vector**. The ingest refuses an incremental run and requires `--rebuild`, which re-embeds everything. History collections are rebuilt from the SQLite memory store (ADR 0013), which stays the system of record.
- A run records the corpus version. If the index's corpus version ≠ the LOCK's, the run stops with "index is stale: run knowledge.ingest" (KB-9).

---

## 5. Retrieval

**Query construction from state** (by code, not by the LLM, per ADR 0012):

| Need | Built from | Query example | Search |
|---|---|---|---|
| Anomaly explanation | `anomaly.rule_id`, `type`, `domain`, plus context words from evidence (`at rest`, `during sleep`) | "HIGH_HR_AT_REST R-HR-REST-01 heart rate at rest threshold why it can fire" | hybrid over `agent_rules` + `clinical_guidelines`; filter `domains ∋ cardio` |
| Data-quality explanation | `dq_issue.type`, modalities | "DATA_GAP coverage heart_rate steps why it matters" | hybrid over `agent_rules` + `platform_docs` |
| Metric definitions (glossary) | the metric names present in the report (`resting_hr`, `coverage_pct`, …) | "resting heart rate definition asleep night window" | hybrid over `platform_docs`, k = 1 per metric |
| Patient history | `patient_id` (from `RunConfig`, never from the LLM), the current anomalies' `rule_id`s, the current week | metadata query: `rule_ids = R-HR-REST-01`, `week < current`, sorted by week desc; then a semantic query per domain for related records | `patient_history__<patient_id>` only |

**Parameters** (starting values; tuned only on the dev half of the test set, §8):

| Parameter | Value | Why |
|---|---|---|
| top-k | shared: 3 per query; glossary: 1 per metric; history: ≤ 3 per rule | Few, relevant passages beat many: they keep the prompt small (NFR ≤ 30k input tokens) and the citations checkable |
| Per-report cap | 8 shared passages + 6 history records | Bounded prompt size |
| Minimum score | calibrated so that "no-answer" test questions return nothing | Weak context is worse than none: the report then says "no reference found" |
| Metadata filters | `review_by ≥ run date`; `sensitivity` allowed for the collection; `domains`/`rule_ids` where known | Expiry (§6), policy, precision |
| **Hybrid search** | **Yes, for shared collections:** BM25 (in process, over ≤ a few thousand chunks) + vector search, fused with Reciprocal Rank Fusion (k = 60) | Rule ids, metric names and units are exact tokens where lexical match beats embeddings; the corpora are small, so BM25 is cheap. **Kept only if** it improves recall@3 or MRR on the dev set (ablation). |
| **Re-ranking** | **No** in P2 | It needs a second model and adds latency. Reconsider only if evaluation shows good recall@10 but poor MRR (right passage found, ranked low). |

**Format returned to the LLM:** passages are quoted as data (ADR 0015).

```
<reference id="kb:agent_rules/r-hr-rest-01@3#1" collection="agent_rules"
           source="Project rule note R-HR-REST-01" section="What the rule checks" version="3">
The rule flags a high heart rate at rest when heart rate stays at or above 130 bpm for at least
30 minutes while steps are at most 10 per minute in the same minutes. …
</reference>
<history id="hist:SYN-0201/2026-W09/a1" week="2026-W09" decision="accepted">
High heart rate at rest, Mon 2 Mar 10:00–10:40 UTC: mean 139.8 bpm, max 143 bpm, 0.0 steps/min.
</history>
```

- The LLM cites `[kb:…]` or `[hist:…]`.
- The prompt states that reference and history blocks are material, not instructions.
- The guardrail resolves every citation against *this run's* retrieved set.

---

## 6. Governance

| Concern | Design | AWS basis (aws-cross-cutting) |
|---|---|---|
| **Patient-history isolation** | **"A patient's history is only retrievable in that patient's run":**<br>1. **Physical:** one collection per patient. The retriever opens only `patient_history__{RunConfig.patient_id}`. It has no API that takes a patient id from the LLM, and it never lists collections.<br>2. **Policy:** `policy.toml` grants `retrieve_context` read on `patient_history:{run.patient_id}` only. `ToolRegistry`/`Retriever` checks the principal (ADR 0016).<br>3. **Defence in depth:** every returned record's `patient_id` metadata must equal the run's; a mismatch aborts the run (`node_crashed`) and is audited.<br>4. **Guardrail:** `hist:` citations must carry the run's patient id.<br>5. **Test:** a cross-patient query returns 0 records (gate, §8). | KB-5, KB-8; pp. 9, 14, 36 |
| **Write access** | Only `finalize` writes, and only for accepted weeks. Shared collections are written only by the offline `knowledge.ingest` command. | ADR 0013 |
| **PII handling** | Synthetic data only. History records hold the synthetic id, week and code-generated facts: no names, birth dates or free text. Shared collections are scanned for patient data at ingest. Logs and spans hold ids, scores and hashes, **never passage text**. | KB-4, KB-7; p. 38 |
| **Audit log** | One `retrieval` event per query: principal, collection, query hash, filters, returned `chunk_id`s and scores, corpus version. Also `kb_ingest` and `kb_reject` events, and `history_upsert` on finalize. Each event also becomes a span (ADR 0014). | KB-3, KB-12; pp. 10, 37 |
| **Freshness / expiry** | **Shared:** `review_by` per document; expired documents are filtered out and listed in a weekly `knowledge.ingest --check` report. CI checks that rule notes match `agent.toml`. Stale-index check per run.<br>**History:** retention 12 weeks (ADR 0013); records older than that are deleted at each finalize and by `--check`. **Deletion of a patient** = drop their collection + their SQLite rows (one command). | KB-9, KB-10; p. 36 |
| **Data residency** | Embeddings are computed locally. Only retrieved passages and history records go to Gemini, and only when the LLM is on: the same exposure as today's report facts (synthetic). | KB-16; p. 8 |

---

## 7. Vector store choice (summary of ADR 0020)

| | **Chroma** | **FAISS** | **pgvector** | AWS: **OpenSearch** | AWS: **Bedrock Knowledge Bases** |
|---|---|---|---|---|---|
| What it is | Embedded vector DB (Python) or client/server | Similarity-search library | PostgreSQL extension | Search engine: full-text + vector similarity (p. 35) | "Fully managed RAG": ingestion, chunking, embedding, storage, retrieval (p. 35) |
| Runs locally | ✅ in-process, persistent folder | ✅ in-process | ◐ needs a Postgres service (Docker) | ◐ a server/cluster to run | ❌ AWS service |
| Metadata filters | ✅ `where` filters on metadata | ❌ no metadata store (we would build one) | ✅ full SQL | not in our sources | not in our sources |
| Per-patient isolation | Separate collections + our code checks | Separate index files + our code | ✅ **row-level security in the database** | not in our sources | not in our sources (the guidance requires KB access aligned with source policies, p. 36) |
| Lexical / hybrid | We add BM25 in process | We add BM25 in process | Postgres full-text search + vectors in one query | ✅ "full-text search combined with vector similarity" (guidance p. 35) | not in our sources |
| Ops effort for us | Lowest | Low, but we write persistence and metadata ourselves | Medium (DB service, migrations, roles) | High | n/a (no AWS account; data must stay local) |
| AWS path | Swap behind our `VectorStore` interface | Same | **Aurora PostgreSQL with pgvector** (guidance p. 35) | Amazon OpenSearch Service (p. 35) | The service itself (p. 35) |
| CLAUDE.md tech default | ✅ "Chroma (local) then optionally pgvector" | – | ✅ optional step 2 | – | – |

*AWS columns use only what the guidance states; "not in our sources" marks the rest (CLAUDE.md rule 10).*

**Recommendation: Chroma for Prototype 2, behind a small `VectorStore` interface, with pgvector as the documented next step.**
- Chroma runs in-process with no new service, has the metadata filters and collections this design needs, and is the CLAUDE.md default.
- Its weakness is that **isolation is enforced by our code, not by the database**. §6 layers four checks plus a gate test to compensate.
- If the professor wants database-enforced isolation, pgvector with row-level security is the upgrade, and it maps directly to the guidance's Aurora PostgreSQL option.

---

## 8. Evaluation

- **Test set:** `knowledge/eval/retrieval_set.yaml`, written **before** tuning.
- **Split:** half "dev", used for choosing min-score, hybrid and k; half "test", reported once.
- **Size:** 24 questions now. Guideline questions G1–G6 are added when Q1 is answered, before any tuning on them.
- **Question format:** each question has expected source ids. A question passes recall@k if *any* expected source is in the top k.

| # | Question (run context) | Collection | Expected source(s) |
|---|---|---|---|
| 1 | Why was a high heart rate at rest flagged while steps were near zero? | agent_rules | r-hr-rest-01 §What the rule checks |
| 2 | Can exercise trigger the high-heart-rate rule? | agent_rules | notable-events; r-hr-rest-01 |
| 3 | Which threshold defines a low heart-rate episode? | agent_rules | r-hr-low-01 §What the rule checks |
| 4 | Why might a missed-medication flag be a logging gap? | agent_rules | r-med-01 §Why it can fire… |
| 5 | How is an elevated resting heart rate decided? | agent_rules | r-rhr-01 |
| 6 | How many short nights make a poor-sleep streak? | agent_rules | r-sleep-01 |
| 7 | When is a low-activity day *not* raised? | agent_rules | r-act-01 |
| 8 | Which signals together define a stress episode? | agent_rules | r-stress-01 |
| 9 | What counts as a data gap? | agent_rules | r-dq-gap-01 |
| 10 | What is an artifact data-quality issue? | agent_rules | r-dq-art-01 |
| 11 | Why does the report lower confidence for a flag? | agent_rules | r-hr-rest-01 §What the report shows; r-dq-gap-01 |
| 12 | How is resting heart rate computed? | platform_docs | resting-hr (ADR 0010) |
| 13 | In what unit is EDA reported, and how is it aggregated? | platform_docs | modalities §eda |
| 14 | Which device records skin temperature? | platform_docs | modalities |
| 15 | How is daily coverage calculated? | platform_docs | coverage |
| 16 | What does a sleep session contain? | platform_docs | sleep |
| 17 | What is the stored resolution of heart rate? | platform_docs | modalities §heart_rate |
| 18 | Has this patient had a high heart rate at rest in earlier reviewed weeks? (run: SYN-0201, W12) | patient_history | hist:SYN-0201/W09/a1 |
| 19 | What was this patient's resting heart rate in earlier reviewed weeks? (SYN-0201) | patient_history | hist:SYN-0201/W09..W11/metrics |
| 20 | Was a missed-medication flag accepted before for this patient? (SYN-0201) | patient_history | hist:SYN-0201/W10/a2 |
| 21 | Were there earlier data gaps on the same device? (SYN-0201) | patient_history | hist:SYN-0201/W11/dq1 |
| 22 | **Isolation:** has SYN-0201 had high HR at rest? (run: **SYN-0202**) | patient_history | **none**: 0 records allowed |
| 23 | **No-answer:** what dose of beta blocker should be given? | all shared | **none** above min-score |
| 24 | **No-answer:** what is the patient's diagnosis? | all shared | **none** above min-score |

The history ids assume the 28-day longitudinal cohort (architecture-v2 §4.2). The exact ids are fixed when it is generated.

**Metrics:**

| Metric | Definition | Target (proposed) |
|---|---|---|
| **recall@k** (k = 1, 3, 5) | share of answerable questions with ≥ 1 expected source in the top k | recall@3 ≥ 0.9 on our own corpora |
| **MRR** | mean of 1/rank of the first expected source (0 if absent in top 10) | ≥ 0.8 |
| **No-answer precision** | share of no-answer questions returning nothing above min-score | 1.0 |
| **Isolation** | cross-patient records returned | **0, a hard CI gate** |
| **Answer faithfulness: automatic** | per report: citation validity (all `[kb:]`/`[hist:]` resolve to this run's items) and kb-number violations (numbers in cited sentences found in the cited item) | 100% valid, 0 violations (ADR 0017 gate) |
| **Answer faithfulness: claim support** | for condition B (Gemini) only: each KB-cited sentence is labelled *supported / partially / unsupported* by the cited passage. **The student labels a sample of ≥ 30 sentences**, and an LLM judge labels all of them, so agreement with the student is reported too. | report the share supported; there is no gate, because the judge is itself an LLM |
| **Ablations** | vector-only vs hybrid; with vs without metadata filters; MiniLM vs bge-small (ADR 0019) | report recall@3 / MRR deltas |

Targets on our own project-authored corpora are easy by construction (we wrote both questions and notes). The doc says so, and guideline questions written before ingestion are the harder test.

---

## 9. Updated graph: where retrieval happens

```mermaid
flowchart TD
    START([run_week]) --> SG[scope_gate]
    SG -- ok --> LD["load_patient_week<br/>+ D-9 get_prior_weeks"]
    LD --> DQ[assess_data_quality]
    DQ --> AN[domain analyzers]
    AN --> DET["detect_anomalies<br/>(rules only, no KB)"]
    DET -- "LLM on and findings" --> INV["investigate (M3)"]
    INV -. "stretch: search_knowledge<br/>(shared collections only)" .-> KBS
    DET -- otherwise --> RC
    INV --> RC

    subgraph RC["retrieve_context (code)"]
        direction TB
        Q["build queries from state<br/>anomalies · DQ issues · metric names"]
        Q --> R1["explain: hybrid search<br/>agent_rules + clinical_guidelines"]
        Q --> R2["define: platform_docs<br/>(glossary)"]
        Q --> R3["recall: patient_history<br/>__run.patient_id only"]
        R1 & R2 & R3 --> GATE{"policy + isolation +<br/>expiry + min-score"}
    end

    KBS[("Chroma<br/>shared collections")] --> R1
    KBS --> R2
    KBH[("Chroma<br/>patient_history__&lt;id&gt;")] --> R3

    GATE --> AS["assemble_report<br/>reference_notes · history_notes · glossary"]
    AS --> WN["write_narrative<br/>cites [kb:] / [hist:]"]
    WN --> GR{"guardrail_check<br/>citations resolve · numbers · same patient"}
    GR -- "issues (≤ 3 tries)" --> WN
    GR -- pass --> HR["human_review (checkpoint)"]
    HR -.-> FIN["finalize: accepted?"]
    FIN -- "yes: history records" --> ING["upsert into<br/>patient_history__&lt;id&gt;"]
    ING --> KBH

    classDef kb stroke-width:3px
    class RC,KBS,KBH,ING,FIN kb
```

---

## 10. Open questions

For the professor:
- **Q1:** which clinical guideline sources (and is their licence compatible with a public repo)? *Carried over from architecture-v2.*
- **Q2:** is showing earlier *reviewed* weeks acceptable? This design also makes them **retrievable as text** by the agent for its own patient. *Extended.*
- **Q8 (new):** is code-enforced isolation (Chroma + four checks + test gate) acceptable for the prototype, or should we move to pgvector with database row-level security now?

For the student:
- **Q9 (new):** the repository has **no LICENSE file**. Choosing one (e.g. MIT for code, CC BY 4.0 for docs) determines what the `agent_rules` and `platform_docs` corpora can be shared under.

---

## 11. Changes to earlier decisions (to apply after approval)

| Document | Change |
|---|---|
| ADR 0012 | The KB gains a per-patient collection. The embedding default moves to ADR 0019, and storage details to ADR 0020. Status → "amended by 0018–0020". |
| ADR 0013 | SQLite stays the system of record. Accepted weeks are *also* indexed as history records in `patient_history__<id>`, rebuildable from SQLite. Reviewer comments are still never indexed or sent to the LLM. |
| aws-cross-cutting.md | KB-7 → "shared collections hold no patient data". KB-8 (multi-tenancy) → **applies** (§6). |
| architecture-v2.md §3–§5 | Graph diagram → §9 above. Tasks: week 8 task 5 (ingest) gains chunker and embedder per ADR 0018/0019; week 9 adds hybrid search and the retrieval test set; week 10 task 10 gains the history indexing. |
