# Sequence 3: Patch Proposal with Human-Approval Pause/Resume

Covers the bounded repair loop, the durable approval interrupt, restart survival, resume, and export of approved items only.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Web as Web App
    participant Proxy as Reverse Proxy
    participant API as API Server (Approval Controller)
    participant Export as Export Worker
    participant Outbox as Outbox Publisher
    participant DB as PostgreSQL
    participant Broker as Redis Broker
    participant Graph as Review Graph
    participant LLM as LLM Provider
    participant Guard as Injection Guard
    participant SM as Sandbox Manager
    participant SR as Sandbox Runner
    participant OS as MinIO
    participant Git as Git Hosting

    Note over Graph: Entry point: a persisted confirmed finding that has a proposed fix
    Graph->>Guard: Apply input controls to finding and retrieved context
    Guard-->>Graph: Delimited untrusted input
    Graph->>LLM: Propose patch for confirmed finding
    LLM-->>Graph: Candidate patch

    Graph->>DB: Create patch and immutable initial revision
    loop Initial check plus up to three repairs while verification is needed
        Graph->>DB: Reserve slot before each new physical attempt including infrastructure retries
        alt No slot available
            Graph->>Graph: End patch checking with finding confirmed and patch unverified
        else Slot reserved
        Note over Graph,SM: Reconcile replay by stable attempt ID before executing
        Graph->>SM: Apply patch in fresh sandbox, run target tests and lint
        SM->>OS: Retrieve immutable reviewed snapshot
        SM->>SR: Create ephemeral container (same isolation limits)
        SR-->>SM: Test and lint output
        SM->>SR: Stop and remove container
        SM-->>Graph: Result and logs
        Graph->>OS: Store patch-check sandbox logs
        Graph->>DB: Persist sandbox run status, exit code, limits and log object key
        alt Tests pass
            Graph->>Graph: Patch verified, exit loop
        else Tests fail and iterations remain
            Graph->>Guard: Apply input controls to failing logs and context
            Guard-->>Graph: Delimited untrusted input
            Graph->>LLM: Repair patch using guarded output
            LLM-->>Graph: Revised patch
            Graph->>DB: Persist new immutable revision before checking it
        else Iteration cap reached
            Graph->>Graph: Mark patch unverified and do not offer it
        end
        end
    end

    Note over Graph,DB: Only verified revisions can enter patch approval
    Graph->>DB: Checkpoint state, status = awaiting_approval
    Note over Graph,DB: Interrupt: run is suspended, worker slot is released, nothing waits in memory
    opt Service restart while pending
        Note over Graph,DB: Workers and API may restart. Pending approval is still in PostgreSQL.
    end

    Dev->>Web: Review patch side by side with sandbox logs
    Web->>Proxy: POST /api/reviews/:id/patches/:pid/decision
    Proxy->>API: Forward approve or reject decision
    API->>API: Auth guard and role check
    API->>DB: Atomically persist decision, audit and resume event plus export event for approval only
    API-->>Proxy: 202 Accepted
    Proxy-->>Web: 202 Accepted
    Outbox->>DB: Read unpublished events
    Outbox->>Broker: Publish resume and approved export jobs
    Outbox->>DB: Mark events published and retry safely on failure
    Note over Outbox,Export: Delivery may repeat. Use stable export IDs and reconcile remote effects before retry

    par Graph resume
        Broker->>Graph: Deliver resume job
        Graph->>DB: Load checkpoint and all required durable decisions
        Graph->>Graph: Resume from interrupt
        alt All required items decided
            Graph->>DB: Finalize graph state, status = completed
        else Items still pending
            Graph->>DB: Remain awaiting_approval and suspend again
        end
    and Export delivery
        opt Item approved
        Broker->>Export: Deliver approved export job
        Export->>DB: Recheck approval, prior outcome and reviewed commit SHA
        alt Approved download target (default for archive-only review)
            Export->>OS: Write or reuse approved review or patch under stable export key
            Export->>DB: Record download object and success
        else Approved Git target with explicitly linked remote
        Export->>Git: Look up stable marker before checking the current head
        alt Prior effect found
            Export->>DB: Record recovered success and external reference
        else No prior effect
        Export->>Git: Read current branch head
        alt Head still matches reviewed SHA
            Export->>Git: Perform approved write against reviewed head using stable marker
            alt Export succeeds
                Git-->>Export: Result
                Export->>DB: Record export success and external reference
            else Export fails
                Export->>DB: Record failure and retry safely within limit
            end
        else Head has moved
            Export->>DB: Mark approval stale, require re-review
        end
        end
        end
        end
    end
    Note over API,Export: Rejected decisions create no export job. Feedback is recorded with the decision
    Web->>Proxy: Poll review and export status
    Proxy->>API: Forward request
    API->>DB: Read graph and export statuses separately
    API-->>Proxy: Review status and export outcome or pending
    Proxy-->>Web: Review status and export outcome or pending
    opt Download export available
        Web->>Proxy: Request approved artifact
        Proxy->>API: Authorize review access and issue signed read URL
        Web->>Proxy: Download using signed URL
        Proxy->>OS: Forward signed read
    end
```
