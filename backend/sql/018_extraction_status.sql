alter table public.document_extractions
  add column if not exists status text not null default 'done';

update public.document_extractions
   set status = 'done'
 where status is null;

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
end $$;

notify pgrst, 'reload schema';
