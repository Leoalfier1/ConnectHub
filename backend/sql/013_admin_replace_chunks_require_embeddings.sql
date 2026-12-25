create or replace function public.admin_replace_chunks(
  p_document_id uuid,
  p_chunks jsonb
)
returns int
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_inserted int := 0;
begin
  select d.status into v_status
  from public.documents d
  where d.id = p_document_id
  for update;

  if v_status is null then
    raise exception 'not_found';
  end if;

  if v_status not in ('draft', 'pending') then
    raise exception 'not_a_draft';
  end if;

  if p_chunks is null or jsonb_typeof(p_chunks) <> 'array' then
    return 0;
  end if;

  if exists (
    select 1
    from jsonb_array_elements(p_chunks) as c
    where c->'embedding' is null
       or jsonb_typeof(c->'embedding') <> 'array'
       or jsonb_array_length(c->'embedding') = 0
  ) then
    raise exception 'embeddings_missing';
  end if;

  delete from public.chunks where document_id = p_document_id;

  insert into public.chunks (
    document_id,
    content,
    section,
    page_number,
    position,
    metadata,
    char_count,
    content_sha256,
    embedding
  )
  select
    p_document_id,
    c->>'content',
    c->>'section',
    coalesce((c->>'page_number')::int, 1),
    coalesce((c->>'position')::int, 0),
    coalesce(c->'metadata', '{}'::jsonb),
    coalesce((c->>'char_count')::int, char_length(c->>'content')),
    c->>'content_sha256',
    (c->'embedding')::text::vector
  from jsonb_array_elements(p_chunks) as c;

  get diagnostics v_inserted = row_count;

  if v_inserted > 0 then
    update public.documents
    set updated_at = now()
    where id = p_document_id;
  end if;

  return v_inserted;
end;
$$;

revoke all on function public.admin_replace_chunks(uuid, jsonb)
  from public, anon, authenticated;

grant execute on function public.admin_replace_chunks(uuid, jsonb)
  to service_role;
