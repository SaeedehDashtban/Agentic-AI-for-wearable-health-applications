# ADR 0012: A curated, version-locked knowledge base, retrieved by code after detection

- **Status:** proposed (2026-12-14); **amended by ADRs 0018–0020** (2026-12-14, approved by the student). Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.1. Full design: [knowledge-base.md](../architecture/knowledge-base.md).

> **Amendments (2026-12-14):**
> 1. **Collections:** the KB now has three shared collections (`clinical_guidelines`, `agent_rules`, `platform_docs`) **and one per-patient collection**, `patient_history__<id>`, holding code-generated records of clinician-accepted weeks (knowledge-base.md §3). The original rule "the KB holds no patient data" now applies to the **shared** collections only. Per-patient isolation is designed in knowledge-base.md §6.
> 2. **Chunking** → ADR 0018. **Embedding model** → ADR 0019 (`bge-small-en-v1.5`, local, confirmed by a MiniLM ablation), replacing `all-MiniLM-L6-v2` below. **Vector store** → ADR 0020 (Chroma behind a `VectorStore` interface).
> 3. **Retrieval** adds hybrid BM25 + vector search (kept only if the evaluation shows a gain), a minimum score, and expiry filters (knowledge-base.md §5).
> The text below is the original decision, kept for the record.

## Context
Prototype 2 must ground the report's reasoning in a knowledge base (CLAUDE.md project goal; design requirement R7). Three risks shape the design:
- the LLM inventing clinical claims;
- RAG poisoning and prompt injection through retrieved text (state-of-the-art §8);
- grounding that changes *which* anomalies are flagged, which would break the P1 evaluation baseline and the rule-based-detection decision (ADR 0008).

## Options
1. **LLM-driven RAG:** the LLM writes queries and decides when to retrieve, e.g. as a tool in `investigate`. More "agentic", but non-deterministic, harder to evaluate, and the LLM sees free text it could be steered by.
2. **Code-driven retrieval:** a node builds one query per anomaly and per data-quality issue from structured fields, then retrieves from an allowlisted corpus. The LLM only *uses* the passages in the narrative.
3. **No vector store:** a static lookup from rule id to explanatory text. Simplest, but it is not retrieval, and it misses the Prototype 2 learning goal.

**Store:** Chroma (local, in the CLAUDE.md tech defaults) vs pgvector (needs Postgres). **Embeddings:** a local model vs the Gemini embedding API, which would send the corpus to Google.

## Decision
**Option 2**, with:
- **Corpus:**
  - a curated folder `knowledge/corpus/` with a `MANIFEST.yaml` recording source, license, version, sha256 and tags;
  - `knowledge/LOCK.json` pins each chunk hash, and only locked chunks are retrievable;
  - seed content is our own notes describing our rules, data-quality types and device caveats;
  - clinical sources are added only when the professor names them and their license allows it.
- **Store and embeddings:** Chroma `PersistentClient`, rebuilt from the corpus (`data/kb/`, gitignored). Local `all-MiniLM-L6-v2` embeddings; a deterministic hash embedder in tests.
- **Node:** `retrieve_context` runs after `detect_anomalies` and `investigate`, before `assemble_report`. Retrieval is metadata filter + top-3 similarity per query, capped at 8 passages per report.
- **Report:** code fills `reference_notes[]`. The narrative may cite `[kb:doc#n]`, and the guardrail checks every citation (ADR 0015).
- Option 1 is kept as a possible stretch goal: a `search_knowledge` tool in `investigate`, under the same policy.

## Consequences
- **Positive:**
  - grounding cannot add, remove or change flags, so P1 detection metrics carry over unchanged (checked in CI, ADR 0017);
  - it works with the LLM off;
  - retrieval quality is measurable against gold labels;
  - the corpus allowlist and lock limit poisoning to what we commit.
- **Negative:**
  - the metadata filter makes retrieval partly rule-based, so its precision is flattering; an ablation without the filter is reported;
  - the seed corpus explains *our* rules rather than clinical knowledge until Q1 is answered;
  - the first run downloads the embedding model;
  - *(amendment)* with `patient_history`, the KB holds per-patient data, so multi-tenancy isolation applies. Isolation is code-enforced in Chroma (ADR 0020); professor question Q8 asks whether that is acceptable.
- **AWS mapping:** Amazon Bedrock Knowledge Bases; OpenSearch / Aurora pgvector / S3 Vectors (guidance pp. 34–35).
