-- 019_separate_approval_from_publication.sql
--
-- Approval and publication are two separate gates.
-- This migration redefines admin_review_decide so that approving a source only
-- records the review decision and sets the document to 'approved'. It does NOT:
--   * set documents.published_at,
--   * create or switch a repository version,
--   * clear backend caches, or
--   * make chunks retrievable for the public SAREC gate.
--
-- Publication remains the sole responsibility of public.admin_publish_repository
-- (008_repository_publishing.sql), which already requires status = 'approved'
-- and published_at IS NULL before it stamps published_at and creates a version.
--
-- This function body is the 007/012 decision semantics minus the publication
-- call. It is idempotent: create or replace keeps existing grants.
--
-- Existing data is untouched: redefining a function never updates rows, so any
-- document that is already approved and published keeps its published_at and
-- is not re-versioned. Apply then verify with:
--   select
--     count(*) filter (where status = 'approved' and published_at is not null) as approved_published,
--     count(*) filter (where status = 'approved' and published_at is null) as approved_unpublished
--   from public.documents;
-- Run that query before and after applying; the two counts must be identical.

create or replace function public.admin_review_decide(
  p_document_id uuid,
  p_action text,
  p_admin_id uuid,
  p_admin_name text,
  p_note text,
  p_expected_updated_at timestamptz,
  p_fields jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_doc public.documents%rowtype;
  v_submission_no int;
  v_review_action text;
  v_status text;
begin
  select * into v_doc
  from public.documents
  where id = p_document_id
  for update;

  if v_doc.id is null then
    raise exception 'not_found';
  end if;

  if v_doc.status <> 'pending' then
    raise exception 'not_pending';
  end if;

  if p_expected_updated_at is not null
     and v_doc.updated_at is distinct from p_expected_updated_at then
    raise exception 'stale';
  end if;

  select submission_no into v_submission_no
  from public.document_reviews
  where document_id = p_document_id
    and action = 'submitted'
  order by created_at desc, submission_no desc
  limit 1;

  v_submission_no := coalesce(v_submission_no, 0);

  if p_action = 'approved' then
    v_review_action := 'approved';
    v_status := 'approved';

    if p_fields is not null and jsonb_typeof(p_fields) = 'array' then
      insert into public.document_fields (
        document_id,
        service_id,
        field_key,
        value,
        evidence_chunk_id
      )
      select
        p_document_id,
        nullif(f->>'service_id', '')::uuid,
        f->>'field_key',
        coalesce(f->'value', 'null'::jsonb),
        nullif(f->>'evidence_chunk_id', '')::uuid
      from jsonb_array_elements(p_fields) as f
      where nullif(f->>'field_key', '') is not null
      on conflict (document_id, field_key) do update
        set service_id = excluded.service_id,
            value = excluded.value,
            evidence_chunk_id = excluded.evidence_chunk_id;
    end if;

    -- Approval only. published_at intentionally stays NULL; the document is not
    -- retrievable until admin_publish_repository runs.
    update public.documents
    set status = 'approved',
        wizard_step = 5
    where id = p_document_id;

  elsif p_action = 'changes_requested' then
    v_review_action := 'changes_requested';
    v_status := 'draft';

    update public.documents
    set status = 'draft',
        wizard_step = 3
    where id = p_document_id;

  elsif p_action = 'rejected' then
    v_review_action := 'rejected';
    v_status := 'archived';

    update public.documents
    set status = 'archived'
    where id = p_document_id;

  else
    raise exception 'invalid_action';
  end if;

  insert into public.document_reviews (
    document_id,
    action,
    submission_no,
    actor_id,
    actor_name,
    note,
    fingerprint
  )
  values (
    p_document_id,
    v_review_action,
    v_submission_no,
    p_admin_id,
    p_admin_name,
    p_note,
    null
  );

  -- Shape kept for the existing API client; approval never publishes.
  return jsonb_build_object(
    'status', v_status,
    'submission_no', v_submission_no,
    'published', false,
    'version_label', null,
    'published_at', null,
    'publication', null
  );
end;
$$;

revoke all on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  from public, anon, authenticated;

notify pgrst, 'reload schema';
