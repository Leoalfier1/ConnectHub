alter table public.documents
  add column if not exists wizard_step int,
  add column if not exists doc_category text,
  add column if not exists document_date date,
  add column if not exists original_filename text,
  add column if not exists file_size_bytes bigint,
  add column if not exists file_sha256 text,
  add column if not exists page_count int,
  add column if not exists service_fields jsonb not null default '{}'::jsonb,
  add column if not exists replaces_document_id uuid references public.documents(id) on delete set null,
  add column if not exists created_by uuid;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_wizard_step_check'
  ) then
    alter table public.documents
      add constraint documents_wizard_step_check
      check (wizard_step between 1 and 5);
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_doc_category_check'
  ) then
    alter table public.documents
      add constraint documents_doc_category_check
      check (doc_category in ('applicant_guide', 'service_guide', 'fee_schedule', 'ordinance', 'form', 'service_page', 'other'));
  end if;
end $$;

drop index if exists public.documents_file_sha256_active_unique;

create unique index documents_file_sha256_active_unique
  on public.documents (file_sha256)
  where file_sha256 is not null and status <> 'archived';

create table if not exists public.document_extractions (
  document_id uuid primary key references public.documents(id) on delete cascade,
  method text not null check (method in ('pdf_text', 'html')),
  page_count int not null default 1,
  char_count int not null default 0,
  blocks jsonb not null,
  warnings jsonb not null default '[]'::jsonb,
  truncated boolean not null default false,
  extracted_at timestamptz default now()
);

alter table public.document_extractions enable row level security;

do $$
declare
  policy_row record;
begin
  for policy_row in
    select policyname
    from pg_policies
    where schemaname = 'public'
      and tablename = 'document_extractions'
  loop
    execute format('drop policy %I on public.document_extractions', policy_row.policyname);
  end loop;
end $$;
