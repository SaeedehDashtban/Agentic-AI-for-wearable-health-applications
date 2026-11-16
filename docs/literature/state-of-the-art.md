# State of the Art: Agentic AI in Healthcare

Week 1 literature review. Everything below comes from the two papers. Anything marked **(unverified)** is uncertain: either the PDF text extraction lost it (figures, tables), or it is our own interpretation, not the authors' words. Lines marked **(our note)** are our own analysis.

---

## 1. Citations (IEEE style)

[1] T. R. Gadekallu, T. Huynh-The, A. Chehri, S. Y. Mohammed, H. M. Saleh, P. Bhattacharya, D. Kodati, P. K. Donta, M. Masuduzzaman, G. Yenduri, A. M. Abdelmoniem, K. Fang, and H. Feng, "Agentic AI in Healthcare 5.0: Reference architecture, applications, and challenges," *IEEE Internet Things J.*, early access, 2026, doi: 10.1109/JIOT.2026.3718925.

[2] M. Gridach, J. Nanavati, K. Zine El Abidine, C. Yacoubian, and C. Mack, "Agentic AI in healthcare: Opportunities, challenges, and future directions," *ACM Comput. Surv.*, vol. 58, no. 13, Art. no. 328, pp. 1–30, Jun. 2026, doi: 10.1145/3809164.

Citation notes:
- [1] is the accepted author's version ("not fully edited; content may change prior to final publication"). Volume, issue and page numbers are not assigned in our copy, so it is cited as early access.
- [2] is the final published version (CC BY-NC-ND 4.0).

---

## 2. Summaries

### [1] Gadekallu et al.: Agentic AI in Healthcare 5.0 (IEEE IoT Journal)
**Problem:** Healthcare is data-rich but fragmented and reactive. "Healthcare 5.0" calls for human-centric, resilient care with humans and AI working together, and existing surveys treat agents as standalone assistants rather than as the layer that coordinates the whole system.
**Approach:** A system-level survey with four contributions:
- a reference architecture with a five-layer stack (IoT sensing → communication → data → digital twin → agentic intelligence), agent types, device/edge/cloud tiers, and an internal loop of perception → reasoning → planning → action → memory;
- an autonomy–criticality taxonomy (levels L1 decision support to L4 high autonomy) across four application domains;
- an analysis of safety, security, privacy, ethics and regulation;
- a phased deployment roadmap.

The paper also gives an adaptive multi-agent escalation algorithm (Algorithm 1) and reports a wearable PPG heart-rate case study taken from Feli et al. (EMBC 2025).
**Main findings:** Clinical value comes from bounded, auditable, human-supervised coordination, not unrestricted autonomy. In the PPG case study, an LLM orchestrator that calls validated signal-processing tools reached MAE 2.83 bpm, against 8.93 for a GPT-4o assistant and 9.41 for GPT-4o-mini (outlier rate 0.08% vs 6.20% and 17.55%). The authors conclude that LLMs should coordinate the workflow while validated domain modules do the numerical physiological estimation. The three real-world deployments discussed are documented mainly through vendor reports, so the authors make no efficacy claims.

### [2] Gridach et al.: Agentic AI in Healthcare (ACM Computing Surveys)
**Problem:** Earlier agentic-AI surveys are general-purpose, cover other domains, or focus on LM-based agents. No dedicated systematic review covers agentic AI in healthcare: its applications, risks and future directions.
**Approach:** A survey of work from 2020 to mid-2025. It:
- defines agents and compares single-agent with multi-agent systems;
- catalogues open-source frameworks (AutoGen, LangGraph, CrewAI, MetaGPT and others) and medical agents (EHRAgent, EHRFlow, TriageAgent, MedAgents, MDAgents, RareAgents and others);
- classifies those agents by autonomy level (L1 Operator to L5 Observer), clinical domain and deployment context;
- compares them on safety, confidence gating, scalability and deployment readiness;
- reviews security threats, interoperability, scalability, ethics, regulation, benchmarks and metrics.

It also proposes runtime governance components and a formal human-oversight scheme: control points, confidence thresholds τ_low/τ_high, and audit-record fields.
**Main findings:** Most frameworks rely on implicit safety (prompting, roles, post-hoc evaluation). Only TriageAgent and EHRFlow have explicit confidence gating, and none offers provable runtime safety bounds. Every surveyed system is a research prototype or pilot, with no regulatory approval and no prospective clinical validation. More agents does not mean better results: MDAgents matched or beat larger setups with 3 agents and about 9.3 API calls. Open problems include compounding error in multi-step workflows, LLM over-confidence (the "calibration–autonomy mismatch"), multimodal fusion and cost.

---

## 3. Comparison

| Dimension | [1] Gadekallu et al. (IEEE IoT J.) | [2] Gridach et al. (ACM CSUR) |
|---|---|---|
| **Definition of agentic AI** | Goal-oriented systems with contextual perception, persistent memory, multi-step planning, tool use and *bounded* action. They pursue explicit clinical goals over time and interact with EHRs, decision-support services, digital twins and devices. The definition stresses bounded autonomy, auditability and safety-by-design. | Also called "compound AI systems". An agent is an autonomous entity that acts appropriately in response to sensory input. Agents solve problems through perception, reasoning, acting and learning, and intelligence emerges from autonomy, learning, memory, perception, planning, decision-making and action. Traces roots to MYCIN, INTERNIST-I, CADUCEUS, Blackboard and A-Teams. |
| **Architecture / agent patterns** | Five-layer infrastructure stack. Functional agent types: clinical decision support, research, hospital operations, personal health/monitoring. Deployment tiers: device, edge, cloud. Closed loop: perception → reasoning → planning → action → memory. A multi-agent coordination hub (monitoring, planning and operational agents under human-on-the-loop supervision, Algorithm 1). Resource-aware fusion: local signal processing, edge fusion, LLM called only selectively. Autonomy levels L1–L4. | Single-agent vs multi-agent: single for well-defined tasks, multi for collaborative ones needing multiple runs. LM-based agent with an LLM backbone that reasons, plans and runs tools. Multi-agent patterns: role/persona experts, debate and argumentation (ArgMed-Agents), MDT consensus (MedAgents, RareAgents), moderator-based adaptive recruitment (MDAgents), plan/tool/code/review pipelines (EHRFlow). Autonomy levels L1 Operator to L5 Observer. |
| **Tools** | EHR interfaces, lab systems, imaging viewers, guideline repositories, digital twins, decision-support tools, device controllers. Healthcare 4.0 predictive models are used *as tools*. PPG case: the LLM selects and calls a validated PPG-analysis tool. Actions run through controlled interfaces with approval gates and rollback. | Code generation and execution (EHRAgent), RAG (TriageAgent), domain tools (RareAgents → Phenomizer/LIRICAL/DrugBank; ProtAgents → folding/DSSP), function calling. ToolEmu is used to test tool-use safety. "Tool calling efficiency" is listed as an emerging metric. |
| **Memory** | Persistent episodic and semantic memory for patient trajectories, prior decisions and preferences, backed by retrieval. It must respect consent, access control, retention and audit. It carries privacy risk: membership-inference and reconstruction attacks on retrieval-augmented memory. | Reviewed through frameworks: buffer/summary/retriever (LangGraph), vector stores (AutoGPT, BabyAGI), persistent state (Letta), MemGPT for long-term autonomy. RareAgents uses long-term memory retrieval. "Memory persistence" is an evaluation metric. Context-window limits restrict long tasks. |
| **Evaluation methods** | Task metrics (AUC, sensitivity, specificity, F1, calibration) **plus** workflow metrics: time-to-escalation, override rate, false-escalation rate, documentation time, audit completeness, safety incidents, drift. Behavioural benchmark checklist (Table XIII): safety, robustness, auditability, human factors, privacy/security. Prospective designs: A/B, cluster-randomized, stepped-wedge. CUSUM drift monitoring. PPG case: MAE, RMSE, MAPE, MAD, outlier rate against ECG reference. | Benchmarks: MedQA, PubMedQA, JAMA, Medbullets (QA); DDXPlus, SymCat (diagnosis); PMC-VQA, PathVQA, MedVidQA, MIMIC-CXR (visual). Metric families (Table 6): performance, security, privacy, task adherence, self-behaviour/adaptation. User-centred chatbot metrics (accuracy, trustworthiness, empathy, performance). Notes a lack of standardized agent benchmarks and that interactive settings (AgentClinic) show order-of-magnitude accuracy drops compared with static QA. |
| **Safety / privacy issues** | Cascading failures across chained agents and the "stop problem" (when to hand control back). Verification and validation of adaptive agents, including digital-twin sandboxes. IoMT threats: device compromise, sensor spoofing, firmware exploits. Prompt injection via EHR text, images or audio. Federated-learning poisoning. Memory inference. Accountability in multi-agent decisions, with an orchestrator-centric liability model proposed. Bias in longitudinal care. Consent as an ongoing process. EU AI Act, FDA, HIPAA. | Adversarial input and prompt-hacking attacks, hallucination, malicious or fake content, poisoning (including RAG poisoning). The "blast radius" of actions. A runtime-governance gap: action validation, real-time audit trail, confidence thresholding, policy engine (HIPAA/GDPR). Formal oversight: pre-execution, mid-execution and post-execution control points. Ethics: emotional reliance, dependency, accountability gaps, privacy. Regulatory readiness table for the USA, EU, UK, Canada, Australia and Japan. |
| **Data types (wearables noted)** | **Wearables central:** IoMT wearables, implantables, ambient and home sensors, plus EHR, imaging, lab, patient-reported data, medication history and behavioural signals. Activity, sleep, rehabilitation and mobility signals are named for mixture-of-experts routing. Sensor–language alignment (SensorLLM, SensorLM) can produce clinician-readable summaries from wearable streams. PPG wearable case: Samsung Gear Sport, 621 × 15-min recordings, 12 participants, ECG reference. | EHR and structured tables (MIMIC-III/IV, eICU), clinical text, exam QA, dialogue, medical images (X-ray, pathology WSI), video. **Wearables:** only "telemedicine and remote monitoring" is listed as an application. No wearable-specific agents, datasets or methods are discussed (not in the sources). |
| **Limitations** | Stated by the authors: the case studies are not clinical evidence and rely on vendor reports; readiness scores are qualitative rather than efficacy measures; the PPG results are reported from another study, not new experiments. (our note) The copy is pre-final; Fig. 3 and Fig. 5 are images whose content we could not extract **(unverified)**; there are no experiments of their own. | (our note) The review window is stated as 2020–mid-2025, but paper selection is said to be "finalized in February 2025", so later work may be missing **(unverified which applies)**. Coverage of healthcare agents leans towards LLM QA and diagnosis on benchmarks. Wearables and continuous sensor data are barely covered. Fig. 1–3 are images whose content we could not extract **(unverified)**. |

---

## 4. Common agentic architecture

Both papers describe the same core pattern. A perception → reasoning/planning → action loop with memory sits inside a safety envelope of tool constraints, confidence/uncertainty gating, human escalation and audit logging. [1] spells out all five loop stages. [2] names four (perception, reasoning, acting, learning) and adds planning and tool execution for LM-based agents.

```mermaid
flowchart LR
    subgraph SRC["Data sources"]
        W["Wearables / IoMT streams"]
        E["EHR, labs, patient-reported data"]
    end

    subgraph LOOP["Agent loop (bounded autonomy)"]
        P["1. Perception<br/>integrate + data-quality checks<br/>(missingness, noise, drift)"]
        R["2. Reasoning<br/>LLM + guidelines / knowledge<br/>+ evidence provenance"]
        PL["3. Planning<br/>risk-bounded multi-step plan"]
        T["Tools<br/>validated, constrained interfaces"]
        G{"Safety + confidence gate<br/>hard constraints, uncertainty"}
        A["4. Action<br/>alert, summary, draft recommendation"]
        M[("5. Memory<br/>episodic + semantic")]
    end

    H["Clinician<br/>approve / override / review"]
    L[("Audit trail<br/>inputs, steps, tools,<br/>confidence, outcome")]

    W --> P
    E --> P
    P --> R --> PL
    PL <--> T
    PL --> G
    G -- "within constraints, confident" --> A
    G -- "uncertain or hard violation: escalate / halt" --> H
    A --> H
    H -- "feedback, overrides" --> M
    M --> R
    P -.-> L
    R -.-> L
    PL -.-> L
    G -.-> L
    A -.-> L
    H -.-> L
```

Where each part comes from:
- Loop stages: [1] Sec. III-E, [2] Sec. 1 and 2.
- Data-quality-aware perception: [1] Table III.
- Grounded reasoning with provenance: [1] Table III.
- Gate with hard-violation bypass: [1] Algorithm 1; [2] Sec. 3.4 (τ_low/τ_high).
- Controlled tool interfaces: [1] Table III and XII; [2] Sec. 3.1 runtime governance.
- Audit-record fields: [2] Sec. 3.4; [1] Sec. VI-D.

---

## 5. Taxonomy of agentic AI patterns in healthcare

Synthesized from systems the two papers name. The grouping into these three axes is ours **(our note)**; the systems and their descriptions come from the papers.

### A. Structure: how many agents, and how they interact

| Pattern | What it does | Examples (source) | When it fits |
|---|---|---|---|
| **A1. Single tool-using agent** | One LLM interprets the request, selects tools, calls them and explains the result | EHRAgent: code generation and execution over EHRs [2]; OpenCHA PPG agent [1] | Well-defined tasks that need no collaboration [2] |
| **A2. Role-separated pipeline** | Fixed roles hand work along a chain | EHRFlow: Plan → Tool → Code → Review agents [2]; Algorithm 1: monitoring → planning → operational agents under supervision [1] | Multi-step workflows with clear stages |
| **A3. Multi-expert consensus** | Specialist "doctor" agents analyse the case independently, then converge | MedAgents, RareAgents (MDT) [2]; MedARC, MAGIC [1] | Mimics multidisciplinary team reasoning |
| **A4. Debate / critique** | Agents argue, review and moderate each other's hypotheses | ArgMed-Agents (argumentation schemes) [2]; Coated-LLM (researcher / reviewer / moderator) [1] | Explainability, hypothesis generation |
| **A5. Adaptive routing** | A moderator sizes the team or decomposes intents according to case complexity | MDAgents [2]; MedAide [1], [2] | Cost-sensitive settings: 3 adaptive agents matched larger teams [2] |
| **A6. Simulation environment** | Agents play doctor, patient or nurse roles to train or evaluate other agents | Agent Hospital, AgentClinic, MedChain [2] | Evaluation; not patient-facing |

### B. Capability patterns, combinable with any structure

| Pattern | Examples (source) |
|---|---|
| **B1. Retrieval / knowledge grounding** | TriageAgent (RAG over the ESI handbook) [2]; knowledge-infused CHA for diabetes: 92.1% vs GPT-4 at 51.8% [1] |
| **B2. Reflection / self-revision** | EHRAgent iterative debugging, EHRFlow ReviewAgent, REFLECTOOL, PRefLexOR [2]; output validation step in the PPG agent [1] |
| **B3. Domain tool delegation** | PPG signal-processing tools [1]; Phenomizer, LIRICAL, DrugBank (RareAgents) [2] |
| **B4. Persistent memory** | RareAgents long-term memory retrieval [2]; episodic and semantic memory [1] |
| **B5. Confidence gating / escalation** | TriageAgent threshold [2]; adaptive escalation threshold with hard-violation bypass [1] |

### C. Oversight and deployment

- **Autonomy:**
  - [1] uses L1 decision support, L2 supervised, L3 conditional, L4 high autonomy, each paired with human-in-the-loop or human-on-the-loop oversight.
  - [2] uses L1 Operator to L5 Observer. The two scales do not map one-to-one **(unverified)**.
- **Deployment tier** [1]: device, edge, cloud. LLMs are invoked selectively at the higher tiers.

**Where our agent sits:** **A1 + B2 + B3 + B5 at L1 with human-in-the-loop review**. B1 is added in prototype 2. These are the patterns the papers associate with lower risk and better numerical accuracy, and they match the course modules: workflows, reflection, tool use.

---

## 6. Research gaps both papers point to

1. **No clinical validation of agents.** [1]: deployments are known only from vendor reports, which creates an "evaluation blind spot". [2]: every system is a research prototype or pilot, with no prospective validation or regulatory approval.
2. **Runtime safety governance is missing or informal.** [1]: the stop problem, runtime assurance and V&V of adaptive agents. [2]: implicit safety only, no provable bounds, offline-only tools such as ToolEmu and R-Judge.
3. **Uncertainty and calibration for escalation.** [1]: adaptive, uncertainty-driven escalation thresholds and alert fatigue. [2]: LLM over-confidence breaks confidence-based escalation (the calibration–autonomy mismatch).
4. **Error propagation in multi-step or multi-agent workflows.** [1]: cascading failures across chained agents. [2]: compounding error, with no framework that models it.
5. **Heterogeneous and multimodal data plus interoperability.** [1]: noisy, missing, asynchronous IoMT and EHR data, and schema fragmentation. [2]: multimodal fusion is "underexplored", and agent interoperability protocols are immature.
6. **Evaluation beyond task accuracy.** [1]: workflow-level and behavioural benchmarks (Table XIII). [2]: no standardized agent benchmarks; static QA overstates real performance.
7. **Accountability and explainability in distributed decisions.** Both papers flag that responsibility becomes unclear when several agents and humans contribute to a decision.
8. **Security and privacy of memory and retrieval.** [1]: membership inference on memory, prompt injection. [2]: RAG poisoning, prompt injection, data leakage.
9. **Cost and resource constraints.** [1]: LLMs should not be always-on; use edge and cloud splitting. [2]: multi-agent cost, for example about $172,705 for MDAgents' GPT-4V experiments and up to $0.60 per EHRAgent query.

---

## 7. Implications for our project: design requirements

Each requirement is a concrete rule for our weekly wearable-summary agent, traced back to the papers.

**R1. The LLM orchestrates; deterministic tools compute every number.**
Heart-rate statistics, sleep duration, step totals and anomaly detection run as validated Python functions, and the LLM only selects tools, sequences them and explains the results. The summary must not contain any number that did not come from a tool output.
Source: [1] PPG case study (MAE 2.83 vs 8.93); [2] hallucination risk.

**R2. Start as a single-agent workflow at autonomy level L1 (decision support).**
The agent's only output is a *draft* summary that a clinician must approve. It takes no actions and never diagnoses or prescribes. Multi-agent designs are added only if evaluation shows a gain.
Source: [1] L1 definition and Table V; [2] MDAgents shows more agents ≠ better, and single agents suit well-defined tasks.

**R3. Perception includes data quality.**
Each day and signal gets a quality record: wear-time coverage, missing windows, implausible values. Low-quality data lowers confidence in a finding or routes it to "needs review" instead of producing a confident anomaly flag.
Source: [1] Table III (perception), Algorithm 1 (data-quality term q_t).

**R4. Tools are read-only, allowlisted and schema-validated, and the agent checks actions before running them.**
Every tool call is checked against an allowlist and input/output schemas before execution. Text inside data is treated as data, never as instructions (prompt-injection defence).
Source: [2] Sec. 3.1 (action validation, blast radius, prompt injection); [1] Table XII (policy guards, sandboxed execution).

**R5. Hard rules bypass the LLM, and uncertainty triggers escalation.**
Deterministic thresholds, such as sustained extreme heart rate, *always* produce a flag, whatever the LLM concludes. Findings are tiered (routine / review / urgent-review) by rule-based scores, not by the LLM's self-reported confidence.
Source: [1] Algorithm 1 (hard violations bypass the adaptive threshold); [2] Sec. 3.4 tiers, plus the calibration–autonomy mismatch warning.

**R6. Every run writes a complete audit record.**
The record holds the input data reference, each step and tool call with its inputs and outputs, scores, the final draft, whether a human reviewed it and the review outcome, and a timestamp. Trace completeness is itself a test.
Source: [2] Sec. 3.4 audit-record fields; [1] Table XIII (trace coverage) and Sec. VI-D.

**R7. Reasoning is grounded with provenance (prototype 2).**
Interpretive statements in the summary cite entries from a curated, version-controlled knowledge base. Only that allowlisted corpus is retrievable, which limits RAG poisoning.
Source: [1] Table III (reasoning grounded in guidelines, provenance); [2] RAG poisoning (PoisonedRAG).

**R8. Evaluation covers safety and workflow, not just accuracy.**
On synthetic weeks with injected anomalies we measure:
- anomaly recall and precision;
- false-flag rate, as an alert-fatigue proxy;
- faithfulness (zero unsupported numbers);
- forbidden-content rate (diagnosis or prescription language);
- trace completeness;
- robustness to missing data and noise.

Source: [1] workflow metrics and Table XIII; [2] Table 6 (task adherence, tool-calling efficiency).

---

## 8. Spoken summary (for the professor)

> I read two 2026 surveys on agentic AI in healthcare: Gadekallu et al. in the IEEE IoT Journal and Gridach et al. in ACM Computing Surveys. Both describe the same core architecture: a loop of perception, reasoning, planning, action and memory, wrapped in safety controls such as tool constraints, confidence-based escalation to clinicians, and audit trails. The IEEE paper is more systems- and IoT-oriented. It explicitly covers wearables, and it reports a PPG heart-rate study where an LLM that only orchestrates validated signal-processing tools cut the error by about 68% compared with GPT-4o computing the answer directly. The ACM paper catalogues medical agents and finds that all of them are still research prototypes, with mostly implicit safety and no clinical validation, and that LLM over-confidence undermines confidence-based escalation. For our project I took eight design requirements from this. The main ones: the LLM orchestrates while deterministic tools compute every number; the agent stays at decision-support level with mandatory clinician review; data quality feeds into every flag; hard safety rules bypass the LLM; and every run is fully auditable. We'll evaluate safety and faithfulness, not just accuracy.
