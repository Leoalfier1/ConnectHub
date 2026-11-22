# ConnectHub

## Database setup

Run `backend/sql/002_answer_content.sql` through `backend/sql/009_voice_events.sql` in order in the Supabase SQL Editor. Migration 004 allows `query_logs.decision = 'unsupported'`; migration 005 creates the admin tables, policies, and RPC functions used by the admin dashboard and documents screens; migration 006 adds wizard draft columns, extraction storage, and the active-file duplicate index for source registration; migration 007 adds `documents.published_at`, indexing runs, review decisions, chunk metadata, the published-only `match_chunks`, and the trigger that clears `published_at` whenever a document leaves `approved`; migration 008 adds repository versions, version items, demo passage counts, and the atomic `admin_publish_repository` function; migration 009 adds privacy-preserving `voice_events` with no transcript or user identifier columns.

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
- `EMBEDDING_BACKEND`: `sentence-transformers` by default; `stub` is allowed only in development/test and is never suitable for real retrieval.
- `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_DEVICE`: embedding settings, defaults `BAAI/bge-m3`, `1024`, `8`, and `cpu`.
- `MAX_PASSAGES`, `PASSAGE_TARGET_CHARS`, `PASSAGE_MAX_CHARS`: passage limits, defaults `400`, `900`, and `1400`.
- `INDEX_STALE_SECONDS`: reaps abandoned index runs after this many seconds, default `90`.
- `ALLOW_SELF_APPROVAL`: allow an author to approve their own submission, default `true`; set `false` to require a second administrator.
- `CITY_LOCATION`: office location used in service fields, default `Dapitan City`.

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

The file is written to `backend/sample_files/Business_Permit_Guide_v2.pdf`. Clean up abandoned wizard drafts (dry run by default):

```powershell
venv\Scripts\python.exe -m scripts.cleanup_source_drafts --days 14
venv\Scripts\python.exe -m scripts.cleanup_source_drafts --days 14 --apply
```

Webpage registration allows HTTPS only on allowlisted government domains, rejects credentials and private DNS targets, follows at most three redirects with revalidation, and never fetches PDF URLs. Uploaded files and extracted text are treated as untrusted and rendered as text only.

## Indexing, review, and publication

Indexing cleans the extracted text, builds deduplicated passages with sections and page numbers, and stores embeddings with the configured model. Each run records its phase, progress, heartbeat, model/dimension, and fingerprint. A run left running past `INDEX_STALE_SECONDS` is reaped as `index_stale`. Submission is blocked when checks fail or the index belongs to older document content. A development-stub index is allowed but shown as a warning and is not suitable for real retrieval.

Reviewers see the readiness checks, source pages, searchable passages, and editable service fields. Decisions are `approved`, `changes_requested`, or `rejected`; changes and rejections require a note, and approval is blocked while any check is an error. Approval only changes the document status; it does not publish. Public reads and `match_chunks` require `status = 'approved'`, `published_at IS NOT NULL`, and non-expired validity.

Publication is performed only from the admin Knowledge Base screen. The screen recomputes the pending plan, blocks documents that are expired, unembedded, stale, or indexed with development stubs outside development, and asks for confirmation before a single atomic publish. `POST /api/admin/repository/publish` returns `409 plan_changed` if the list changed since the screen loaded. It accepts a UUID `client_request_id`; a retry with the same id returns the original version with `already_applied = true`.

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

Answers use only approved, published, non-expired Supabase field values. If any required field is unsupported, the result is `insufficient` and includes `reason_code`, `requested_topics`, localized `limitation.texts`, a `referral`, and `generated_at`; it never includes partial answer values. The public limitation notice renders those fields without a new API request when the UI language changes. The pipeline has TODOs marking the future LLM/SAREC replacement points.

The frontend routes are `/checking/{jobId}`, `/answer/{jobId}`, `/unsupported`, and `/offline`. `/answer` without an id redirects to `/`. `/unsupported` renders from navigation state or a short-lived `sessionStorage` fallback; a direct visit without state redirects to `/`. Its `Try` button prefills and focuses the suggested question on Home. Development builds also expose `/dev/checking-preview?step=3&progress=60&q=...` to inspect the checking UI and `/dev/dialog-preview?dialog=source|voice&state=...` to inspect source preview and voice dialog states without making API calls; both are absent from production builds.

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
| `GET` | `/api/admin/sources/{draft_id}/extraction` | Return extracted text blocks and warnings. |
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

cd ..\frontend
npm run build
npm run lint
npm run test:source-preview
```

`backend/pytest.ini` limits collection to `backend/tests` so the exploratory `backend/test_ai.py` script is not run as part of the suite. The suite includes admin authentication, dashboard, documents, source registration, indexing/review modules and API routes, repository planning/formatting/API, voice events, integrity, and public regression tests.
