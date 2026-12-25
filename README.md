# ConnectHub

## Database setup

Run `backend/sql/002_answer_content.sql` through `backend/sql/020_chunk_provenance_guards.sql` in filename order in the Supabase SQL Editor, including both `013`, `016`, and `017` scripts. Migration 004 allows `query_logs.decision = 'unsupported'`; migration 005 creates the admin tables, policies, and RPC functions used by the admin dashboard and documents screens; migration 006 adds wizard draft columns, extraction storage, and the active-file duplicate index for source registration; migration 007 adds `documents.published_at`, indexing runs, review decisions, chunk metadata, the published-only `match_chunks`, and the trigger that clears `published_at` whenever a document leaves `approved`; migration 008 adds repository versions, version items, demo passage counts, and the atomic `admin_publish_repository` function; migration 009 adds privacy-preserving `voice_events` with no transcript or user identifier columns; migration 010 adds the service-filtered, published-only `match_field_chunks` vector RPC and the `query_logs.trace`/`sarec_mode` columns; migration 011 marks legacy chunks for reindexing; migration 012 previously published a reviewed source when it was approved and is superseded by 019; migration 013 adds follow-up columns and tightens chunk replacement; migration 014 adds multiformat source columns and page storage; migration 015 adds extraction quality, revision, and confirmation fields and RPCs; migration 016 adds `documents.page_paths`; migration 017 installs the optimistic extraction revision guard required by extraction edits; migration 018 restores `document_extractions.status` on databases created before migration 014, backfills existing rows, and reloads the PostgREST schema cache; migration 019 makes approval a review-only decision and leaves publication to the separate Knowledge Base step; migration 020 guards chunk replacement against stale or mixed extraction provenance.

Seed the demo services, approved document, chunks, and field values:

```powershell
cd backend
venv\Scripts\python.exe -m scripts.seed_sample_data
```

To also seed the limitation-notice demo services:

```powershell
venv\Scripts\python.exe -m scripts.seed_sample_data --with-limitation-demos
```

The seed script is idempotent and can be run again without creating duplicate rows. The referral directory and contact URLs are sample placeholders; replace them with verified city links.

## Administrator setup

After migration 005, create an administrator. The script prompts for the password interactively:

```powershell
cd backend
venv\Scripts\python.exe -m scripts.create_admin --email admin@example.com --name "Full Name"
```

Add these values to `backend/.env` (copy `backend/.env.example` first):

- `SUPABASE_ANON_KEY`: the Supabase anon/public key used only for the separate admin login client.
- `ADMIN_SESSION_SECRET`: a long random value, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `ADMIN_SESSION_HOURS`: session lifetime in hours, default `8`.
- `COOKIE_SECURE`: `false` for localhost HTTP, `true` only for HTTPS.
- `APP_TIMEZONE`: display/reporting timezone, default `Asia/Manila`.
- `ALLOWED_SOURCE_DOMAINS`: comma-separated public URL allowlist, default `gov.ph`.
- `MAX_UPLOAD_MB`: PDF upload limit, default `20`.
- `MAX_PDF_PAGES`: page limit for PDF extraction, default `200`.
- `STORAGE_BUCKET`: private Supabase Storage bucket for originals, default `documents`.
- `URL_FETCH_TIMEOUT_SECONDS`: webpage fetch timeout, default `10`.
- `MAX_HTML_MB`: fetched webpage size limit, default `5`.
- `MAX_FILES_PER_UPLOAD`: file count per upload, default `20`.
- `MAX_IMAGE_PIXELS`, `MAX_DECOMPRESSED_MB`, `MAX_ZIP_RATIO`, `MAX_ZIP_ENTRIES`: decompression and image safety limits, defaults `50000000`, `100`, `100`, and `2000`.
- `OCR_ENABLED`: enables scanned PDF/image OCR, default `true`; set `false` to keep extraction text-only.
- `OCR_ENGINE`: OCR engine, default `tesseract`.
- `TESSERACT_CMD`: explicit Tesseract executable path; empty uses PATH or the standard Windows install location.
- `OCR_LANGS`: installed Tesseract language packs, default `eng+fil+ceb`; only installed packs are used.
- `OCR_MAX_PAGES`, `OCR_MIN_CONFIDENCE`, `OCR_TIMEOUT_SECONDS`: OCR page limit, confidence gate, and per-call timeout, defaults `50`, `70`, and `120`.
- `LIBREOFFICE_CMD`: explicit LibreOffice executable path for legacy Office formats; empty uses PATH or the standard Windows install location.
- `EMBEDDING_BACKEND`: `sentence-transformers` by default; `stub` is allowed only in development/test and is never suitable for real retrieval.
- `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_DEVICE`: embedding settings, defaults `BAAI/bge-m3`, `1024`, `8`, and `cpu`.
- `MAX_PASSAGES`, `PASSAGE_TARGET_CHARS`, `PASSAGE_MAX_CHARS`: passage limits, defaults `400`, `900`, and `1400`.
- `INDEX_STALE_SECONDS`: reaps abandoned index runs after this many seconds, default `90`.
- `SAREC_WARMUP`: load the query embedding model in a background thread at startup, default `true`; set `false` to keep it lazily loaded.
- `SAREC_BLEND`: `on` by default; adds the resident question to each field query. All blend queries for a question are encoded in one batched call. Set `off` to retrieve with field queries only.
- `SAREC_TAU_REQUIREMENTS`, `SAREC_TAU_OFFICE`, `SAREC_TAU_FEES`, `SAREC_TAU_PROCESSING_TIME`, `SAREC_TAU_CONDITIONS`: per-field passage similarity thresholds, defaults `0.62`, `0.60`, `0.70`, `0.66`, and `0.58`.
- `SAREC_COVERAGE`: minimum normalized candidate-token coverage for corroboration, default `0.75`.
- `SAREC_MAX_ROUNDS`: maximum follow-up synonym retrieval rounds for unresolved fields, default `2`.
- `SAREC_TOPK_ROUND2`: passage limit for follow-up retrieval, default `15`.
- `SAREC_MODE`: `full` by default; `no_selective` skips follow-up retrieval; `no_assessment` skips evidence checks and is forced back to `full` outside development/evaluation.
- `GEMINI_API_KEY`: secret key for SAREC service mapping; leave empty to use fallbacks only. Never commit it.
- `GEMINI_MODEL`: exact Gemini model name to use. No default is assumed; leave empty to disable the LLM path.
- `GEMINI_TIMEOUT_SECONDS`: mapping request timeout, default `8`.
- `ALLOW_SELF_APPROVAL`: allow an author to approve their own submission, default `true`; set `false` to require a second administrator.
- `CITY_LOCATION`: office location used in service fields, default `Dapitan City`.
- `LANGUAGE_DETECTOR`: `fasttext` by default; `heuristic` keeps detection fully offline using marker words.
- `LANGUAGE_MODEL_FILE`, `LANGUAGE_MODEL_URL`, `LANGUAGE_MODEL_AUTO_DOWNLOAD`, `LANGUAGE_MODEL_TIMEOUT`: compressed model location (default `backend/models/lid.176.ftz`), HTTPS download URL, first-use download flag (default `true`), and timeout in seconds (default `30`).
- `LANGUAGE_MIN_CONFIDENCE`, `LANGUAGE_SHORT_WORDS`, `LANGUAGE_CEB_FIL_MARGIN`, `LANGUAGE_MARKER_BONUS`, `LANGUAGE_STRONG_MARKERS`: detection thresholds with defaults `0.65`, `3`, `0.20`, `0.15`, and `2`.

The browser never receives Supabase keys or service-role tokens. Admin sign-in exchanges the email/password with a short-lived Supabase client, then sets an HttpOnly JWT cookie named `connecthub_admin` scoped to `/api/admin` with `SameSite=Lax`. Every admin response uses `Cache-Control: no-store`. Admin mutations require the `X-Requested-With: ConnectHub-Admin` header and an allowed Origin.

Optional demo data for the dashboard/documents screens can be added and removed idempotently:

```powershell
cd backend
venv\Scripts\python.exe -m scripts.seed_admin_demo
venv\Scripts\python.exe -m scripts.seed_admin_demo --remove
```

The admin demo seed marks its generated sample services and documents so public question answering still excludes sample and non-approved documents.

## Source registration

The admin Upload source wizard has five steps: upload or register a source, review extracted text, confirm suggested metadata, index the source, then submit it for review. Indexing is synchronous from the UI's perspective: the backend runs it in a background thread while the screen polls progress and offers cancellation. Any PDF containing the phrase `Prototype sample` is marked as a sample and must be replaced with a verified source before publication.

Generate a four-page sample PDF with readable text and a verified peso sign:

```powershell
cd backend
venv\Scripts\python.exe -m scripts.create_sample_pdf
```

The file is written to `backend/sample_files/Business_Permit_Guide_v2.pdf`. Three additional prototype guides for PWD ID renewal, barangay clearance and sanitary permit are generated with:

```powershell
venv\Scripts\python.exe -m scripts.create_sample_pdfs
```

They are written to `backend/sample_files/` with `Prototype sample · fictional values, not an official document` as the first line of every page; the barangay guide intentionally omits processing time. Clean up abandoned wizard drafts (dry run by default):

```powershell
venv\Scripts\python.exe -m scripts.cleanup_source_drafts --days 14
venv\Scripts\python.exe -m scripts.cleanup_source_drafts --days 14 --apply
```

Webpage registration allows HTTPS only on allowlisted government domains, rejects credentials and private DNS targets, follows at most three redirects with revalidation, and never fetches PDF URLs. Uploaded files and extracted text are treated as untrusted and rendered as text only.

## Indexing, review, and publication

Indexing cleans the extracted text, builds deduplicated passages with sections and page numbers, and stores embeddings with the configured model. Each run records its phase, progress, heartbeat, model/dimension, and fingerprint. A run left running past `INDEX_STALE_SECONDS` is reaped as `index_stale`. Submission is blocked when checks fail or the index belongs to older document content. A development-stub index is allowed but shown as a warning and is not suitable for real retrieval.

Reviewers see the readiness checks, source pages, searchable passages, and editable service fields. Decisions are `approved`, `changes_requested`, or `rejected`; changes and rejections require a note, and approval is blocked while any check is an error. Approval only changes the document status; it does not publish. Public reads and `match_chunks` require `status = 'approved'`, `published_at IS NOT NULL`, and non-expired validity.

Migration 010 adds `match_field_chunks`, a service-filtered vector RPC over published, non-expired chunks, and the `query_logs.trace`/`sarec_mode` columns. `trace` is reserved for SAREC decision metadata and must never contain the question text; a database constraint rejects obvious question keys.

`scripts.embed_missing` reports chunks with no vector on approved and published documents, grouped by document. It is a dry run by default; `--apply` embeds with the real model in batches and refuses stub embeddings.

Publication is performed only from the admin Knowledge Base screen.
 The screen recomputes the pending plan, blocks documents that are expired, unembedded, stale, or indexed with development stubs outside development, and asks for confirmation before a single atomic publish. `POST /api/admin/repository/publish` returns `409 plan_changed` if the list changed since the screen loaded. It accepts a UUID `client_request_id`; a retry with the same id returns the original version with `already_applied = true`.

The publish function creates the next `vX.Y` version, records added and retired passages, and switches the live version in one transaction. It writes `repository_published`, `document_published`, and `document_retired` audit rows, then clears backend caches. `scripts/publish_document.py` is deprecated and no longer changes data.

## Start the backend

From the repository root:

```powershell
cd backend
venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The backend expects `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` in `backend/.env`.

Set `STEP_MIN_MS` to change the minimum duration of each checking step (default `800`). For local development only, set `APP_ENV=development` to enable the optional step hold; leave it unset or use `production` in deployed environments. `STEP_HOLD` uses `step:seconds` (for example `3:20`) to hold step 3 for 20 seconds so the cancellation flow can be tested. See `backend/.env.example`.

## Start the frontend

In a second terminal, from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173 for the public app and http://127.0.0.1:5173/admin/login for admin screens while the backend is at http://127.0.0.1:8000. The dev server binds to 127.0.0.1 so the HttpOnly admin cookie is not treated as cross-site; opening the frontend on `localhost` while the API is on `127.0.0.1` makes the browser drop the `SameSite=Lax` cookie and causes `401 not_authenticated` after login.

To override the API base URL, copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_URL`.

## Question flow

The public flow uses a short-lived in-memory job so the checking screen can show progress:

- `POST /api/ask` returns `202` with `{ "job_id": "...", "status": "running" }`, or `200` with an unsupported response.
- Unsupported questions use a deterministic, keyword/pattern-based scope check. They return `{ "status": "unsupported", "reason_code": "medical|legal|personal|off_topic|manipulation", "question": "...", "detected_language": "ceb|fil|en", "suggested_question_key": "business_permit_requirements" }`. The same UI message is shown for every reason code. Replace the heuristic with the LLM/SAREC classifier when the mapping is available.
- Unsupported requests are logged with `question = NULL`, `decision = 'unsupported'`, the detected language, reason code, and response time. Logging is best-effort and never changes the response.
- Empty, whitespace-only, and letter-less questions return structured `422` errors, for example `{ "detail": { "code": "empty_question", "message": "Please enter a question." } }`. Other codes are `question_too_long` and `invalid_request`.
- `GET /api/ask/{job_id}/status` returns `{ job_id, status, question, ui_language, detected_language, current_step, steps, progress, error }`.
- `GET /api/ask/{job_id}/result` returns `200` with either a `sufficient` answer or an `insufficient` result; it returns `409` while the job is not complete.
- `POST /api/ask/{job_id}/cancel` marks the job cancelled and is idempotent.
- `GET /api/sources/{document_id}/preview?lang=en|fil|ceb` returns `{ id, title, is_sample, language, language_fallback, office, service_title, requirements, fees, processing_time, conditions, issue_date, valid_until }` for an approved, published, current source, or `404` with `{ "detail": { "code": "source_not_found", "message": "This source is not available." } }` when it is missing or not publicly available.
- `POST /api/voice-events` records `{ event_type, language, error_code?, duration_ms?, answer_request_id? }` and returns `{ "status": "ok" }`. Event types are `started`, `offline`, `timeout`, `error`, `submitted`, and `cancelled`; no transcript or question text is accepted or stored.
- `GET|HEAD /api/ping` returns `{ "status": "ok", "server_time": "..." }` with `Cache-Control: no-store`; connection checks use a separate rate limit from questions.
- `POST /api/ask` checks, in order: validation, privacy, rate limit, idempotency lookup, scope. It accepts an optional UUID `client_request_id`; repeating the same key returns the identical accepted or unsupported response without another query log or pipeline run. Privacy-rejected questions are never looked up in the idempotency store. Repeats still count toward the rate limit.
- Unknown or expired jobs return `404`.
- Jobs and idempotency entries expire after 30 minutes.

Answers use only approved, published, non-expired Supabase field values. If any required field is unsupported, the result is `insufficient` and includes `reason_code`, `requested_topics`, localized `limitation.texts`, a `referral`, and `generated_at`; it never includes partial answer values. Document gate reason codes distinguish `no_approved_documents` (none attached), `not_approved` (draft/pending/archived only), `not_published` (approved but unpublished), and `expired_source` (approved and published but past validity). The public limitation notice renders those fields without a new API request when the UI language changes. The pipeline has TODOs marking the future LLM/SAREC replacement points.

Step 2 now maps the question to a service through `app/sarec/mapping.py`. With Gemini configured, invalid JSON, invalid service ids, timeouts, HTTP 429, and unknown fields are discarded and fall back to keyword matching, then cached embeddings, then no match. `checking_summary.mapping` records `method`, `confidence`, `alternatives`, and `requested_fields`; it never contains the raw question. Privacy and scope checks still run before the job is created.

### Language detection

Question language is detected with fastText `lid.176.ftz` through the Windows-friendly `fasttext-predict` package (prediction-only, prebuilt `cp312` wheels, no NumPy dependency). Lingua-py was not used because its supported-language list contains Tagalog but not Cebuano, while fastText lid.176 covers both `ceb` and `tl`. `fasttext-wheel` was also tested but its 0.9.2 binding calls `numpy.array(..., copy=False)`, which fails with the project's pinned NumPy 2.x. The model is loaded once lazily; if it is missing, it is downloaded on first use into `backend/models/`, which is gitignored. The model is distributed under CC BY-SA 3.0. If the package, download, or model file is unavailable, detection silently falls back to marker words and the UI language, so no request fails.

The pure decision logic lives in `app/services/language.py` behind a `LanguageModel` interface; tests inject a fake model instead of downloading anything. `detect_language(text, ui_language)` returns `{ language, confidence, method }`, where `method` is `fasttext`, `fasttext+markers`, `markers`, `ui_language`, or `heuristic`. Short inputs (fewer than `LANGUAGE_SHORT_WORDS` words) and low-confidence predictions are resolved from marker words, then the UI language. Because Cebuano and Filipino are easily confused, a small fastText score gap is resolved by distinct marker counts, with an exact tie going to the UI language. Unsupported model labels such as `es` or `id` use the same marker resolution. `understand_question` stores the full detection object, and it is exposed as `checking_summary.detection` on both result shapes; no detected text or model output is used as the user-facing answer.

The labelled dev set is `backend/eval/dev_questions.csv` (`id, question, language`). It is a small illustrative set and should be expanded with reviewed city-hall questions before treating the numbers as a quality gate. With the model available (or with `LANGUAGE_DETECTOR=heuristic` to check the fallback):

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
venv\Scripts\python.exe eval\langid_check.py
```

It prints per-language accuracy and a `ceb`/`fil`/`en` confusion matrix.

### Service & requirement mapping

`app/sarec/mapping.py` keeps SAREC step 1 pure and unit-testable behind `MappingLLM` and `MappingEmbedder` interfaces. The Gemini prompt treats the question as untrusted data and sends only service ids, English names, English descriptions, and keywords. Model output is accepted only when it is JSON with a listed service id or `null`, numeric confidence from 0 to 1, known field keys, and a boolean ambiguity flag; free text and extra keys are discarded and never appear in an answer. Results are cached for 10 minutes by normalized question and language, and a client-side limiter allows 6 calls per minute with a 60-second cooldown after HTTP 429.

The keyword fallback preserves `exclude_keywords`, so a renewal question does not select a new-permit service. The embedding fallback reuses the query embedder from the retrieval foundation and caches service vectors. Tests inject fakes, so no network or model download is needed. `eval/dev_questions.csv` includes an optional `expected_service` column for mapping evaluation:

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
venv\Scripts\python.exe eval\mapping_check.py
```

Seed the services first; set `GEMINI_API_KEY` and `GEMINI_MODEL` to exercise the LLM path, or leave them empty to measure the fallbacks.

### Field retrieval and evidence criteria

The required fields come from `service.required_fields`, falling back to `requirements`, `office`, `fees`, `processing_time`, and `conditions`. For each field, `check_evidence` uses the English value from the current approved document's `document_fields` row as the candidate. The current document is the approved document with the latest `published_at` or `effective_date`. The user-facing answer still uses the requested language when the result is sufficient.

`app/sarec/retrieval.py` embeds the English field query plus the original question as a second query, searches service-filtered published chunks, and merges duplicate passages by best similarity. `app/sarec/assessment.py` is pure. A field is supported only when **all** of these pass on the highest-similarity passage:

- `similarity_ok`: passage similarity is at least the field threshold.
- `type_ok`: passage text passes the field validator (requirement list/connectors, office noun, PHP/peso amount or free, durations, or non-empty conditions).
- `corroborated`: a candidate exists, normalized candidate-token coverage is at least `SAREC_COVERAGE`, and every number/currency amount in the candidate appears in the passage.
- `validity_ok`: the passage document has `status = 'approved'`, a non-empty `published_at`, and no `validity_until` earlier than today.

The documented calibration defaults are `SAREC_TAU_REQUIREMENTS=0.62`, `SAREC_TAU_OFFICE=0.60`, `SAREC_TAU_FEES=0.70`, `SAREC_TAU_PROCESSING_TIME=0.66`, `SAREC_TAU_CONDITIONS=0.58`, and `SAREC_COVERAGE=0.75`. `app/sarec/selective.py` retries only unresolved fields with unused English synonyms, `SAREC_TOPK_ROUND2=15`, and at most `SAREC_MAX_ROUNDS=2` rounds. `app/sarec/decision.py` is pure and returns insufficient with `no_service_match`, `no_approved_documents`, `not_approved`, `not_published`, `expired_source`, or `missing_fields`; otherwise it returns sufficient. `SAREC_MODE` supports `full`, `no_selective`, and development/evaluation-only `no_assessment`. In production an invalid or disabled mode falls back to `full`; `no_assessment` skips evidence checks and relies only on candidate presence while still enforcing the public gate. Insufficient results never include passage text or partial supported values.

`eval/run_pipeline.py` runs questions in-process through language detection, scope, mapping, retrieval, assessment, selective retrieval, decision, and answer preparation. It writes timestamped CSVs under `eval/results/` with per-field similarity/status, rounds, timings, the effective settings, seed, and git commit, then prints answer/abstain confusion, mapping/language accuracy, and median/p95 latency. `eval/calibrate.py` sweeps one-factor-at-a-time threshold grids on `eval/dev_questions.csv` only and refuses `eval/test_questions.csv`.

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
venv\Scripts\python.exe eval\run_pipeline.py --file eval\dev_questions.csv --mode full
venv\Scripts\python.exe eval\calibrate.py --file eval\dev_questions.csv
```

`eval/retrieval_check.py` still prints per-field similarity, coverage, status, and reason for quick calibration inspection. Completed queries log the effective `sarec_mode` and a `query_logs.trace` containing the decision, mapping method, field statuses/reasons/checks, follow-up rounds, and timings. The trace never includes the question, passage text, or answer text. HowCheckedPanel renders those real trace values, including checks, rounds, queries, and timings, while safely ignoring older cached summaries that lack the new fields.

The frontend routes are `/checking/{jobId}`, `/answer/{jobId}`, `/unsupported`, and `/offline`.
 `/answer` without an id redirects to `/`. `/unsupported` renders from navigation state or a short-lived `sessionStorage` fallback; a direct visit without state redirects to `/`. Its `Try` button prefills and focuses the suggested question on Home. Development builds also expose `/dev/checking-preview?step=3&progress=60&q=...` to inspect the checking UI and `/dev/dialog-preview?dialog=source|voice&state=...` to inspect source preview and voice dialog states without making API calls; both are absent from production builds.

## Admin API and screens

The admin frontend routes are `/admin/login`, `/admin`, `/admin/documents`, `/admin/review`, `/admin/review/{documentId}`, `/admin/knowledge-base`, the source wizard at `/admin/upload`, `/admin/upload/{draftId}`, and `/admin/upload/{draftId}/{source|extraction|metadata|indexing|submit}`. Unknown `/admin/*` paths show an admin 404. Every protected screen sets its own document title; the login screen is standalone and does not render the admin shell.

Backend endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/admin/auth/login` | Verify Supabase credentials and set the admin cookie. |
| `POST` | `/api/admin/auth/logout` | Clear the cookie and denylist the session `jti`. |
| `GET` | `/api/admin/me` | Return the current administrator profile. |
| `GET` | `/api/admin/dashboard` | Return counts, evidence coverage, and recent activity. |
| `GET` | `/api/admin/documents` | Search/filter documents with status, service, office, source type, date, sample flag, and pagination. |
| `GET` | `/api/admin/documents/lookups` | Return services/offices for filters and edit dialogs. |
| `GET` | `/api/admin/documents/{document_id}` | Return document detail, passages, and change history. |
| `PATCH` | `/api/admin/documents/{document_id}` | Edit document fields with optimistic concurrency. |
| `POST` | `/api/admin/documents/{document_id}/archive` | Archive a non-archived document. |
| `POST` | `/api/admin/documents/{document_id}/restore` | Restore an archived document to draft. |
| `GET` | `/api/admin/documents/{document_id}/index` | Return the latest index state and progress. |
| `POST` | `/api/admin/documents/{document_id}/index` | Start or restart indexing in a background thread. |
| `POST` | `/api/admin/documents/{document_id}/index/cancel` | Request cancellation of a running index. |
| `GET` | `/api/admin/documents/{document_id}/submission` | Return readiness checks and the submission summary. |
| `POST` | `/api/admin/documents/{document_id}/submit` | Submit a draft for review with an optional note. |
| `GET` | `/api/admin/review/queue` | List pending submissions with search and pagination. |
| `GET` | `/api/admin/review/{document_id}` | Return checks, fields, citations, submission details, and history. |
| `GET` | `/api/admin/review/{document_id}/passages` | Search indexed passages for the submission. |
| `GET` | `/api/admin/review/{document_id}/page/{page_number}` | Render a private source page as a no-store PNG. |
| `POST` | `/api/admin/review/{document_id}/decide` | Record an approval, change request, or rejection with field edits. |
| `GET` | `/api/admin/repository` | Return the live version, integrity checks, drift, publication plan, history, and demo flag. |
| `GET` | `/api/admin/repository/history` | Page through repository versions. |
| `GET` | `/api/admin/repository/versions/{version_id}` | Return one version with its added and retired sources. |
| `POST` | `/api/admin/repository/publish` | Confirm a plan and atomically publish approved updates. |
| `GET` | `/api/admin/sources/lookups` | Return lookup values for source metadata. |
| `POST` | `/api/admin/sources/upload` | Upload a PDF, validate it, and create or reuse a wizard draft. |
| `POST` | `/api/admin/sources/validate-url` | Validate an allowlisted webpage URL without creating a draft. |
| `POST` | `/api/admin/sources/register-url` | Register an allowlisted webpage URL and store extracted text. |
| `GET` | `/api/admin/sources/{draft_id}` | Return a source wizard draft. |
| `DELETE` | `/api/admin/sources/{draft_id}` | Discard a source wizard draft and its extraction. |
| `GET` | `/api/admin/sources/{draft_id}/extraction` | Return extracted text blocks, quality, revision state, and warnings; accepts `page` and `per_page`. |
| `GET` | `/api/admin/sources/{draft_id}/extraction/blocks/{block_id}/source` | Render a block's source fragment as a no-store PNG. |
| `PATCH` | `/api/admin/sources/{draft_id}/extraction/blocks` | Apply revision-guarded text, table, list, and structural edits. |
| `GET` | `/api/admin/sources/{draft_id}/extraction/revisions` | List extraction edit history. |
| `POST` | `/api/admin/sources/{draft_id}/extraction/revert` | Restore an earlier extraction revision. |
| `POST` | `/api/admin/sources/{draft_id}/extraction/confirm` | Confirm extraction quality with explicit issue acknowledgements. |
| `POST` | `/api/admin/sources/{draft_id}/ocr-verify` | Confirm OCR extraction and preserve the OCR verification response shape. |
| `GET` | `/api/admin/sources/{draft_id}/original` | Redirect to a short-lived signed URL for the original file. |
| `POST` | `/api/admin/sources/{draft_id}/advance` | Advance a confirmed wizard draft to the next step. |
| `GET` | `/api/admin/sources/{draft_id}/metadata` | Return metadata suggestions and the current draft form. |
| `PATCH` | `/api/admin/sources/{draft_id}/metadata` | Save partial or confirmed metadata with optimistic concurrency. |

Login failures return the same `invalid_credentials` response for unknown emails, wrong passwords, and inactive/non-admin users. Unauthenticated admin requests return `not_authenticated`. Invalid query strings and edit payloads return `invalid_query`; stale edits return `409`. Editing an approved document returns it to `pending` with `returned_to_review` and excludes it from public answers until it is approved and published again. Login is limited to 10 requests/minute per IP and five failed attempts per email within 15 minutes. Source upload is limited to 30 requests/hour and URL validation/registration to 30 requests/10 minutes. Index starts are limited to 20/hour, page renders to 240/hour, review decisions to 60/hour, repository reads to 240/hour, and publication to 10/hour per administrator; exceeded limits return `rate_limited`. Errors use a structured `detail` object with `code`, `message`, and optional `fields` instead of exposing server paths, keys, or stack traces.

## No internet screen

The public `/offline` screen shows a saved question and never shows an answer. It distinguishes browser offline (`Connection unavailable`) from a browser that is online but cannot reach ConnectHub (`Service unavailable`). While offline, pressing `Try again` reports the connection status inline and returns focus to the button. Once a server check succeeds, retry resumes an existing running/completed job, returns to a cached answer, or recreates a question with the original client request id.

Production builds register `sw.js` to cache the app shell; API responses are never cached. To test it locally, run `npm run build`, serve `frontend/dist` over HTTP on a secure/localhost origin, load the app once while online, then stop the backend or use DevTools Network > Offline and reload.

## Test the endpoints

With the backend running:

```powershell
$body = @{ question = 'Unsa ang requirements sa business permit?'; ui_language = 'ceb' } | ConvertTo-Json
$response = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/ask' -ContentType 'application/json' -Body $body
$jobId = $response.job_id

Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/ask/$jobId/status"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/ask/$jobId/result"
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/ask/$jobId/cancel"

$voiceEvent = @{ event_type = 'started'; language = 'ceb'; duration_ms = 1200 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/voice-events' -ContentType 'application/json' -Body $voiceEvent
```

Source preview uses an approved, published source id:

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/sources/{document_id}/preview?lang=en'
```

Sample questions and expected outcomes:

| Question | Expected |
| --- | --- |
| `Unsa ang requirements sa business permit?` | `sufficient`, Cebuano answer |
| `What are the requirements for a business permit?` | `sufficient`, English answer |
| `Ano ang requirements sa business permit?` | `sufficient`, Filipino answer |
| `Business permit renewal fees` | `insufficient`, no service match |
| `PWD ID renewal fees` | `insufficient`, no approved document |
| `Pila ang bayad sa pag-renew sa PWD ID?` | `insufficient`, Cebuano limitation and PWD referral |
| `Unsa ang mga kinahanglanon sa demo missing?` | `insufficient`, missing field (requires `--with-limitation-demos`) |
| `Unsa ang bayad sa demo expired?` | `insufficient`, expired source (requires `--with-limitation-demos`) |
| `What can I ask?` | `insufficient`, no service match |
| `I have a fever, what medicine should I take?` | `200 unsupported`, `medical` reason, no job |

Privacy-rejected questions return `400` and are not written to `query_logs`. Completed insufficient jobs write `reason_code` and `service_id` to `query_logs`; unsupported jobs write `decision = 'unsupported'`, the reason code, and `question = NULL`. Empty or letter-less questions return structured `422` errors.

## Checks

```powershell
cd backend
venv\Scripts\python.exe -m compileall -q app scripts tests
$env:PYTHONPATH = (Get-Location).Path
venv\Scripts\python.exe -m pytest -q
venv\Scripts\python.exe -m scripts.verify_extraction

cd ..\frontend
npm run build
npm run lint
npm run test:source-preview
```

`backend/pytest.ini` limits collection to `backend/tests` so the exploratory `backend/test_ai.py` script is not run as part of the suite. The suite includes admin authentication, dashboard, documents, source registration, extraction edits/quality, the generated golden corpus, indexing/review modules and API routes, repository planning/formatting/API, voice events, integrity, and public regression tests.

`python -m scripts.verify_extraction` generates its own PDF, DOCX, XLSX, PPTX, and image fixtures, then checks schema v2, deterministic blocks and quality, table continuation, page furniture, value integrity, XML cross-checks, and OCR when Tesseract is available. It prints `OK`, `SKIP`, and `FAIL` lines and exits `1` if any check fails. The extractor version, quality formula, confirmation gates, and integrity rules are specified in `docs/extraction_spec.md`; quality defaults are `QUALITY_MIN_COVERAGE=0.97`, `QUALITY_MIN_OCR_COVERAGE=0.90`, and `QUALITY_MIN_SCORE=85`. Extraction edits advance a revision, record the editor, and invalidate downstream fingerprints; indexing keeps previous embeddings until a new run completes and marks stale reviews for reindexing.
