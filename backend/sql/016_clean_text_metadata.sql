alter table public.documents
  add column if not exists field_status jsonb not null default '{}'::jsonb,
  add column if not exists metadata_prefilled_at timestamptz;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_field_status_check'
  ) then
    alter table public.documents
      add constraint documents_field_status_check
      check (jsonb_typeof(field_status) = 'object');
  end if;
end $$;

create table if not exists public.document_clean_text (
  document_id uuid primary key references public.documents(id) on delete cascade,
  extraction_revision int not null check (extraction_revision > 0),
  text text not null,
  blocks jsonb not null,
  normalisation_report jsonb not null,
  text_sha256 text not null,
  created_at timestamptz not null default now(),
  constraint document_clean_text_blocks_check check (jsonb_typeof(blocks) = 'array'),
  constraint document_clean_text_report_check check (jsonb_typeof(normalisation_report) = 'object')
);

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_clean_text'::regclass
      and conname = 'document_clean_text_extraction_revision_check'
  ) then
    alter table public.document_clean_text
      add constraint document_clean_text_extraction_revision_check
      check (extraction_revision > 0);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_clean_text'::regclass
      and conname = 'document_clean_text_blocks_check'
  ) then
    alter table public.document_clean_text
      add constraint document_clean_text_blocks_check
      check (jsonb_typeof(blocks) = 'array');
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_clean_text'::regclass
      and conname = 'document_clean_text_report_check'
  ) then
    alter table public.document_clean_text
      add constraint document_clean_text_report_check
      check (jsonb_typeof(normalisation_report) = 'object');
  end if;
end $$;

create table if not exists public.document_field_suggestions (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  extraction_revision int not null,
  field_key text not null,
  value jsonb,
  status text not null,
  method text not null,
  confidence real not null,
  source jsonb not null default '[]'::jsonb,
  alternatives jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  constraint document_field_suggestions_document_revision_field_key unique (document_id, field_key, extraction_revision),
  constraint document_field_suggestions_extraction_revision_check check (extraction_revision > 0),
  constraint document_field_suggestions_field_key_check check (length(field_key) between 1 and 120),
  constraint document_field_suggestions_status_check check (status in ('found', 'not_found', 'conflict', 'low_confidence')),
  constraint document_field_suggestions_method_check check (method in ('rule', 'table', 'service_match', 'office_match', 'llm')),
  constraint document_field_suggestions_confidence_check check (confidence >= 0 and confidence <= 1),
  constraint document_field_suggestions_source_check check (jsonb_typeof(source) = 'array'),
  constraint document_field_suggestions_alternatives_check check (jsonb_typeof(alternatives) = 'array')
);

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_document_revision_field_key'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_document_revision_field_key
      unique (document_id, field_key, extraction_revision);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_extraction_revision_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_extraction_revision_check
      check (extraction_revision > 0);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_field_key_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_field_key_check
      check (length(field_key) between 1 and 120);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_status_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_status_check
      check (status in ('found', 'not_found', 'conflict', 'low_confidence'));
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_method_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_method_check
      check (method in ('rule', 'table', 'service_match', 'office_match', 'llm'));
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_confidence_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_confidence_check
      check (confidence >= 0 and confidence <= 1);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_source_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_source_check
      check (jsonb_typeof(source) = 'array');
  end if;
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.document_field_suggestions'::regclass
      and conname = 'document_field_suggestions_alternatives_check'
  ) then
    alter table public.document_field_suggestions
      add constraint document_field_suggestions_alternatives_check
      check (jsonb_typeof(alternatives) = 'array');
  end if;
end $$;

alter table public.document_clean_text enable row level security;
alter table public.document_field_suggestions enable row level security;

do $$
declare
  policy_row record;
begin
  for policy_row in
    select policyname
    from pg_policies
    where schemaname = 'public' and tablename = 'document_clean_text'
  loop
    execute format('drop policy %I on public.document_clean_text', policy_row.policyname);
  end loop;

  for policy_row in
    select policyname
    from pg_policies
    where schemaname = 'public' and tablename = 'document_field_suggestions'
  loop
    execute format('drop policy %I on public.document_field_suggestions', policy_row.policyname);
  end loop;
end $$;
