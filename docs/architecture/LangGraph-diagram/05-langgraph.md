# LangGraph Design: Review, Verification, Repair and Approval

This graph owns review processing and application of durable decisions. The API owns approval decisions and their outbox events; the independent Export Worker owns export outcomes. Voice-message Q&A is outside this graph.

## 1. Graph topology

```mermaid
flowchart TD
    startNode([START]) --> loadReview["load_review<br/>load diff and pinned snapshot and standards versions"]
    loadReview --> retrieve["retrieve_context<br/>authorized hybrid search against pinned versions"]
    retrieve --> guardAnalyze["guard_prompt<br/>mark diff and retrieved text as untrusted"]
    guardAnalyze --> analyze["analyze_diff<br/>produce bounded candidate findings"]
    analyze --> nextCandidate{"candidate remaining?"}
    nextCandidate -->|yes| citation{"pinned citation independently confirms violation?"}
    citation -->|yes| keepFinding
    citation -->|no| reserveFinding["reserve sandbox budget<br/>stable attempt ID"]
    reserveFinding --> findingBudget{"budget reserved?"}
    findingBudget -->|no| unfinished["mark this candidate unverified"]
    findingBudget -->|yes| verifyFinding["verify_finding<br/>run against pinned snapshot and persist evidence"]
    verifyFinding --> confirmed{"failure reproduced?"}
    confirmed -->|no| dropFinding["exclude or label unverified"]
    dropFinding --> nextCandidate
    confirmed -->|yes| keepFinding["upsert confirmed finding and evidence"]
    keepFinding --> patchable{"safe automatic patch appropriate?"}
    patchable -->|no| nextCandidate
    patchable -->|yes| guardPropose["guard_prompt<br/>finding and retrieved context"]
    guardPropose --> propose["propose_patch<br/>create patch and immutable revision"]
    propose --> reservePatch["reserve sandbox budget<br/>stable attempt ID"]
    reservePatch --> patchBudget{"budget reserved?"}
    patchBudget -->|no| unfinishedPatch["mark patch unverified<br/>retain confirmed finding"]
    unfinishedPatch --> nextCandidate
    patchBudget -->|yes| verifyPatch["verify_patch<br/>test exact revision and persist evidence"]
    verifyPatch --> patchOk{"checks pass?"}
    patchOk -->|yes| savePatch["mark exact revision verified"]
    savePatch --> nextCandidate
    patchOk -->|no| capGuard{"repair iterations remain?"}
    capGuard -->|no| markUnverified["mark patch unverified<br/>retain confirmed finding"]
    markUnverified --> nextCandidate
    capGuard -->|yes| guardRepair["guard_prompt<br/>sandbox logs and retrieved context"]
    guardRepair --> repair["repair_patch<br/>persist new immutable revision"]
    repair --> reservePatch
    nextCandidate -->|no| consolidate
    unfinished --> nextCandidate
    consolidate["consolidate_findings<br/>deduplicate and idempotently persist findings"] --> ready["publish findings immediately<br/>ready_for_review and briefing pending"]
    ready -.-> briefing["independent briefing generation"]
    briefing --> briefingResult{"briefing generated?"}
    briefingResult -->|yes| available["record briefing available"]
    briefingResult -->|no| unavailable["record briefing unavailable<br/>keep findings usable"]
    ready --> exportable{"approval required?"}
    exportable -->|no| finalize
    exportable -->|yes| prepareGate["create required approval requests<br/>status = awaiting_approval"]
    prepareGate --> gate["approval_gate<br/>durable interrupt and release worker"]
    gate -.->|outbox-delivered resume| decisions["load durable decisions<br/>idempotently apply decision set"]
    decisions --> allDecided{"all required items decided?"}
    allDecided -->|no| gate
    allDecided -->|yes| finalize["finalize graph<br/>status = completed"]
    finalize --> endNode([END])
    analyze -.->|retries exhausted| failure
    verifyFinding -.->|infrastructure retries exhausted| failure
    verifyPatch -.->|infrastructure retries exhausted| failure
    failure["handle_failure<br/>persist error and status = failed"] --> endNode

    classDef llm fill:#e3f2fd,stroke:#1565c0,color:#0d1b2a
    classDef sandbox fill:#ffebee,stroke:#c62828,color:#2a0d0d
    classDef guard fill:#f3e5f5,stroke:#6a1b9a,color:#1a0d2a
    classDef interrupt fill:#fff8e1,stroke:#f9a825,color:#2a2200
    class analyze,propose,repair llm
    class verifyFinding,verifyPatch sandbox
    class guardAnalyze,guardPropose,guardRepair guard
    class gate interrupt
```

Prompt controls delimit untrusted input and limit its authority; they reduce risk but do not guarantee that malicious instructions are removed. Validate standards citations against the pinned document versions. A clear citation may confirm a standards finding without a reproducible sandbox failure.

## 2. State and durable records

The graph checkpoint stores execution state; PostgreSQL business records remain authoritative for decisions, attempts and evidence. `thread_id` identifies the review run.

| State | Purpose |
|---|---|
| `review_id`, `thread_id`, `head_sha`, `snapshot_id` | Run identity and immutable repository snapshot used for retrieval and sandbox execution. |
| `standards_version_ids`, `review_config_hash` | Pinned published standards set and review configuration. |
| `diff_files`, `context` | Diff and authorized context, with snapshot-specific locations and versioned citations. |
| `candidates`, `current`, `confirmed` | Bounded work queue and findings retained with evidence or valid citations. |
| `patch_id`, `patch_revision_id`, `repair_iteration` | Current immutable patch revision and repair count. |
| `sandbox_runs_used`, `attempt_id` | Durable budget reservations and stable execution attempt identity. |
| `briefing_key`, `briefing_status` | Generated audio reference or explicit unavailable status. |
| `approval_ids`, `decision_ids` | Required items and durable decisions loaded after resume. |
| `status`, `error` | Review graph progress and failure reason; export status is separate. |

At run creation, persist the actual selected standards version IDs along with the snapshot and configuration; a hash alone cannot reconstruct them. Use the review_standards_versions rows created with the review. Retrieve only from the pinned published versions and validate returned vector candidates against their authorized membership.

For each patch, create the patch record before its first check, then persist every proposed or repaired revision before testing it. Each sandbox attempt records a stable attempt key, the pinned snapshot, exact revision when applicable, limits, status, exit code and MinIO log reference. Approval and export refer to the exact verified revision.

## 3. Limits and decision policy

| Guard | Policy |
|---|---|
| Candidate findings | Configurable maximum, applied before verification. |
| Sandbox executions | Configurable per-review maximum. Atomically reserve a slot before every execution, including a new infrastructure retry; retries never exceed the budget. Replaying a reservation for the same attempt ID does not consume another slot. |
| Repair | At most three repair iterations per finding; each revised patch is a distinct immutable revision. |
| Sandbox execution | CPU, memory, PID and wall-clock limits enforced by the Sandbox Manager. |
| Whole run | Recursion limit and execution deadline bound processing; the human waiting period is not an active worker deadline. |

When the budget is exhausted, preserve confirmed findings, label remaining work and unchecked patches unverified, and continue evaluating candidates for citation-only confirmation. A finding may remain confirmed without an automatic patch. Infrastructure failures and timeouts must be distinguished from evidence that a finding or patch is valid.

Each exportable item requiring approval has a durable request. The API commits decisions, audit entries and outbox events. A resume event causes the graph to reload the current decision set; duplicate deliveries do not duplicate decisions or side effects. Until every required item is approved or rejected, the graph returns to the interrupt. This design does not define a deferred decision: an undecided item remains pending. The Export Worker independently processes approved items, reconciles existing Git effects before checking the branch head for a new write. Archive-only exports produce approved downloadable artifacts in MinIO. Git actions require an explicitly linked remote.

## 4. Review and export lifecycles

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: worker starts
    running --> ready_for_review: findings saved with briefing pending
    running --> failed: processing retries exhausted
    ready_for_review --> awaiting_approval: decisions required
    ready_for_review --> completed: no decisions required
    awaiting_approval --> awaiting_approval: some decisions still pending
    awaiting_approval --> completed: all required decisions applied
    failed --> queued: manual retry
    completed --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> pending: approved export job created
    pending --> running: export worker starts
    running --> succeeded: existing effect recovered or approved output recorded
    running --> stale: no prior Git effect and head moved
    running --> failed: retries exhausted
    failed --> pending: authorized retry
    succeeded --> [*]
    stale --> [*]
```

Graph completion means required decisions were applied; it does not imply export success. A stale approval or export requires re-review and remains visible separately even if the graph already completed. Rejected items have no export job.

## 5. Checkpoints, retries and failures

Resume from the last **durable** checkpoint. A node may execute again if the process stops after a side effect but before its checkpoint is saved. For each node, use stable operation IDs and idempotent writes, or reconcile the external result before repeating the action. PostgreSQL and checkpoint writes may share a transaction where supported; MinIO, sandbox execution and model calls are external effects and require their own recovery strategy.

- **Retrieval and input controls:** bounded retries; keep the same pinned versions. Guard each LLM call after collecting its untrusted inputs.
- **LLM calls:** bounded retries and schema validation; use stable logical operation IDs and persist accepted output before downstream work. Validation alone does not make a call idempotent.
- **Sandbox calls:** retry only infrastructure failures within the remaining budget. Reconcile an uncertain attempt by its stable ID before launching another. A new execution uses a new attempt ID and budget slot; test failure and timeout are results, not automatic infrastructure retries.
- **Finding consolidation and patch revisions:** idempotent writes keyed by review and finding fingerprint or stable revision identity. Never approve a revision other than the one verified.
- **Briefing:** bounded retries with idempotent output identity. On exhaustion record `briefing_status = unavailable` independently of approval and graph completion.
- **Approval interrupt:** the worker is released while waiting. The API's transaction and outbox are responsible for durable decisions and resume delivery; the graph reloads decisions on every resume.

The generic failure path applies to required review processing after its retry budget is exhausted. It records a failure and supports manual retry. Briefing failure is handled separately and does not fail the review.

## Local implementation

The local graph materializes the verified report before asking for a decision. PostgreSQL stores each completed node and each reserved patch slot. The API and export worker handle the human decision after graph execution. This lets the browser display results while a decision is pending.

```mermaid
flowchart LR
    A[Retrieve pinned context] --> B[Sandbox verification]
    B --> C[Analyze evidence]
    C --> D[Propose and verify bounded repairs]
    D --> E[Persist report]
    E --> F{Decision for this revision and artifact}
    F -->|Reject| G[Persist rejection]
    F -->|Approve| H[Persist approval and export job in one transaction]
    H --> I[Export worker]
```
