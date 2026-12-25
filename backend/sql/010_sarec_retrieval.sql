-- 010_sarec_retrieval.sql
-- Adds the SAREC field-chunk retrieval RPC and decision-trace columns.
-- Idempotent: safe to re-run.

alter table public.query_logs
  add column if not exists trace jsonb,
  add column if not exists sarec_mode text;

comment on column public.query_logs.trace is 'SAREC decision trace only; must never contain the raw question text.';
comment on column public.query_logs.sarec_mode is 'SAREC execution mode for the logged query.';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.query_logs'::regclass
      and conname = 'query_logs_trace_no_question_check'
  ) then
    alter table public.query_logs
      add constraint query_logs_trace_no_question_check
      check (
        trace is null
        or jsonb_typeof(trace) = 'null'
        or (
          jsonb_typeof(trace) = 'object'
          and not (trace ? 'question')
          and not (trace ? 'question_text')
          and not (trace ? 'raw_question')
          and not (trace ? 'query')
          and not (trace ? 'query_text')
        )
      );
  end if;
end $$;

do $$
declare
  function_row record;
begin
  for function_row in
    select p.oid::regprocedure as signature
    from pg_proc p
    where p.pronamespace = 'public'::regnamespace
      and p.proname = 'match_field_chunks'
  loop
    execute 'drop function if exists ' || function_row.signature;
  end loop;
end $$;

create function public.match_field_chunks(
  query_embedding vector(1024),
  match_count int,
  filter_service uuid,
  p_today date
)
returns table (
  id uuid,
  document_id uuid,
  document_title text,
  content text,
  section text,
  page_number int,
  similarity float
)
language sql
stable
set search_path = public, pg_temp
as $$
  select
    c.id,
    c.document_id,
    d.title as document_title,
    c.content,
    c.section,
    c.page_number,
    (1 - (c.embedding <=> query_embedding))::float as similarity
  from public.chunks c
  join public.documents d on d.id = c.document_id
  where d.status = 'approved'
    and d.published_at is not null
    and (d.validity_until is null or d.validity_until >= p_today)
    and d.service_id = filter_service
    and c.embedding is not null
  order by c.embedding <=> query_embedding
  limit greatest(coalesce(match_count, 8), 1);
$$;

revoke all on function public.match_field_chunks(vector, int, uuid, date) from public, anon, authenticated;
grant execute on function public.match_field_chunks(vector, int, uuid, date) to service_role;
