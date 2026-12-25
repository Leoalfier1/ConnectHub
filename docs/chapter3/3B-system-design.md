# 3B System Design and Diagrams

> **Basis.** The diagrams in this section are derived from the implemented ConnectHub
> codebase: `backend/app/main.py`, `backend/app/routers/`, `backend/app/services/pipeline.py`,
> `backend/app/sarec/`, `backend/app/admin/`, `frontend/src/App.tsx`, and
> `backend/sql/002…017*.sql`. Where the repository does not define something (for example,
> the four base tables created outside the migration folder), that is stated explicitly.

## 3B.1 Design Approach

ConnectHub uses a **layered, server-authoritative monolith**:

| Layer | Responsibility |
| --- | --- |
| Presentation | React 18 single-page application for the public site and the admin console; no Supabase keys or service-role credentials in the browser |
| API | FastAPI routers expose `/api/*` public endpoints and `/api/admin/*` cookie-protected endpoints; middleware enforces CORS, admin CSRF/origin checks, and `no-store` |
| Domain | Public pipeline and SAREC modules; admin source, extraction, indexing, review, and repository modules |
| Data access | Supabase client and SQL RPC functions; Row-Level Security on exposed tables; private Storage bucket for originals |
| Data | PostgreSQL with pgvector for passages/embeddings, plus Storage, audit, review, and version tables |
| Supporting AI/utilities | Local BGE-M3 embeddings on CPU, fastText language identification, optional Gemini mapping, Tesseract OCR, LibreOffice conversion |

Design principles visible in the implementation:

1. **Evidence-gated answering** — an answer is produced only when every required field passes
   similarity, field-type, corroboration, and document-validity checks (`app/sarec/assessment.py`).
2. **Fail-closed public gate** — only `status = 'approved'`, `published_at IS NOT NULL`, and
   non-expired documents are retrievable (`match_field_chunks`, `app/services/repository.py`).
3. **Separation of public and admin trust** — the public API and the admin API have different
   authentication, rate limits, and screens.
4. **Deterministic core, optional LLM** — mapping, retrieval, assessment, and decision logic are
   testable without network access; Gemini is optional and always has fallbacks.
5. **Optimistic concurrency and fingerprints** — edits and reviews use `expected_updated_at`;
   fingerprints bind content, metadata, and model versions to detect stale work.
6. **Single backend instance** — jobs, idempotency entries, rate-limit buckets, caches, and the
   session denylist are held in process, so the current design assumes one application instance.

## 3B.2 Context Diagram (DFD Level 0)

Figure 3B-1 shows ConnectHub as a single process with its external entities. Supabase is an
external managed system because it provides the database, vector search, storage, and admin
credential verification. Gemini is optional and used only for service mapping; OCR and
LibreOffice are local supporting programs invoked by the backend.

```mermaid
flowchart LR
    PU["Public User<br/>(resident)"]
    AD["Administrator<br/>(author / reviewer)"]

    SYS(("ConnectHub<br/>Web application"))

    SUPA[("Supabase<br/>PostgreSQL + pgvector<br/>Storage + Auth")]
    GEM["Gemini API<br/>(optional)"]
    TESS["Tesseract OCR<br/>(local)"]
    LO["LibreOffice<br/>(local)"]
    SPEECH["Browser Web Speech API<br/>(client-side)"]

    PU -->|"question, UI language, feedback"| SYS
    SYS -->|"answer, limitation notice, source preview, offline state"| PU

    AD -->|"credentials, source files/URLs, edits, review decisions, publish confirmation"| SYS
    SYS -->|"dashboard, documents, extraction, review queue, repository plan/version"| AD

    SYS <-->|"SQL, RPC, Storage objects"| SUPA
    SYS -.->|"service-mapping request (optional)"| GEM
    SYS -->|"scanned pages / images"| TESS
    SYS -->|"legacy Office conversion"| LO
    SPEECH -.->|"recognized question text"| PU
```

**Figure 3B-1.** System context diagram (DFD level 0).

## 3B.3 Use Case Diagram

Figure 3B-2 groups the implemented use cases by actor. The public actor can ask, listen, retry,
and preview a source; the administrator actor manages the full content lifecycle. The system
performs scope/privacy screening, evidence assessment, and publication validation as included
behaviour rather than as user-invoked use cases.

```mermaid
flowchart LR
    PU(["Public User"])
    AD(["Administrator"])

    subgraph CH["ConnectHub"]
        direction TB
        U1(("Ask a question"))
        U2(("Use voice input"))
        U3(("View checking progress"))
        U4(("View supported answer"))
        U5(("View limitation and referral"))
        U6(("Preview a published source"))
        U7(("Use offline / retry screen"))
        U8(("Switch language / accessibility"))

        A1(("Sign in / sign out"))
        A2(("View dashboard"))
        A3(("Search and manage documents"))
        A4(("Register file or URL source"))
        A5(("Verify and edit extraction"))
        A6(("Confirm metadata"))
        A7(("Index source"))
        A8(("Submit for review"))
        A9(("Review submission"))
        A10(("Publish repository version"))
    end

    PU --> U1
    PU --> U2
    PU --> U5
    PU --> U6
    PU --> U7
    PU --> U8
    U1 -.->|"include"| U3
    U3 -.->|"include"| U4
    U2 -.->|"include"| U1
    U1 -.->|"extend: unsupported"| U5

    AD --> A1
    AD --> A2
    AD --> A3
    AD --> A4
    AD --> A5
    AD --> A6
    AD --> A7
    AD --> A8
    AD --> A9
    AD --> A10
    A4 -.->|"include"| A5
    A5 -.->|"include"| A6
    A7 -.->|"include"| A8
    A9 -.->|"include"| A10
```

**Figure 3B-2.** Use case diagram.

### 3B.3.1 Principal Use Case Descriptions

| Use case | Actor | Precondition | Main success flow | Alternative / failure flow |
| --- | --- | --- | --- | --- |
| Ask a question | Public user | App loaded; question is not empty and has letters | Submit question → job accepted (`202`) → checking steps 1–4 → sufficient answer or limitation → result screen | Invalid input (`422`), privacy rejection (`400`), unsupported scope (`200 unsupported`), cancelled job, job expired (`404`) |
| Use voice input | Public user | Browser exposes `SpeechRecognition`/`webkitSpeechRecognition`; microphone permission | Start listening → interim/final transcript → use transcript as question | Unsupported browser, permission denied, no speech, network error, 20-second timeout; event metadata logged without transcript |
| Preview a source | Public user | Result cites an approved, published, current source | Open preview → `GET /api/sources/{id}/preview` → localized metadata | `404 source_not_found` when unavailable |
| Register a source | Administrator | Signed in; active admin profile | Upload file or validate/register allowlisted URL → draft created → extraction starts | Invalid type/size/page/zip limits; URL not HTTPS/allowlisted/private; duplicate returns existing active draft |
| Verify extraction | Administrator | Draft with extraction | Review blocks/quality → edit with revision guard, revert, or acknowledge issues → confirm | Stale revision (`409`), unacknowledged blocking issues, OCR not verified |
| Index a source | Administrator | Confirmed draft | Start run → chunk → embed with BGE-M3 → integrity checks → record fingerprint | Stub embedding warning, stale run reaped, cancellation, integrity failure |
| Submit for review | Administrator | Draft with passing readiness checks and current index | Submit → status `pending` → reviewer queue | Blocking check error, stale/older index, note required |
| Review submission | Reviewer | Pending document | Inspect checks/passages/pages/fields → approve, request changes, or reject | Approval blocked by blocking checks or unverified OCR; changes/rejection require a note; self-approval policy may block |
| Publish repository | Administrator | Approved document(s); clean recomputed plan | Confirm plan with `plan_token` → atomic next `vX.Y` → caches cleared | `409 plan_changed`; blocked for expired/unembedded/stale/stub documents; idempotent retry via `client_request_id` |

## 3B.4 Data Flow Diagram — Level 1

The level-1 DFD is split into two partitions for readability: the public question-answering
partition (Figure 3B-3) and the administrator content-governance partition (Figure 3B-4).
Together they decompose the single process in Figure 3B-1.

### 3B.4.1 Public Question-Answering Partition

**Processes:** P1 validate and screen; P2 understand question; P3 map service; P4 retrieve field
evidence; P5 assess and decide; P6 prepare result; P7 log privacy-safe telemetry; P8 serve source
preview.

**Data stores:** D1 `services`; D2 `documents`; D3 `chunks` + embeddings; D4 `document_fields`;
D5 `query_logs`; D6 `voice_events`.

```mermaid
flowchart LR
    PU["Public User"]

    P1["P1<br/>Validate & screen<br/>(input, privacy, scope, rate limit, idempotency)"]
    P2["P2<br/>Understand question<br/>(language detection)"]
    P3["P3<br/>Map service<br/>(Gemini → keyword → embedding)"]
    P4["P4<br/>Retrieve field evidence<br/>(match_field_chunks + selective retry)"]
    P5["P5<br/>Assess & decide<br/>(similarity · type · corroboration · validity)"]
    P6["P6<br/>Prepare result<br/>(localized answer or limitation)"]
    P7["P7<br/>Log telemetry<br/>(privacy-safe trace)"]
    P8["P8<br/>Serve source preview"]

    D1[("D1 services")]
    D2[("D2 documents")]
    D3[("D3 chunks + embeddings")]
    D4[("D4 document_fields")]
    D5[("D5 query_logs")]
    D6[("D6 voice_events")]
    GEM["Gemini API<br/>(optional)"]

    PU -->|"question + ui_language + client_request_id"| P1
    P1 -->|"invalid / privacy / unsupported response"| PU
    P1 -->|"sanitized question"| P2
    P2 -->|"language + question"| P3
    P3 <-->|"service rows, keywords, required_fields"| D1
    P3 -.->|"service ids/names/descriptions only"| GEM
    P3 -->|"service + required fields"| P4
    P4 -->|"similarity query (published gate)"| D3
    P4 -->|"candidate English field values"| D4
    P4 -->|"passages + candidates"| P5
    P5 -->|"field assessments + decision"| P6
    P6 -->|"sufficient answer / insufficient limitation"| PU
    P6 -->|"decision, reason, service, timings, trace"| P7
    P7 -->|"no question text"| D5
    PU -->|"document_id + language"| P8
    P8 -->|"approved, published, current preview"| D2
    P8 -->|"preview or 404"| PU
    PU -->|"voice event metadata only"| D6
```

**Figure 3B-3.** Public question-answering DFD level 1.

Flow notes:

- P1 runs validation → privacy → rate limit → idempotency lookup → scope, in that order.
  Unsupported scope returns before a job is created; privacy rejections are not logged.
- P3 records only mapping method, confidence, alternatives, and requested fields in the trace.
  The raw question is not sent to Gemini as free-form context and is not stored in traces.
- P4 queries only service-filtered, approved, published, non-expired passages through
  `match_field_chunks`. Selective retrieval retries only unresolved fields with unused
  synonyms, up to `SAREC_MAX_ROUNDS` rounds.
- P5 requires all four checks on the best passage for each field. A failure produces an
  insufficient result, never a partial answer.
- P7 writes `decision`, `reason_code`, language, service id, `sarec_mode`, timings, and a trace
  without question, passage, or answer text.

### 3B.4.2 Administrator Content-Governance Partition

**Processes:** P9 authenticate admin; P10 register source; P11 extract and score quality; P12
verify extraction and metadata; P13 index; P14 review; P15 publish.

**Data stores:** D7 `admin_profiles`; D8 `admin_audit_log`; D9 Storage bucket `documents`; D2
`documents`; D10 extraction/clean-text/suggestions; D11 index runs + integrity checks; D12
`document_reviews` + `extraction_revisions`; D13 `repository_versions` + items; D1 `services` /
`offices`; D3 `chunks` + embeddings.

```mermaid
flowchart LR
    AD["Administrator"]

    P9["P9<br/>Authenticate admin<br/>(Supabase verify → JWT cookie)"]
    P10["P10<br/>Register source<br/>(file or allowlisted URL)"]
    P11["P11<br/>Extract & score<br/>(parsers, OCR, LibreOffice, quality)"]
    P12["P12<br/>Verify extraction & metadata<br/>(revision-guarded edits, confirmation)"]
    P13["P13<br/>Index<br/>(chunk, embed, integrity, fingerprint)"]
    P14["P14<br/>Review<br/>(checks, passages, pages, decision)"]
    P15["P15<br/>Publish<br/>(plan, atomic version, cache clear)"]

    D7[("D7 admin_profiles")]
    D8[("D8 admin_audit_log")]
    D9[("D9 Storage: documents")]
    D2[("D2 documents")]
    D10[("D10 extraction, clean text, suggestions")]
    D11[("D11 index runs + integrity checks")]
    D12[("D12 reviews + extraction revisions")]
    D13[("D13 repository versions + items")]
    D1[("D1 services / offices")]
    D3[("D3 chunks + embeddings")]

    AD -->|"email + password"| P9
    P9 <-->|"credential verification"| D7
    P9 -->|"HttpOnly session cookie"| AD
    P9 -->|"login/logout audit"| D8

    AD -->|"file / URL + metadata"| P10
    P10 -->|"validated original"| D9
    P10 -->|"draft document + wizard step"| D2
    P10 -->|"extraction request"| P11
    P11 -->|"blocks + quality report"| D10
    P11 -->|"read source bytes"| D9
    P12 <-->|"blocks, quality, metadata, revisions"| D10
    P12 -->|"confirmed metadata + fields"| D2
    P12 -->|"service/office lookup"| D1
    P12 -->|"audit + revision history"| D12

    AD -->|"start / cancel index"| P13
    P13 -->|"clean text + confirmed fields"| D10
    P13 -->|"replace chunks + embeddings"| D3
    P13 -->|"run phases, fingerprint, checks"| D11
    P13 -->|"index state / warnings"| D2

    AD -->|"submit for review"| P14
    P14 <-->|"document, checks, fields, passages"| D2
    P14 -->|"passages + source pages"| D3
    P14 -->|"review decision + note"| D12
    P14 -->|"status approved / pending / draft"| D2
    P14 -->|"review audit"| D8

    AD -->|"publish plan + plan_token + client_request_id"| P15
    P15 -->|"approved, current, verified documents"| D2
    P15 -->|"plan, integrity, drift, blockers"| D11
    P15 -->|"new version + added/retired items"| D13
    P15 -->|"audit rows"| D8
    P15 -->|"clear backend caches"| P14
```

**Figure 3B-4.** Administrator content-governance DFD level 1.

Flow notes:

- P10 detects format by magic bytes, not the filename extension, and enforces upload, page,
  pixel, decompression, zip-ratio, macro, encryption, and embedded-object limits. URL
  registration is HTTPS-only, allowlisted, revalidates redirects, and rejects private targets.
- P11 stores extraction as schema-v2 blocks with quality issues. OCR is used for scans/images
  and legacy Office files are converted with LibreOffice when configured.
- P12 is revision-guarded: every edit increments a revision and invalidates downstream
  fingerprints. Confirmation requires explicit acknowledgement of unresolved issues.
- P13 uses the `source-aware-labelled-fact-v6` chunker and BGE-M3 embeddings, records model and
  dimension, and runs integrity checks before the run can be used for submission. Chunk
  replacement also rejects stale or mixed extraction provenance.
- P14 approval changes the document status only. It does not publish.
- P15 recomputes the plan, rejects stale plans with `409 plan_changed`, blocks sources whose
  latest index run failed integrity checks, and calls `admin_publish_repository` to switch the
  live version atomically.

## 3B.5 Entity-Relationship Diagram (Conceptual)

Figure 3B-5 shows the principal entities and relationships. The full attribute-level schema and
data dictionary are in **3C Database Design**. The base tables `services`, `documents`, `chunks`,
and `query_logs` are not created by the repository migrations (the migrations start at `002` and
alter them); this is called out again in 3C.

```mermaid
erDiagram
    SERVICES ||--o{ DOCUMENTS : "has"
    SERVICES ||--o{ DOCUMENT_FIELDS : "defines"
    SERVICES ||--o{ QUERY_LOGS : "logs"
    DOCUMENTS ||--o{ CHUNKS : "indexed as"
    DOCUMENTS ||--o{ DOCUMENT_FIELDS : "extracts"
    CHUNKS ||--o{ DOCUMENT_FIELDS : "supports evidence"
    DOCUMENTS ||--|| DOCUMENT_EXTRACTIONS : "has"
    DOCUMENTS ||--|| DOCUMENT_CLEAN_TEXT : "has"
    DOCUMENTS ||--o{ DOCUMENT_FIELD_SUGGESTIONS : "suggests"
    DOCUMENTS ||--o{ DOCUMENT_INDEX_RUNS : "runs"
    DOCUMENTS ||--o{ DOCUMENT_REVIEWS : "reviewed"
    DOCUMENTS ||--o{ EXTRACTION_REVISIONS : "revised"
    DOCUMENTS ||--o{ REPOSITORY_VERSION_ITEMS : "included in"
    DOCUMENTS ||--o| DEMO_PASSAGE_COUNTS : "demo count"
    DOCUMENT_INDEX_RUNS ||--o{ INDEX_INTEGRITY_CHECKS : "checks"
    REPOSITORY_VERSIONS ||--o{ REPOSITORY_VERSION_ITEMS : "contains"
    ADMIN_PROFILES ||--o{ DOCUMENT_REVIEWS : "acts"
    ADMIN_PROFILES ||--o{ ADMIN_AUDIT_LOG : "acts"

    SERVICES {
        uuid id PK
        text name
        jsonb name_i18n
        text_array keywords
        jsonb required_fields
        bool is_sample
    }
    DOCUMENTS {
        uuid id PK
        uuid service_id FK
        text title
        text status
        text office_code
        timestamptz published_at
        date validity_until
        bool is_sample
        int wizard_step
        text source_format
        text file_sha256
        text fingerprint
    }
    CHUNKS {
        uuid id PK
        uuid document_id FK
        text section
        text content
        vector embedding
        int position
        jsonb metadata
    }
    DOCUMENT_FIELDS {
        uuid id PK
        uuid document_id FK
        uuid service_id FK
        text field_key
        jsonb value
        uuid evidence_chunk_id FK
    }
    QUERY_LOGS {
        uuid id PK
        text decision
        text reason_code
        uuid service_id FK
        text sarec_mode
        jsonb trace
        bool is_followup
    }
    ADMIN_PROFILES {
        uuid user_id PK
        text email
        text name
        text role
        bool is_active
    }
    ADMIN_AUDIT_LOG {
        uuid id PK
        uuid actor_id FK
        text action
        text entity_type
        uuid entity_id
        jsonb details
    }
    DOCUMENT_EXTRACTIONS {
        uuid document_id PK
        jsonb blocks
        text extractor_version
        jsonb quality
        real quality_score
        jsonb issues
        int revision
        bool confirmed_at
    }
    DOCUMENT_CLEAN_TEXT {
        uuid document_id PK
        text clean_text
        text content_sha256
    }
    DOCUMENT_FIELD_SUGGESTIONS {
        uuid id PK
        uuid document_id FK
        text field_key
        jsonb value
        real confidence
    }
    DOCUMENT_INDEX_RUNS {
        uuid id PK
        uuid document_id FK
        text status
        text phase
        text fingerprint
        text embedding_model
        int embedding_dim
        bool is_stub
    }
    INDEX_INTEGRITY_CHECKS {
        uuid id PK
        uuid document_id FK
        uuid run_id FK
        text check_key
        text status
        jsonb details
    }
    DOCUMENT_REVIEWS {
        uuid id PK
        uuid document_id FK
        text action
        int submission_no
        uuid actor_id
        text note
        text fingerprint
    }
    EXTRACTION_REVISIONS {
        uuid id PK
        uuid document_id FK
        int revision
        uuid actor_id
        jsonb blocks
    }
    REPOSITORY_VERSIONS {
        uuid id PK
        text version_label
        text status
        timestamptz published_at
        uuid published_by
    }
    REPOSITORY_VERSION_ITEMS {
        uuid id PK
        uuid version_id FK
        uuid document_id FK
        text action
        text document_title
    }
    DEMO_PASSAGE_COUNTS {
        uuid document_id PK
        int passage_count
    }
```

**Figure 3B-5.** Conceptual entity-relationship diagram.

## 3B.6 System Flowchart — Public Question Answering

Figure 3B-6 shows the complete public flow, including validation, scope/privacy rejection, the
four checking steps, the sufficient/insufficient branch, cancellation, and retry.

```mermaid
flowchart TD
    S(["Start"]) --> A["Home screen<br/>type or speak a question"]
    A --> B{"Input valid?<br/>non-empty · has letters · ≤ 500 chars"}
    B -- "No" --> B1["Show structured error<br/>empty_question / invalid_request / question_too_long"]
    B1 --> A
    B -- "Yes" --> C{"Privacy or scope rejected?"}
    C -- "Privacy" --> C1["400 privacy notice<br/>not logged"]
    C -- "Out of scope" --> C2["Unsupported screen<br/>reason_code + suggested question"]
    C2 --> C3{"Try suggested<br/>question?"}
    C3 -- "Yes" --> A
    C3 -- "No" --> Z(["End"])
    C -- "No" --> D["POST /api/ask<br/>idempotency lookup and rate limit"]
    D --> E{"Duplicate<br/>client_request_id?"}
    E -- "Yes" --> E1["Return identical previous response"]
    E1 --> R
    E -- "No" --> F["Create job (202)<br/>checking screen with 4 steps"]
    F --> G{"Cancelled?"}
    G -- "Yes" --> G1["Cancelled result"]
    G1 --> Z
    G -- "No" --> H["Step 1<br/>Understand question<br/>detect language"]
    H --> I["Step 2<br/>Find service<br/>Gemini → keyword → embedding"]
    I --> J["Step 3<br/>Check evidence<br/>retrieve per field · assess · selective retry"]
    J --> K{"Service matched and<br/>all required fields supported?"}
    K -- "No" --> L["Step 4<br/>Prepare limitation<br/>reason_code · topics · referral"]
    K -- "Yes" --> M["Step 4<br/>Prepare localized answer<br/>field values · citation"]
    L --> R["GET /api/ask/{id}/result"]
    M --> R
    R --> N{"Sufficient?"}
    N -- "No" --> N1["Limitation screen<br/>explanation + referral"]
    N -- "Yes" --> N2["Answer screen<br/>localized values + source preview"]
    N1 --> O{"Ask another / retry?"}
    N2 --> O
    O -- "Yes" --> A
    O -- "No" --> Z
```

**Figure 3B-6.** Public question-answering system flowchart.

## 3B.7 System Flowchart — Administrator Document Management

Figure 3B-7 covers the implemented source lifecycle: registration, extraction, verification,
metadata, indexing, submission, review, and publication. Approval and publication are separate
gates; a document can be approved but not yet published.

```mermaid
flowchart TD
    S(["Administrator"]) --> A["Sign in<br/>POST /api/admin/auth/login"]
    A --> A1{"Active admin<br/>profile?"}
    A1 -- "No" --> A2["invalid_credentials<br/>(same message for all failures)"]
    A2 --> A
    A1 -- "Yes" --> B["Admin shell<br/>dashboard / documents / review / knowledge base"]
    B --> C{"Register a source"}
    C -- "Upload file" --> D["Validate magic bytes, size,<br/>pages, pixels, archive limits"]
    C -- "Register URL" --> D1["Validate HTTPS, allowlist,<br/>redirects, private-address block"]
    D --> E{"Source accepted?"}
    D1 --> E
    E -- "No" --> E1["Show rejection reason"] --> C
    E -- "Yes" --> F["Store original in private bucket<br/>create or reuse draft"]
    F --> G["Extract text<br/>parser / OCR / LibreOffice"]
    G --> H["Compute quality, issues,<br/>clean text, field suggestions"]
    H --> I{"Review extraction"}
    I -- "Edit / revert" --> I1["Revision-guarded edit<br/>advance revision, invalidate fingerprints"] --> I
    I -- "Confirm" --> J["Acknowledge issues<br/>confirm extraction"]
    J --> K["Review and confirm metadata<br/>service, office, title, validity"]
    K --> L["Start indexing"]
    L --> M["Chunk → embed BGE-M3 → integrity checks<br/>record fingerprint and model/dimension"]
    M --> N{"Integrity and<br/>readiness pass?"}
    N -- "No" --> N1["Show blockers<br/>fix metadata/extraction or re-index"] --> K
    N -- "Yes" --> O["Submit for review<br/>status = pending"]
    O --> P{"Reviewer decision"}
    P -- "Changes requested" --> P1["Note required<br/>return to draft"] --> I
    P -- "Rejected" --> P2["Record rejection"]
    P2 --> Z(["End"])
    P -- "Approved" --> Q["Status = approved<br/>published_at remains null"]
    Q --> R["Knowledge Base<br/>recompute publication plan"]
    R --> S1{"Plan clean and<br/>token current?"}
    S1 -- "No" --> S2["409 plan_changed<br/>fix blockers or reload"] --> R
    S1 -- "Yes" --> T["Confirm publish<br/>client_request_id"]
    T --> U["admin_publish_repository<br/>atomic next vX.Y<br/>added/retired items + audit"]
    U --> V["Clear caches<br/>live answers use new version"]
    V --> Z
```

**Figure 3B-7.** Administrator document-management flowchart.

## 3B.8 Component Architecture

Figure 3B-8 shows how the browser, FastAPI layers, and Supabase components relate. The public
and admin APIs share middleware but use separate routers, services, and data-access paths.

```mermaid
flowchart TB
    subgraph Browser["Browser (SPA)"]
        PUB["Public app<br/>pages · hooks · i18n"]
        ADM["Admin app<br/>dashboard · documents · wizard · review · KB"]
        SW["Service worker<br/>app-shell cache only"]
    end

    subgraph API["FastAPI monolith"]
        MW["Middleware<br/>CORS · admin CSRF/origin · no-store"]
        subgraph PR["Public routers"]
            R1["ask"]
            R2["sources"]
            R3["system"]
            R4["voice_events"]
            R5["home"]
        end
        subgraph AR["Admin routers"]
            R6["auth"]
            R7["dashboard"]
            R8["documents"]
            R9["sources"]
            R10["indexing"]
            R11["review"]
            R12["repository"]
        end
        subgraph PS["Public domain"]
            PIPE["pipeline + jobs"]
            LANG["language"]
            SCOPE["privacy / scope / topic"]
            SAREC["SAREC<br/>mapping · retrieval · assessment<br/>selective · decision"]
            REPO["repository reads"]
        end
        subgraph AS["Admin domain"]
            EXTRACT["sources<br/>detect · extract · OCR · quality"]
            META["clean text · field extraction · metadata"]
            INDEX["chunking · embeddings · integrity"]
            REVIEW["checks · citations · fingerprint · page render"]
            PUBLISH["plan · versions · publication"]
            SEC["security · audit"]
        end
    end

    subgraph Data["Supabase"]
        PG[("PostgreSQL + pgvector")]
        ST[("Storage<br/>private bucket documents")]
        RPC[["RPCs<br/>match_chunks · match_field_chunks<br/>admin_replace_chunks · admin_review_decide<br/>admin_publish_repository"]]
    end

    PUB --> MW
    ADM --> MW
    SW -.-> PUB
    MW --> PR
    MW --> AR
    PR --> PS
    AR --> AS
    PS --> SAREC
    PS --> REPO
    AS --> EXTRACT
    AS --> META
    AS --> INDEX
    AS --> REVIEW
    AS --> PUBLISH
    PS --> PG
    AS --> PG
    AS --> ST
    SAREC --> RPC
    RPC --> PG
```

**Figure 3B-8.** Component architecture.

## 3B.9 Sequence Diagram — Public Request Through SAREC

Figure 3B-9 makes the time ordering of the public flow explicit. The API returns a job before
the pipeline runs, and the client polls status and result endpoints.

```mermaid
sequenceDiagram
    autonumber
    actor U as Public user
    participant UI as React SPA
    participant API as Public API
    participant P as Pipeline
    participant M as SAREC mapping
    participant R as SAREC retrieval
    participant A as SAREC assessment
    participant D as Decision
    participant DB as Supabase

    U->>UI: Enter or speak question
    UI->>API: POST /api/ask
    API->>API: validate · privacy · rate limit · idempotency · scope
    alt Out of scope
        API-->>UI: 200 unsupported (reason_code)
    else Accepted
        API-->>UI: 202 (job_id, running)
        API->>P: run_job in background
        P->>P: Step 1 understand_question
        P->>M: Step 2 find_service
        M->>DB: services + optional Gemini/fallbacks
        P->>R: Step 3 retrieve per required field
        R->>DB: match_field_chunks (published gate)
        P->>A: assess similarity/type/coverage/validity
        P->>R: selective retry for unresolved fields
        P->>D: decide sufficient or insufficient
        P->>P: Step 4 prepare localized result
        P->>DB: log query trace (no question text)
        loop While running
            UI->>API: GET /api/ask/{job_id}/status
            API-->>UI: step + progress
        end
        UI->>API: GET /api/ask/{job_id}/result
        API-->>UI: 200 answer or limitation
    end
```

**Figure 3B-9.** Sequence diagram for the public request.

## 3B.10 Design Traceability

| Diagram | Implemented source of truth |
| --- | --- |
| Figure 3B-1 context | `frontend/src/App.tsx`, `backend/app/main.py`, `.env.example` |
| Figure 3B-2 use cases | `frontend/src/pages/`, `frontend/src/admin/pages/`, `backend/app/routers/`, `backend/app/admin/` |
| Figures 3B-3/3B-4 DFD level 1 | `app/services/pipeline.py`, `app/sarec/`, `app/admin/sources/`, `app/admin/indexing/`, `app/admin/review/`, `app/admin/repository/` |
| Figure 3B-5 ERD | `backend/sql/002…017*.sql` (plus the base tables noted as pre-existing) |
| Figure 3B-6 public flowchart | `routers/ask.py`, `services/pipeline.py`, `services/jobs.py`, `sarec/decision.py` |
| Figure 3B-7 admin flowchart | `admin/sources/router.py`, `admin/indexing/router.py`, `admin/review/router.py`, `admin/repository/router.py` |
| Figure 3B-8 components | `backend/app/main.py` router assembly and module tree |
| Figure 3B-9 sequence | `services/pipeline.py` `run_job`, `sarec/mapping.py`, `retrieval.py`, `assessment.py`, `decision.py` |
