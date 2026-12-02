# CodeSense

## Local stack

Install Docker Compose. Copy the entries you need from `.env.example` into your local `.env`. Blank provider keys support archive indexing, Python checks and approved JSON downloads. Set `GEMINI_API_KEY` in the local `.env` to use Gemini for indexing, review, and voice. Set `ZEHN_API_KEY` for ZEHNMIND instead. CodeSense selects ZEHNMIND first, then Gemini, then OpenAI. The API, index worker, review worker and voice service read the key server-side. `ZEHN_LLM_MODEL` defaults to `glm-5.3-flash`. Re-index to build the 1,024-dimensional `zehn-embed` collection. Only upload code, instructions and recordings you may share with your provider. Recreate the API, worker, and voice services after changing keys. Import a fresh snapshot to enable semantic search when switching embedding models. With either provider configured before indexing, the workers also build Qdrant embeddings, retrieve semantic context and request model findings. The voice service uses the same key for hosted transcription and speech synthesis. With both keys blank, **Play briefing** generates an MP3 locally from the review findings and sandbox result.

```sh
docker compose build api sandbox-runner
docker compose up -d
```

Open http://localhost:8080 and register a local account. Sign in, upload a ZIP of the **head revision**, and paste its unified diff and any team standards. The review worker retrieves indexed context and runs Python checks against the uploaded snapshot. Approving a summary queues its downloadable JSON artifact. The API reference is available at http://localhost:8080/api/openapi.json.

Authenticated GitHub archive reads use the server token only for the repository and account configured through GITHUB_REPOSITORY and GITHUB_OWNER_ID (the registration UUID without hyphens). Public archive reads require no credential. Uploaded PDF, Markdown and text standards are available through POST /api/standards. Pass the returned version in the review request.

Run the offline unit tests with `uv run python -m unittest discover -s tests`. Inspect services with `docker compose ps -a` and worker failures with `docker compose logs review-worker sandbox-manager`.

The local stack binds the proxy and development database to loopback. The implementation sequence and broader acceptance criteria are in [the service plan](docs/development/implementation.md).

## Approval and providers

Use the verified patch download action to export a sandbox-checked proposal. GitHub branch creation has its own approval endpoint, `POST /api/reviews/{id}/approve-commit`. It checks the linked repository and reviewed revision and writes a new branch. The export job records the branch and commit SHA. Review-only approval authorizes a JSON summary.

For live voice, select **Start live voice** after opening a review and grant microphone access. The browser detects speech and sends recorded turns over the authenticated WebSocket. Starting a new turn interrupts playback. Hosted integrations require your own keys in the local environment.

Run `uv run python tests/smoke_stack.py` against a running blank-key stack to exercise the full archive-to-approved-download path with a seeded syntax error.

## Seeded evaluation

Six seeded reviews cover arithmetic and empty-input regressions, a standards violation and three clean controls. Each case includes unrelated files and a pinned standards document. Run `uv run python tests/benchmark_stack.py` to compare lexical retrieval with reranking, and a fixed pattern-based candidate baseline with sandbox and standards verification.

| Metric | Baseline | Verified or reranked |
| --- | ---: | ---: |
| Defect precision | 75% | 100% |
| Defect recall | 100% | 100% |
| False-positive rate | 33% | 0% |
| Relevant code in top four | 100% | 100% |
| Relevant standard in top four | 100% | 100% |

Median review latency in this local run was 1.05 seconds, including client polling and excluding indexing. The small dataset measures these six fixtures only.

## Team review walkthrough

1. Create a shared project under **Account** and add another registered account as a viewer or reviewer. API clients select the project with the `X-Project-ID` header. Omitting it selects personal storage.
2. Under **Repositories**, index the head ZIP or GitHub ref. Previously indexed revisions can be reopened by snapshot ID.
3. In **Review workspace**, attach a Markdown, text or PDF standard and submit a diff. For an offline example, add a Python file containing `print(1)` and upload a standard containing “Do not use print in application code.” Open the changed file and inspect the linked source line and standard.
4. Inspect sandbox output, record feedback, and approve or reject each export action. Decisions persist for the specific review and artifact. The worker checks a linked Git head before publishing a new branch.
5. Open **Discussion** to ask about the review. Use `docker compose exec -T api python - < tests/mocked_pr_stack.py` to exercise GitHub intake, embeddings, patch verification, approval, and a complete voice turn with deterministic provider doubles. This test uses a temporary PostgreSQL schema and real local workers' processing functions, object storage, vector search, and Docker sandbox.
6. Run `uv run python tests/project_stack.py` to verify viewer/reviewer permissions, personal isolation, standards citations and a shared approved export against the running stack.

For local HTTPS, set `TLS_CERTIFICATE` and `TLS_PRIVATE_KEY` to certificate and key paths and start Compose with `-f compose.yaml -f deploy/compose.tls.yaml`. The HTTPS listener binds to loopback port 8443.

To check the disposable runner itself, run `docker compose exec -T sandbox-manager python - < tests/sandbox_stack.py`. It inspects its effective resource limits and runs a sleeping test through the real wall timeout.

The five-turn WebSocket fixture measured a **4.35 ms median** from submitted audio bytes to returned audio bytes in the in-process test client. Transcription, model and synthesis responses were mocked. This measures application overhead, including retrieval, and excludes microphone, Internet and hosted inference latency.

## GitHub sign-in

Email registration signs you in immediately. The browser retains your session across refreshes in the same tab. Use **Account → Sign out** to revoke it.

To enable **Continue with GitHub**, register a GitHub OAuth App with homepage `http://localhost:8080` and callback `http://localhost:8080/auth/github/callback`. Set `GITHUB_OAUTH_CLIENT_ID` and `GITHUB_OAUTH_CLIENT_SECRET` in the local .env and recreate the API container. For HTTPS deployments set `GITHUB_OAUTH_CALLBACK_URL` to the matching public callback. Existing email users can sign in with their password and select **Link GitHub** using the same verified primary email. The login flow requests email access. Private repository imports use the separately configured repository token.

### Select a PR or a diff

In Code review, select an indexed repository and open **Pull requests**. Filter by state, select a PR to inspect its diff and branches, then run the review. CodeSense indexes the selected head commit when needed and checks the head again before submission. Under **Unified diff**, paste a patch into Monaco or open a local .diff or .patch file against the selected snapshot. Attach review standards below the editor.

To try a real review, index `mirkhamroev/mediflow-erp` at `main`, select **Closed**, and open **#1 Develop**. GitHub serves this large PR in pages of changed files. Select a file to inspect its unified diff. Select **All changed files** and **Run review** to review validated text patches across the PR. The result lists coverage and any unavailable patches. Open **Discussion → Play briefing** to hear the result.

The review workspace uses React, TypeScript, Vite, TanStack Query, Tailwind CSS and Monaco Editor. WaveSurfer renders briefing audio in Discussion. Compose builds the frontend into the proxy image. Rebuild it after frontend edits with `docker compose build proxy`.

### Account integrations

Set a persistent random CODESENSE_CREDENTIAL_KEY in the server environment (generate one with openssl rand -hex 32). Back it up separately from PostgreSQL. Replacing this key requires re-entering saved credentials. Account → GitHub settings accepts a personal token scoped to one owner/repository. Use pull request and contents read access for review, and contents write access for approved branch exports.

Set CODESENSE_ADMIN_USER_ID to the trusted administrator’s CodeSense UUID displayed on Account, then recreate the API service. That account can configure GitHub and Google under Sign-in providers. Register a web OAuth application with the selected provider, copy the callback URL from Account, and save its client ID and secret. Set the corresponding GITHUB_OAUTH_CALLBACK_URL or GOOGLE_OAUTH_CALLBACK_URL for a public HTTPS deployment. Existing users sign in first and choose Link GitHub or Link Google to attach a verified identity.
