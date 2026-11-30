# Sequence 2: PR Review with Sandbox Execution

Covers idempotent submission, context retrieval, LLM analysis, bounded sandbox verification and false-positive filtering.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Web as Web App
    participant Proxy as Reverse Proxy
    participant API as API Server
    participant DB as PostgreSQL
    participant Broker as Redis Broker
    participant Graph as Review Graph
    participant Guard as Injection Guard
    participant Ret as Hybrid Retriever
    participant VS as Qdrant
    participant LLM as LLM Provider
    participant SM as Sandbox Manager
    participant SR as Sandbox Runner
    participant OS as MinIO

    Dev->>Web: Submit PR or branch diff
    Web->>Proxy: POST /api/reviews
    Proxy->>API: Forward request
    API->>API: Auth guard checks user and project authorization
    API->>DB: Resolve published snapshot matching repository and head, and published standards versions
    API->>DB: Look up comparison by project, repository, base, head and configuration hash including standards
    alt Review already exists for this comparison
        API-->>Web: 200 existing review id (no new run, no duplicate findings)
    else New comparison
        API->>DB: Atomically insert queued review and pinned standards version IDs using the unique comparison key
        Note over API,DB: Unique constraint makes concurrent duplicate submits safe
        API->>Broker: Enqueue review job
        API-->>Web: 202 Accepted (review id)
    end

    Broker->>Graph: Deliver job (start run, thread id = review id)
    Graph->>DB: Status = running
    Graph->>Graph: Parse diff into files, hunks and exact line ranges
    Graph->>Guard: Apply input controls to untrusted diff and repository text
    Guard-->>Graph: Delimited input
    Graph->>Ret: Request context for changed symbols within pinned snapshot and standards versions
    Ret->>VS: Semantic search (callers, schemas, tests, standards)
    Ret->>DB: Symbol and keyword search
    Ret->>Ret: Merge results and rerank
    Ret-->>Graph: Top-k context with exact locations
    Graph->>Guard: Apply input controls to retrieved context before LLM call
    Guard-->>Graph: Delimited context
    Note over Guard,LLM: Input controls reduce risk but cannot guarantee neutralization
    Graph->>LLM: Analyze diff with context (structured output)
    LLM-->>Graph: Candidate findings (path, lines, claim, cited standard)
    Graph->>DB: Checkpoint state

    loop Each candidate within finding limit
        alt Valid citation independently confirms violation in pinned standard
            Graph->>DB: Upsert confirmed finding and citation before patch proposal
        else Execution evidence required
        Graph->>DB: Reserve budget and queued attempt before each new execution including retries
        alt Budget exhausted
            Graph->>Graph: Leave candidate unverified and continue to next candidate
        else Slot reserved or same attempt replayed
        Note over Graph,SM: Reconcile replay by attempt ID before executing
        Graph->>SM: Verify request (snapshot ref, commit, lint/test/repro commands)
        SM->>OS: Retrieve immutable snapshot by reference
        SM->>SR: Create ephemeral container
        Note over SR: Non-root, no network, CPU/memory/PID/time caps, read-only mount, no secrets, no host paths
        SR->>SR: Run linters, tests and targeted reproduction
        SR-->>SM: Exit code and logs (or killed on timeout)
        SM->>SR: Stop and remove container
        SM-->>Graph: Result (status, logs)
        Graph->>OS: Store sandbox logs
        Graph->>DB: Persist sandbox run status, exit code, limits and log object key
        alt Failure reproduced
            Graph->>DB: Upsert confirmed finding with evidence before patch proposal
        else Not reproduced or inconclusive
            Graph->>Graph: Drop finding or label unverified and exclude from main list
        end
        end
        end
    end

    Graph->>Graph: Deduplicate findings by fingerprint (path, line range, rule)
    Graph->>DB: Upsert findings (idempotent on review + fingerprint)
    Graph->>DB: Publish findings immediately with ready_for_review and briefing pending
    Note over Graph,DB: Briefing generation proceeds independently and records available or unavailable

    Dev->>Web: Open review
    Web->>Proxy: GET /api/reviews/:id/findings
    Proxy->>API: Forward request
    API->>API: Auth guard
    API->>DB: Load findings, citations and log references
    API-->>Web: Findings with severity, exact paths, line numbers and log links
    Web-->>Dev: File tree, side-by-side diff and inline findings
```
