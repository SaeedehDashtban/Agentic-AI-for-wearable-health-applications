# Tutorial 04: AWS agentic-AI patterns we adopt

These are three small, runnable examples of patterns from the AWS Prescriptive Guidance *Governing and architecting the diversity of agentic AI at scale* (2026), built on our health use case with synthetic data. Each one previews a Prototype 2 component, so the idea can be learned and tested in isolation before it goes into `src/agent/`.

- **Background:** [aws-reference.md](../../docs/architecture/aws-reference.md) (what the guidance defines), [aws-gap-analysis.md](../../docs/architecture/aws-gap-analysis.md) (what we lack) and [architecture-v2.md](../../docs/architecture/architecture-v2.md) (the Prototype 2 target).
- **Sources:** the guidance describes patterns, not code. All code here is our own. No course lab code is used.

| # | Pattern | AWS component (guidance pages) | Shows | Becomes, in Prototype 2 |
|---|---|---|---|---|
| 1 | [Policy-enforcing tools gateway](01_policy_gateway/) | Tools gateway, AgentCore Policy and Gateway Interceptors (pp. 25, 30–33) | Default-deny `policy.toml`; a principal on every call; request and response interceptors; budget and scope; an audit of every allow or deny | ADR 0015, ADR 0016: `ToolRegistry` reads `policy.toml` (week 8) |
| 2 | [OpenTelemetry tracing](02_tracing/) | Cross-layer observability (pp. 37–38) | One run = one trace; one span per step; GenAI attributes; guardrail events; error spans; no patient values in spans | ADR 0014: spans in `run_week` (week 8) |
| 3 | [Guarded RAG loop](03_rag_loop/) | Knowledge bases (p. 36), guardrails (p. 28) | Allowlist + injection scan + hash lock; similarity search; cited answer; grounding check with a revise loop | ADR 0012, ADR 0015: `retrieve_context` node (weeks 8–9) |

## Run everything

From the repo root, with the venv active (`pip install -r requirements.txt`; `opentelemetry-sdk` is new):

```bash
pytest tutorials/04_aws_patterns                                   # 50 tests, offline, < 2 s
python tutorials/04_aws_patterns/01_policy_gateway/run_policy_gateway.py
python tutorials/04_aws_patterns/02_tracing/run_tracing.py
python tutorials/04_aws_patterns/03_rag_loop/run_rag_loop.py --llm hallucinating
python tutorials/04_aws_patterns/03_rag_loop/run_rag_loop.py --poison
```

## How the three fit together

```mermaid
flowchart LR
    A["agent node"] -->|"tool call + Principal"| GW["1 · tools gateway<br/>policy.toml"]
    A -->|"flag → query"| RAG["3 · guarded RAG<br/>allowlist · lock · scan"]
    RAG --> LLM["LLM"] --> CHK["grounding check"]
    GW --> AUD[("audit")]
    A -.-> TR["2 · tracing<br/>one span per step"]
    GW -.-> TR
    RAG -.-> TR
```

They share three rules:
- **Synthetic data only.**
- **Code checks what the LLM produces,** in line with the M2 external-feedback pattern.
- **Logs and spans never hold patient values.** The tests check this.
