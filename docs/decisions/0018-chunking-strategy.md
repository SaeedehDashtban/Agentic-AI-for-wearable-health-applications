# ADR 0018: Heading-aware chunking, at most 350 tokens, atomic history records

- **Status:** accepted by the student (2026-12-14). Part of [knowledge-base.md](../architecture/knowledge-base.md) §4. Amends ADR 0012 ("chunk by heading, about 200–400 tokens").

## Context
Chunks are what gets embedded, retrieved, quoted to the LLM and cited in the report. Our content has three shapes:
- **short, well-structured notes**: `agent_rules`, `platform_docs`, each with a few `##` sections;
- **long documents**: clinical guidelines, once chosen (Q1), with nested headings, tables and long sections;
- **small factual records**: `patient_history`, one finding per record.

Constraints:
- the embedding model reads at most 512 tokens (ADR 0019), and text beyond that is silently truncated;
- the prompt budget is ≤ 30k input tokens per run (design NFR), with up to 8 shared passages + 6 history records;
- citations must point to a span a clinician can check.

## Options
1. **Fixed-size windows** (e.g. 512 tokens, 20% overlap). Simple, but it cuts mid-sentence and mid-table, and a citation then points to an arbitrary slice.
2. **Heading-aware with a size cap:** one chunk per section if it is small enough; longer sections split on paragraph boundaries, with a little overlap.
3. **Semantic chunking** (split where embedding similarity between sentences drops). Adaptive, but non-deterministic across model versions, harder to test, and of little benefit on our already-structured notes.
4. **Whole documents.** Our rule notes would fit, but guidelines would not, and retrieval loses precision.

## Decision
**Option 2**, with per-collection settings:

| Collection | Rule | Size |
|---|---|---|
| `agent_rules`, `platform_docs` | one chunk per `##` section | sections are written to be ≤ 350 tokens; ingest warns if not |
| `clinical_guidelines` | split on headings. A section ≤ 350 tokens is one chunk. Longer sections are split on paragraph boundaries into 250–350-token chunks with ~50 tokens of overlap. A table is never split; a table over 350 tokens becomes its own chunk, with a warning. | target 250–350 tokens |
| `patient_history` | **one record = one chunk**, no splitting or overlap | ~30–80 tokens |

- Each chunk is prefixed with its heading path ("High heart rate at rest › Why it can fire without a problem"). The heading carries the topic, which helps both lexical and vector search.
- Token counts use the embedding model's tokenizer.
- `chunker_version` is recorded in the LOCK. Changing it forces a full re-ingest (knowledge-base.md §4).

**Why 350:**
- It stays well under the model's 512-token window, so the heading prefix and the query instruction never push text into truncation.
- It is about one coherent idea per chunk, which is what a citation should point to.
- 8 passages × 350 ≈ 2.8k tokens of context, about 10% of the prompt budget.

**Why ~50 tokens of overlap, and only inside long sections:** it keeps a sentence that spans a split retrievable from either side. Section boundaries are natural topic breaks, so they get no overlap, which avoids near-duplicate hits.

## Consequences
- **Positive:**
  - deterministic: same input gives the same chunks, so the LOCK hashes are stable;
  - every citation maps to a named section a reviewer can find;
  - history records are exact facts with no partial overlap.
- **Negative:**
  - depends on documents having usable headings; badly converted PDFs need cleaning (an ingest warning flags sections over the cap);
  - 350 tokens is a starting value, not tuned. The ablation in knowledge-base.md §8 can test 200 vs 350 on the dev split once guidelines exist.
- **AWS mapping:** Bedrock Knowledge Bases performs "chunking" as part of managed ingestion (guidance p. 35). Its strategies and sizes are not in our sources.
