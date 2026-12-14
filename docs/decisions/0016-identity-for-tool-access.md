# ADR 0016: An agent card and a Principal on every tool, retrieval and memory call

- **Status:** proposed (2026-12-14), awaiting the student's and professor's approval. Part of [architecture-v2.md](../architecture/architecture-v2.md) §4.5.

## Context
Access control today is keyed on the *node* name, and the audit log records the node and the run. Several things are missing:
- the run does not record *which agent version* made a call;
- it does not record *on whose behalf* the run was made;
- nothing machine-readable describes the agent: capabilities, owner, approval.

The AWS guidance asks for identity propagation "from users through agent chains" and an agent registry (pp. 23, 25). The sandbox API key is a dummy and is "NOT a security control".

## Options
1. **Asserted identity:** a `Principal` object built from the agent card plus CLI flags, recorded everywhere and used in policy decisions.
2. **Authenticated identity:** OIDC (e.g. Keycloak) for humans and signed tokens for the agent. Real security, but heavy for a local, single-user prototype with no UI.
3. Do nothing.

## Decision
**Option 1.**
- **Agent card:** `src/agent/agent-card.yaml` with `agent_id`, version, owner, purpose, model, data classification, approval status and eval link. Its tool grants are generated from `policy.toml` and checked in CI.
- **Principal:** `{agent_id, agent_version, node, run_id, on_behalf_of}` is created per run (`--requested-by`) and passed to `ToolRegistry`, `retrieve_context` and the memory store.
- **Recording:** it goes into the audit log and the spans. The sandbox logs `X-Agent-Id`.
- **Honesty:** the docs and the run summary state plainly that the identities are **asserted, not authenticated**. Option 2 is the step that comes with a review UI.

## Consequences
- **Positive:**
  - every action can be attributed to the agent version and requester;
  - the policy can deny by principal;
  - the agent card fills the "agent catalog" role for presentations;
  - the shape matches AgentCore Identity, so swapping to real identities changes the source of the principal, not its users.
- **Negative:**
  - anyone running the CLI can claim any name; acceptable only because the data is synthetic and the system is local (professor question Q3).
- **AWS mapping:** Amazon Bedrock AgentCore Identity; IAM / IAM Identity Center; the agent registry and catalog (guidance pp. 23, 25).
