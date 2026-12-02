# CodeSense implementation sequence

Start from the existing PostgreSQL Compose service, Alembic migration and Python package. Each numbered step describes implementation work and an acceptance check. The C4 container names identify deployment boundaries. The SPA runs in the browser and the sandbox runner exists only for the duration of a job.

1. **PostgreSQL and migrations.** Package the Python application and migrations in a reusable image. Run Alembic as a one-shot job after PostgreSQL becomes healthy. Verify a fresh install and a second startup against the same volume. Both must reach the same schema revision.
2. **Redis message broker.** Configure separate queues for indexing, review, resume and export. Persist queued jobs, acknowledge after processing and make consumers safe against duplicate delivery. Kill a consumer after it writes its result and verify that redelivery produces one logical result.
3. **MinIO object storage.** Provision private storage for uploads, immutable snapshots, standards, logs, audio and exports. Scope object keys to the owning project and issue expiring download URLs after authorization. Test access across two projects and after URL expiry.
4. **Qdrant vector store.** Configure collections against the selected embedding dimensions. Index project, repository, snapshot and standards-version filters. Use PostgreSQL for symbol and text lookup. Verify a search excludes other tenants and superseded versions.
5. **FastAPI server.** Implement authentication and project membership checks, then repository and standards ingestion, review submission, findings, feedback, approvals and authorized artifact reads. Atomically persist approval, audit and outbox records. Run the outbox publisher with retry and stable job identifiers. Test an unauthorized read and restart immediately after an approval commits.
6. **Index worker.** Consume Git and archive inputs, persist immutable snapshots, parse functions and classes, extract versioned standards sections and write metadata and embeddings. Publish a snapshot after its index is ready. Test two commits containing an unchanged file, a rename and a deletion. Check retrieval for both commits.
7. **Sandbox runner and manager.** Build a non-root runner image with a fixed check suite. Give only the manager access to the Docker runtime. Stage the selected snapshot read-only, disable networking, drop capabilities and enforce CPU, memory, PID, output and wall-clock limits. Capture logs and remove runners on completion or timeout. Verify isolation and cleanup with harmless fixtures.
8. **Review worker.** Parse the diff, retrieve relevant code and standards, and checkpoint the LangGraph workflow in PostgreSQL. Link findings to exact lines, pinned citations and sandbox evidence. Meter each verification attempt, cap repairs and deduplicate repeated findings. Publish findings before briefing generation. Restart at the approval pause and verify that resuming preserves decisions and run budgets.
9. **Export worker.** Consume approved outbox jobs and bind every export to the reviewed revision. Produce an authorized download for archives. For linked Git remotes, reconcile the stable export marker and check the current head before writing. Test duplicate delivery, a moved head and a crash after a successful remote write.
10. **Shared Q&A and voice service.** Use the same access-scoped retrieval library for text and speech. Implement transcription, grounded answers, optional synthesis and stored briefings. Test with deterministic speech and model adapters. The C4 design specifies recorded HTTP messages. The product brief also requires live WebSocket voice with interruption. Track and test both interaction modes independently.
11. **Browser web app.** Connect project selection, upload and review submission to the API. Render file navigation, side-by-side diffs, inline findings, citations, verification logs and explicit approval controls. Add review history, feedback, text chat, recording and playback. Exercise an archive review through an approved download.
12. **Nginx and Compose integration.** Serve built SPA assets, route API, voice, WebSocket and signed storage traffic, and configure TLS for deployment. Add readiness checks, private service networking and persistent volumes. Launch the stack from a fresh checkout, interrupt it during a review, then verify recovery through the browser entry point.
13. **Evaluation and handoff.** Run the automated suite offline with provider doubles. Benchmark seeded PRs for retrieval, finding precision, false positives and latency. Record the dataset revision and results. Document startup, configuration, indexing, review, approval and voice in the README.

## External configuration

Keep hosted model, embedding, Git and speech API credentials empty in the distributed configuration template. Supply real values through local configuration when testing those integrations. Keep provider-specific settings independent so the offline suite can run with every credential blank.

## Design sources

- [Product requirements and deliverables](<Code Review Tool Development.md>)
- [C4 container model](../architecture/c4-diagram/workspace.dsl)
- [Service responsibilities](../architecture/c4-diagram/explanation.md)
- [Workflow sequences](../architecture/sequence-diagrams/)

## Implementation and verification record

| Boundary | Runtime entry point | Evidence |
| --- | --- | --- |
| Browser and Nginx | `web/index.html`, `web/app.js`, `deploy/nginx.conf` | Proxy smoke test, JavaScript syntax check |
| API and migrations | `codesense.main:app`, `alembic upgrade head` | Registration, login, archive upload, review, approval and download in Compose |
| Index worker and storage | `python -m codesense.workers.consumer index`, MinIO, Qdrant | Archive retrieval tested with local storage. Hosted embeddings require a key. |
| Review worker and queue | `python -m codesense.workers.consumer review`, Redis, PostgreSQL | Seeded reviews, result persistence and duplicate submission tested |
| Review graph | `codesense.review.workflow.review_graph` | Graph unit test and local review fixture |
| Sandbox manager and per-job runner | `codesense.sandbox_manager.app:app`, `deploy/check.py` | Syntax error and Python unit-test regressions detected inside Docker |
| Export worker | `python -m codesense.workers.consumer export` | Approved JSON artifact downloaded and compared with review output |
| Voice | `codesense.services.voice:app` | WebSocket transcription, answer and audio delivery tested with mocked providers |

Private reviews use the authenticated account namespace. Shared projects use an explicit project header and membership checks on HTTP and WebSocket access. The acceptance suite verifies a viewer can inspect a shared review and only a reviewer or owner can approve an export. PostgreSQL stores decisions independently for summary, patch and commit exports.

The six-case evaluation, reproduction commands and optional local TLS configuration are in the README. Provider doubles exercise the external interfaces without credentials. Live provider quality, network latency and writes to an actual hosted repository require a separately configured environment.

## Requirements audit

| Requirement | Implemented behavior | Acceptance evidence |
| --- | --- | --- |
| Source intake and versioning | ZIP and GitHub head snapshots, pinned PR diffs, content-addressed archive keys, versioned standards, stable review IDs | Local smoke test, repeated archive import, mocked GitHub PR |
| Context retrieval | Python symbol and import metadata, keyword candidates, optional embedding search, rank fusion and pinned standards passages | Chunk and reranking unit tests, actual Qdrant search with test embeddings, six seeded reviews |
| Verification and repair | Independent non-root runners, static checks, Python test discovery, bounded corrective patches, preserved test files and immutable verification output | Syntax and logic regression fixtures, actual CPU/memory/PID/network limits and timeout, mocked repair accepted only after sandbox checks |
| Review and approval | Changed-file tree, side-by-side diffs, inline findings, severity, standard citations, logs, review feedback, per-revision approval or rejection | Browser test through inline finding and pending decision at mobile width, permission tests and approved artifact comparison |
| Access control | Private accounts and shared projects, read-only viewers, reviewer writes, project-scoped artifacts and session checks | Nonmember denial, private namespace isolation, role change and shared export in Compose |
| Voice and chat | Authorized retrieval for follow-up questions, stored briefings, signed audio links, HTTP recordings and interruptible WebSocket turns | Mocked transcription, retrieval-backed answer and synthesis across five voice turns |
| Deliverables | Editable architecture sources, migrations, container stack, offline suite, seeded evaluation, README walkthrough | DBML compiled to SQL, Compose configuration validated, unit and integration suites run |

Python is the execution target of the bundled sandbox. Other text formats can contribute retrieval context. The seeded benchmark measures the bundled checks. Hosted voice latency and model quality need a credentialed evaluation. The separately labeled stretch goals in the product brief are optional.
