alter table public.document_extractions
  add column if not exists extractor_version text,
  add column if not exists quality jsonb not null default '{}'::jsonb,
  add column if not exists quality_score real,
  add column if not exists issues jsonb not null default '[]'::jsonb,
  add column if not exists confirmed_by uuid,
  add column if not exists confirmed_at timestamptz,
  add column if not exists edited boolean not null default false,
  add column if not exists revision int not null default 1;

update public.document_extractions
   set quality = coalesce(quality, '{}'::jsonb),
       issues = coalesce(issues, '[]'::jsonb),
       edited = coalesce(edited, false),
       revision = coalesce(revision, 1)
 where quality is null
    or issues is null
    or edited is null
    or revision is null;

alter table public.document_extractions alter column quality set not null;
alter table public.document_extractions alter column issues set not null;
alter table public.document_extractions alter column edited set not null;
alter table public.document_extractions alter column revision set not null;

do $$
declare
  constraint_row record;
begin
  for constraint_row in
    select conname
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ~* '(^|[^a-z_])status([^a-z_]|$)'
  loop
    execute format('alter table public.document_extractions drop constraint %I', constraint_row.conname);
  end loop;
end $$;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_status_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_status_check
      check (status in ('processing', 'done', 'failed', 'needs_confirmation'));
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_revision_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_revision_check
      check (revision > 0);
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_quality_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_quality_check
      check (jsonb_typeof(quality) = 'object');
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_issues_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_issues_check
      check (jsonb_typeof(issues) = 'array');
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_quality_score_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_quality_score_check
      check (quality_score is null or (quality_score >= 0 and quality_score <= 100));
  end if;
end $$;

create table if not exists public.extraction_revisions (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  revision int not null check (revision > 0),
  blocks jsonb not null,
  changed_by uuid,
  changed_by_name text,
  summary text,
  created_at timestamptz not null default now(),
  constraint extraction_revisions_document_revision_key unique (document_id, revision)
);

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.extraction_revisions'::regclass
      and conname = 'extraction_revisions_document_revision_key'
  ) then
    alter table public.extraction_revisions
      add constraint extraction_revisions_document_revision_key unique (document_id, revision);
  end if;
end $$;

alter table public.extraction_revisions enable row level security;

do $$
declare
  policy_row record;
begin
  for policy_row in
    select policyname
    from pg_policies
    where schemaname = 'public'
      and tablename = 'extraction_revisions'
  loop
    execute format('drop policy %I on public.extraction_revisions', policy_row.policyname);
  end loop;
end $$;

do $$
declare
  function_row record;
begin
  for function_row in
    select p.oid::regprocedure as signature
    from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public'
      and p.proname = 'admin_save_extraction_revision'
  loop
    execute format('drop function %s', function_row.signature);
  end loop;
end $$;

create function public.admin_save_extraction_revision(
  p_document_id uuid,
  p_blocks jsonb,
  p_changed_by uuid,
  p_changed_by_name text,
  p_summary text,
  p_quality jsonb,
  p_quality_score real,
  p_issues jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_document_id uuid;
  v_document_status text;
  v_old_revision int;
  v_old_blocks jsonb;
  v_new_revision int;
  v_quality jsonb;
  v_issues jsonb;
begin
  select id, status
    into v_document_id, v_document_status
    from public.documents
   where id = p_document_id
   for update;

  if v_document_id is null then
    raise exception 'not_found' using errcode = 'P0002';
  end if;

  if v_document_status <> 'draft' then
    raise exception 'extraction_revision_requires_draft' using errcode = '23514';
  end if;

  if p_blocks is null or jsonb_typeof(p_blocks) <> 'array' then
    raise exception 'invalid_extraction_blocks' using errcode = '22023';
  end if;

  select revision, coalesce(blocks, '[]'::jsonb)
    into v_old_revision, v_old_blocks
    from public.document_extractions
   where document_id = p_document_id;

  if not found then
    raise exception 'extraction_not_found' using errcode = 'P0002';
  end if;

  v_old_revision := coalesce(v_old_revision, 1);
  v_new_revision := v_old_revision + 1;

  insert into public.extraction_revisions (
    document_id,
    revision,
    blocks,
    changed_by,
    changed_by_name,
    summary
  )
  values (
    p_document_id,
    v_old_revision,
    v_old_blocks,
    p_changed_by,
    p_changed_by_name,
    p_summary
  );

  v_quality := case
    when p_quality is null or jsonb_typeof(p_quality) <> 'object' then '{}'::jsonb
    else p_quality
  end;
  v_issues := case
    when p_issues is null or jsonb_typeof(p_issues) <> 'array' then '[]'::jsonb
    else p_issues
  end;

  update public.document_extractions
     set blocks = p_blocks,
         revision = v_new_revision,
         edited = true,
         confirmed_by = null,
         confirmed_at = null,
         ocr_verified_by = null,
         ocr_verified_at = null,
         quality = v_quality,
         quality_score = p_quality_score,
         issues = v_issues
   where document_id = p_document_id;

  update public.documents
     set wizard_step = least(coalesce(wizard_step, 2), 2)
   where id = p_document_id;

  return jsonb_build_object(
    'document_id', p_document_id,
    'revision', v_new_revision,
    'previous_revision', v_old_revision,
    'block_count', jsonb_array_length(p_blocks),
    'edited', true,
    'confirmed', false
  );
end;
$$;

revoke all on function public.admin_save_extraction_revision(uuid, jsonb, uuid, text, text, jsonb, real, jsonb)
  from public, anon, authenticated;

grant execute on function public.admin_save_extraction_revision(uuid, jsonb, uuid, text, text, jsonb, real, jsonb)
  to service_role;
