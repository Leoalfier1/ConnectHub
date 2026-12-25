alter table public.documents
  add column if not exists page_paths jsonb;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_page_paths_check'
  ) then
    alter table public.documents
      add constraint documents_page_paths_check
      check (page_paths is null or jsonb_typeof(page_paths) = 'array');
  end if;
end $$;
