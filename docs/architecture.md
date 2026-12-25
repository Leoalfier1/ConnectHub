# ConnectHub — System Architectural Design

> Status: current-state design derived from the implemented codebase.
> Scope: backend (`backend/`), frontend (`frontend/`), database migrations (`backend/sql/`), evaluation harness (`backend/eval/`).

---

## Table of Contents

1. [Overview](#1-overview)
2. [Architectural Style & Principles](#2-architectural-style--principles)
3. [System Context](#3-system-context)
4. [Component Architecture](#4-component-architecture)
5. [Public Q&A Flow (SAREC)](#5-public-qa-flow-sarec)
6. [Content Pipeline (Ingestion → Publication)](#6-content-pipeline-ingestion--publication)
7. [Admin Authentication](#7-admin-authentication)
8. [Data Architecture](#8-data-architecture)
9. [API Surface](#9-api-surface)
10. [Security & Privacy Architecture](#10-security--privacy-architecture)
11. [Technology Stack](#11-technology-stack)
12. [Deployment Topology](#12-deployment-topology)
13. [Quality Attributes & Trade-offs](#13-quality-attributes--trade-offs)
14. [Repository Map](#14-repository-map)

---

## 1. Overview

ConnectHub is a bilingual (Cebuano / Filipino / English) government-service question-answering system with a full content-governance pipeline. It answers only from approved, published, non-expired source documents, and abstains with a localized limitation notice and referral when evidence is insufficient.

Four cooperating subsystems:

1. **Public Q&A (SAREC)** — language detection → scope/privacy screening → service mapping → evidence retrieval → assessment → decision → answer.
2. **Admin ingestion & extraction** — multi-format upload / URL registration → text extraction → OCR → quality scoring → field suggestion.
3. **Indexing, review & publication** — chunking → embeddings → integrity checks → reviewer approval → atomic repository versioning.
4. **Evaluation harness** — offline comparison of SAREC against keyword and naive-RAG baselines.

---

## 2. Architectural Style & Principles

| Principle | Implementation |
| --- | --- |
| Layered monolith | FastAPI monolith with router → service → repository → Supabase boundaries |
| Server-authoritative trust | Supabase service-role credentials stay server-side; the browser only talks to `/api/*` |
| Evidence-gated answering | No answer without per-field `similarity`, `type`, `corroboration`, and `validity` checks |
| Fail-closed public gate | Only `status = 'approved'`, `published_at IS NOT NULL`, non-expired documents are retrievable |
| Untrusted input | Uploads, URLs, OCR text, and LLM output are validated/sanitized; prompt-injection guards |
| Deterministic core | Language/retrieval/assessment/decision logic is pure and unit-testable behind interfaces |
| Optimistic concurrency | `expected_updated_at` on edits/reviews; fingerprints bind content + metadata + versions |
| Auditability | `admin_audit_log`, extraction revisions, index runs, repository versions, query traces |
| Schema-evolution resilience | Data layer falls back to legacy column projections when migrations are partially applied |

---

## 3. System Context

```mermaid
flowchart LR
    Citizen([Citizen / Public User])
    Admin([Administrator])
    Reviewer([Reviewer])

    subgraph ConnectHub
        UI[React SPA<br/>Public + Admin]
        API[FastAPI Backend]
        DB[(Supabase Postgres<br/>pgvector + RLS)]
        ST[(Supabase Storage<br/>private bucket)]
    end

    Gemini[[Gemini API<br/>optional]]
    BGE[[BAAI/bge-m3<br/>local embeddings]]
    OCR[[Tesseract OCR]]
    LO[[LibreOffice]]
    LID[[fastText lid.176]]

    Citizen --> UI
    Admin --> UI
    Reviewer --> UI
    UI -->|HTTPS /api/*| API
    API --> DB
    API --> ST
    API -.-> Gemini
    API --> BGE
    API --> OCR
    API --> LO
    API --> LID
```

---

## 4. Component Architecture

```mermaid
flowchart TB
    subgraph Browser["Browser (SPA)"]
        PUB["Public App<br/>pages · components · hooks · i18n"]
        ADM["Admin App<br/>dashboard · documents · wizard · review · KB"]
        PWA["Service Worker<br/>app-shell cache only"]
    end

    subgraph Backend["FastAPI Monolith"]
        MW["Middleware<br/>CORS · admin CSRF · no-store"]

        subgraph PublicAPI["Public API"]
            R_ASK["routers/ask"]
            R_SRC["routers/sources"]
            R_SYS["routers/system"]
            R_VOICE["routers/voice_events"]
        end

        subgraph PublicDomain["Public Domain"]
            PIPE["services/pipeline"]
            JOBS["services/jobs"]
            LANG["services/language"]
            SCOPE["services/scope · privacy · topic"]
            REPO["services/repository"]
            SAREC["sarec/*<br/>mapping · retrieval · assessment<br/>selective · decision"]
        end

        subgraph AdminAPI["Admin API"]
            A_AUTH["auth"]
            A_DASH["dashboard"]
            A_DOCS["documents"]
            A_SRC["sources"]
            A_IDX["indexing"]
            A_REV["review"]
            A_REPO["repository"]
        end

        subgraph AdminDomain["Admin Domain"]
            EXTRACT["sources/*<br/>detect · extract · OCR · quality"]
            META["sources/*<br/>clean_text · field_extract · metadata"]
            REVIEW["review/*<br/>checks · fields · fingerprint"]
            INDEX["indexing/*<br/>chunker · embedder · integrity"]
            PUBLISH["repository/*<br/>plan · versions · publish"]
            ADMINREPO["repository_admin"]
            SECURITY["security"]
        end
    end

    subgraph Data["Supabase"]
        PG[("Postgres + pgvector")]
        STORAGE[("Storage: documents")]
        RPCS[["RPCs: match_chunks · match_field_chunks<br/>admin_review_decide · admin_publish_repository"]]
    end

    PUB --> MW
    ADM --> MW
    MW --> PublicAPI
    MW --> AdminAPI
    PublicAPI --> PublicDomain
    AdminAPI --> AdminDomain
    PublicDomain --> REPO
    PublicDomain --> SAREC
    AdminDomain --> ADMINREPO
    REPO --> PG
    ADMINREPO --> PG
    ADMINREPO --> STORAGE
    SAREC --> RPCS
    RPCS --> PG
```

---

## 5. Public Q&A Flow (SAREC)

### 5.1 Sequence

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant UI as React SPA
    participant API as routers/ask
    participant J as services/jobs
    participant P as services/pipeline
    participant M as sarec/mapping
    participant R as sarec/retrieval
    participant A as sarec/assessment
    participant D as sarec/decision
    participant DB as Supabase

    U->>UI: Ask question
    UI->>API: POST /api/ask
    API->>API: validate · privacy · rate limit · idempotency
    API->>API: detect language · classify scope
    alt Unsupported by scope
        API-->>UI: 200 {status:"unsupported", reason_code}
    else Supported
        API->>J: create job + thread turn
        API-->>UI: 202 {job_id, status:"running"}
        API->>P: BackgroundTasks.run_job
        P->>P: 1. understand_question
        P->>M: 2. find_service
        M->>DB: services + Gemini/keyword/embedding
        P->>R: 3a. retrieve per field
        R->>DB: match_field_chunks (published only)
        P->>A: 3b. assess similarity/type/coverage/validity
        P->>P: 3c. selective retry (unresolved fields)
        P->>D: 3d. decide sufficient/insufficient
        P->>P: 4. prepare_answer (localized)
        P->>DB: log query trace (no question text)
        loop Poll
            UI->>API: GET /api/ask/{id}/status
            API-->>UI: step progress
        end
        UI->>API: GET /api/ask/{id}/result
        API-->>UI: 200 answer | 409 not ready
    end
```

### 5.2 Evidence decision rules

A field is `supported` only when **all** pass on the best passage:

| Check | Meaning |
| --- | --- |
| `similarity_ok` | Passage similarity ≥ field threshold (`SAREC_TAU_*`) |
| `type_ok` | Value passes the field validator (list/connector, office noun, currency/duration, non-empty) |
| `corroborated` | Candidate token coverage ≥ `SAREC_COVERAGE`; numeric values present in passage |
| `validity_ok` | Document `approved`, `published_at` set, not past `validity_until` |

`decision.py` is pure: `sufficient` only if a service matched and every required field is supported; otherwise a reason code (`no_service_match`, `no_approved_documents`, `not_approved`, `not_published`, `expired_source`, `topic_not_covered`, `missing_fields`, `retrieval_unavailable`).

### 5.3 Runtime state

- Jobs, idempotency keys, threads, and rate limits live **in process** with a 30-minute TTL (`services/jobs.py`).
- The 4 pipeline steps report progress over polling endpoints; cancellation is cooperative.
- Query traces deliberately exclude question, passage, and answer text.

---

## 6. Content Pipeline (Ingestion → Publication)

### 6.1 Sequence

```mermaid
sequenceDiagram
    autonumber
    actor A as Administrator
    actor R as Reviewer
    participant W as Upload Wizard (SPA)
    participant S as admin/sources
    participant Q as quality + field_extract
    participant I as admin/indexing
    participant V as admin/review
    participant K as admin/repository
    participant DB as Supabase
    participant ST as Storage

    A->>W: Upload file or register URL
    W->>S: POST /sources/upload | /register-url
    S->>S: magic-byte detect · safety limits · SSRF guard
    S->>ST: store original
    S->>DB: draft + pending extraction row
    S->>S: background extraction (thread pool)
    S->>Q: blocks (schema v2) + quality report
    Q->>Q: normalize · reading order · tables · coverage
    Q->>DB: save clean text + field suggestions
    A->>W: Review extraction, edit, confirm
    W->>S: PATCH blocks · POST confirm · PATCH metadata
    A->>W: Start indexing
    W->>I: POST /documents/{id}/index
    I->>I: chunk (source-aware labelled fact v6)
    I->>I: batch embed BAAI/bge-m3 (1024-dim)
    I->>I: integrity checks (9)
    I->>DB: replace chunks · record run + fingerprint
    W->>I: GET /index/stream (SSE) or poll
    A->>W: Submit for review
    R->>V: GET checks · fields · citations · page render
    alt Approve
        R->>V: POST decide {approved}
        V->>DB: admin_review_decide RPC (status only)
    else Changes requested / rejected
        R->>V: POST decide {note required}
    end
    R->>K: GET /repository (plan + blockers)
    R->>K: POST /repository/publish {client_request_id}
    K->>DB: admin_publish_repository RPC (atomic vX.Y)
    K->>K: clear caches
```

### 6.2 Extraction and quality

- **Format detection** uses magic bytes, not extensions; rejects executables/archives and enforces size, page, pixel, zip-bomb, macro, encryption, and embedded-object limits (`admin/sources/detect.py`).
- **Per-format extractors** for PDF, DOCX, XLSX, PPTX, legacy Office (LibreOffice), ODF, RTF, TXT/MD/HTML/CSV, and images.
- **OCR** preprocesses (deskew, grayscale, autocontrast, upscale), runs Tesseract with page-segmentation fallback, and flags numeric/currency/digit-letter confusion.
- **Quality model** (`schema-v2-quality-v1`): score starts at 100, penalties by severity, coverage shortfall capped at 30; `needs_confirmation` on high issues or score < 85.
- **Field extraction** is rules-first with optional Gemini; LLM output must quote source text, preserve numeric tokens, and pass injection checks.
- **Extraction edits** are revision-guarded and invalidate downstream fingerprints.

Acceptance criteria: `docs/extraction_spec.md`.

### 6.3 Indexing and publication

- Chunker `source-aware-labelled-fact-v6` builds deduplicated, section-aware passages with page numbers and overlap.
- Embedder is a singleton `BAAI/bge-m3` (single-worker executor, CPU) with dev/test-only stub mode.
- Integrity checks: passages present, content present, embeddings present, vector dimension, unique positions/content, provenance, text coverage, fact coverage.
- Publication is atomic via `admin_publish_repository`; creates the next `vX.Y`, records added/retired passages, switches the live version, and writes audit rows.
- `POST /api/admin/repository/publish` is idempotent on `client_request_id` and returns `409 plan_changed` if the plan moved.

---

## 7. Admin Authentication

```mermaid
sequenceDiagram
    autonumber
    actor A as Admin
    participant UI as Admin SPA
    participant API as admin/auth
    participant SB as Supabase Auth
    participant SEC as security.py
    participant DB as admin_profiles

    A->>UI: email + password
    UI->>API: POST /api/admin/auth/login
    API->>SEC: IP rate limit + email lockout check
    API->>SB: verify credentials (short-lived client)
    SB-->>API: session / user
    API->>DB: load active admin profile
    API->>SEC: issue HS256 JWT {sub,jti,iat,exp}
    SEC-->>UI: Set-Cookie connecthub_admin<br/>HttpOnly · SameSite=Lax · path=/api/admin
    UI->>API: protected request
    API->>SEC: verify cookie · jti denylist · profile cache
    Note over UI,API: Mutations also require<br/>X-Requested-With: ConnectHub-Admin<br/>and an allowed Origin
    A->>UI: Logout
    UI->>API: POST /api/admin/auth/logout
    API->>SEC: denylist jti + clear cookie
```

Key properties:

- Login is limited to 10 requests/minute per IP and 5 failed attempts per email within 15 minutes.
- All admin responses use `Cache-Control: no-store`.
- Profile verification is cached for 30 seconds; logout denylists the token's `jti`.
- Per-action rate limits: uploads, URL registration, indexing, page renders, decisions, repository reads, publication.

---

## 8. Data Architecture

### 8.1 Entity relationships

```mermaid
erDiagram
    SERVICES ||--o{ DOCUMENTS : "has"
    SERVICES ||--o{ DOCUMENT_FIELDS : "defines"
    DOCUMENTS ||--o{ CHUNKS : "indexed as"
    DOCUMENTS ||--o{ DOCUMENT_FIELDS : "extracts"
    DOCUMENTS ||--o{ DOCUMENT_EXTRACTIONS : "extracted"
    DOCUMENTS ||--o{ DOCUMENT_CLEAN_TEXT : "cleaned"
    DOCUMENTS ||--o{ DOCUMENT_FIELD_SUGGESTIONS : "suggests"
    DOCUMENTS ||--o{ DOCUMENT_INDEX_RUNS : "runs"
    DOCUMENTS ||--o{ DOCUMENT_REVIEWS : "reviewed"
    DOCUMENTS ||--o{ EXTRACTION_REVISIONS : "revised"
    DOCUMENTS ||--o{ REPOSITORY_VERSION_ITEMS : "included"
    DOCUMENT_INDEX_RUNS ||--o{ INDEX_INTEGRITY_CHECKS : "checks"
    REPOSITORY_VERSIONS ||--o{ REPOSITORY_VERSION_ITEMS : "contains"
    SERVICES ||--o{ QUERY_LOGS : "logged"
    ADMIN_PROFILES ||--o{ ADMIN_AUDIT_LOG : "acts"
    ADMIN_PROFILES ||--o{ DOCUMENT_REVIEWS : "reviews"

    SERVICES {
        uuid id PK
        text name
        jsonb name_i18n
        text[] keywords
        jsonb required_fields
    }
    DOCUMENTS {
        uuid id PK
        uuid service_id FK
        text title
        text status
        timestamptz published_at
        date validity_until
        bool is_sample
    }
    CHUNKS {
        uuid id PK
        uuid document_id FK
        text section
        text content
        vector embedding
        int position
    }
    DOCUMENT_FIELDS {
        uuid id PK
        uuid document_id FK
        text field_key
        jsonb value
        uuid evidence_chunk_id FK
    }
    QUERY_LOGS {
        uuid id PK
        text decision
        text sarec_mode
        jsonb trace
        text reason_code
    }
    REPOSITORY_VERSIONS {
        uuid id PK
        text version_label
        timestamptz published_at
    }
```

### 8.2 Notes

- **Vector search** is delegated to SQL RPCs: `match_chunks` (general) and `match_field_chunks` (service-filtered). Both enforce the public gate.
- **Migration order**: `backend/sql/002…020` in filename order (both `013`, `016`, and `017` scripts). Migrations add admin foundation, extraction quality, review/indexing, repository publishing, SAREC retrieval, follow-ups, multi-format sources, clean-text metadata, chunking, the approval/publication split, and chunk provenance guards.
- **Storage**: private bucket `documents`, object path `sources/{id}/{sha256}.{ext}`. Originals are never linked directly; the admin gets short-lived signed URLs and server-rendered page PNGs.
- **Demo isolation**: sample/demo services and documents are flagged and excluded from public answering.

---

## 9. API Surface

### 9.1 Public

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/ask` | Validate, screen, and enqueue a question (`202` or `200 unsupported`) |
| `GET` | `/api/ask/{job_id}/status` | Job progress and step state |
| `GET` | `/api/ask/{job_id}/result` | Answer or limitation (`409` until complete) |
| `POST` | `/api/ask/{job_id}/cancel` | Idempotent cancellation |
| `GET` | `/api/threads/{thread_id}` | Conversation turns |
| `GET` | `/api/sources/{id}/preview` | Approved/published/current source preview |
| `POST` | `/api/voice-events` | Privacy-preserving UX event logging |
| `GET`/`HEAD` | `/api/ping` | Connection check |
| `GET` | `/health` | DB + model readiness |

### 9.2 Admin

| Area | Endpoints |
| --- | --- |
| Auth | `POST /api/admin/auth/login`, `/logout`, `GET /api/admin/me` |
| Dashboard | `GET /api/admin/dashboard` |
| Documents | list, lookups, detail, `PATCH`, archive/restore, index state/start/cancel, submission, submit |
| Review | queue, detail, passages, page render, `POST decide` |
| Repository | overview, history, version detail, `POST publish` |
| Sources | lookups, upload, validate/register URL, draft CRUD, extraction (blocks/revisions/revert/confirm/ocr-verify), original, advance, metadata |

Errors are structured as `detail: { code, message, optional fields }`; no server paths, keys, or stack traces are exposed.

---

## 10. Security & Privacy Architecture

| Control | Location |
| --- | --- |
| No client-side Supabase keys / service role | `backend/app/main.py`, `admin/security.py` |
| HttpOnly cookie + CSRF header + origin check | `admin/security.py` |
| Login throttling, email lockout, jti denylist | `admin/security.py` |
| Per-action admin rate limits | `admin/security.py` |
| Structured error responses | `main.py` |
| Row-Level Security on exposed tables | `backend/sql/*.sql` |
| PII filter before storage/LLM | `services/privacy.py`, `routers/ask.py` |
| Question text excluded from traces/logs | `services/pipeline.py`, migration 010 constraint |
| Upload safety: magic bytes, zip/OLE bombs, macros, encryption, pixel/page caps | `admin/sources/detect.py` |
| SSRF/DNS-rebinding-safe URL fetch (HTTPS, allowlist, private-IP block) | `admin/sources/url_guard.py` |
| LLM prompt-injection and output verification | `sarec/mapping.py`, `admin/sources/field_extract.py` |
| Optimistic concurrency + content fingerprints | `admin/review/fingerprint.py`, edit/review routers |
| Evaluation isolation (non-production gate) | `sarec/baselines/config.py` |

---

## 11. Technology Stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.12, FastAPI 0.163, Uvicorn, Pydantic v2, httpx |
| Data | Supabase (Postgres, pgvector, Storage, RLS), SQL RPCs |
| AI/ML | `sentence-transformers` + `BAAI/bge-m3` (1024-dim, torch CPU), fastText LID, optional Gemini |
| Extraction | PyMuPDF, pdfplumber, python-docx, LibreOffice, Tesseract OCR, Pillow, charset-normalizer, BeautifulSoup/lxml |
| Frontend | React 18, TypeScript 5.6, Vite 5, Tailwind 3, React Router 6, ESLint |
| Testing/Eval | pytest, `scripts.seed_*`, `scripts.verify_extraction`, `backend/eval/` harness |

---

## 12. Deployment Topology

```mermaid
flowchart TB
    subgraph Client
        B[Browser<br/>SPA + service worker]
    end

    subgraph Host["Application Host"]
        WEB[Static hosting<br/>frontend/dist]
        APP[Uvicorn / FastAPI<br/>127.0.0.1:8000]
        MODELS[(BGE-M3 model cache)]
        BIN[Tesseract · LibreOffice]
    end

    subgraph Managed["Managed Services"]
        SUPA[(Supabase<br/>Postgres + Storage)]
        GEM[Gemini API<br/>optional]
    end

    B -->|HTTPS| WEB
    B -->|HTTPS /api/*| APP
    APP --> SUPA
    APP --> MODELS
    APP --> BIN
    APP -.-> GEM
```

Runtime assumptions:

- Jobs, idempotency, rate limits, caches, and session denylists are **in-process**, so the design currently assumes a **single backend instance**.
- Horizontal scaling would require shared state (e.g., Redis) for jobs, rate limiting, and the jti denylist.
- Embeddings run on CPU; the model is downloaded on first use.

---

## 13. Quality Attributes & Trade-offs

### 13.1 Decisions

| Decision | Rationale | Consequence |
| --- | --- | --- |
| Monolith over microservices | Simple deploy, transactional consistency | Scale-out constrained by shared in-memory state |
| Postgres + pgvector only | Fewer moving parts | Retrieval depends on Supabase RPCs |
| Rules-first, LLM-optional | Deterministic, offline-capable, testable | Lower recall than pure-LLM approaches |
| Abstain by default | Trust and safety | Some answerable questions return limitations |
| In-memory jobs/caches | Low latency, simple | State lost on restart; single instance |
| Structured, versioned migrations | Safe incremental evolution | Data layer needs legacy-column fallbacks |

### 13.2 Quality attribute summary

| Attribute | Design response |
| --- | --- |
| Correctness / trust | Evidence checks, public gate, integrity checks, fingerprints |
| Security | Server-side secrets, HttpOnly cookie, CSRF, RLS, SSRF guards, input validation |
| Privacy | PII filter, no question text in traces, transcript-free voice events |
| Availability | Retry with backoff on reads, model warmup, connection checks, offline screen |
| Performance | Caching, batched embeddings, parallel field retrieval, SSE progress |
| Maintainability | Layered modules, pure decision logic, interface-based testability |
| Auditability | Audit log, revisions, index runs, repository versions, query traces |
| Accessibility / i18n | Cebuano/Filipino/English UI, high contrast, text size, voice input |

### 13.3 Known constraints

- Single-instance in-memory state (jobs, rate limits, denylist, caches).
- CPU-bound embedding/OCR workloads; first-use model download.
- Retrieval quality depends on calibration thresholds in `field_specs`/environment.
- Gemini is optional; when unconfigured, mapping falls back to keywords and embeddings.

---

## 14. Repository Map

```text
backend/
  app/
    main.py                 API assembly, middleware, error handling
    db.py                   Supabase client (service role)
    routers/                public API (ask, sources, system, home, voice_events)
    services/               public domain + pipeline + jobs + language + repository
    sarec/                  mapping · retrieval · assessment · selective · decision · baselines
    schemas/                Pydantic contracts
    admin/
      routers/              auth, dashboard, documents
      sources/              ingestion → extraction → quality → metadata
      review/               checks, citations, fingerprint, decisions, page render
      indexing/             chunking, embeddings, integrity, runner
      repository/           planning, versions, publication
      repository_admin.py   data access + RPC orchestration
      security.py           JWT cookie auth, CSRF, rate limits
      audit.py              audit writes
  sql/                      22 migration files, numbers 002…020 (duplicate 013/016/017 series)
  scripts/                  seed, admin creation, sample PDFs, verification
  eval/                     pipeline and baseline evaluation harness
  tests/                    backend test suite
frontend/
  src/
    pages/ components/ hooks/ context/ i18n/ api/ utils/ types/
    admin/                  pages, components, hooks, api, types, auth
docs/
  extraction_spec.md        extraction acceptance criteria
  architecture.md           this document
```

---

## Appendix A — Glossary

| Term | Meaning |
| --- | --- |
| SAREC | Selective Abstention / Retrieval Evidence Checking pipeline |
| Public gate | Document must be approved, published, and non-expired to be retrievable |
| Passage / chunk | Indexed unit of source text with section and page metadata |
| Fingerprint | Deterministic hash of metadata + passages + versions used to detect staleness |
| Limitation notice | Localized "cannot answer" result with reason code and referral |
| Repository version | Immutable snapshot of published documents (`vX.Y`) |
| Plan | Pending set of additions/retirements shown before publication |
