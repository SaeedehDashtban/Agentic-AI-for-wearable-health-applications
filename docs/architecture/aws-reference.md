# AWS reference architecture for agentic AI: what the guidance defines

**Source:** AWS Prescriptive Guidance, *Governing and architecting the diversity of agentic AI at scale*, by Pinault, Angelino, Grazzini, Lacroute and Perez. First published April 23, 2026. Local copy: `papers/govern-architect-agentic-ai.pdf`. It is not committed because it is copyrighted.

> The project brief calls this document "Govern and architect agentic AI — enterprise architecture". Its actual title is the one above.

**What this file is:**
- It is an inventory of the layers and components the guidance defines, with page references.
- Page numbers (`p. N`) are the document's own printed page numbers, not the PDF page index.
- Short phrases in "quotes" are the document's own wording. Everything else is a close paraphrase.

**What it is not:**
- It does not say how our project maps onto this architecture. That belongs in a separate document or ADR.
- Nothing is added that the guidance does not define.
- Where the guidance is silent, this file says **not in the sources**.

**How the content was read:**
- The text was extracted with `pypdf`.
- The figure was read by decoding the PDF's embedded images. There is one reference-architecture figure, reused with each layer highlighted in turn.
- The figure has no caption in the extracted text, so it is cited by its section: "Agentic AI architecture in the enterprise", pp. 13–14.

---

## 1. Diagram

This diagram is redrawn from the guidance's reference-architecture figure. It has the same boxes and the same arrows.

The figure does not show three things the text defines, so the diagram adds them with dashed outlines and the tag *(text)*:
- Multi-agent coordination;
- Access control and authentication;
- Discoverability as a cross-layer concern.

The figure's own labels are kept verbatim, for example "Agent Catalog" and "LLM Gateway (optional)".

```mermaid
flowchart TB
    User((User))

    subgraph APP["Applications layer"]
        direction LR
        subgraph GENAI["GenAI End User apps"]
            CA["Coding Assistants"]
            DW["Generative AI Digital Workspace<br/>(agentic & chatbot)<br/>Can be custom built"]
        end
        subgraph NONGENAI["Non-GenAI End User Apps"]
            EA["Enterprise applications"]
        end
    end

    subgraph AGL["Agents layer"]
        direction LR
        AEX["Agent Execution"]
        AG["Agents"]
        AQ["Agent Quality"]
        ACAT["Agent Catalog"]
        MAC["Multi-agent coordination<br/>(text)"]
        ACA["Access control and authentication<br/>(text)"]
    end

    subgraph CORE["Core Services layer"]
        direction LR
        subgraph KBC["Knowledge Bases Component"]
            KB["Knowledge Bases"]
        end
        subgraph MAC2["Model Access Component"]
            LLMG["LLM Gateway (optional)"]
            GR["Guardrails"]
            MP["Model providers"]
            SH["Self hosted models"]
        end
        subgraph TC["Tools Component"]
            TG["Tools Gateway<br/>(with search capability)"]
            T["Tools"]
            TR["Tool Registry"]
            POL["Policies"]
        end
    end

    subgraph XL["Cross-layer concerns"]
        direction TB
        SEC["Security (including IAM)"]
        OBS["Observability"]
        DISC["Discoverability<br/>(text)"]
    end

    User --> GENAI
    User --> NONGENAI
    DW <--> EA
    DW --> KB
    DW --> AG
    EA --> AG
    CA -.-> LLMG
    AG --> LLMG
    AG --> KB
    AG --> TG
    TG --> T
    T --> EA
    LLMG --> MP
    LLMG --> SH
    GR -.- LLMG

    APP ~~~ XL
    CORE ~~~ XL

    classDef textOnly stroke-dasharray: 5 5
    class MAC,ACA,DISC textOnly
```

**Notes on the diagram:**
- In the figure, Security and Observability are vertical bars beside all three layers. The diagram shows them as a separate "Cross-layer concerns" group, and the invisible `~~~` links only position that group. They are not data flows.
- In the figure, Guardrails attaches with a dashed line to the path between the LLM Gateway and the model providers. The diagram approximates this with a dashed link to the LLM Gateway.
- In the figure, Tool Registry and Policies have no arrows, and neither do Agent Execution, Agent Quality and Agent Catalog. The diagram keeps it that way.
- The text says the architecture is organized into layers that "work together" (p. 13). The meaning of each arrow (call, data flow or dependency) is **not in the sources**.

---

## 2. Layers and components

### 2.1 Applications layer (pp. 13–14, 15–21)

| Component | Responsibility (per the guidance) | Governance concerns the guidance attaches to it |
|---|---|---|
| **Generative AI end-user applications** (figure: "GenAI End User apps": *Coding Assistants*, *Generative AI Digital Workspace (agentic & chatbot), can be custom built*) | "User-facing applications that enable interaction with agentic AI systems". They provide conversational interfaces, productivity features that augment workflows, and no-code tools that let business users create and deploy custom agents. They also provide interfaces to schedule and monitor agents. They can be off the shelf (IDE and productivity tools) or custom built (pp. 13–14, 15–17). | **Integration patterns:** connector-based, API-based, agent-to-system protocols (MCP), event-driven, and embedded experiences.<br>**Identity federation:** SSO, OIDC/OAuth 2.0.<br>**Citizen-developer enablement**, which links to governance models, p. 12.<br>The off-the-shelf vs custom-built decision (pp. 15–17). |
| **Non-GenAI applications** (figure: "Non-GenAI End User Apps": *Enterprise applications*) | Business systems such as ERP, CRM, HRMS and SCM; operational systems such as Jira, ServiceNow and Salesforce; workflow engines; BI platforms; and content systems (p. 20). They are "not inherently agentic" but "can consume agentic AI services or expose their functions as tools that agents can invoke" (pp. 14, 18–21). The guidance lists these capabilities: bidirectional integration, business-logic access, system-of-record integration, process automation and secure delegation. | **Tool exposure:** function wrapping via MCP, parameter validation, response formatting.<br>**Event-driven integration.**<br>**Data access:** permission-aware access, cached views, semantic transformation, knowledge graphs.<br>**Implementation considerations:** propagating the auth context with on-behalf-of tokens, rate limiting, coordinating maintenance windows, credential management, error handling and graceful degradation, format transformation (pp. 18–21). |

### 2.2 Agents layer (pp. 14, 22–25)

The layer as a whole "contains the components that enable AI agents to function and interact" and "also provides agent discoverability" (p. 14). Agents need:
- access to an LLM, to interpret goals and to reason and plan;
- tools, to perform operations;
- knowledge sources, to retrieve information;
- short- and long-term memory;
- agent-to-agent communication and orchestration.

| Component | Responsibility | Governance concerns addressed |
|---|---|---|
| **Agents** (figure only, the central box) | The agents themselves. The figure routes their calls to the LLM gateway, the knowledge bases and the tools gateway. | Covered by the sub-components below. |
| **Agent execution** (p. 23) | Runs agents: long-running execution, isolation, context handling, MCP/A2A support, persistence, and code and browser capabilities. | Isolation and secure execution. Identity integration through AgentCore identity (p. 23). |
| **Agent registry and catalog** (figure: "Agent Catalog", p. 23) | Records each agent's capabilities, permissions, purpose, ownership, version, dependencies, performance and usage, and approval status or governance classification. Supports self-service access requests and lifecycle management. | Registry management.<br>Approval status and classification.<br>Ownership, accountability, and delegating authorization to agent owners.<br>Integration with the MCP gateway's access controls (p. 23). |
| **Multi-agent coordination** (text only, p. 24) | Coordinates agents through MCP/A2A, with conventions for messages and state. | State isolation.<br>Authentication and authorization between agents.<br>Checking permissions for delegated actions (p. 24). |
| **Agent quality and safety** (figure: "Agent Quality", pp. 24–25) | Evaluation frameworks, safety testing, performance monitoring and regression detection, and feedback loops. | Quality control.<br>Safety guardrails, through Bedrock Guardrails.<br>Evaluation with programmatic metrics, human evaluators and LLM-as-judge.<br>Storing safety audit logs (pp. 24–25). |
| **Access control and authentication** (text only, p. 25) | "Identity propagation from users through agent chains, permission boundaries for agent actions and tool access, audit trails of agent decisions and actions, and circuit breakers for abnormal behavior patterns" (p. 25). | Identity and permissions.<br>Audit trail.<br>Circuit breakers.<br>Fine-grained contextual authorization (AgentCore Policy, Cedar).<br>Interceptors that can block MCP tool calls.<br>Secrets management (p. 25). |

### 2.3 Core services layer: three components (p. 14)

| Component | Responsibility | Governance concerns addressed |
|---|---|---|
| **Model access component** (figure: *LLM Gateway (optional)*, *Guardrails*, *Model providers*, *Self hosted models*; pp. 14, 25–28) | "Controls access to foundation models with policy enforcement, safety measures including guardrails, and cost tracking/allocation capabilities" (p. 14). There are two patterns:<br>• **cloud native:** direct access to the provider's model services;<br>• **LLM gateway:** a unified API with centralized policy, monitoring, cost management and API normalization.<br>The choice depends on governance maturity, performance, multi-provider strategy, operational capacity, innovation velocity and the features of managed services (pp. 26–27). | Policy enforcement and cost allocation.<br>**Guardrails "regardless of pattern"**: filter inappropriate content, enforce compliance, "validate inputs and outputs to prevent prompt injection", and support domain-specific customization (p. 28).<br>Gateway features: usage tracking, rate limiting, model routing (p. 28). |
| **Tools component** (figure: *Tools Gateway (with search capability)*, *Tools*, *Tool Registry*, *Policies*; pp. 14, 28–33) | "Manages discovery and secure execution of tools", with authorization "so tools can be used only by the right actors and for the right context" (p. 14). Three patterns (pp. 29–30):<br>• **in-runtime tools:** inline function calls;<br>• **direct access with remote tools:** for example over MCP, without a gateway;<br>• **tools gateway:** a central gateway that handles discovery, security, versioning and invocation.<br>A comparison table (pp. 31–32) covers latency, complexity, governance, audit, discovery, versioning, scalability and isolation. | Registration and approval workflows.<br>Access control policies ("which agents can invoke specific tools").<br>Usage tracking and audit logs of every tool invocation.<br>Version management.<br>Quality validation.<br>Discovery and search (p. 32). |
| **Knowledge bases component** (figure: *Knowledge Bases*; pp. 14, 34–36) | "Provides access to enterprise data through knowledge bases that can leverage vector stores, graph storage", with semantic retrieval. Required for RAG (p. 14). Workflow: the agent formulates a query, the store runs a similarity search with relevance scores, results are ranked and assembled into context, and the LLM produces a grounded response "with citations to source documents" (p. 36). | RBAC "to enforce least privilege and need-to-know" (p. 14).<br>Data lineage from source through retrieval to response.<br>Knowledge-base permissions that match the source's access policies.<br>Keeping retention and lifecycle in sync with index refreshes.<br>Monitoring retrieval quality.<br>Source attribution.<br>Multi-tenancy isolation (p. 36). |

### 2.4 Cross-layer concerns (pp. 13–14, 36–38)

| Concern | Responsibility | Governance concerns addressed |
|---|---|---|
| **Observability** (figure: vertical bar, p. 37) | "End-to-end request tracing across agents, LLMs, tools, and knowledge bases".<br>Performance monitoring.<br>Cost tracking with attribution.<br>Quality monitoring: "response accuracy, hallucination rates, and guideline compliance".<br>Usage analytics (p. 37). | Validating compliance.<br>Cost attribution to business units.<br>Diagnostics.<br>OpenTelemetry export (p. 38). |
| **Security, including IAM** (figure: vertical bar, p. 38) | Identity and access management (authentication and authorization).<br>Protecting sensitive data in inputs, outputs and knowledge bases.<br>Prompt security against injection.<br>Supply-chain security, by validating models and dependencies.<br>Network isolation (p. 38). | Compliance with regulations.<br>AI-specific threats.<br>Encryption at rest and in transit.<br>Discovering sensitive data in knowledge bases (p. 38). |
| **Discoverability** (text only) | Named as cross-layer on pp. 13 and 14. The Agents layer "provides agent discoverability" (p. 14). | **Inconsistency in the source:** the later cross-layer section lists only observability and security (p. 36), and the figure has no discoverability bar. No separate responsibilities are defined: **not in the sources**. |

---

## 3. The governance concerns themselves (pp. 7–12)

The guidance defines governance separately from the architecture, as seven **governance-scope** areas.

| # | Governance-scope area (p.) | What it covers (paraphrase) |
|---|---|---|
| G1 | Agent, tool, and MCP registry management (p. 7) | Central registries holding capabilities, permissions, security classification, rate limits, approval, data-access patterns, owner, business purpose, versions, dependencies, metrics and incident history. |
| G2 | LLM model management (p. 8) | A catalog of approved models per use case, with regional availability, quotas, lifecycle and deprecation, and which applications use which model. |
| G3 | Quality control and approval processes (p. 8) | Agent evaluation of functional correctness, response quality, safety boundaries and policy alignment, using automated tests plus human review. Model approval covers benchmarks, cost, data residency and responsible AI. Rigor is calibrated to risk. |
| G4 | Platform standards and agentic platform (p. 8) | An approved stack, MCP/A2A communication standards, tested patterns, governance as code, and sandbox environments. |
| G5 | Mitigating shadow AI (p. 9) | Make the governed path more attractive: responsive approvals, self-service, education. |
| G6 | Multi-level access and agent permissions (p. 9) | Agent identity. Tool access restricted by identity. Explicit authorization. Respect for the invoking user's rights. Agent-to-agent permissions. |
| G7 | Lineage and audit requirements (p. 10) | Log agent and tool invocations so the chain of actions can be reconstructed, balanced against performance, storage and privacy. Access reviews, detecting and escalating violations, accountability, policy review. |

The guidance also covers:
- **Governance models** (pp. 10–12): centralized, federated or hybrid; single-cloud or multi-cloud; balancing innovation with control through sandboxes, innovation labs, proof-of-concept programs and feedback loops; and citizen-developer enablement through training, role-based certification, template libraries, and permissions that grow with demonstrated competence.
- **Use-case typologies** (pp. 3–6):
  - internal productivity: simple chatbot, personal AI assistant, autonomous team agent;
  - business applications: specialized solutions, customer-facing.

These are organizational concepts rather than architecture components, so they are not in the diagram.

### Which architecture component addresses which governance area

The guidance does **not** provide this matrix. It is our reading, based on the concerns each section names in §2. It is kept separate so it is not mistaken for the source.

| Component | G1 | G2 | G3 | G4 | G5 | G6 | G7 |
|---|---|---|---|---|---|---|---|
| GenAI end-user apps | | | | ✓ | ✓ | ✓ | |
| Non-GenAI apps | | | | ✓ | | ✓ | |
| Agent execution | | | | ✓ | | ✓ | |
| Agent registry and catalog | ✓ | | ✓ | | ✓ | ✓ | |
| Multi-agent coordination | | | | ✓ | | ✓ | |
| Agent quality and safety | | | ✓ | | | | ✓ |
| Access control and authentication | | | | | | ✓ | ✓ |
| Model access | | ✓ | ✓ | ✓ | | | |
| Tools | ✓ | | ✓ | ✓ | | ✓ | ✓ |
| Knowledge bases | | | ✓ | | | ✓ | ✓ |
| Observability | | | ✓ | | | | ✓ |
| Security | | | | | | ✓ | ✓ |

---

## 4. Maturity guidance (introduction, p. 2)

The guidance says to use it according to the organization's maturity stage:
- **Early stage**, when exploring chatbots and personal assistants: focus on use-case typologies and foundational governance. "Do not attempt to build the entire reference architecture in the first iteration." Instead, focus on one or two pilot use cases, build only the components they need, then add capabilities iteratively.
- **Growing maturity**, when deploying team agents and business applications: emphasize governance models and architectural patterns.
- **Advanced maturity**, when building customer-facing applications: prioritize the enterprise architecture, with advanced controls for agent permissions.

## 5. Not in the sources

- Healthcare, clinical or HIPAA-specific guidance. The document is domain-neutral.
- Requirements for human-in-the-loop review of agent outputs, beyond "human review" in agent evaluation (G3).
- Prescribed protocols for agent memory schemas, or retention periods.
- What the arrows in the figure mean (see §1).
