# Sequence 4: Voice PR Briefing and Voice-Message Q&A

Covers playback of a pre-generated briefing (A) and recorded voice questions with STT, grounded text answers and optional TTS (B). Audio is exchanged as complete messages.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Web as Web App
    participant Proxy as Reverse Proxy
    participant API as API Server
    participant Voice as Voice Service
    participant QA as Shared Q&A Module
    participant Speech as Speech Provider
    participant VS as Qdrant
    participant DB as PostgreSQL
    participant LLM as LLM Provider
    participant OS as MinIO

    rect rgb(235, 245, 255)
    Note over Dev,OS: A. Pre-generated spoken briefing
    Dev->>Web: Play spoken briefing
    Web->>Proxy: GET /api/reviews/:id/briefing
    Proxy->>API: Forward request
    API->>API: Check user, project and review authorization
    API->>DB: Look up audio metadata
    alt Briefing available
    API->>OS: Create short-lived read URL
    API-->>Web: Signed URL through proxy
    Web->>Proxy: GET complete briefing audio using signed URL
    Proxy->>OS: Forward signed read
    OS-->>Proxy: Complete audio file
    Proxy-->>Web: Complete audio file
    Web-->>Dev: Play briefing
    else Briefing pending or unavailable
        API-->>Web: Return briefing status and keep findings accessible
    end
    end

    rect rgb(240, 255, 240)
    Note over Dev,OS: B. Recorded voice-message Q&A
    Dev->>Web: Record and send a voice question and choose text or voice answer
    Web->>Proxy: POST /voice/reviews/:id/questions (complete audio, answer preference)
    Proxy->>Voice: Forward request
    Voice->>Voice: Validate identity and review authorization
    Voice->>DB: Create or load authorized conversation session
    Voice->>Speech: Submit complete recording for STT
    alt STT fails
        Speech-->>Voice: Transcription error
        Voice->>DB: Record failed attempt and latency
        Voice-->>Proxy: Transcription error with retry option
        Proxy-->>Web: Transcription error
        Web-->>Dev: Show error and offer retry
    else STT succeeds
    Speech-->>Voice: Complete transcript
    Voice->>QA: Request answer for transcript and review
    QA->>DB: Load authorized review context and sandbox log references
    QA->>VS: Retrieve relevant code and standards
    opt Raw sandbox logs needed
        QA->>OS: Read logs using authorized references
    end
    QA->>QA: Treat transcript, retrieved text and logs as untrusted input
    Note over QA,LLM: Input controls reduce risk but cannot guarantee neutralization
    QA->>LLM: Generate grounded textual answer
    LLM-->>QA: Complete textual answer
    QA-->>Voice: Textual answer
    alt Voice answer requested
        Voice->>Speech: Synthesize complete textual answer with TTS
        alt TTS succeeds
            Speech-->>Voice: Complete audio message
            Voice->>DB: Persist completed turn, transcript and latency metrics
            Voice-->>Proxy: Text answer and complete audio message
            Proxy-->>Web: Text answer and complete audio message
            Web-->>Dev: Display text and play voice answer
        else TTS fails
            Speech-->>Voice: Synthesis error
            Voice->>DB: Persist completed text turn and TTS failure
            Voice-->>Proxy: Text answer and audio unavailable
            Proxy-->>Web: Text answer and audio unavailable
            Web-->>Dev: Display text and offer audio retry
        end
    else Text answer requested
        Voice->>DB: Persist turn, transcript and latency metrics
        Voice-->>Proxy: Text answer
        Proxy-->>Web: Text answer
        Web-->>Dev: Display text answer
    end
    end
    opt Session ends or expires after inactivity
        Voice->>DB: Finalize or expire session and retain persisted turns
    end
    end
```
