-- Point the draft wrapper back at the guarded core from 020 (text[] version)
create or replace function public.admin_replace_chunks(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language sql
security definer
set search_path = public, pg_temp
as $$
  select public.admin_replace_chunks_core(
    p_document_id,
    p_chunks,
    array['draft']::text[]
  );
$$;

-- Remove the broken overload introduced by 021
drop function if exists public.admin_replace_chunks_core(uuid, jsonb, text);

revoke all on function public.admin_replace_chunks(uuid, jsonb)
  from public, anon, authenticated;
grant execute on function public.admin_replace_chunks(uuid, jsonb)
  to service_role;

notify pgrst, 'reload schema';