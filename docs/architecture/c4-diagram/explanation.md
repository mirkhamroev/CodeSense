# C4 model notes

The DSL is the editable source for the system context, container and component views. The model depicts a hosted provider deployment: hosted LLM/embedding and speech services are external. A deployment using local vLLM/TEI or faster-whisper/Piper needs a separate deployment view or profile that places those services inside its own operational boundary. Providers are mocked in automated tests.

## API Server

The authorization guard checks access to repositories, documents, reviews, chat and audio. Repository and standards controllers store uploads and dispatch indexing; the review controller creates and reads reviews. The approval controller commits decisions, audit records and outbox events together. The API's background outbox publisher delivers resume and approved export jobs to Redis. The audio controller issues a short-lived URL; the browser reads audio through the reverse proxy to object storage. The chat controller uses the shared Q&A library for guarded retrieval and grounded answers.

## Index Worker

The job consumer coordinates snapshot creation, parsing and incremental indexing. The snapshot manager fetches Git repositories or reads uploaded archives and stores immutable snapshots in object storage. The parser produces code and standards chunks; the index writer updates metadata and vectors, including removal of stale entries. The sandbox manager retrieves the same immutable snapshot for an execution.

## Review Worker

The job consumer starts or resumes the Review Graph. The graph coordinates diff parsing, input controls, hybrid retrieval, verification and bounded repair, status updates, checkpointing and briefing generation. The sandbox client submits isolated runs and stores returned logs. A pinned standards citation can confirm a finding without a sandbox slot. Each new physical execution reserves budget, including the initial patch check and up to three repairs. Findings are published before independent briefing generation. The verifier filters and deduplicates findings; the checkpointer persists state in PostgreSQL. Input controls reduce prompt-injection risk but do not guarantee that untrusted content is safe.

## Voice Service and shared Q&A

Request authorization checks review access. The browser records a complete message and sends it over HTTP. The voice orchestrator obtains a transcript through STT, requests a textual answer and invokes TTS only when an audio answer is requested. It returns the text and, when requested, the completed audio message, and stores transcripts and latency metrics. Both voice and text chat use the same Q&A library within their own processes: it applies controls to untrusted transcripts and retrieved content, retrieves authorized context and generates grounded answers. The two component boxes represent one shared library, not a separate network service.

## Export and sandbox boundaries

The Export Worker consumes approved export jobs independently of the API request. It reconciles an existing Git marker before checking the head for a new write. Archive-only reviews offer approved downloads through signed URLs. Git targets require an explicitly linked remote. Export status is tracked separately from graph completion; stale heads require re-review. Durable dispatch and idempotent processing must prevent a lost or duplicated export when a process fails.

The Sandbox Manager alone has Docker access. It retrieves a snapshot and uses the Docker runtime to start, limit, monitor and remove an ephemeral runner. The runner executes untrusted code without network access, secrets or host paths, under resource and time limits. The runner relationship describes lifecycle control rather than an API endpoint on the runner.
