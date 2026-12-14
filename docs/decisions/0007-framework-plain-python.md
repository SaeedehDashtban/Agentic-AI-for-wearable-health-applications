# ADR 0007: Framework: plain Python (course style) instead of a graph library

- **Status:** proposed (2026-12-13), awaiting the student's and professor's approval. Replaces the planned "ADR 0001 plain-Python agents" (PROGRESS D1).
- **Context documents:** [agent-graph-v1.md](../architecture/agent-graph-v1.md) §2; CLAUDE.md "Tech defaults"

## Context
The agent is a graph of about 12 nodes, mostly a fixed pipeline, with:
- one bounded tool-use loop;
- one writer ⇄ guardrail retry loop;
- a human-review pause that can last days.

CLAUDE.md asks for plain Python in the DeepLearning.AI *Agentic AI* course style "unless the professor asks". The literature lists graph libraries (LangGraph, AutoGen, CrewAI) as common options ([2] Table 1).

## Options

| Criterion | **Plain Python (chosen)** | Graph library (e.g. LangGraph) |
|---|---|---|
| Matches the course and CLAUDE.md | ✅ course patterns map 1:1 to functions and loops | ❌ needs the professor's approval |
| Explainability in the presentation | ✅ every step is visible code | 🟠 framework concepts to explain (reducers, checkpointers) |
| Fixed pipeline + 2 small loops | ✅ about 100 lines of runner code | ✅ native |
| Human-review pause | 🟠 our own checkpoint: a JSON file + `submit_review` | ✅ built-in interrupts and checkpointers |
| Parallel branches | 🟠 sequential (fine at this data size) | ✅ native |
| Testing offline with a mock LLM | ✅ direct | ✅ possible, more setup |
| Dependencies and version churn | ✅ none added | 🟠 a fast-moving library |
| Tracing/visualisation | 🟠 our audit log + Mermaid | ✅ library tooling |

## Decision
**Plain Python.** A small runner calls node functions over a typed `AgentState` (Pydantic), with routing written as plain `if` statements that mirror the routing table (§2.9). Human review is a saved checkpoint plus a separate `submit_review` entry point.

## Consequences
- **Positive:**
  - every course pattern is visibly implemented by us, which is easy to defend;
  - no framework lock-in;
  - deterministic, offline tests.
- **Negative:** we write and test our own checkpoint/resume and loop limits (small: one file per run); no built-in tracing UI.
- **Reversible:** nodes are pure functions over the state, so they could later be wrapped as LangGraph nodes without being rewritten if the professor prefers a library (open question 11).
