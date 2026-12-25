-- 1. audit log
do $$
declare c record;
begin
  for c in
    select conname from pg_constraint
    where conrelid = 'public.admin_audit_log'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%entity_type%'
  loop
    execute format('alter table public.admin_audit_log drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.admin_audit_log
  add constraint admin_audit_log_entity_type_check
  check (entity_type is null or entity_type in ('document','repository','session','service','office'));

alter table public.admin_audit_log
  alter column entity_id type text using entity_id::text;

-- 2. prefill marker must not bump updated_at
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  if tg_op = 'UPDATE' then
    if (to_jsonb(new) - 'updated_at' - 'published_at' - 'metadata_prefilled_at')
       = (to_jsonb(old) - 'updated_at' - 'published_at' - 'metadata_prefilled_at') then
      new.updated_at := old.updated_at;
    else
      new.updated_at := now();
    end if;
  end if;
  return new;
end;
$$;

-- 3. remove stale overload
drop function if exists public.admin_submit_for_review(uuid, uuid, text, text, text, timestamptz);

notify pgrst, 'reload schema';