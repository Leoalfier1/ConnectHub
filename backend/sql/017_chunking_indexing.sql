-- 017_chunking_indexing.sql
-- Hardens chunk provenance, integrity reporting and atomic chunk replacement.
-- Idempotent: safe to re-run.

-- ---------------------------------------------------------------------------
-- 1. Chunk provenance columns
-- ---------------------------------------------------------------------------

alter table public.chunks
  add column if not exists block_ids text[] not null default '{}'::text[],
  add column if not exists char_start int,
  add column if not exists char_end int,
  add column if not exists token_count int,
  add column if not exists chunker_version text,
  add column if not exists extraction_revision int,
  add column if not exists clean_text_sha256 text,
  add column if not exists field_keys text[] not null default '{}'::text[],
  add column if not exists quality jsonb not null default '{}'::jsonb;

create index if not exists chunks_document_start_idx
  on public.chunks (document_id, char_start);

create index if not exists chunks_document_field_keys_idx
  on public.chunks using gin (field_keys);

-- ---------------------------------------------------------------------------
-- 2. Index run provenance + integrity
-- ---------------------------------------------------------------------------

alter table public.document_index_runs
  add column if not exists chunker_version text,
  add column if not exists clean_text_sha256 text,
  add column if not exists integrity jsonb not null default '{}'::jsonb,
  add column if not exists warnings jsonb not null default '[]'::jsonb,
  add column if not exists resumed_from int;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_index_runs'::regclass
      and conname = 'document_index_runs_integrity_check'
  ) then
    alter table public.document_index_runs
      add constraint document_index_runs_integrity_check
      check (jsonb_typeof(integrity) = 'object');
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_index_runs'::regclass
      and conname = 'document_index_runs_warnings_check'
  ) then
    alter table public.document_index_runs
      add constraint document_index_runs_warnings_check
      check (jsonb_typeof(warnings) = 'array');
  end if;
end $$;

-- ---------------------------------------------------------------------------
-- 3. Integrity check results
-- ---------------------------------------------------------------------------

create table if not exists public.index_integrity_checks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  run_id uuid not null references public.document_index_runs(id) on delete cascade,
  check_key text not null,
  ok boolean not null,
  detail jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  constraint index_integrity_checks_run_check unique (run_id, check_key),
  constraint index_integrity_checks_detail_check check (jsonb_typeof(detail) = 'object')
);

create index if not exists index_integrity_checks_document_idx
  on public.index_integrity_checks (document_id, created_at desc);

alter table public.index_integrity_checks enable row level security;

revoke all on table public.index_integrity_checks from public, anon, authenticated;
grant select, insert, update, delete on table public.index_integrity_checks to service_role;

-- ---------------------------------------------------------------------------
-- 4. Atomic chunk replacement
--    admin_replace_chunks          -> draft documents
--    admin_replace_chunks_review   -> pending documents (review re-index)
--    admin_replace_chunks_published-> approved documents (published re-index)
-- ---------------------------------------------------------------------------

create or replace function public.admin_replace_chunks_core(
  p_document_id uuid,
  p_chunks jsonb,
  p_allowed_statuses text[]
)
returns int
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_inserted int := 0;
  v_allowed text[] := coalesce(p_allowed_statuses, array['draft']::text[]);
begin
  select d.status into v_status
  from public.documents d
  where d.id = p_document_id
  for update;

  if v_status is null then
    raise exception 'not_found';
  end if;

  if not (v_status = any(v_allowed)) then
    raise exception 'not_a_draft';
  end if;

  if p_chunks is null or jsonb_typeof(p_chunks) <> 'array' then
    return 0;
  end if;

  if exists (
    select 1
    from jsonb_array_elements(p_chunks) as c
    where c->'embedding' is null
       or jsonb_typeof(c->'embedding') <> 'array'
       or jsonb_array_length(c->'embedding') = 0
  ) then
    raise exception 'embeddings_missing';
  end if;

  delete from public.chunks where document_id = p_document_id;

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
    block_ids,
    char_start,
    char_end,
    token_count,
    chunker_version,
    extraction_revision,
    clean_text_sha256,
    field_keys,
    quality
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
    (c->'embedding')::text::vector,
    case
      when jsonb_typeof(c->'block_ids') = 'array'
        then array(select jsonb_array_elements_text(c->'block_ids'))
      else '{}'::text[]
    end,
    nullif(c->>'char_start', '')::int,
    nullif(c->>'char_end', '')::int,
    nullif(c->>'token_count', '')::int,
    c->>'chunker_version',
    nullif(c->>'extraction_revision', '')::int,
    c->>'clean_text_sha256',
    case
      when jsonb_typeof(c->'field_keys') = 'array'
        then array(select jsonb_array_elements_text(c->'field_keys'))
      else '{}'::text[]
    end,
    case
      when jsonb_typeof(c->'quality') = 'object' then c->'quality'
      else '{}'::jsonb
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

create or replace function public.admin_replace_chunks(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language sql
security definer
set search_path = public, pg_temp
as $$
  select public.admin_replace_chunks_core(
    p_document_id,
    p_chunks,
    array['draft']::text[]
  );
$$;

create or replace function public.admin_replace_chunks_review(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language sql
security definer
set search_path = public, pg_temp
as $$
  select public.admin_replace_chunks_core(
    p_document_id,
    p_chunks,
    array['pending']::text[]
  );
$$;

create or replace function public.admin_replace_chunks_published(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language sql
security definer
set search_path = public, pg_temp
as $$
  select public.admin_replace_chunks_core(
    p_document_id,
    p_chunks,
    array['approved']::text[]
  );
$$;

revoke all on function public.admin_replace_chunks_core(uuid, jsonb, text[])
  from public, anon, authenticated;
revoke all on function public.admin_replace_chunks(uuid, jsonb)
  from public, anon, authenticated;
revoke all on function public.admin_replace_chunks_review(uuid, jsonb)
  from public, anon, authenticated;
revoke all on function public.admin_replace_chunks_published(uuid, jsonb)
  from public, anon, authenticated;

grant execute on function public.admin_replace_chunks_core(uuid, jsonb, text[])
  to service_role;
grant execute on function public.admin_replace_chunks(uuid, jsonb)
  to service_role;
grant execute on function public.admin_replace_chunks_review(uuid, jsonb)
  to service_role;
grant execute on function public.admin_replace_chunks_published(uuid, jsonb)
  to service_role;
