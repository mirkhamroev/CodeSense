# Code Review Tool Development

## Project snapshot

| Field | Details |
| --- | --- |
| Project | AI Code Review Agent |
| Project ID | AI-APP-06 |
| Product type | Full-stack AI web application |
| Difficulty | Advanced |
| Suggested duration | 5–7 working days |
| Primary focus | Code-aware RAG, sandboxed test verification, LangGraph review/patch loops, and spoken PR walkthroughs |

## Product vision

Engineering teams spend significant senior developer time reviewing pull requests for missing edge cases, subtle regressions, **style violations,** and broken tests. **Diff-only LLM reviewers** often lack repository context and can produce noisy or unverified comments.

Build a **complete web application** that lets engineering teams:

- Connect Git repositories or upload repository archives.
- Add internal coding standards, Architecture Decision Records (ADRs), and security checklists.
- Submit pull requests or branch diffs for review.
- Inspect findings verified in an **isolated sandbox**, with suggested fixes in a **web diff viewer**.
- Approve changes before any review is exported or any patch is accepted or committed.
- Discuss reviews **through chat or live voice.**

### Example end-to-end workflow

1. **Connect and index:** A team lead connects a repository and uploads engineering guidance. Background workers parse code by structure—such as functions, classes, and modules—and index it with the documents.
2. **Review a change:** A developer submits a pull request or branch diff. The agent analyzes changed files and retrieves relevant callers, tests, schemas, and team standards from across the codebase.
3. **Verify findings:** The agent runs linters, tests, and optional targeted reproduction checks in an **isolated Docker sandbox**. A bounded repair loop can test proposed fixes; unverified or noisy findings are filtered out.
4. **Inspect and approve:** The developer reviews side-by-side diffs, inline comments with exact paths and line numbers, sandbox logs, and suggested patches. Nothing is exported or applied without explicit approval.
5. **Discuss by voice:** For a large pull request, the developer can generate a spoken walkthrough or ask live questions while browsing the diff—for example, why a sandbox test failed and which callers may be affected.

## Core product features

### Repository and standards indexing

- **Connect Git repositories or upload archives; maintain an up-to-date branch/commit snapshot**.
- Store internal standards and architecture documents **(PDF, Markdown, and TXT) in MinIO**.
- Use **structure-aware code chunking** that preserves module paths, class/function boundaries, and imports rather than arbitrary character slices.
- Combine **semantic retrieval** with **symbol/keyword search** and reranking.
- **Incrementally re-index new commits** so unchanged files are not unnecessarily re-embedded.

### Context-aware review and verification

- Analyze submitted pull requests and diffs using surrounding repository context, including callers, schemas, and tests, plus uploaded standards.
- Identify potential bugs, missing error handling, concurrency issues, and standards violations.
- Run linters, static checks, and tests in an isolated, resource-capped Docker sandbox with strict timeouts and no unrestricted network access.
- Use a bounded review-and-repair workflow to verify suspected bugs and proposed patches against real test output.
- Distinguish confirmed defects from unverified suggestions; cite exact code and standards locations.

### Review workspace and approval

- Provide a file tree, side-by-side diff viewer, and inline findings mapped to exact paths and line numbers.
- Show severity badges, linked engineering-document citations, and reproducible sandbox logs.
- Propose concrete patches with sandbox evidence.
- Keep approval persistent across service restarts. Require explicit developer approval before exporting review summaries, accepting patches, or creating a branch/commit.
- Track review history, engineer feedback on false positives, and versioned re-reviews as commits change.
- Make re-running a review on the same commit idempotent so findings are not duplicated.

### Audio and live voice

- Generate concise spoken PR briefings covering high-risk changes, test results, and key findings; store and stream audio safely from object storage.
- Support live voice Q&A over WebSocket using VAD and STT, followed by retrieval/graph context and TTS, with barge-in support.
- Answer questions about impacted modules, dependency graphs, test failures, and suggested fixes while the developer inspects diffs.

## Project lifecycle and architecture design

Follow the three phases below. Complete the architecture design before writing application code.

### Phase 1 — Requirements and problem discovery

Study:

- AST- and structure-aware code indexing.
- Sandbox isolation and security boundaries.
- Diff-context retrieval.
- False-positive filtering.

### Phase 2 — Architecture and design

Submit an architecture pack with editable sources and written rationale for key trade-offs. Include:

- **C4 diagrams:** System Context, Container, and Component views showing the web app, API, workers, isolated sandbox runner, vector store, object storage, speech/LLM services, and internal modules.
- **Sequence diagrams:** End-to-end flows for repository/standards indexing, PR review with sandbox execution, patch proposal with human-approval pause/resume, and voice PR Q&A.
- **Database diagram:** An entity-relationship diagram for chosen tables, relationships, constraints, and indexing boundaries.
- **LangGraph diagrams:** Graph topology and state flow for diff-review nodes, sandbox verification/repair loops, bounded iteration guards, human-approval interrupts, and retry/checkpoint boundaries.

Possible editable diagram tools include Mermaid, Draw.io/diagrams.net, Excalidraw, PlantUML, Structurizr, D2, and dbdiagram.io.

### Phase 3 — Build, test, and evaluate

Implement the containerized application incrementally. Prove sandbox safety and review accuracy with automated tests, then measure retrieval, defect detection, and latency.

## Engineering expectations and constraints

The database schema, code-indexing strategy, sandbox boundaries, API contracts, and LangGraph workflows are design responsibilities. Justify decisions before implementation—for example, how chunks retain symbol context, how sandbox containers are isolated and cleaned up, and how incremental indexing avoids stale references.

<aside>
🛡️

**Critical: sandbox and security requirements**

- Never run untrusted repository code inside API or worker processes. Execute it only in ephemeral, resource-capped containers with CPU, memory, and time limits; run as non-root and restrict network access.
- Protect against prompt injection in repository comments, READMEs, and commit messages.
- Never expose secrets or host filesystem paths to sandboxed runs.
- Enforce user/project authorization across repositories, diffs, standards documents, and audio briefings.
- Clean up isolated containers and preserve strict execution boundaries.
</aside>

<aside>
✅

**Human approval is mandatory:** Proposed fixes and review submissions must pause for explicit developer approval before export, acceptance, or commit. Pending approvals must survive service restarts.

</aside>

Additional expectations:

- Do not emit unverified patch noise: findings and patches must cite exact code/standard locations and reflect actual sandbox verification rather than blind LLM guesses.
- Bound iterative repair loops so agents cannot run indefinitely.
- Make reviews idempotent for the same commit and avoid duplicate findings.
- Ensure the full local stack boots through Docker Compose, including frontend, API, workers, sandbox manager, database, vector store, broker, object storage, and reverse proxy.

## Verification and quality bar

### Automated tests

Cover:

- Structure-aware code chunking and hybrid retrieval.
- Sandbox timeout and resource enforcement.
- Prompt-injection safeguards.
- Review state transitions and approval pause/resume.
- Idempotent re-reviews.
- WebSocket voice interactions.
- End-to-end PR review flows using mocked AI providers.

### Seeded PR evaluation benchmark

Create seeded PRs containing real logic bugs, missing edge cases, standards violations, and clean decoy PRs. Measure and report:

- Code and standards retrieval Recall@k, with and without reranking.
- Bug-detection precision/recall and false-positive rate before versus after sandbox verification.
- Review completion latency and live voice Q&A turn latency.

## Technology options and references

Choose tools that fit the design and justify the choices; these are options, not a prescribed stack.

- **Architecture diagrams:** Mermaid, Draw.io/diagrams.net, Excalidraw, PlantUML, Structurizr, D2, dbdiagram.io.
- **Backend and data modeling:** FastAPI, Pydantic, SQLAlchemy, SQLModel, Alembic.
- **Code and repository indexing:** Tree-sitter, GitPython.
- **Databases, vector search, and object storage:** PostgreSQL, pgvector, Qdrant, Milvus, MinIO.
- **Queues and workflow orchestration:** Celery, ARQ, NATS JetStream, RabbitMQ, Redis, LangGraph, LangChain, PydanticAI.
- **LLMs and embeddings:** OpenAI API, vLLM, Sentence Transformers, Text Embeddings Inference.
- **Speech and audio:** FFmpeg, faster-whisper, Silero VAD, Deepgram, ElevenLabs, Piper TTS.
- **Frontend and review UI:** React, Next.js, Vite, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, Monaco Editor, WaveSurfer.js, MDN WebSockets API.
- **Infrastructure and testing:** Docker, Docker SDK for Python, Nginx, Pytest, HTTPX.
- **Observability and evaluation:** OpenTelemetry, Langfuse, Ragas.

## Deliverables

1. Git repository with meaningful commit history.
2. Architecture design pack with editable C4, sequence, database, and LangGraph diagrams, plus written rationale for key trade-offs.
3. Full-stack containerized web application: PR/diff review UI, FastAPI backend, workers, isolated sandbox runner, storage, reverse proxy, and Docker Compose setup.
4. Automated test suite that passes without paid external AI calls.
5. Seeded PR benchmark dataset and a brief report covering retrieval, defect precision/false-positive reduction, and latency measurements.
6. Clear README with setup instructions and a demonstration of repository/standards indexing, sandbox-verified PR review, human patch approval, and spoken walkthrough or voice Q&A.

## Stretch goals

- Add specialized correctness, security, and performance reviewers that consolidate and deduplicate findings.
- Add GitHub/GitLab webhook ingestion and export PR comments only after approval.
- Visualize call graphs or impact radius to show downstream modules affected by a diff.
- Support dependency indexing across multiple repositories and shared internal packages.