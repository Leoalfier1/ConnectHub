-- 007_review_and_indexing.sql
-- Adds the publication gate, evidence indexing metadata, indexing runs,
-- and the review / approval workflow. Idempotent: safe to re-run.

-- ---------------------------------------------------------------------------
-- 1. documents.published_at + updated_at preservation + publication gate
-- ---------------------------------------------------------------------------

alter table public.documents
  add column if not exists published_at timestamptz;

-- Keep updated_at stable when an UPDATE only changes published_at. The
-- backfill below must not overwrite every demo document's updated_at (the
-- Dashboard "Recently updated" count depends on it).
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  if tg_op = 'UPDATE' then
    if (to_jsonb(new) - 'updated_at' - 'published_at')
       = (to_jsonb(old) - 'updated_at' - 'published_at') then
      new.updated_at := old.updated_at;
    else
      new.updated_at := now();
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists documents_set_updated_at on public.documents;

create trigger documents_set_updated_at
before update on public.documents
for each row execute function public.set_updated_at();

-- A document that stops being approved can never keep its publication mark.
-- Re-approval therefore never silently re-publishes it.
create or replace function public.clear_published_at_when_not_approved()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  if new.status is distinct from 'approved' then
    new.published_at := null;
  end if;
  return new;
end;
$$;

drop trigger if exists documents_clear_published_at on public.documents;

create trigger documents_clear_published_at
before insert or update on public.documents
for each row execute function public.clear_published_at_when_not_approved();

-- Backfill already-approved documents so the existing public behaviour is
-- unchanged. set_updated_at preserves updated_at for this update.
update public.documents
set published_at = updated_at
where status = 'approved'
  and published_at is null;

-- ---------------------------------------------------------------------------
-- 2. chunks indexing columns
-- ---------------------------------------------------------------------------

alter table public.chunks
  add column if not exists metadata jsonb not null default '{}'::jsonb,
  add column if not exists char_count int,
  add column if not exists content_sha256 text;

create unique index if not exists chunks_document_position_unique
  on public.chunks (document_id, position);

-- ---------------------------------------------------------------------------
-- 3. document_index_runs
-- ---------------------------------------------------------------------------

create table if not exists public.document_index_runs (
  id uuid primary key default gen_random_uuid(),
  document_id uuid references public.documents(id) on delete cascade,
  status text not null default 'running'
    check (status in ('running', 'completed', 'failed', 'cancelled')),
  phase text,
  total int not null default 0,
  done int not null default 0,
  chunk_count int,
  fingerprint text,
  embedding_model text,
  embedding_dim int,
  is_stub boolean not null default false,
  error_code text,
  started_by uuid,
  started_at timestamptz not null default now(),
  heartbeat_at timestamptz not null default now(),
  finished_at timestamptz
);

create unique index if not exists document_index_runs_one_running
  on public.document_index_runs (document_id)
  where status = 'running';

alter table public.document_index_runs enable row level security;

-- ---------------------------------------------------------------------------
-- 4. document_reviews
-- ---------------------------------------------------------------------------

create table if not exists public.document_reviews (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  action text not null
    check (action in ('submitted', 'approved', 'changes_requested', 'rejected')),
  submission_no int not null,
  actor_id uuid,
  actor_name text,
  note text,
  fingerprint text,
  created_at timestamptz not null default now()
);

create index if not exists document_reviews_document_created_idx
  on public.document_reviews (document_id, created_at desc);

alter table public.document_reviews enable row level security;

-- ---------------------------------------------------------------------------
-- 5. admin_replace_chunks
-- ---------------------------------------------------------------------------

create or replace function public.admin_replace_chunks(
  p_document_id uuid,
  p_chunks jsonb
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

  if v_status <> 'draft' then
    raise exception 'not_a_draft';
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
    embedding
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
    end
  from jsonb_array_elements(p_chunks) as c;

  get diagnostics v_inserted = row_count;

  if v_inserted > 0 then
    update public.documents
    set updated_at = now()
    where id = p_document_id;
  end if;

  return v_inserted;
end;
$$;

-- ---------------------------------------------------------------------------
-- 6. admin_submit_for_review
-- ---------------------------------------------------------------------------

create or replace function public.admin_submit_for_review(
  p_document_id uuid,
  p_admin_id uuid,
  p_admin_name text,
  p_note text,
  p_fingerprint text,
  p_expected_updated_at timestamptz
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_doc public.documents%rowtype;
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
    'submission_no', v_submission_no
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- 7. admin_review_decide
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
    null
  );

  return jsonb_build_object(
    'status', v_status,
    'submission_no', v_submission_no
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- 8. match_chunks now requires a published document
-- ---------------------------------------------------------------------------

do $$
declare
  function_row record;
begin
  for function_row in
    select p.oid::regprocedure as signature
    from pg_proc p
    where p.pronamespace = 'public'::regnamespace
      and p.proname = 'match_chunks'
  loop
    execute 'drop function if exists ' || function_row.signature;
  end loop;
end $$;

create function public.match_chunks(
  query_embedding vector(1024),
  match_threshold float default 0.0,
  match_count int default 8,
  filter_service_id uuid default null
)
returns table (
  id uuid,
  document_id uuid,
  content text,
  section text,
  page_number int,
  similarity float
)
language sql
stable
set search_path = public, pg_temp
as $$
  select
    c.id,
    c.document_id,
    c.content,
    c.section,
    c.page_number,
    (1 - (c.embedding <=> query_embedding))::float as similarity
  from public.chunks c
  join public.documents d on d.id = c.document_id
  where d.status = 'approved'
    and d.published_at is not null
    and (d.validity_until is null or d.validity_until >= current_date)
    and (filter_service_id is null or d.service_id = filter_service_id)
    and c.embedding is not null
    and (1 - (c.embedding <=> query_embedding)) >= coalesce(match_threshold, 0.0)
  order by c.embedding <=> query_embedding
  limit greatest(coalesce(match_count, 8), 1);
$$;

-- ---------------------------------------------------------------------------
-- 9. Function privileges
-- ---------------------------------------------------------------------------

revoke all on function public.admin_replace_chunks(uuid, jsonb)
  from public, anon, authenticated;
revoke all on function public.admin_submit_for_review(uuid, uuid, text, text, text, timestamptz)
  from public, anon, authenticated;
revoke all on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  from public, anon, authenticated;
revoke all on function public.match_chunks(vector, float, int, uuid)
  from public, anon, authenticated;

grant execute on function public.admin_replace_chunks(uuid, jsonb)
  to service_role;
grant execute on function public.admin_submit_for_review(uuid, uuid, text, text, text, timestamptz)
  to service_role;
grant execute on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  to service_role;
grant execute on function public.match_chunks(vector, float, int, uuid)
  to service_role;
