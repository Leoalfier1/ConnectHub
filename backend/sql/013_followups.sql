alter table public.query_logs add column if not exists thread_turn integer;
alter table public.query_logs add column if not exists is_followup boolean;
alter table public.query_logs alter column is_followup set default false;
update public.query_logs set is_followup = false where is_followup is null;
alter table public.query_logs alter column is_followup set not null;
