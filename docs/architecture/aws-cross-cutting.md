# Knowledge bases and their cross-cutting concerns in the AWS guidance

**Source:** AWS Prescriptive Guidance, *Governing and architecting the diversity of agentic AI at scale* (2026). Local copy: `papers/govern-architect-agentic-ai.pdf`. Page numbers are the document's printed numbers.

**Scope:**
- Everything the guidance says about **knowledge bases (KBs)**, plus what it says about the concerns it ties to them: data governance, access control, freshness, observability and security.
- The guidance has no separate "cross-cutting concerns" document. It has a "Cross-layer concerns" section (pp. 36–38, observability and security) and a knowledge-bases section (pp. 34–36). Other passages mention KBs too. All of them are collected here.
- Quotes are verbatim; the rest is close paraphrase. Where the guidance is silent, this file says **not in the sources**.
- §3 turns this into requirements for our KB component (ADR 0012). Those requirements are *our* reading of the guidance applied to our project, and each one cites the passage it rests on.

Related: [aws-reference.md](aws-reference.md) (all layers), [architecture-v2.md](architecture-v2.md) §4.1 (our KB design), [ADR 0012](../decisions/0012-knowledge-base.md).

---

## 1. What a knowledge base is and does

| Topic | What the guidance says | Page |
|---|---|---|
| **Role in the architecture** | One of three core-service components. It "provides access to enterprise data through knowledge bases that can leverage vector stores, graph storage, and provide interfaces for semantic information retrieval". It "is required for retrieval-augmented generation (RAG) implementations." | 14 |
| **Why agents need it** | Agents "retrieve information from knowledge sources" (p. 14) and "retrieve information from knowledge bases" (p. 22), alongside LLMs, tools and memory. | 14, 22 |
| **Purpose of RAG** | RAG lets agents "ground their responses in factual, up-to-date information from organizational data sources, reducing hallucinations and enabling domain-specific intelligence without requiring model retraining." | 34 |
| **How RAG works** | "Agents retrieve relevant information from a knowledge base through semantic search, then provide that retrieved context to the LLM to generate grounded responses." | 34 |
| **Integration workflow** | "The agent analyzes the user request and formulates retrieval queries. The knowledge base performs a similarity search, returning relevant documents or passages with relevance scores. Retrieved information is ranked and assembled into context for the LLM prompt. The LLM generates responses grounded in the retrieved knowledge, with citations to source documents." | 36 |
| **Pipeline stages** | A managed KB handles "document ingestion, chunking, embedding generation, vector storage, and retrieval", automating "the entire workflow from data sources through to context-enhanced LLM prompts". | 35 |
| **Where KB data comes from** | Enterprise applications can be indexed by "semantic transformation": unstructured data (text, audio, video) turned into "generative AI-friendly semantic representations using embeddings and vector databases". "Knowledge graphs" represent complex relations "via graphs and ontologies". | 20–21 |
| **Choosing a store** | **Vector databases**, chosen "based on specific requirements":<br>• OpenSearch Service, for full-text plus vector search integrated with analytics and observability;<br>• Aurora PostgreSQL with pgvector, when vectors "coexist with transactional data";<br>• S3 Vectors, for massive scale at low cost.<br>**Graph databases**, "for use cases where connections between data entities are central":<br>• Bedrock Knowledge Bases with GraphRAG, which combines vector search with graph traversal;<br>• Neptune Analytics;<br>• Neptune.<br>**Supporting services:** S3 for document storage, Lambda for custom retrieval logic and preprocessing, Kendra for enterprise search. | 35–36 |
| **Managed vs custom** | Managed services such as Bedrock Knowledge Bases bring "platform-specific capabilities". This is one factor in the model-access pattern decision. | 27 |

**Not in the sources:**
- chunk size or chunking strategy;
- which embedding model to use;
- how many passages to retrieve;
- re-ranking methods;
- how to build retrieval queries, beyond "the agent … formulates retrieval queries".

---

## 2. Related concerns, as the guidance ties them to knowledge bases

### 2.1 Data governance: lineage, attribution, documentation

| Concern | What the guidance says | Page |
|---|---|---|
| **Lineage in the KB** | The KB layer needs "data lineage tracking from source documents through retrieval to agent responses, enabling transparency and compliance." | 36 |
| **Source attribution** | "Source attribution mechanisms enable citing source documents in agent responses, supporting verification and compliance requirements." The integration workflow ends with responses "with citations to source documents". | 36 |
| **Lineage in general** | Agent and tool invocations must be "logged with sufficient detail to reconstruct the complete chain of actions". Lineage policies "must balance comprehensiveness with performance, storage, and privacy". The goal is to know "how and why" a result was produced "without necessarily logging all the intermediate steps". | 10 |
| **Documenting data access** | Central agent registries record, among other things, each agent's "data access patterns". | 7 |

### 2.2 Access control

| Concern | What the guidance says | Page |
|---|---|---|
| **Least privilege** | The KB component "provides role-based access control … for the data to enforce least privilege and need-to-know principles." | 14 |
| **Aligned with the source** | "Access control must ensure knowledge base permissions align with source data access policies, with agents respecting organizational data boundaries." | 36 |
| **Multi-tenancy** | "For shared knowledge bases, multi-tenancy isolation ensures proper data segregation and access control across organizational boundaries." | 36 |
| **Agents as proxies** | Access governance must "prevent users from exploiting agents as proxies to access information or systems they lack direct permission to use". Invocations must respect "the user's access rights, to avoid unauthorized access to data". | 9 |
| **Permission-aware access** | One data-access pattern for enterprise data is "data access that respects user authorization contexts". The user's identity should be preserved when agents act on their behalf, e.g. with "on-behalf-of tokens". | 20–21 |

### 2.3 Freshness, retention and lifecycle

| Concern | What the guidance says | Page |
|---|---|---|
| **Up-to-date grounding** | RAG grounds responses in "factual, up-to-date information". | 34 |
| **Index synchronization** | "Data retention and lifecycle management requires synchronization between source data updates and vector index refreshes, with policies for data deletion and archival." | 36 |

**Not in the sources:** refresh frequencies, staleness limits, or how to detect a stale index.

### 2.4 Quality and evaluation

| Concern | What the guidance says | Page |
|---|---|---|
| **Monitoring retrieval quality** | "Organizations monitor retrieval quality metrics including relevance scores and retrieval accuracy to ensure knowledge base effectiveness." | 36 |
| **Evaluation tooling** | Bedrock Evaluations can "evaluate LLMs and semantic retrieval systems using programmatic metrics, human evaluators and LLM-as-judge." | 25 |
| **Quality gates** | Agent evaluation covers "functional correctness, response quality, safety boundaries, and alignment with organizational policies before deployment", calibrated to the application's risk. | 8 |

### 2.5 Observability (cross-layer)

| Concern | What the guidance says | Page |
|---|---|---|
| **Tracing includes KBs** | Observability includes "end-to-end request tracing across agents, LLMs, tools, and knowledge bases". | 37 |
| **Quality monitoring** | It also includes monitoring "response accuracy, hallucination rates, and guideline compliance", plus performance, cost attribution and usage analytics. | 37 |
| **Cross-layer principle** | Observability and security "must be integrated throughout the entire system rather than treated as isolated components." | 36 |
| **Search and observability** | OpenSearch is "ideal when search must integrate with analytics and observability use cases". | 35 |

### 2.6 Security (cross-layer)

| Concern | What the guidance says | Page |
|---|---|---|
| **Data protection in KBs** | Security includes "data protection safeguarding sensitive information in inputs, outputs, and knowledge bases". | 38 |
| **Sensitive-data discovery** | Amazon Macie: "automated discovery and protection of sensitive data in knowledge bases". | 38 |
| **Prompt security** | Security includes "prompt security preventing injection attacks and manipulation". Guardrails, required "regardless of pattern", must "validate inputs and outputs to prevent prompt injection". | 38, 28 |
| **Supply chain** | Security includes "supply chain security validating models and dependencies". | 38 |
| **Model approval** | Model approval considers "data residency requirements". This is relevant because retrieved KB text is sent to the model. | 8 |

**Not in the sources:**
- prompt injection through *retrieved documents* specifically; the guidance discusses injection in general only;
- RAG or corpus poisoning;
- encryption specific to KBs, beyond KMS for data "at rest and in transit" (p. 38).

---

## 3. Requirements this implies for our KB component

**Context:**
- Our KB (ADR 0012, architecture-v2 §4.1) is a curated corpus of project-authored notes, and later possibly public clinical references.
- It is read by a `retrieve_context` node and stored in a local Chroma index.
- It holds **no patient data**: patient data stays in the mock Technohealth API.
- Some requirements therefore apply in a reduced form. The "In our design" column says where each one is already covered (✅), partly covered (◐), or a new gap (➕).

| ID | Requirement for our KB | Rests on (p.) | In our design |
|---|---|---|---|
| **KB-1** | Retrieval is RAG: retrieve passages by semantic similarity with relevance scores, rank them, and assemble them into the LLM prompt. The narrative is generated from that context. | 34, 36 | ✅ ADR 0012 (`retrieve_context`, top-k, scores) |
| **KB-2** | Every KB-derived statement in a report cites its source passage (`[kb:doc#n]`), and code checks that each citation resolves. | 36 | ✅ ADR 0012 + ADR 0015 (`kb_citations`, `kb_numbers`) |
| **KB-3** | **Lineage from source to response:** each chunk records document, source, version and hash. Each run records which chunks were retrieved and used, *and which corpus version (LOCK hash) was active*, so any sentence can be traced to a source document. | 36, 10 | ◐ chunk ids and hashes are planned. ➕ Record the LOCK-file hash on each run (audit + span) and in `reference_notes`. |
| **KB-4** | **Lineage stays proportionate:** log chunk ids, scores and hashes, not passage text, per run. The passage text can always be recovered from the locked corpus version. | 10 | ➕ State this in ADR 0012/0014. Span and audit fields use ids, not text. |
| **KB-5** | **Least privilege and need-to-know:** only the `retrieve_context` node (and, if the stretch tool is added, only `investigate`) may query the KB. Access is declared in `policy.toml` and audited like any tool call. | 14, 9 | ◐ ADR 0015 covers tools. ➕ Add the KB as a resource in `policy.toml` grants. |
| **KB-6** | **Permissions aligned with the source:** each corpus document carries a data classification and license in `MANIFEST`. Only documents classified as publishable (public or project-authored) may be ingested, because the repo and its outputs are public. | 36 | ◐ the manifest has source and license. ➕ Add a `classification` field and an ingest check. |
| **KB-7** | **No proxy access to patient data:** the **shared** collections must never contain patient data, so retrieval cannot become a side channel around the patient scope enforced on tools. Ingest into shared collections rejects documents with patient-identifier patterns (e.g. `SYN-\d+`, dates with times) or raw data tables. *(Amended 2026-12-14: patient data now lives only in the per-patient `patient_history__<id>` collections, see knowledge-base.md §3.)* | 9, 38 | ➕ New: an ingest-time sensitive-data scan (our stand-in for the Macie role). |
| **KB-8** | **Multi-tenancy isolation:** *(amended 2026-12-14)* **applies.** Patient history is stored per patient (`patient_history__<id>`), and a run can only retrieve its own patient's records. Enforcement: separate collections, a policy grant, a patient-id check on every result, and a guardrail on `hist:` citations, plus a cross-patient test that is a hard CI gate. | 36 | ✅ knowledge-base.md §6; ADR 0020 (code-enforced; Q8 asks the professor whether that suffices) |
| **KB-9** | **Freshness and synchronization:** the index is always rebuilt from the corpus. A run refuses to use an index whose LOCK hash differs from the corpus's current LOCK (stale index). | 34, 36 | ◐ rebuild and lock are planned. ➕ Add the stale-index check at run start. |
| **KB-10** | **Deletion and archival:** removing a document from `MANIFEST` removes its chunks from the next index build. Earlier corpus versions stay recoverable from git history, so past reports remain explainable (KB-3). | 36 | ◐ follows from rebuild-from-corpus. ➕ Write it down as the retention policy. |
| **KB-11** | **Retrieval-quality monitoring:** measure relevance and retrieval accuracy (precision@k and recall@k against gold labels) in the evaluation harness, and gate CI on it. | 36, 25, 8 | ✅ ADR 0017 |
| **KB-12** | **Traceable:** retrieval is a span in the run trace, with query id, chunk ids, scores, latency and corpus version, but no passage text. | 37, 36 | ◐ ADR 0014 has a `retrieve` span. ➕ Add corpus version and the no-text rule. |
| **KB-13** | **Hallucination monitoring:** report how often KB-grounded statements fail the grounding check (invalid citations, unsupported numbers), per run and in the evaluation. | 37 | ✅ ADR 0017 (citation validity, kb-number violations) |
| **KB-14** | **Input validation against prompt injection:** retrieved text is treated as untrusted input to the LLM. It is validated at ingest (scan + lock) and quoted as data in the prompt. | 38, 28 | ✅ ADR 0015. *Note: the guidance requires injection protection in general. Applying it to retrieved text is our design choice; the guidance doesn't say it.* |
| **KB-15** | **Supply chain:** the embedding model and the vector-store library are dependencies. Pin their versions, and record the embedding model name and version in the LOCK file, so the same corpus always produces the same index. | 38 | ➕ New. |
| **KB-16** | **Data residency for retrieved text:** passages sent to Gemini must be publishable (KB-6). Embeddings are computed locally, so the corpus never leaves the machine for indexing. | 8, 38 | ✅ ADR 0012 (local embeddings). The KB-6 check makes it enforceable. |
| **KB-17** | **Registry entry:** the agent card lists the KB as a data source (corpus path, classification, LOCK hash), documenting the agent's "data access patterns". | 7 | ➕ Add to the agent card (ADR 0016). |

**Gaps to fold into the week-8 and week-9 tasks:**

| Gap | Requirement | Task |
|---|---|---|
| LOCK hash recorded on runs | KB-3 | 6 |
| KB in `policy.toml` | KB-5 | 2 |
| `classification` field + check | KB-6 | 5 |
| Patient-data scan at ingest | KB-7 | 5 |
| Stale-index check | KB-9 | 6 |
| Retention policy text | KB-10 | ADR 0012 |
| Span fields | KB-12 | 4 |
| Pinned embedding model in LOCK | KB-15 | 5 |
| Agent-card entry | KB-17 | 3 |

None of them changes the architecture. They are small additions to tasks already planned in architecture-v2 §5. If you agree, I'll update ADR 0012 and §5 accordingly.
