-- 021_submission_integrity.sql
-- Fixes index/submit integrity without weakening freshness checks.
-- - Removes documents.updated_at bump from chunk replacement (optimistic lock
--   must protect concurrent metadata edits, not indexing writes).
-- - Binds submit to the actual completed index run + fingerprint atomically.
-- - Allows reindex to invalidate a pending submission (returns to draft) so a
--   submitted snapshot is never silently carried over.
-- Idempotent: safe to re-run.

-- ---------------------------------------------------------------------------
-- 1. Replace chunks without bumping documents.updated_at
--    (content freshness is enforced by index run fingerprint, not updated_at)
-- ---------------------------------------------------------------------------

create or replace function public.admin_replace_chunks_core(
  p_document_id uuid,
  p_chunks jsonb,
  p_expected_status text
)
returns int
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_inserted int := 0;
begin
  select d.status into v_status
  from public.documents d
  where d.id = p_document_id
  for update;

  if v_status is null then
    raise exception 'not_found';
  end if;

  if p_expected_status is not null and v_status <> p_expected_status then
    raise exception 'status_conflict';
  end if;

  if v_status not in ('draft', 'pending', 'approved') then
    raise exception 'not_indexable';
  end if;

  delete from public.chunks where document_id = p_document_id;

  if p_chunks is null or jsonb_typeof(p_chunks) <> 'array' then
    return 0;
  end if;

  insert into public.chunks (
    document_id,
    content,
    section,
    page_number,
    position,
    metadata,
    char_count,
    content_sha256,
    embedding,
    char_start,
    char_end,
    token_count,
    chunker_version,
    extraction_revision,
    source_block_ids
  )
  select
    p_document_id,
    c->>'content',
    c->>'section',
    coalesce((c->>'page_number')::int, 1),
    coalesce((c->>'position')::int, 0),
    coalesce(c->'metadata', '{}'::jsonb),
    coalesce((c->>'char_count')::int, char_length(c->>'content')),
    c->>'content_sha256',
    case
      when c ? 'embedding' and jsonb_typeof(c->'embedding') = 'array'
        then (c->'embedding')::text::vector
      else null
    end,
    nullif(c->>'char_start', '')::int,
    nullif(c->>'char_end', '')::int,
    nullif(c->>'token_count', '')::int,
    c->>'chunker_version',
    nullif(c->>'extraction_revision', '')::int,
    case
      when c ? 'source_block_ids' and jsonb_typeof(c->'source_block_ids') = 'array'
        then coalesce(
          array(
            select value::uuid
            from jsonb_array_elements_text(c->'source_block_ids') as value
            where value ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
          ),
          '{}'::uuid[]
        )
      else '{}'::uuid[]
    end
  from jsonb_array_elements(p_chunks) as c;

  get diagnostics v_inserted = row_count;

  -- Intentionally no documents.updated_at bump here.
  -- Metadata edits bump updated_at (optimistic lock). Indexing freshness is
  -- enforced by the index run fingerprint / submission snapshot.

  return v_inserted;
end;
$$;

-- Keep draft-only wrapper for compatibility.
create or replace function public.admin_replace_chunks(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  return public.admin_replace_chunks_core(p_document_id, p_chunks, 'draft');
end;
$$;

-- ---------------------------------------------------------------------------
-- 2. Submit binds to the completed index run + fingerprint atomically
-- ---------------------------------------------------------------------------

create or replace function public.admin_submit_for_review(
  p_document_id uuid,
  p_admin_id uuid,
  p_admin_name text,
  p_note text,
  p_fingerprint text,
  p_expected_updated_at timestamptz,
  p_index_run_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_doc public.documents%rowtype;
  v_run public.document_index_runs%rowtype;
  v_submission_no int;
  v_created_at timestamptz;
begin
  select * into v_doc
  from public.documents
  where id = p_document_id
  for update;

  if v_doc.id is null then
    raise exception 'not_found';
  end if;

  if v_doc.status <> 'draft' then
    raise exception 'not_a_draft';
  end if;

  if p_expected_updated_at is not null
     and v_doc.updated_at is distinct from p_expected_updated_at then
    raise exception 'stale';
  end if;

  if p_index_run_id is null then
    raise exception 'index_required';
  end if;

  select * into v_run
  from public.document_index_runs
  where id = p_index_run_id
  for update;

  if v_run.id is null or v_run.document_id is distinct from p_document_id then
    raise exception 'index_required';
  end if;

  if v_run.status <> 'completed' then
    raise exception 'index_incomplete';
  end if;

  if coalesce(v_run.fingerprint, '') = '' or coalesce(p_fingerprint, '') = '' then
    raise exception 'index_stale';
  end if;

  if v_run.fingerprint is distinct from p_fingerprint then
    raise exception 'index_stale';
  end if;

  select coalesce(count(*), 0) + 1 into v_submission_no
  from public.document_reviews
  where document_id = p_document_id
    and action = 'submitted';

  update public.documents
  set status = 'pending',
      wizard_step = 5
  where id = p_document_id;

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
    'submitted',
    v_submission_no,
    p_admin_id,
    p_admin_name,
    p_note,
    p_fingerprint
  )
  returning created_at into v_created_at;

  return jsonb_build_object(
    'submitted_at', v_created_at,
    'submission_no', v_submission_no,
    'index_run_id', v_run.id,
    'fingerprint', p_fingerprint
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- 3. Invalidate a pending submission when indexing/content is re-run
-- ---------------------------------------------------------------------------

create or replace function public.admin_invalidate_submission_for_reindex(
  p_document_id uuid,
  p_admin_id uuid,
  p_admin_name text,
  p_note text default 'Indexing restarted; previous submission invalidated.'
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_doc public.documents%rowtype;
  v_submission_no int;
  v_submission_fingerprint text;
begin
  select * into v_doc
  from public.documents
  where id = p_document_id
  for update;

  if v_doc.id is null then
    raise exception 'not_found';
  end if;

  if v_doc.status <> 'pending' then
    return jsonb_build_object('status', v_doc.status, 'invalidated', false);
  end if;

  select submission_no, fingerprint
    into v_submission_no, v_submission_fingerprint
  from public.document_reviews
  where document_id = p_document_id
    and action = 'submitted'
  order by created_at desc, submission_no desc
  limit 1;

  v_submission_no := coalesce(v_submission_no, 0);

  update public.documents
  set status = 'draft',
      wizard_step = greatest(coalesce(wizard_step, 1), 4)
  where id = p_document_id;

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
    'changes_requested',
    v_submission_no,
    p_admin_id,
    p_admin_name,
    p_note,
    v_submission_fingerprint
  );

  return jsonb_build_object(
    'status', 'draft',
    'invalidated', true,
    'submission_no', v_submission_no
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- 4. Approval verifies the submitted snapshot (fingerprint + run) still matches
-- ---------------------------------------------------------------------------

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
  v_submission_fingerprint text;
  v_run public.document_index_runs%rowtype;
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

  select submission_no, fingerprint
    into v_submission_no, v_submission_fingerprint
  from public.document_reviews
  where document_id = p_document_id
    and action = 'submitted'
  order by created_at desc, submission_no desc
  limit 1;

  v_submission_no := coalesce(v_submission_no, 0);

  if p_action = 'approved' then
    if coalesce(v_submission_fingerprint, '') = '' then
      raise exception 'submission_snapshot_missing';
    end if;

    select * into v_run
    from public.document_index_runs
    where document_id = p_document_id
      and status = 'completed'
    order by finished_at desc nulls last, started_at desc
    limit 1;

    if v_run.id is null then
      raise exception 'index_required';
    end if;
    if coalesce(v_run.fingerprint, '') is distinct from v_submission_fingerprint then
      raise exception 'index_stale';
    end if;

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

    -- published_at intentionally stays NULL. Publication is a separate gate.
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
    case when p_action = 'approved' then v_submission_fingerprint else null end
  );

  return jsonb_build_object(
    'status', v_status,
    'submission_no', v_submission_no
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- 5. Privileges
-- ---------------------------------------------------------------------------

revoke all on function public.admin_replace_chunks(uuid, jsonb)
  from public, anon, authenticated;
revoke all on function public.admin_replace_chunks_core(uuid, jsonb, text)
  from public, anon, authenticated;
revoke all on function public.admin_submit_for_review(uuid, uuid, text, text, text, timestamptz, uuid)
  from public, anon, authenticated;
revoke all on function public.admin_invalidate_submission_for_reindex(uuid, uuid, text, text)
  from public, anon, authenticated;
revoke all on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  from public, anon, authenticated;

grant execute on function public.admin_replace_chunks(uuid, jsonb)
  to service_role;
grant execute on function public.admin_replace_chunks_core(uuid, jsonb, text)
  to service_role;
grant execute on function public.admin_submit_for_review(uuid, uuid, text, text, text, timestamptz, uuid)
  to service_role;
grant execute on function public.admin_invalidate_submission_for_reindex(uuid, uuid, text, text)
  to service_role;
grant execute on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  to service_role;
