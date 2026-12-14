# ADR 0019: A local embedding model (bge-small-en-v1.5), confirmed by evaluation

- **Status:** accepted by the student (2026-12-14). Part of [knowledge-base.md](../architecture/knowledge-base.md) §4. Amends ADR 0012, which named Chroma's default model.

> **Amendment (2026-12-14, implementation, approved by the student):**
> - **Runtime: `fastembed` instead of `sentence-transformers`.** It runs the same model through ONNX on the CPU, with no PyTorch. It loads `Qdrant/bge-small-en-v1.5-onnx-Q`, a **quantized ONNX conversion** of `BAAI/bge-small-en-v1.5`, not the original weights, so scores can differ slightly from the reference model. The week-9 comparison against MiniLM measures retrieval quality either way.
> - **Verified on install** (model card facts now checked): 384-dimensional, L2-normalized vectors; separate `query_embed` and `passage_embed`. Download size about 64 MB into `data/kb/models/` (gitignored).
> - **Pinned revision:** the embedder name recorded with every chunk and in each `LOCK.json` includes the downloaded snapshot, e.g. `BAAI/bge-small-en-v1.5@qdrant/bge-small-en-v1.5-onnx-q:aa8f8b060edb`.
> - **Observation for week 9:** similarities on our corpus fall in a narrow high band. Answerable questions score 0.74–0.86, but an out-of-scope question ("what dose of beta blocker…") still scored 0.64. The minimum-score threshold (knowledge-base.md §5) must therefore be calibrated on the test set; a fixed value like 0.5 would not filter anything.

## Context
Every chunk and every query is embedded, and retrieval quality depends on it. Requirements:
1. **Local:** the corpus and, now, the patient-history records must not be sent to an external API just to be indexed (KB-16; AWS guidance p. 8 on data residency).
2. **Offline tests:** tests use a deterministic stand-in embedder (CLAUDE.md rule 5).
3. **CPU-friendly and small:** runs on a student laptop and in Docker without a GPU.
4. **Long enough input window** for 350-token chunks plus the heading prefix (ADR 0018).
5. **English** clinical and technical text, with terms like "resting heart rate", "EDA" and "coverage".
6. **Pinned and recorded:** model id and revision go into the LOCK, and a model change forces a full re-embed (KB-15).

Facts about the candidate models below are taken from their published model cards. They will be **re-verified when installed in week 8**; nothing here was measured yet.

## Options
| Model | Size / dims | Input window | Licence | Notes |
|---|---|---|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` | ~22M params / 384 | 256 word pieces (trained on 128) | Apache-2.0 | Chroma's default; fast. The window is **too short** for 350-token chunks, so text would be truncated. |
| **`BAAI/bge-small-en-v1.5`** | ~33M / 384 | 512 | MIT | Built for retrieval; uses a short instruction prefix on queries; still CPU-friendly |
| Larger general models (e.g. bge-base, ~110M / 768) | bigger | 512 | varies | Likely better, but 3–4× slower on CPU, and the corpora are small |
| Biomedical-domain models | varies | varies | varies | Could help with guideline vocabulary, but it is unknown whether they help on our mostly operational text. Worth an ablation once guidelines exist. |
| Gemini embedding API | n/a | n/a | Google terms | Sends corpus and history text to Google, and needs a network and a key for every ingest. Violates requirement 1. |

## Decision
- **Default: `BAAI/bge-small-en-v1.5`**, run locally through `sentence-transformers`. It meets requirements 1–4: a 512-token window, built for retrieval, small.
- **Query side:** the model's retrieval instruction prefix. **Document side:** no prefix.
- **Pinned** to a specific model revision, recorded in `knowledge/LOCK.json`.
- **Evaluation decides, not this ADR.** In week 9 the retrieval test set (knowledge-base.md §8) is run with bge-small and with MiniLM as the baseline, on the **dev** split. bge-small stays unless MiniLM matches it on recall@3 and MRR. The result is reported either way.
- **Tests** use a deterministic hash embedder behind the same `Embedder` interface (as in `tutorials/04_aws_patterns/03_rag_loop`).
- **Offline fallback:** if the model cannot be downloaded, `knowledge.ingest` stops with a clear message. It does not silently switch models, because mixed vectors are not comparable.

## Consequences
- **Positive:**
  - no text leaves the machine for indexing;
  - deterministic, pinned and reproducible;
  - small enough for CI if we ever embed there (we won't: CI uses the hash embedder).
- **Negative:**
  - a one-time model download (tens of MB);
  - adds `sentence-transformers`, which pulls in a deep-learning runtime as a sizeable dependency;
  - general-domain English, so clinical vocabulary in future guidelines may embed less well, which the hybrid BM25 leg partly compensates for (knowledge-base.md §5).
- **AWS mapping:** Bedrock Knowledge Bases handles "embedding generation" (guidance p. 35). Which embedding models it offers is not in our sources.
