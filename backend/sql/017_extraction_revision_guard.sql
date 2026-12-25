do $$
declare
  function_row record;
begin
  for function_row in
    select p.oid::regprocedure as signature
    from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public'
      and p.proname = 'admin_save_extraction_revision'
  loop
    execute format('drop function if exists %s', function_row.signature);
  end loop;
end $$;

create function public.admin_save_extraction_revision(
  p_document_id uuid,
  p_blocks jsonb,
  p_changed_by uuid,
  p_changed_by_name text,
  p_summary text,
  p_quality jsonb,
  p_quality_score real,
  p_issues jsonb,
  p_expected_revision int
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_document_id uuid;
  v_document_status text;
  v_old_revision int;
  v_old_blocks jsonb;
  v_new_revision int;
  v_quality jsonb;
  v_issues jsonb;
begin
  select id, status
    into v_document_id, v_document_status
    from public.documents
   where id = p_document_id
   for update;

  if v_document_id is null then
    raise exception 'not_found' using errcode = 'P0002';
  end if;

  if v_document_status <> 'draft' then
    raise exception 'extraction_revision_requires_draft' using errcode = '23514';
  end if;

  if p_blocks is null or jsonb_typeof(p_blocks) <> 'array' then
    raise exception 'invalid_extraction_blocks' using errcode = '22023';
  end if;

  select revision, coalesce(blocks, '[]'::jsonb)
    into v_old_revision, v_old_blocks
    from public.document_extractions
   where document_id = p_document_id
   for update;

  if not found then
    raise exception 'extraction_not_found' using errcode = 'P0002';
  end if;

  v_old_revision := coalesce(v_old_revision, 1);
  if v_old_revision <> coalesce(p_expected_revision, -1) then
    raise exception 'revision_conflict' using errcode = '40001';
  end if;
  v_new_revision := v_old_revision + 1;

  insert into public.extraction_revisions (
    document_id,
    revision,
    blocks,
    changed_by,
    changed_by_name,
    summary
  )
  values (
    p_document_id,
    v_old_revision,
    v_old_blocks,
    p_changed_by,
    p_changed_by_name,
    p_summary
  );

  v_quality := case
    when p_quality is null or jsonb_typeof(p_quality) <> 'object' then '{}'::jsonb
    else p_quality
  end;
  v_issues := case
    when p_issues is null or jsonb_typeof(p_issues) <> 'array' then '[]'::jsonb
    else p_issues
  end;

  update public.document_extractions
     set blocks = p_blocks,
         revision = v_new_revision,
         edited = true,
         confirmed_by = null,
         confirmed_at = null,
         ocr_verified_by = null,
         ocr_verified_at = null,
         quality = v_quality,
         quality_score = p_quality_score,
         issues = v_issues
   where document_id = p_document_id;

  return jsonb_build_object(
    'document_id', p_document_id,
    'revision', v_new_revision,
    'previous_revision', v_old_revision,
    'block_count', jsonb_array_length(p_blocks),
    'edited', true,
    'confirmed', false
  );
end;
$$;

revoke all on function public.admin_save_extraction_revision(uuid, jsonb, uuid, text, text, jsonb, real, jsonb, int)
  from public, anon, authenticated;

grant execute on function public.admin_save_extraction_revision(uuid, jsonb, uuid, text, text, jsonb, real, jsonb, int)
  to service_role;
