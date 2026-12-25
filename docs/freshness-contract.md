# Index Freshness Contract

## Purpose

A document's indexed passages are reusable only while the current source inputs
(`extraction`, cleaned text, chunker version, embedding model, and the pinned
passage set) match the inputs that produced the stored index run. ConnectHub
must make that decision in exactly one place so the wizard, submission,
review, repository, and approval paths cannot disagree.

The contract does not weaken, skip, or bypass freshness checks. Every path must
refuse to continue when the index is not fresh and must report the same
`stale_components` reason.

## Single source of truth

`backend/app/admin/review/fingerprint.py`

- `evaluate_index_freshness(document, chunks, extraction=..., index_run=...,
  clean_text_sha256=...)` returns:
  - `fingerprint` — fingerprint from current inputs.
  - `index_fingerprint` — fingerprint stored on the index run.
  - `fresh` / `stale` — whether the stored index may be reused.
  - `stale_components` — exact changed inputs (no document text).
  - `clean_text_stale` — whether the cleaned text changed after indexing.
- `compute_document_fingerprint(...)` resolves inputs in a fixed order:
  - extraction provenance: extraction record → document fields → chunk provenance
  - `clean_text_sha256`: explicit value → document → run
  - `chunker_version`: run → document → `CHUNKER_VERSION` (never chunk metadata)
  - `embedding_model`: run → document
- `indexed_extraction_provenance(chunks)` builds the pinned fingerprint from the
  extraction provenance carried by the indexed passages.

`document_fingerprint_payload` whitelists metadata keys. Status, wizard step,
timestamp, review rows, notes, and actor names never participate. A re-index
that changes none of the inputs therefore produces the same fingerprint, while
an extraction-revision bump, clean-text change, chunker change, model change,
metadata change, or passage change produces a stale result.

## Consumers

All of these call `evaluate_index_freshness` (directly or through
`evaluate_submission`):

- Indexing state: `backend/app/admin/indexing/router.py`
- Submission check: `backend/app/admin/review/checks.py`
- Review detail/queue/decision paths: `backend/app/admin/review/router.py`
- Wizard continuation: `backend/app/admin/sources/router.py`
- Repository/approval plan: `backend/app/admin/repository/service.py`
- Approval blockers: `backend/app/admin/repository/plan.py`

Reason codes are shared:

- `ready` — fresh and continue allowed.
- `extraction_required` / `extraction_not_confirmed` — no confirmed extraction.
- `index_missing` — no completed run.
- `index_running` — a run is in progress.
- `index_stale` — stored fingerprint differs from current inputs.
- `integrity_failed` / `coverage_failed` / `no_passages` — index failed its own
  checks.
- `index_not_fresh` — approval blocker with `stale_components` attached.
- `index_stale` submission code carries the same `stale_components` list.

`stored_fingerprint_format` means the stored fingerprint does not match a
freshly computed fingerprint even though the pinned and expected payloads agree.
It identifies legacy runs that were written with a different fingerprint
scheme; the fix is a normal re-index, not a manual fingerprint edit.

## Concurrency

The database already enforces one running index run per document through the
partial unique index `document_index_runs_one_running` (`backend/sql/007_review_and_indexing.sql`).
`create_index_run` maps a unique violation to `IndexRunConflict`, and the runner
returns the already-running run instead of starting a second one or raising a
generic error. No `023` migration is required for this guarantee.

## Historical root cause

Artifacts `backend/_fp_debug.json`, `backend/_fp_after.json`, and
`backend/_fp_old.json` capture the original mismatch:

- Runner wrote the fingerprint with `chunker_version: "labelled-fact-v6"`.
- Router/review rebuilt it with `"source-aware-labelled-fact-v6"`.
- Stored fingerprint `aa98c378…` did not match the router `abbb37ce…` or runner
  `fae13ef8…`.

The mismatch was a label-resolution bug, not stale source content. The
centralized resolver now uses the run's chunker version for pinned comparisons
and never reads chunk metadata for that decision. Existing documents that still
carry the legacy scheme are detected as `stored_fingerprint_format` and must be
re-indexed normally.

## Live evidence

Read-only checker: `backend/scripts/verify_freshness_contract.py`

```
cd backend
$env:PYTHONPATH = (Get-Location)
..\venv\Scripts\python.exe -m scripts.verify_freshness_contract --json
```

Before/after snapshots are stored in:

- `docs/freshness-evidence-before.json`
- `docs/freshness-evidence-after.json`

In-scope re-index verification (real runner, real database, real `BAAI/bge-m3`):

| Document | Before status | Before fingerprint | After run | After status | After fingerprint |
| --- | --- | --- | --- | --- | --- |
| `Business_Permit_Guide_v2` | draft | `9fdbbc11…` | `fa6c2277-2466-4cc0-b9c4-4db674759658` | draft | `9fdbbc11…` (unchanged) |
| `PWD_ID_Guide_Sample` | pending | `5024fcf9…` | `2ea853fd-8bb6-47ca-9482-8f35b32c7759` | draft | `5024fcf9…` (unchanged) |

Re-indexing reproduced the same fingerprint, proving that the repaired pipeline
reuses unchanged input deterministically. Re-indexing a pending document
necessarily invalidates its submission and returns it to draft, so PWD now
sits at draft and was not re-submitted (submit/approve/publish remain out of
scope).

The checker reports `inconsistent: 0`. Two approved legacy documents,
`Barangay_Clearance_Guide_Sample` and `SANITARY PERMIT APPLICANT GUIDE`, remain
correctly flagged as `stored_fingerprint_format`; they are outside the
authorized re-index set and were not modified.

## Verification

- `backend/tests/test_review_checks.py`
  - extraction revision bump after indexing is stale even with identical text
  - clean-text change after indexing is stale
- `backend/tests/test_indexing_safety.py`
  - concurrent `start_index` returns the existing run
  - `create_index_run` maps unique violation to conflict
- Full backend suite: `711 passed, 26 warnings`.
