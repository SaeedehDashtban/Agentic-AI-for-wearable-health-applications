# Gap analysis: our Prototype 1 against the AWS agentic-AI reference architecture

**Compares:**
- *us*: [`agent-graph-v1.md`](agent-graph-v1.md) plus `src/` at release `v0.1-prototype1` (commit `0d79330`);
- *reference*: [`aws-reference.md`](aws-reference.md), a summary of AWS Prescriptive Guidance, *Governing and architecting the diversity of agentic AI at scale* (2026).

**Stance:**
- We stay local and open-source.
- Each local choice is designed so it could later be swapped for the AWS-native service in the last column, behind the same interface.
- AWS service names in that column come only from the guidance. "—" means the guidance names no service for that role.
- Open-source equivalents are our own suggestions; the guidance names only LangFuse.

**Priority key:**
- **must:** needed for the project's own requirements (CLAUDE.md rules, design NFRs, or Prototype 2 scope) by the final presentation.
- **should:** strengthens the governance story at low cost. Do it if time allows.
- **won't:** out of scope for a single-agent, single-user, synthetic-data student project. It is a conscious omission that we can defend with the guidance's own advice: early-stage organizations should "focus on one or two pilot use cases and build only the necessary components" (p. 2).

---

## 1. Component table

### Applications layer

| AWS component | What we have now | Gap | Priority | Local / open-source implementation | AWS-native equivalent |
|---|---|---|---|---|---|
| **GenAI end-user app: Generative AI Digital Workspace** | Two CLIs: `python -m agent.run` produces the report and `python -m agent.review` records the clinician's decision. Output is `report.md` and `report.json`. | No UI for the clinician. The reviewer's "identity" is a free-text `--reviewer` string. | **should**, as a minimal review UI for the demo | A Streamlit or FastAPI + HTML page that lists runs awaiting review, shows the report and evidence, and submits accept, accept-with-edits or reject by calling the existing `review.finalize()`. | AWS Quick, or a custom-built app (pp. 16–18) |
| **GenAI end-user app: Coding Assistants** | Used for *development* (Claude Code), not part of the product. | None: not a product component. | **won't** | n/a | Kiro; Claude Code with Amazon Bedrock (pp. 16–18) |
| **Non-GenAI app: Enterprise applications** | The mock Technohealth API (`sandbox/api`, FastAPI, read-only, `127.0.0.1` only, dummy `X-API-Key`, fault injection, audit log). It stands in for the real platform behind `TechnohealthClient`. | No real system. Data flows only *to* the agent: the report is not written back anywhere, which is deliberate (CLAUDE.md rule 3). No event-driven trigger: runs are started by hand. | Real platform: **won't** (no access). Event trigger: **won't**. | Keep the mock. If a scheduled run is wanted for the demo, use a cron job or a `docker compose` service that calls `agent.run` weekly. | Amazon API Gateway, Amazon EventBridge (p. 21) |

### Agents layer

| AWS component | What we have now | Gap | Priority | Local / open-source implementation | AWS-native equivalent |
|---|---|---|---|---|---|
| **Agents** | One agent: a fixed plain-Python graph (`graph.py`) of single-purpose nodes. The LLM appears in only two nodes, `investigate` and `write_narrative` (ADR 0006, 0007). | None for our scope. | (done) | n/a | Agents hosted on AgentCore runtime (p. 23) |
| **Agent execution** | `run_week()` runs in-process, with nodes of the form `(state, ctx) -> updates`. The runner enforces declared reads and writes; a crash is caught and recorded as `node_crashed`. The circuit breaker (`llm_down`) degrades gracefully to templates (ADR 0011). Docker is used only for the sandbox. | The agent is not containerized. No isolation between runs beyond separate run directories. No long-running or async execution, which is not needed for a weekly batch. | **should**: containerize the agent | Add an `agent` service to `docker-compose.yml`: a non-root user, read-only filesystem except the run directory, network access only to `mock-api` and the LLM endpoint. | AgentCore runtime; Lambda; ECS/Fargate (p. 23) |
| **Agent registry and catalog** | No registry. The design doc and `agent.toml` describe the agent's purpose, tools and limits informally. | Nothing machine-readable records capabilities, owner, version, permissions, approval status or classification. | **should**: cheap, and directly illustrates governance area G1 | An `agent-card.yaml` (or JSON) checked into the repo: purpose, owner, version (git tag), granted tools (generated from `DEFAULT_GRANTS`), model, data classification ("synthetic only"), approval status, link to the eval report. CI validates it against a schema. | Agent registry and catalog (p. 23). The guidance names no service for the registry itself. |
| **Multi-agent coordination** | None. The design chose a single agent first (design §1.6, R2). | No agent-to-agent communication. | **won't**: no evaluation evidence that a second agent is needed | n/a. If ever needed, A2A or MCP between two local processes. | AgentCore memory, EventBridge, Step Functions, DynamoDB (p. 24) |
| **Agent quality and safety** | Strong:<br>• the `agent_eval` harness (P/R/F1 with Wilson CIs, decoys, stress cohort, error attribution);<br>• guardrail checks (schema, numbers, omission, forbidden terms, citations, questions, disclaimer, attention level);<br>• M2 reflection loop with external feedback;<br>• 305 offline tests in CI. | Evaluation runs by hand, not in CI. No regression gate on the eval numbers. Conditions B/C (real Gemini) have not been run. No LLM-as-judge for narrative quality (deliberately: the checks are code). | **must**: eval regression gate in CI (condition A is offline and ~0.3 s per patient). **should**: one pinned Gemini run (B) for the final report. | A CI step runs `python -m agent_eval run --condition A`. It fails if recall or precision on the dev cohort drops, or if guardrail violations are above 0. Results stay in `eval/reports/`. | AgentCore Evaluations; Bedrock Evaluations; Bedrock Guardrails; CloudWatch (pp. 24–25) |
| **Access control and authentication** | Per-node tool allowlists (`DEFAULT_GRANTS`), per-node call budgets, and a scope gate that pins the patient and window. Read-only tools only, with an audit record for every call. The sandbox uses a dummy API key. The LLM circuit breaker covers abnormal LLM behaviour. | No real identity: there is no user, reviewer or agent identity, and nothing propagates "who asked" through the chain. The API key is explicitly "NOT a security control". Authorization is in code rather than declarative policy. | Identity: **won't** for the agent itself. Reviewer identity: **should** (a named login if a review UI is built). Declarative policy: **should** | Express the tool grants as a policy file, e.g. YAML loaded by `ToolRegistry`, or Cedar via `cedarpy` if we want to mirror the AWS model. If a review UI exists, put basic auth or Keycloak OIDC in front of it so `reviewer` comes from the login, not a flag. | AgentCore Identity; AgentCore Gateway Interceptors; AgentCore Policy (Cedar); IAM / IAM Identity Center; Secrets Manager; CloudTrail (p. 25) |

### Core services layer

| AWS component | What we have now | Gap | Priority | Local / open-source implementation | AWS-native equivalent |
|---|---|---|---|---|---|
| **Model access: LLM Gateway (optional)** | One thin wrapper, `src/agent/llm.py`. It handles providers `mock`, `gemini` and `off`. It retries on 429/503/504 with exponential backoff, has an ordered model fallback list and per-model cooldown, and spaces calls for the free tier. The model is set only in `agent.toml`. | It is a library, not a shared service: no central quota or rate limiting across processes, and no cost dashboard. That is fine for one agent. | **won't** add a separate gateway (the guidance calls it optional; our wrapper already gives one swap point) | If ever needed, put LiteLLM proxy behind the same `LLMClient` protocol. | Guidance for Multi-Provider Generative AI Gateway (p. 28) |
| **Model access: Model providers / Self-hosted models** | Google Gemini (`google-genai`), free tier. A deterministic simulated LLM for offline runs. | No self-hosted model. The data-residency question for the free tier is open with the professor. | **should**: add an Ollama provider so a fully local run is possible if the professor rejects the free tier | An `OllamaLLM` class implementing `LLMClient` (`complete()`), selected by `provider = "ollama"`. | Amazon Bedrock; Amazon SageMaker (pp. 27–28) |
| **Model access: Guardrails** | Output guardrails in code (`guardrail_check`: numbers, forbidden diagnosis and treatment terms, omission, citations, schema, disclaimer). Input-side: prompts contain only computed facts, never raw streams (tested). | No input or prompt-injection screening. This is not needed while every prompt input is our own computed data. It **becomes needed in Prototype 2**, where retrieved knowledge-base text enters prompts. No PII redaction (synthetic data only). | Output guardrails: (done). Injection checks for retrieved text: **must** in P2 | In P2, treat retrieved passages as untrusted:<br>• delimit them and tell the model they are data;<br>• strip or flag instruction-like patterns;<br>• keep the existing rule that the LLM cannot change flags or numbers.<br>Optionally, the NeMo Guardrails or Guardrails AI library. | Amazon Bedrock Guardrails (p. 28) |
| **Tools: Tools** | Read-only tools D-1..D-6 (data, called by code) and I-1 `get_signal_window` (the only tool the LLM sees, budget 4). Each has a Pydantic input/output schema, typed errors, and scope checks against patient and window. | None for P1 scope. | (done) | n/a | AgentCore Gateway targets; AgentCore code execution and browser tools are not used (p. 33) |
| **Tools: Tools Gateway (with search capability)** | In-runtime pattern: `ToolRegistry` is an in-process gate that does existence, allowlist, budget, argument and output validation, plus audit. | No out-of-process gateway, no MCP, no tool search. | MCP server: **should**, since the course M3 covers MCP and the design §2.3 promised the tools "could be exposed through an MCP server later". Gateway with search: **won't** (seven tools don't need search). | Expose the same registry through a local MCP server using the official `mcp` Python SDK. Keep `ToolRegistry` as the enforcement point behind it, so allowlists and audit still apply. | AgentCore Gateway (native MCP, REST→MCP, centralized discovery) (p. 33) |
| **Tools: Tool Registry** | `ToolRegistry` plus `DEFAULT_GRANTS` in code. Every tool has a name, description and schemas. | Not exported as a catalog. No version field on tools. | **should** (pairs with the agent card) | Generate `docs/architecture/tool-catalog.json` from the registry (name, version, schemas, read-only flag, granted nodes) and check it in CI. | Tool registry in AgentCore Gateway (p. 33) |
| **Tools: Policies** | Allowlists, budgets and scope checks hard-coded in Python, and covered by tests. | Not declarative or reviewable by a non-programmer. | **should** (same item as the declarative policy under access control) | Load the policy file into `ToolRegistry`. | AgentCore Policy (Cedar); Gateway Interceptors (p. 25) |
| **Knowledge Bases** | Empty `src/knowledge/{ingest,store,retrieval}` folders. Prototype 2 scope (CLAUDE.md, design §1.6). | Everything: ingestion, embeddings, store, retrieval, citations, retrieval-quality evaluation. | **must** (Prototype 2 is the project's second deliverable) | Chroma (local), as in the CLAUDE.md tech defaults, with pgvector as an option. Sources must be public, citable documents. The design already requires citations (`evidence_ref`), so extend that to `source_doc` and `chunk_id`. Add retrieval metrics (hit rate, faithfulness) to `agent_eval`. Add lineage: store the source file hash and ingest date on each chunk. | Amazon Bedrock Knowledge Bases; OpenSearch Service; Aurora PostgreSQL with pgvector; S3 Vectors (pp. 34–35) |

### Cross-layer concerns

| AWS component | What we have now | Gap | Priority | Local / open-source implementation | AWS-native equivalent |
|---|---|---|---|---|---|
| **Observability** | Per-run JSON-lines audit: `run_started`, `node_started`, `route`, `tool_call`, `llm_call` (model, template SHA-256, prompt SHA-256, token counts, latency), `llm_error`, `guardrail`, `node_crashed`, `awaiting_review`. Also `llm_calls.jsonl`, a checkpoint `state.json` without raw rows, and eval reports with latency, tokens and cost. | Traces are files, not spans, so there is no trace viewer and no cross-run dashboard. No standard format: the CLAUDE.md tech defaults name LangSmith/OpenTelemetry. | **must**: OpenTelemetry spans (CLAUDE.md tech default). **should**: a viewer. | Wrap `run_week` and each node, tool call and LLM call in OpenTelemetry spans, reusing the audit fields as attributes. Export to the console or a file by default, and to Langfuse or Jaeger in `docker-compose` for the demo. Keep the JSONL audit as the compliance record. | AgentCore observability (OpenTelemetry export); CloudWatch; OpenSearch Service; Cost Explorer / Budgets (p. 38) |
| **Security (including IAM)** | Synthetic data only. `.env` is gitignored and `.env.example` has placeholders. The sandbox binds to `127.0.0.1` and mounts data read-only. Tools are read-only. Patient data is never logged. Prompts contain no raw rows (tested). | No secret scanning, even though design §1.5 promises "no secrets in repo (CI)". The real key was twice pasted into `.env.example` locally and caught by hand. No dependency or supply-chain audit. No encryption at rest, which isn't needed for synthetic data. | **must**: secret scanning in CI. **should**: dependency audit. Encryption and network policy: **won't** (synthetic, local). | Add `gitleaks` (GitHub Action) or a `detect-secrets` pre-commit hook. Run `pip-audit` in CI. | IAM / IAM Identity Center; Bedrock Guardrails; AgentCore Identity; KMS; Macie (p. 38) |
| **Discoverability** (text only in the guidance) | Covered informally by the README and design docs. | Same as the agent and tool catalog gaps above. | **should**: covered by the agent card and tool catalog | See the agent card and tool catalog rows. | Agent registry and catalog; AgentCore Gateway discovery |

---

## 2. Governance-scope areas (G1–G7 in `aws-reference.md` §3)

| Area | Where we stand |
|---|---|
| G1 Registry management | Partial: the in-code `ToolRegistry`. Agent card and tool catalog: **should**. |
| G2 LLM model management | Partial: one config file names the model and fallbacks, and every call records which model answered. No lifecycle or deprecation tracking. Acceptable for one model family. |
| G3 Quality control and approval | Strong: eval harness, guardrails, tests in CI, human review of every report (ADR 0009). The gap is the eval regression gate in CI (**must**). |
| G4 Platform standards | Partial: Docker, versioned prompts with a lock file, ADRs. MCP not yet used (**should**). |
| G5 Shadow AI | **won't**: an organizational concern, not applicable to a single-team project. |
| G6 Access and agent permissions | Partial: per-node allowlists, budgets and scope gate. No identities (**won't**, except reviewer identity: **should**). |
| G7 Lineage and audit | Strong for one run: the audit log reconstructs every tool and LLM call, and finalize refuses a report that differs from the checkpoint (review C2). The gap is that lineage for P2 knowledge-base chunks is still to be built (**must**, with the KB). |

---

## 3. Summary

**Must** (before the final presentation):
1. Knowledge base with citations and lineage (Prototype 2).
2. Prompt-injection handling for retrieved text (Prototype 2).
3. OpenTelemetry tracing.
4. Eval regression gate in CI.
5. Secret scanning in CI.

**Should**, ordered by value per effort:
1. Agent card and tool catalog.
2. Declarative tool policy.
3. Containerized agent.
4. MCP server over the existing registry.
5. Minimal review UI with a named reviewer.
6. Ollama provider.
7. `pip-audit`.
8. One pinned Gemini evaluation.

**Won't** (each a conscious omission):
- separate LLM gateway;
- tool search;
- multi-agent coordination;
- real identities for the agent;
- event-driven triggers;
- encryption and network isolation;
- shadow-AI governance.

**Why the mapping holds:** every local choice above sits behind an interface we already have:
- `LLMClient` for model access;
- `ToolRegistry` for tools and policies;
- `TechnohealthClient` for the enterprise system;
- `AuditLog` for audit and observability.

So moving to the AWS-native column would replace an implementation, not the graph.
