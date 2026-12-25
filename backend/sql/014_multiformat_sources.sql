alter table public.documents
  add column if not exists source_format text,
  add column if not exists mime_type text;

do $$
declare
  constraint_row record;
begin
  for constraint_row in
    select conname
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ~* '(^|[^a-z_])doc_type([^a-z_]|$)'
  loop
    execute format('alter table public.documents drop constraint %I', constraint_row.conname);
  end loop;
end $$;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_doc_type_check'
  ) then
    alter table public.documents
      add constraint documents_doc_type_check
      check (doc_type in ('pdf', 'webpage', 'docx', 'spreadsheet', 'presentation', 'text', 'image'));
  end if;
end $$;

alter table public.document_extractions
  add column if not exists status text not null default 'done',
  add column if not exists error_code text,
  add column if not exists ocr_used boolean not null default false,
  add column if not exists ocr_confidence real,
  add column if not exists ocr_engine text,
  add column if not exists low_confidence_pages int[] not null default '{}'::int[],
  add column if not exists ocr_verified_by uuid,
  add column if not exists ocr_verified_at timestamptz;

alter table public.document_extractions alter column blocks drop not null;

do $$
declare
  constraint_row record;
begin
  for constraint_row in
    select conname
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ~* '(^|[^a-z_])method([^a-z_]|$)'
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
      and conname = 'document_extractions_method_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_method_check
      check (method in ('pdf_text', 'html', 'docx', 'spreadsheet', 'presentation', 'text', 'ocr'));
  end if;

  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.document_extractions'::regclass
      and conname = 'document_extractions_status_check'
  ) then
    alter table public.document_extractions
      add constraint document_extractions_status_check
      check (status in ('processing', 'done', 'failed'));
  end if;
end $$;
