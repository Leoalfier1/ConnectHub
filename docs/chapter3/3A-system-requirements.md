# Chapter 3 — System Development and Technical Documentation

## 3A System Requirements

> **Basis of this section.** Every requirement below is derived from the implemented
> ConnectHub repository (`backend/`, `frontend/`, `backend/sql/`). Items that are not
> implemented are explicitly marked as out of scope rather than described as features.
> Requirement identifiers (FR-, NFR-) are used only for traceability in this document.

### 3A.1 System Description and Scope

ConnectHub is a web-based, bilingual (Cebuano, Filipino, English) question-and-answer
system for local government service information. It has two cooperating subsystems:

1. **Public question-answering subsystem** — a resident types or speaks a question about a
   city service. The backend detects the language, screens the question for privacy and
   scope, maps it to a service, retrieves passages from approved and published source
   documents, checks each required field against the evidence, and then returns either a
   supported answer or a limitation notice. Answers are never generated from unapproved,
   unpublished, or expired sources.
2. **Administrator governance subsystem** — an authenticated administrator registers source
   documents (file or allowlisted webpage), reviews and corrects extracted text and
   metadata, indexes the source into vector passages, submits it for review, records a
   review decision, and publishes approved updates to the live knowledge repository as a
   versioned, atomic release.

The system is **not** a general-purpose chatbot, a transaction portal, or a medical/legal
advisory service. It answers only from the current published repository and abstains when
evidence is missing. Public users do not create accounts. Voice input is captured by the
browser's Web Speech API; audio is not uploaded or stored by the backend, and the voice
telemetry endpoint accepts event metadata only (no transcript or question text).

### 3A.2 Actors and External Systems

| Actor / system | Responsibility in ConnectHub | Evidence |
| --- | --- | --- |
| Public user (resident) | Submits questions, views checking progress, reads supported answers or limitation notices, previews cited sources, uses voice input, sees offline screen | `frontend/src/pages/`, `frontend/src/hooks/useVoiceQuestion.ts` |
| Administrator / reviewer | Signs in, manages documents, uploads or registers sources, edits extraction and metadata, starts indexing, reviews submissions, publishes repository versions | `frontend/src/admin/`, `backend/app/admin/` |
| FastAPI backend | Validates requests, enforces privacy/scope/rate limits, runs the SAREC pipeline, serves public and admin APIs, issues/validates the admin session cookie | `backend/app/main.py`, `backend/app/routers/`, `backend/app/admin/` |
| Supabase (PostgreSQL + pgvector + Storage) | Stores services, documents, chunks, embeddings, query logs, audit and review records; private original-file storage | `backend/sql/002…017*.sql`, `backend/app/db.py` |
| Optional Gemini model | SAREC step-1 service mapping only; invalid, slow, or malformed output falls back to keyword and embedding matching | `backend/app/sarec/mapping.py`, `.env` `GEMINI_*` |
| Tesseract OCR | Text extraction from scanned PDFs and images; optional and configurable | `backend/app/admin/sources/ocr.py` |
| LibreOffice | Converts legacy Office formats (`.doc`, `.xls`, `.ppt`) before extraction | `backend/app/admin/sources/extract.py` |
| Browser Web Speech API | Speech-to-text in the client; the resulting text becomes an ordinary question | `frontend/src/hooks/useVoiceQuestion.ts` |

Administrator access is restricted to active rows in `admin_profiles` (created by the
`create_admin` script). The `role` column defaults to `administrator`; authorization in the
implemented code is based on an active administrator profile, not on multiple permission
levels.

### 3A.3 Functional Requirements

#### 3A.3.1 Public Question-Answering Requirements

| ID | Requirement | Implemented behaviour and evidence |
| --- | --- | --- |
| FR-P01 | Accept a question in Cebuano, Filipino, or English | `POST /api/ask` accepts `question` and `ui_language` (`ceb`, `fil`, `en`); Home screen language switcher sets the UI language. |
| FR-P02 | Validate question input | Empty, whitespace-only, or letter-less input returns structured `422` (`empty_question`, `invalid_request`); input longer than 500 characters returns `question_too_long` (`app/main.py`, `app/services/constants.py`). |
| FR-P03 | Detect the question language | fastText `lid.176.ftz` via `fasttext-predict`, with marker-word and UI-language fallbacks; detected language and method are exposed as `checking_summary.detection` (`app/services/language.py`). |
| FR-P04 | Screen for privacy and out-of-scope questions before processing | Deterministic keyword/pattern scope check returns `200 unsupported` with `reason_code` `medical`, `legal`, `personal`, `off_topic`, or `manipulation`; unsupported requests never create a job. Privacy-rejected requests return `400` and are not written to `query_logs`. |
| FR-P05 | Create a cancellable checking job with visible progress | `POST /api/ask` returns `202 {job_id, status:"running"}`; `GET /api/ask/{job_id}/status` reports step, progress, and error; `POST /api/ask/{job_id}/cancel` is idempotent; jobs expire after 30 minutes. |
| FR-P06 | Return the result only when the job is complete | `GET /api/ask/{job_id}/result` returns `409` while running and `404` for unknown or expired jobs. |
| FR-P07 | Map the question to a service with fallbacks | SAREC step 1 uses Gemini when configured, then keyword matching, then cached embedding similarity, then no match; accepted output is schema-validated and the raw question is never stored in the mapping trace (`app/sarec/mapping.py`). |
| FR-P08 | Retrieve evidence per required field | Required fields come from `service.required_fields` (falling back to requirements, office, fees, processing time, conditions); `match_field_chunks` searches service-filtered published chunks; selective follow-up retrieval retries unresolved fields (`app/sarec/retrieval.py`, `app/sarec/selective.py`). |
| FR-P09 | Gate every answer on evidence | A field is supported only when similarity, field-type validation, candidate corroboration, and document validity all pass; thresholds are environment-configurable (`SAREC_TAU_*`, `SAREC_COVERAGE`) (`app/sarec/assessment.py`). |
| FR-P10 | Return a sufficient answer only when all required fields are supported | `app/sarec/decision.py` returns `sufficient` with localized field values, or `insufficient`; insufficient results never contain partial answer values or passage text. |
| FR-P11 | Explain every abstention | Insufficient results include a `reason_code` (`no_service_match`, `retrieval_unavailable`, `no_approved_documents`, `not_approved`, `not_published`, `expired_source`, `topic_not_covered`, `missing_fields`), `requested_topics`, localized limitation texts, a referral, and a timestamp (`app/sarec/decision.py`). |
| FR-P12 | Show a source preview for a published source | `GET /api/sources/{document_id}/preview?lang=…` returns metadata for an approved, published, current source and `404 source_not_found` otherwise. |
| FR-P13 | Support voice input without storing audio or transcripts | The browser performs speech recognition; `POST /api/voice-events` stores only event type, language, error code, duration, and optional answer request id (`voice_events` table has no transcript or user-identifier columns). |
| FR-P14 | Handle poor or lost connectivity | `/offline` distinguishes browser-offline from service-unreachable, retains the saved question, and never shows an answer; production builds register `sw.js` to cache the app shell while never caching API responses. |
| FR-P15 | Provide a connection check | `GET|HEAD /api/ping` returns `{status, server_time}` with `Cache-Control: no-store` and a separate rate limit (60 requests/minute per IP). |
| FR-P16 | Prevent duplicate processing of a repeated submission | `POST /api/ask` accepts an optional UUID `client_request_id`; a repeat returns the identical accepted or unsupported response without a second pipeline run or query log. |
| FR-P17 | Limit abusive request rates | Public questions are limited to 20 requests/minute per IP, ping to 60/minute, and voice events to 60/minute; exceeded limits return `429` with `Retry-After` (`app/services/rate_limit.py`). |
| FR-P18 | Expose accessible controls | Skip link, language switcher, text-size control, high-contrast mode, labelled form controls, and status announcements are implemented in the public shell (`frontend/src/components/`, `frontend/src/pages/`). |
| FR-P19 | Preserve the question across retry | The offline and checking flows retain the original question and client request id so a retry resumes or recreates the same request. |

#### 3A.3.2 Administrator Requirements

| ID | Requirement | Implemented behaviour and evidence |
| --- | --- | --- |
| FR-A01 | Authenticate an administrator securely | `POST /api/admin/auth/login` verifies credentials with a short-lived Supabase client, then sets an HttpOnly, `SameSite=Lax` JWT cookie `connecthub_admin` scoped to `/api/admin`; the browser never receives Supabase keys or the service-role key (`backend/app/admin/security.py`). |
| FR-A02 | Protect admin mutations against CSRF and cross-origin use | Admin mutations require `X-Requested-With: ConnectHub-Admin` and an allowed Origin (`http://localhost:5173`, `http://127.0.0.1:5173`); all admin responses use `Cache-Control: no-store`. |
| FR-A03 | Throttle login and admin operations | Login: 10 requests/minute/IP and five failed attempts per email per 15 minutes; source upload 30/hour; URL validation/registration 30/10 minutes; index starts 20/hour; page renders 240/hour; review decisions 60/hour; repository reads 240/hour; publication 10/hour per administrator. |
| FR-A04 | Sign out and invalidate the session | `POST /api/admin/auth/logout` clears the cookie and denylists the session `jti`; `GET /api/admin/me` returns the current profile. |
| FR-A05 | Show dashboard health and activity | `GET /api/admin/dashboard` returns document counts, evidence coverage, limitations, and recent activity. |
| FR-A06 | Search, filter, and inspect documents | `GET /api/admin/documents` supports status, service, office, source type, date, sample flag, search, and pagination; `GET /api/admin/documents/{id}` returns detail, passages, and change history. |
| FR-A07 | Edit document fields safely | `PATCH /api/admin/documents/{id}` uses optimistic concurrency; stale edits return `409`; editing an approved document returns it to `pending` with `returned_to_review` and removes it from public answers until re-approved and republished. |
| FR-A08 | Archive and restore documents | `POST …/archive` and `POST …/restore` change lifecycle state without destroying the record. |
| FR-A09 | Register multi-format sources | `POST /api/admin/sources/upload` accepts PDF, DOCX, XLSX, PPTX, DOC, XLS, PPT, ODT, ODS, ODP, RTF, TXT, MD, HTML, CSV, JPG, PNG, WEBP, TIFF, BMP, and GIF; extraction uses direct parsers, LibreOffice for legacy Office, and OCR for images/scans (`app/admin/sources/detect.py`, `FORMATS`). |
| FR-A10 | Register allowlisted webpages only | `POST /api/admin/sources/validate-url` and `/register-url` accept HTTPS only on allowlisted government domains (default `gov.ph`), reject credentials and private DNS targets, follow at most three redirects with revalidation, and never fetch PDF URLs. |
| FR-A11 | Review and correct extracted content | The wizard exposes extracted blocks with quality, warnings, revision history, guarded edits, revert, confirmation with explicit issue acknowledgements, OCR verification, and private page-image rendering. |
| FR-A12 | Suggest and confirm metadata | `GET/PATCH /api/admin/sources/{draft_id}/metadata` provides rule-based suggestions and optimistic-concurrency saving; optional metadata LLM is disabled by default. |
| FR-A13 | Index a confirmed source | `POST /api/admin/documents/{id}/index` starts a background indexing run; the UI polls progress and can request cancellation; stale runs are reaped after `INDEX_STALE_SECONDS`. |
| FR-A14 | Build deduplicated, section- and page-aware passages with embeddings | Indexing cleans text, chunks passages, records model/dimension/fingerprint, and stores BGE-M3 (1024-dimensional) embeddings; development stub embeddings are allowed only outside real retrieval and are surfaced as a warning. |
| FR-A15 | Block submission when the source is not ready | `GET …/submission` returns readiness checks; submission is blocked when checks fail, the index is stale, or the index belongs to older content. |
| FR-A16 | Review a submission with evidence | The review screen shows readiness checks, source pages, searchable passages, editable service fields, submission details, and history; `GET …/passages` and `GET …/page/{page_number}` support this. |
| FR-A17 | Record review decisions | `POST /api/admin/review/{id}/decide` records `approved`, `changes_requested`, or `rejected`; changes and rejections require a note; approval is blocked while any readiness check is an error. Approval changes status only and does not publish. Self-approval is controlled by `ALLOW_SELF_APPROVAL`. |
| FR-A18 | Publish atomically as a version | Only the Knowledge Base screen publishes. `POST /api/admin/repository/publish` validates a fresh plan and a `plan_token`, returns `409 plan_changed` on drift, and atomically creates the next `vX.Y` version, records added/retired passages, switches the live version, and writes audit rows. A repeated UUID `client_request_id` returns the original version with `already_applied = true`. |
| FR-A19 | Refuse unsafe publication | Publication is blocked for expired, unembedded, stale, or development-stub indexes outside development, and for documents that fail integrity checks. |
| FR-A20 | Preserve an audit trail | `admin_audit_log`, document reviews, extraction revisions, index runs, and repository versions record administrative actions and state changes. |
| FR-A21 | Keep private source material private | Originals are stored in the private Supabase Storage bucket `documents` at `sources/{id}/{sha256}.{ext}`; the admin views originals through short-lived signed URLs or no-store page renders. |

#### 3A.3.3 Out of Scope (Intentionally Not Implemented)

The following are **not** implemented and must not be presented as features: public user
accounts or saved answer history; online payment or appointment transactions; speech-audio
upload, storage, or server-side speech recognition; SMS or email notifications; multi-tenant
or multi-LGU tenancy; container/CI/CD deployment automation; horizontal scaling of the
backend (runtime jobs, caches, idempotency, rate limits, and the session denylist are
in-process).

### 3A.4 Non-Functional Requirements

| ID | Category | Requirement and how the implementation satisfies it |
| --- | --- | --- |
| NFR-01 | Security | Secrets stay server-side; admin authentication uses an HttpOnly cookie, CSRF header, Origin allowlist, JWT `jti` denylist, and login throttling. Uploads are validated by magic bytes, size, page, pixel, decompression, and zip-ratio limits; webpage fetches have SSRF protections. RLS and a private storage bucket protect data at rest. Errors return structured `detail` objects instead of paths, keys, or stack traces. |
| NFR-02 | Privacy | The pipeline trace never contains question text, passage text, or answer text; unsupported questions are logged with `question = NULL` and `decision = 'unsupported'`; privacy-rejected questions are not logged; voice telemetry stores no transcript or user identifier. `query_logs.trace` has a database constraint rejecting obvious question keys. |
| NFR-03 | Accuracy and integrity | Only approved, published, non-expired documents can answer questions or be previewed. Every field must pass similarity, type, corroboration, and validity checks. Index fingerprints detect stale content; review readiness checks block submission on errors; publication recomputes the plan and fails closed on drift; version switching is atomic. |
| NFR-04 | Performance | `POST /api/ask` returns immediately with a job; expensive retrieval and embedding run in the background, and the UI polls progress. The query embedder is warmed at startup by default (`SAREC_WARMUP=true`); blend queries are batched; mapping results and service vectors are cached; the embedder runs on CPU (`EMBEDDING_DEVICE=cpu`) with batch size 8. Measured on the development machine: backend suite 702 tests in 181.58 s; frontend production build 141 modules. |
| NFR-05 | Availability and degradation | Missing fastText model, OCR failure, LibreOffice absence, Gemini timeout/429/invalid output, or model unavailability degrade to documented fallbacks instead of failing the request where implemented. The public app shell is cached for offline use; API responses are never cached. |
| NFR-06 | Accessibility | Public UI provides a skip link, semantic landmarks, labelled inputs, visible focus, text-size control, high-contrast mode, and status messaging; language controls are always available. |
| NFR-07 | Compatibility | Backend runs on 64-bit Windows (tested on Windows 10 Pro 19045) and on any platform supported by Python 3.12; the frontend targets modern evergreen browsers with service-worker, `fetch`, and ES2020 support. Voice input requires a browser exposing `SpeechRecognition`/`webkitSpeechRecognition` (e.g., Chrome/Edge) and degrades gracefully when unsupported. |
| NFR-08 | Maintainability | The backend is modularized into routers, services, and pure SAREC decision modules (`mapping`, `retrieval`, `assessment`, `selective`, `decision`) behind interfaces so tests inject fakes. The frontend is strictly typed (`tsc --noEmit`) and lint-clean (`eslint --max-warnings 0`). |
| NFR-09 | Testability | Automated checks: 702 backend tests (pytest; `backend/test_ai.py` intentionally excluded by `pytest.ini`), six frontend Node check scripts, ESLint, and a TypeScript/Vite production build. `scripts.verify_extraction` produces its own PDF/DOCX/XLSX/PPTX/image fixtures for extraction checks. |
| NFR-10 | Portability and configuration | All environment-specific values are read from `backend/.env` / `frontend/.env` (Supabase URL and keys, thresholds, limits, optional Gemini, OCR, LibreOffice, language model). No secrets are committed; `.env.example` documents every variable. |
| NFR-11 | Scalability constraint | Public and admin state that must be shared (documents, chunks, audit, versions) lives in Supabase. Short-lived state (jobs, idempotency, rate limits, caches, session denylist) is held in the backend process, so the current implementation assumes **one backend instance**. Scaling out requires an external shared store, which is not implemented. |
| NFR-12 | Observability | `query_logs` records decision, reason, language, service, timing, SAREC mode, and a privacy-safe trace; `admin_audit_log`, `document_index_runs`, `extraction_revisions`, `document_reviews`, and `repository_versions` provide administrative traceability; the dashboard summarizes counts and evidence coverage. |

### 3A.5 Hardware Requirements

#### 3A.5.1 Development and Test Workstation (Measured Environment)

The implementation was developed and verified on the following machine:

| Component | Specification |
| --- | --- |
| Operating system | Microsoft Windows 10 Pro, version 10.0.19045 (64-bit) |
| Processor | AMD PRO A8-9600B R5, 4 cores / 4 logical processors |
| Memory | 7.4 GB usable RAM |
| Storage | Local disk with space for the repository, virtual environments, Python/Node dependencies, and the BGE-M3 model |
| Display | Standard desktop display (1280×720 or higher recommended for the admin screens) |
| Network | Internet access for Supabase, optional Gemini, and first-use fastText download |

This machine runs the full stack (FastAPI, Supabase cloud client, OCR, LibreOffice, and the
BGE-M3 embedder on CPU) and completes the backend test suite in about 3 minutes.
It is therefore a workable **minimum** development configuration, though 16 GB RAM and an
SSD are recommended for comfortable indexing and model loading.

#### 3A.5.2 Recommended Server / Hosting Requirements

| Component | Minimum | Recommended |
| --- | --- | --- |
| CPU | 4 cores, 64-bit, x86-64 | 8 cores |
| RAM | 8 GB | 16 GB or more |
| Disk | 10 GB free (dependencies, models, logs) | 20 GB+ SSD |
| GPU | Not required (`EMBEDDING_DEVICE=cpu`) | Optional, for faster embedding |
| Database/storage | Managed Supabase project with pgvector | Managed Supabase project with backups |
| Network | Outbound HTTPS to Supabase; inbound HTTPS for the API and frontend | HTTPS with a managed reverse proxy or platform router |

The server must run **one** backend process because jobs, caches, rate-limit buckets, the
idempotency store, and the JWT denylist are process-local (NFR-11).

#### 3A.5.3 Client Requirements

| Component | Requirement |
| --- | --- |
| Device | Desktop, laptop, tablet, or smartphone with a modern browser |
| Memory | 2 GB RAM or more (browser only; no local model) |
| Display | Responsive layout; 360 px width and above |
| Network | Internet access to the frontend and API; offline mode shows the cached shell and a saved question |
| Input | Keyboard and pointer; microphone required only for voice questions, and only where the browser supports the Web Speech API |
| Browser | Current Chrome, Edge, Firefox, or Safari with JavaScript, `fetch`, and service-worker support |

### 3A.6 Software Requirements

#### 3A.6.1 Runtime and Platform Software

| Software | Version used | Purpose |
| --- | --- | --- |
| Windows | 10 Pro 19045 (64-bit) | Development/test operating system |
| Python | 3.12.10 | Backend runtime |
| Node.js | 26.13.1 | Frontend build and Node check scripts |
| npm | 11.20.0 | Frontend dependency management and scripts |
| Supabase (PostgreSQL) | Managed service | Primary database, pgvector similarity search, Storage, and admin credential verification |
| pgvector | Supabase extension | Vector columns and `match_chunks` / `match_field_chunks` RPCs |
| Tesseract OCR | Optional, configurable path | OCR for scanned PDFs and images |
| LibreOffice | Optional, configurable path | Conversion of legacy `.doc`, `.xls`, `.ppt` files |

#### 3A.6.2 Backend Libraries (from `backend/requirements.txt`)

| Library | Version | Role |
| --- | --- | --- |
| FastAPI | 0.165.0 | HTTP API framework |
| Starlette | 1.10.0 | ASGI foundation |
| Uvicorn | 0.54.0 | ASGI server |
| Pydantic | 2.14.4 | Request/response validation |
| supabase | 2.34.1 | Supabase database, auth, and storage client |
| PyJWT | 2.15.1 | Admin session JWT signing/verification |
| cryptography | 50.0.2 | Cryptographic support for authentication |
| python-multipart | 0.0.34 | File upload parsing |
| httpx | 0.28.1 | HTTP client for URL registration and Gemini |
| beautifulsoup4 / trafilatura / jusText / htmldate | 4.15.0 / 2.3.1 / 3.0.2 / 1.11.0 | Webpage text extraction and dating |
| pymupdf / pdfplumber / pdfminer.six | 2.1 / 0.11.10 / 20260107 | PDF text, layout, and page rendering |
| python-docx / openpyxl / python-pptx / odfpy / striprtf | 1.2.0 / 3.1.5 / 1.0.2 / 1.4.1 / 0.0.35 | Office and OpenDocument extraction |
| pytesseract / Pillow | 0.3.13 / 13.0.0 | OCR and image handling |
| sentence-transformers / torch / transformers | 6.3.0 / 2.15.0 / 5.23.0 | BGE-M3 embedding generation on CPU |
| fasttext-predict | 0.9.2.4 | Language identification with `lid.176.ftz` |
| google-genai | 3.4.0 | Optional Gemini service mapping |
| scikit-learn / numpy / scipy | 1.9.1 / 2.5.5 / 1.18.1 | Numerical and similarity utilities |
| pytest | 9.2.0 | Automated backend testing |
| python-dotenv | 1.2.4 | Environment configuration |

The complete pinned list (121 packages) is in `backend/requirements.txt`.

#### 3A.6.3 Frontend Libraries (from `frontend/package.json`)

| Library | Version | Role |
| --- | --- | --- |
| React / React DOM | 18.3.1 | User interface |
| react-router-dom | 6.30.1 | Public and admin routing |
| Vite | 5.4.14 (resolved 5.4.21 in build) | Development server and production bundler |
| TypeScript | 5.6.3 | Static typing (`tsc --noEmit`) |
| Tailwind CSS | 3.4.17 | Styling and responsive layout |
| PostCSS / Autoprefixer | 8.4.49 / 10.4.20 | CSS processing |
| ESLint | 8.57.1 | Linting with zero-warning policy |
| @typescript-eslint | 7.18.0 | TypeScript lint rules |
| @fontsource/inter | 5.2.8 | Bundled typeface |

#### 3A.6.4 Configuration Inputs

| File | Purpose |
| --- | --- |
| `backend/.env` | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_ANON_KEY`, `ADMIN_SESSION_SECRET`, limits, thresholds, optional Gemini, OCR/LibreOffice paths, embedder and language-model settings |
| `frontend/.env` | `VITE_API_URL` (default `http://127.0.0.1:8000`) |
| `backend/sql/002…017*.sql` | Database schema, RPC functions, policies, and triggers applied in filename order |
| `backend/models/lid.176.ftz` | Optional cached fastText language model (downloaded on first use; gitignored) |

### 3A.7 Requirement Traceability Summary

| Area | Primary backend evidence | Primary frontend evidence |
| --- | --- | --- |
| Public question flow | `app/routers/ask.py`, `app/services/pipeline.py`, `app/sarec/*` | `src/pages/Home.tsx`, `Checking.tsx`, `Answer.tsx`, `Unsupported.tsx`, `Offline.tsx` |
| Language and voice | `app/services/language.py`, `app/routers/voice_events.py` | `src/i18n/`, `src/hooks/useVoiceQuestion.ts` |
| Admin authentication | `app/admin/security.py`, `app/admin/routers/auth.py` | `src/admin/pages/Login.tsx`, admin route guard |
| Source registration and extraction | `app/admin/sources/` | `src/admin/pages/upload/*` |
| Indexing and review | `app/admin/indexing/`, `app/admin/review/` | `src/admin/pages/upload/Indexing.tsx`, `src/admin/pages/Review*.tsx` |
| Publication | `app/admin/repository/`, `admin_publish_repository` RPC | `src/admin/pages/KnowledgeBase.tsx` |
| Database | `backend/sql/002…017*.sql` | — |
| Verification | `backend/tests/` (702 passing), `backend/scripts/verify_extraction.py` | six `npm run test:*` scripts, `npm run build`, `npm run lint` |
