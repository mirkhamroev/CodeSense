workspace "AI Code Review Agent" "C4 model for AI-APP-06: code-aware RAG, sandbox-verified PR review, human approval, voice walkthroughs" {

    !impliedRelationships false

    model {

        # ---------- People ----------
        developer = person "Developer" "Submits PRs/diffs, inspects sandbox-verified findings, approves or rejects patches, asks questions by chat or voice."
        teamLead = person "Team Lead" "Connects repositories and uploads coding standards, ADRs and security checklists."

        # ---------- External systems ----------
        gitProvider = softwareSystem "Git Hosting" "GitHub / GitLab repositories and approved exports." "External"
        llmProvider = softwareSystem "Hosted LLM and Embedding Provider" "Hosted reasoning and embedding APIs. Local providers are an alternative deployment profile." "External"
        speechProvider = softwareSystem "Hosted Speech Services" "Hosted STT and TTS APIs. Local speech engines are an alternative deployment profile." "External"

        # ---------- The system ----------
        reviewAgent = softwareSystem "AI Code Review Agent" "Indexes repositories and team standards, reviews PRs with repository context, verifies findings in an isolated sandbox, requires human approval before export, and supports spoken briefings and voice-message Q&A." {

            proxy = container "Reverse Proxy" "Single entry point. TLS termination, routes API and voice-message requests, and serves the SPA assets and signed audio reads." "Nginx" "Proxy"

            web = container "Web App" "File tree, side-by-side diff viewer, inline findings with severity and citations, sandbox logs, approval controls, chat and voice panel, audio player." "React, TypeScript, Monaco Editor, WaveSurfer.js, TanStack Query" "Web Browser"

            api = container "API Server" "REST API: authN/authZ, repositories, standards, reviews, approvals, audio access. Never executes repository code." "Python, FastAPI, Pydantic, SQLAlchemy" "Service" {
                authGuard = component "Auth and Authorization Guard" "Validates identity and enforces user/project authorization on every repository, diff, document and audio resource." "FastAPI dependency"
                repoCtl = component "Repository Controller" "Connect repositories or upload archives; trigger (re)indexing of branch/commit snapshots." "FastAPI router"
                standardsCtl = component "Standards Controller" "Upload PDF/Markdown/TXT standards, ADRs and checklists; stores originals in object storage." "FastAPI router"
                reviewCtl = component "Review Controller" "Submit PR/diff, return findings, history, re-reviews. Pins the head snapshot and published standards. Deduplicates by project, repository, base, head and configuration hash including standards." "FastAPI router"
                approvalCtl = component "Approval Controller" "Records explicit approve/reject decisions durably, then requests graph resume." "FastAPI router"
                audioCtl = component "Audio Controller" "Authorizes audio access and issues short-lived read URLs." "FastAPI router"
                chatCtl = component "Chat Controller" "Authorizes text questions and returns grounded answers." "FastAPI router"
                apiQa = component "Q&A Module" "Shared library for guarded retrieval and grounded answer generation, used in API and Voice Service." "Python library"
                outboxPublisher = component "Approval Outbox Publisher" "Polls committed approval events and publishes resume and approved export jobs with stable IDs." "Background publisher"
                dispatcher = component "Job Dispatcher" "Enqueues index and review jobs on the broker." "Celery client"
            }

            indexWorker = container "Index Worker" "Indexes immutable repository snapshots and standards incrementally." "Python, Celery, Tree-sitter, GitPython" "Worker" {
                indexConsumer = component "Index Job Consumer" "Consumes indexing jobs and coordinates snapshots and indexing." "Celery task"
                snapshotter = component "Snapshot Manager" "Fetches Git or uploaded archives and stores immutable commit snapshots." "Python"
                parser = component "Parser and Chunker" "Parses code and standards into symbol-aware or section-aware chunks." "Tree-sitter, Python"
                indexWriter = component "Incremental Index Writer" "Embeds changed chunks and removes stale index entries." "Python"
            }

            reviewWorker = container "Review Worker" "Runs the LangGraph review workflow: diff analysis, hybrid retrieval, sandbox verification, bounded repair loop, false-positive filtering, approval interrupt, spoken briefing generation." "Python, Celery, LangGraph" "Worker" {
                jobConsumer = component "Job Consumer" "Consumes review/resume jobs; starts or resumes a graph run keyed by review ID and commit SHA." "Celery task"
                diffParser = component "Diff Parser" "Parses changed files and hunks into exact paths and line ranges." "Python"
                injectionGuard = component "Prompt-Injection Guard" "Treats repository text as untrusted data and applies input controls before LLM calls; it cannot guarantee removal of all malicious instructions." "Python"
                retriever = component "Hybrid Retriever" "Semantic search plus symbol/keyword search over callers, schemas, tests and standards, followed by reranking." "Python"
                reviewGraph = component "Review Graph" "LangGraph topology with bounded iteration guards, retry boundaries and a human-approval interrupt." "LangGraph"
                sandboxClient = component "Sandbox Client" "Submits verification jobs and persists returned sandbox logs." "HTTP client"
                verifier = component "Finding Verifier and Deduper" "Keeps only findings backed by sandbox evidence or exact standards citations; deduplicates; idempotent upsert." "Python"
                checkpointer = component "Checkpointer" "Persists graph state so pending approvals survive restarts." "LangGraph Postgres checkpointer"
                briefingGen = component "Briefing Generator" "Builds concise spoken PR briefing script, synthesizes audio, stores it." "Python"
            }

            voice = container "Voice Service" "Processes recorded voice questions using STT, shared Q&A and optional TTS; returns complete messages over HTTP." "Python, FastAPI" "Service" {
                voiceAuth = component "Request Authorization" "Validates identity and review access for voice messages." "FastAPI"
                voiceSession = component "Voice Message Orchestrator" "Transcribes completed recordings, requests text answers and optionally synthesizes complete audio replies." "Python"
                voiceQa = component "Q&A Module" "Same shared library as the API: guards untrusted input, retrieves context and generates grounded answers." "Python library"
            }

            exportWorker = container "Export Worker" "Produces downloadable approved artifacts for archives. For a linked Git remote, reconciles the stable marker before checking the head and writing. Export status is tracked separately from graph completion." "Python, Celery" "Worker"

            sandboxMgr = container "Sandbox Manager" "Only service with Docker access. Retrieves the immutable snapshot and starts and cleans up isolated executions." "Python, Docker SDK" "Sandbox"

            sandboxRunner = container "Sandbox Runner" "Ephemeral container per run: non-root, read-only repo snapshot, CPU/memory/PID/time limits, no network, no secrets, no host paths. Runs linters, tests and repro checks." "Docker container" "Sandbox"

            db = container "PostgreSQL" "Users, projects, repositories, commits, chunk/symbol metadata, reviews, findings, patches, approvals, feedback, audio metadata, graph checkpoints, full-text index." "PostgreSQL" "Database"

            vectorDb = container "Vector Store" "Chunk embeddings for code and standards, with symbol and commit metadata filters." "Qdrant" "Database"

            objectStore = container "Object Storage" "Uploaded archives, immutable repository snapshots, standards, sandbox logs, audio briefings and downloadable approved exports." "MinIO (S3 API)" "Database"

            broker = container "Message Broker" "Job queues for indexing, reviews, graph resume and approved exports." "Redis" "Queue"
        }

        # ---------- Context-level relationships ----------
        teamLead -> reviewAgent "Connects repositories, uploads standards" "HTTPS"
        developer -> reviewAgent "Submits PRs, reviews findings, approves patches, asks questions" "HTTPS"
        reviewAgent -> gitProvider "Fetches repositories and diffs; exports approved comments, branches, commits" "HTTPS / Git"
        reviewAgent -> llmProvider "Embeddings, review reasoning, answers" "HTTPS"
        reviewAgent -> speechProvider "Speech-to-text and text-to-speech" "HTTPS"

        # ---------- Container-level relationships ----------
        teamLead -> web "Uses" "HTTPS"
        developer -> web "Uses" "HTTPS"
        web -> proxy "HTTP requests, voice messages and signed audio reads" "HTTPS"
        proxy -> api "Routes /api" "HTTP"
        proxy -> voice "Routes /voice requests" "HTTP"
        proxy -> objectStore "Routes signed briefing and export downloads" "HTTP"

        api -> db "Reads/writes metadata and approval decisions" "SQL"
        api -> broker "Publishes index and review jobs plus outbox-backed resume and approved export jobs" "Redis protocol"
        api -> objectStore "Stores uploads and authorizes signed briefing and export downloads" "S3 API"
        api -> vectorDb "Retrieves context for text Q&A" "gRPC / HTTP"
        api -> llmProvider "Generates grounded text answers" "HTTPS"

        indexWorker -> broker "Consumes index jobs" "Redis protocol"
        indexWorker -> gitProvider "Clones/fetches repositories" "HTTPS / Git"
        indexWorker -> objectStore "Reads archives and standards; stores immutable snapshots" "S3 API"
        indexWorker -> vectorDb "Upserts embeddings for changed files only" "gRPC / HTTP"
        indexWorker -> db "Writes chunk/symbol metadata and index state" "SQL"
        indexWorker -> llmProvider "Requests embeddings" "HTTPS"

        reviewWorker -> broker "Consumes review/resume jobs" "Redis protocol"
        reviewWorker -> db "Checkpoints state; writes findings" "SQL"
        reviewWorker -> vectorDb "Semantic retrieval" "gRPC / HTTP"
        reviewWorker -> llmProvider "Reasoning and rerank calls" "HTTPS"
        reviewWorker -> sandboxMgr "Requests verification runs" "HTTP (internal network)"
        reviewWorker -> objectStore "Stores sandbox logs and audio" "S3 API"
        reviewWorker -> speechProvider "Synthesizes briefings" "HTTPS"

        voice -> speechProvider "Transcribes recordings and optionally synthesizes replies" "HTTPS"
        voice -> llmProvider "Generates answers" "HTTPS"
        voice -> vectorDb "Retrieves code and standards context" "gRPC / HTTP"
        voice -> db "Reads review context; stores transcripts and latency metrics" "SQL"
        voice -> objectStore "Reads authorized sandbox logs when needed" "S3 API"

        exportWorker -> objectStore "Stores approved downloadable artifacts" "S3 API"
        exportWorker -> broker "Consumes approved export jobs" "Redis protocol"
        exportWorker -> db "Checks approval and records export outcome" "SQL"
        exportWorker -> gitProvider "Reconciles prior effect, then checks head for a new approved write" "HTTPS / Git"

        sandboxMgr -> objectStore "Retrieves immutable snapshot for execution" "S3 API"
        sandboxMgr -> sandboxRunner "Starts, limits, monitors and removes isolated execution via Docker" "Docker SDK"

        # ---------- API Server component relationships ----------
        proxy -> authGuard "Forwards API requests" "HTTP"
        authGuard -> repoCtl "Authorized requests"
        authGuard -> standardsCtl "Authorized requests"
        authGuard -> reviewCtl "Authorized requests"
        authGuard -> approvalCtl "Authorized requests"
        authGuard -> audioCtl "Authorized requests"
        authGuard -> chatCtl "Authorized requests"
        repoCtl -> db "Registers repository or archive source" "SQL"
        repoCtl -> dispatcher "Requests indexing"
        repoCtl -> objectStore "Stores uploaded archives" "S3 API"
        standardsCtl -> objectStore "Stores documents" "S3 API"
        standardsCtl -> dispatcher "Requests standards indexing"
        reviewCtl -> db "Idempotent review lookup/creation; reads findings" "SQL"
        reviewCtl -> objectStore "Authorizes signed approved export downloads" "S3 API"
        reviewCtl -> dispatcher "Requests review run"
        approvalCtl -> db "Atomically persists decision, audit and outbox events" "SQL"
        outboxPublisher -> db "Reads committed approval outbox and records publication" "SQL"
        outboxPublisher -> broker "Publishes resume and approved export events" "Redis protocol"
        audioCtl -> objectStore "Creates short-lived read URL" "S3 API"
        chatCtl -> apiQa "Requests grounded answer"
        apiQa -> db "Reads authorized review and keyword context" "SQL"
        apiQa -> vectorDb "Retrieves relevant context" "gRPC / HTTP"
        apiQa -> llmProvider "Generates grounded answer from guarded input" "HTTPS"
        dispatcher -> broker "Publishes jobs" "Redis protocol"

        # ---------- Review Worker component relationships ----------
        jobConsumer -> broker "Consumes jobs" "Redis protocol"
        jobConsumer -> reviewGraph "Starts or resumes run"
        reviewGraph -> diffParser "Parses diff"
        reviewGraph -> injectionGuard "Sanitizes untrusted text"
        reviewGraph -> retriever "Fetches context"
        reviewGraph -> llmProvider "Analyzes with guarded prompts" "HTTPS"
        reviewGraph -> sandboxClient "Verifies findings and patches"
        reviewGraph -> verifier "Filters and deduplicates"
        reviewGraph -> checkpointer "Saves state at node boundaries"
        reviewGraph -> briefingGen "Requests independent briefing after findings publication"
        reviewGraph -> db "Updates review status" "SQL"
        retriever -> vectorDb "Semantic search" "gRPC / HTTP"
        retriever -> db "Symbol and keyword search" "SQL"
        sandboxClient -> sandboxMgr "Submits runs" "HTTP"
        sandboxClient -> objectStore "Stores returned sandbox logs" "S3 API"
        verifier -> db "Idempotent upsert of findings" "SQL"
        checkpointer -> db "Persists checkpoints" "SQL"
        briefingGen -> db "Records briefing availability independently of review status" "SQL"
        briefingGen -> speechProvider "Synthesizes audio" "HTTPS"
        briefingGen -> objectStore "Stores audio" "S3 API"

        indexConsumer -> broker "Consumes indexing jobs" "Redis protocol"
        indexConsumer -> snapshotter "Requests snapshot"
        indexConsumer -> parser "Requests parsing"
        indexConsumer -> indexWriter "Requests incremental update"
        snapshotter -> gitProvider "Fetches repository" "HTTPS / Git"
        snapshotter -> objectStore "Reads archives and stores immutable snapshots" "S3 API"
        parser -> objectStore "Reads snapshots and standards" "S3 API"
        indexWriter -> db "Reads and writes index metadata" "SQL"
        indexWriter -> vectorDb "Updates and removes vectors" "gRPC / HTTP"
        indexWriter -> llmProvider "Requests embeddings" "HTTPS"

        proxy -> voiceAuth "Forwards voice-message request" "HTTP"
        voiceAuth -> db "Checks review authorization" "SQL"
        voiceAuth -> voiceSession "Passes authorized message"
        voiceSession -> speechProvider "Transcribes recording and optionally synthesizes complete reply" "HTTPS"
        voiceSession -> voiceQa "Requests answer for transcript"
        voiceSession -> db "Stores transcript and latency metrics" "SQL"
        voiceQa -> db "Reads review and keyword context" "SQL"
        voiceQa -> objectStore "Reads authorized sandbox logs when needed" "S3 API"
        voiceQa -> vectorDb "Retrieves relevant context" "gRPC / HTTP"
        voiceQa -> llmProvider "Generates grounded answer from guarded input" "HTTPS"
    }

    views {

        systemContext reviewAgent "01-SystemContext" "System Context: users and external systems around the AI Code Review Agent." {
            include *
            autoLayout lr
        }

        container reviewAgent "02-Containers" "Container view: web app, API, workers, voice service, sandbox, and data stores." {
            include *
            autoLayout lr
        }

        component api "03a-Components-API" "Component view: API Server internals." {
            include *
            autoLayout lr
        }

        component reviewWorker "03b-Components-ReviewWorker" "Component view: Review Worker (LangGraph review engine) internals." {
            include *
            autoLayout lr
        }

        component indexWorker "03c-Components-IndexWorker" "Component view: incremental repository and standards indexing." {
            include *
            autoLayout lr
        }

        component voice "03d-Components-Voice" "Component view: authorized voice messages and shared Q&A." {
            include *
            autoLayout lr
        }

        styles {
            element "Person" {
                shape Person
                background #1f4e79
                color #ffffff
            }
            element "Software System" {
                background #1168bd
                color #ffffff
            }
            element "External" {
                background #8c8c8c
                color #ffffff
            }
            element "Container" {
                background #438dd5
                color #ffffff
            }
            element "Component" {
                background #85bbf0
                color #000000
            }
            element "Web Browser" {
                shape WebBrowser
            }
            element "Database" {
                shape Cylinder
            }
            element "Queue" {
                shape Pipe
            }
            element "Worker" {
                background #2e7d6b
            }
            element "Sandbox" {
                background #b3261e
                border dashed
            }
        }
    }
}
