# Sequence 1: Repository and Standards Indexing

Covers repository connection and incremental indexing (A) and standards/ADR indexing (B).

```mermaid
sequenceDiagram
    autonumber
    actor TL as Team Lead
    participant Web as Web App
    participant Proxy as Reverse Proxy
    participant API as API Server
    participant Broker as Redis Broker
    participant IW as Index Worker
    participant Git as Git Hosting
    participant OS as MinIO
    participant DB as PostgreSQL
    participant VS as Qdrant
    participant LLM as Embedding Provider

    rect rgb(235, 245, 255)
    Note over TL,LLM: A. Repository indexing
    TL->>Web: Connect repository or upload archive
    Web->>Proxy: POST /api/repositories
    Proxy->>API: Forward request
    API->>API: Auth guard checks user and project authorization
    API->>DB: Register repository or archive source
    opt Archive upload
        API->>OS: Store archive
    end
    API->>Broker: Enqueue index job (repo id, branch)
    API-->>Web: 202 Accepted (repo id)
    Broker->>IW: Deliver index job
    alt Git remote
        IW->>Git: Fetch branch and resolve head commit SHA
    else Uploaded archive
        IW->>OS: Read archive and derive an immutable revision ID from its SHA-256 digest
    end
    IW->>OS: Store immutable repository snapshot for this commit
    IW->>DB: Load active snapshot and create pending snapshot version
    IW->>IW: Compute changed, added and deleted files
    loop Each changed or added file
        IW->>IW: Tree-sitter parse into symbol-aware chunks (module path, class/function, imports)
        IW->>DB: Idempotently write pending chunk metadata and membership
        IW->>LLM: Embed new or changed chunks only
        LLM-->>IW: Vectors
        IW->>VS: Idempotently upsert vectors with stable IDs and version metadata
    end
    alt All pending metadata and vectors reconciled
        IW->>DB: Atomically publish snapshot as active and mark indexed
        Note over DB,VS: Retrieval resolves the active version and excludes pending data
        IW->>VS: Garbage-collect vectors no longer needed by any active snapshot
    else Partial failure or interrupted job
        IW->>DB: Keep version pending and record error
        Broker->>IW: Retry with backoff and reconcile idempotently
        opt Retry limit exhausted
            IW->>DB: Mark version failed and retain previous active snapshot
        end
    end
    end

    rect rgb(240, 255, 240)
    Note over TL,LLM: B. Standards and ADR indexing
    TL->>Web: Upload standards (PDF, Markdown, TXT)
    Web->>Proxy: POST /api/projects/:id/standards
    Proxy->>API: Forward request
    API->>API: Auth guard checks user and project authorization
    API->>OS: Store original document
    API->>DB: Register logical document and its pending version
    API->>Broker: Enqueue standards job
    API-->>Web: 202 Accepted
    Broker->>IW: Deliver standards job
    IW->>DB: Load pending document version
    IW->>OS: Read document
    IW->>IW: Extract text and split by headings and sections
    IW->>LLM: Embed sections
    LLM-->>IW: Vectors
    IW->>DB: Idempotently write pending section metadata
    IW->>VS: Idempotently upsert vectors with stable IDs and version metadata
    alt Metadata and vectors reconciled
        IW->>DB: Atomically publish document version and mark indexed
        IW->>VS: Garbage-collect vectors unused by active versions
    else Partial failure or interrupted job
        IW->>DB: Keep version pending and record error
        Broker->>IW: Retry with backoff and reconcile idempotently
        opt Retry limit exhausted
            IW->>DB: Mark version failed and retain previous active version
        end
    end
    end
```
