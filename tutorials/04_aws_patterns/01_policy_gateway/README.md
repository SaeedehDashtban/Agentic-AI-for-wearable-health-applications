# Pattern 1: A policy-enforcing tools gateway

**Source:** AWS Prescriptive Guidance, *Governing and architecting the diversity of agentic AI at scale*. See [aws-reference.md](../../../docs/architecture/aws-reference.md) for the full summary.
- Core services, tools: the "tools gateway pattern", pp. 30–33.
- Agents layer, access control and authentication: AgentCore Gateway Interceptors and AgentCore Policy, p. 25.

**Used in our project:** ADR 0015 (policy and guardrail layer) and ADR 0016 (identity for tool access), week 8.

## Concept

The guidance describes three ways an agent can reach tools:
1. **In-runtime:** inline function calls.
2. **Direct remote:** for example MCP, with no intermediary.
3. **Tools gateway:** "a centralized gateway service manages tool discovery, security, versioning, and invocation" (p. 30).

The gateway is where governance can be **enforced** rather than hoped for. The guidance lists what it delivers: access control policies ("which agents can invoke specific tools"), usage tracking and audit logs, version management, quality validation, and discovery (p. 32).

This example builds a minimal gateway for our use case. It has two read-only heart-rate tools over synthetic patients and one declarative [`policy.toml`](policy.toml). The key idea is **default deny**: a call succeeds only if the policy explicitly grants it.

```mermaid
flowchart LR
    A["Agent node<br/>(Principal: agent_id, node,<br/>run_id, patient, on_behalf_of)"] --> G
    subgraph G["ToolsGateway"]
        direction TB
        C1["1. tool exists?"] --> C2["2. agent registered?"]
        C2 --> C3["3. node granted tool?"]
        C3 --> C4["4. budget left?"]
        C4 --> RI["5–6. request interceptor<br/>args schema · patient scope · window size"]
        RI --> T["7. tool (read-only)"]
        T --> RO["8. response interceptor<br/>redact · truncate"]
    end
    P[("policy.toml")] -.-> G
    G --> AU[("audit.jsonl<br/>who · what · allow/deny · reason<br/>(never returned data)")]
    RO --> A
```

| Gateway part | AWS term (guidance) | Here |
|---|---|---|
| `Principal` | identity propagation "from users through agent chains" (p. 25) | agent id, node, run, patient and requester. **Asserted, not authenticated.** |
| `policy.toml` grants and scope | AgentCore Policy (Cedar), "fine-grained authorization" (p. 25) | node → tools + budget; same-patient only; max 4-hour window |
| request and response interceptors | AgentCore Gateway Interceptors: "evaluate, filter, manipulate and block" tool calls and responses (p. 25) | Pydantic argument schemas (extra fields forbidden), scope checks, field redaction, row truncation |
| `list_tools` | centralized discovery (p. 33) | a node sees only the tools it is granted |
| audit log | "usage tracking and audit logs" (p. 32), "audit trails of agent decisions" (p. 25) | one JSONL record per call, allowed or denied, with the reason |

**Differences from our Prototype 1 `ToolRegistry`** (`src/agent/tools/registry.py`):
- Prototype 1 already does checks 1, 3, 4, 5 and the audit.
- This example adds what ADRs 0015 and 0016 plan for week 8: grants in a **file** instead of code, a **principal** on every call, an agent-registration check, and a **response** interceptor.

## How to run

From the repo root, with the venv active:

```bash
python tutorials/04_aws_patterns/01_policy_gateway/run_policy_gateway.py                 # demo
python tutorials/04_aws_patterns/01_policy_gateway/run_policy_gateway.py --audit /tmp/audit.jsonl
pytest tutorials/04_aws_patterns/01_policy_gateway                                       # 15 tests, offline
```

Expected demo output (abridged):

```
node               tool            decision code              reason
load_patient_week  get_week_stats  allow  OK                allowed by policy  [redacted serial: True]
investigate        get_hr_window   allow  OK                allowed by policy  [redacted serial: True, rows: 18]
investigate        get_hr_window   deny   OUT_OF_SCOPE      run may only read its own patient
investigate        get_week_stats  deny   NOT_PERMITTED     node 'investigate' is not granted 'get_week_stats' (default deny)
investigate        get_hr_window   deny   OUT_OF_SCOPE      window of 1440 min is outside 1..240 min
investigate        get_hr_window   deny   BUDGET_EXHAUSTED  node 'investigate' used its budget of 3
investigate        delete_patient  deny   UNKNOWN_TOOL      no tool named 'delete_patient'
(other agent)      get_hr_window   deny   NOT_PERMITTED     agent 'unregistered-agent' is not registered
```

**Exercise:** give `investigate` a budget of 5 in `policy.toml` and rerun. The budget denial disappears, and the file change is the *only* change you made. That reviewability is the point of a declarative policy.

## Design notes

- **A refused call still uses budget** once it passes the grant check. Otherwise an agent could probe the scope rules for free.
- **Extra arguments are rejected** (`extra="forbid"`). A smuggled `"sql": "DROP TABLE"` fails as `INVALID_ARGS` and never reaches a tool.
- **An unknown section in `policy.toml` fails at load time**, so a typo cannot silently disable a rule.
- **The audit stores arguments and result size, never returned rows.** The tests check this.
- **Why not Cedar here:** a dozen rules fit a typed TOML file, and it is easier to test. The file is shaped as principal / action / resource, so it could be translated to Cedar later.

## Mapping to AWS (for presentations)

| This tutorial | AWS-native (guidance) |
|---|---|
| `ToolsGateway` | Amazon Bedrock AgentCore Gateway (p. 33) |
| `policy.toml` | Amazon Bedrock AgentCore Policy (Cedar) (p. 25) |
| interceptors | AgentCore Gateway Interceptors (p. 25) |
| `Principal` | AgentCore Identity; IAM / IAM Identity Center (p. 25) |
| audit JSONL | AWS CloudTrail (p. 25) |
