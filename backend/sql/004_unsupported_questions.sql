do $$
declare c record;
begin
  for c in
    select conname from pg_constraint
    where conrelid = 'public.query_logs'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%decision%'
  loop
    execute format('alter table public.query_logs drop constraint %I', c.conname);
  end loop;
end $$;

alter table public.query_logs
  add constraint query_logs_decision_check
  check (decision is null or decision in ('answered','insufficient','unsupported'));
