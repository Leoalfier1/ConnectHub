-- 020_chunk_provenance_guards.sql
--
-- Guards atomic chunk replacement against stale or mixed extraction provenance.
-- The wrappers admin_replace_chunks / _review / _published are unchanged and keep
-- delegating to admin_replace_chunks_core; only the core body is redefined here.
--
-- A replacement is rejected when:
--   * the incoming chunks mix different extraction_revision / clean_text_sha256
--     values ('inconsistent_chunk_provenance'), or
--   * the provenance they agree on no longer matches the document's current
--     extraction revision or clean text hash ('stale_extraction').
--
-- Provenance is only enforced when the first chunk actually carries it, so
-- legacy callers without the 017 provenance columns keep working.
--
-- Idempotent: safe to re-run. Redefining a function does not touch existing rows.

create or replace function public.admin_replace_chunks_core(
  p_document_id uuid,
  p_chunks jsonb,
  p_allowed_statuses text[]
)
returns int
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_inserted int := 0;
  v_allowed text[] := coalesce(p_allowed_statuses, array['draft']::text[]);
  v_revision int;
  v_clean_hash text;
  v_current_revision int;
  v_current_clean_hash text;
begin
  select d.status into v_status
  from public.documents d
  where d.id = p_document_id
  for update;

  if v_status is null then
    raise exception 'not_found';
  end if;

  if not (v_status = any(v_allowed)) then
    raise exception 'not_a_draft';
  end if;

  if p_chunks is null or jsonb_typeof(p_chunks) <> 'array' then
    return 0;
  end if;

  if jsonb_array_length(p_chunks) > 0 then
    v_revision := nullif(p_chunks->0->>'extraction_revision', '')::int;
    v_clean_hash := nullif(p_chunks->0->>'clean_text_sha256', '');
    if v_revision is not null or v_clean_hash is not null then
      if exists (
        select 1
        from jsonb_array_elements(p_chunks) as c
        where nullif(c->>'extraction_revision', '')::int is distinct from v_revision
           or nullif(c->>'clean_text_sha256', '') is distinct from v_clean_hash
      ) then
        raise exception 'inconsistent_chunk_provenance';
      end if;

      select revision into v_current_revision
      from public.document_extractions
      where document_id = p_document_id;

      select text_sha256 into v_current_clean_hash
      from public.document_clean_text
      where document_id = p_document_id;

      if (v_current_revision is not null and v_revision is distinct from v_current_revision)
         or (v_current_clean_hash is not null and v_clean_hash is distinct from v_current_clean_hash) then
        raise exception 'stale_extraction';
      end if;
    end if;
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
    embedding,
    block_ids,
    char_start,
    char_end,
    token_count,
    chunker_version,
    extraction_revision,
    clean_text_sha256,
    field_keys,
    quality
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
    (c->'embedding')::text::vector,
    case
      when jsonb_typeof(c->'block_ids') = 'array'
        then array(select jsonb_array_elements_text(c->'block_ids'))
      else '{}'::text[]
    end,
    nullif(c->>'char_start', '')::int,
    nullif(c->>'char_end', '')::int,
    nullif(c->>'token_count', '')::int,
    c->>'chunker_version',
    nullif(c->>'extraction_revision', '')::int,
    c->>'clean_text_sha256',
    case
      when jsonb_typeof(c->'field_keys') = 'array'
        then array(select jsonb_array_elements_text(c->'field_keys'))
      else '{}'::text[]
    end,
    case
      when jsonb_typeof(c->'quality') = 'object' then c->'quality'
      else '{}'::jsonb
    end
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

revoke all on function public.admin_replace_chunks_core(uuid, jsonb, text[])
  from public, anon, authenticated;

grant execute on function public.admin_replace_chunks_core(uuid, jsonb, text[])
  to service_role;

notify pgrst, 'reload schema';
