-- Approving a reviewed source publishes it in the same transaction.
-- Idempotent: replacing the function keeps its existing grants.

create or replace function public.admin_review_decide(
  p_document_id uuid,
  p_action text,
  p_admin_id uuid,
  p_admin_name text,
  p_note text,
  p_expected_updated_at timestamptz,
  p_fields jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_doc public.documents%rowtype;
  v_submission_no int;
  v_review_action text;
  v_status text;
  v_approved_updated_at timestamptz;
  v_live_id uuid;
  v_publication jsonb;
  v_published boolean := false;
  v_version_label text;
  v_published_at timestamptz;
begin
  select * into v_doc
  from public.documents
  where id = p_document_id
  for update;

  if v_doc.id is null then
    raise exception 'not_found';
  end if;

  if v_doc.status <> 'pending' then
    raise exception 'not_pending';
  end if;

  if p_expected_updated_at is not null
     and v_doc.updated_at is distinct from p_expected_updated_at then
    raise exception 'stale';
  end if;

  select submission_no into v_submission_no
  from public.document_reviews
  where document_id = p_document_id
    and action = 'submitted'
  order by created_at desc, submission_no desc
  limit 1;

  v_submission_no := coalesce(v_submission_no, 0);

  if p_action = 'approved' then
    v_review_action := 'approved';
    v_status := 'approved';

    if p_fields is not null and jsonb_typeof(p_fields) = 'array' then
      insert into public.document_fields (
        document_id,
        service_id,
        field_key,
        value,
        evidence_chunk_id
      )
      select
        p_document_id,
        nullif(f->>'service_id', '')::uuid,
        f->>'field_key',
        coalesce(f->'value', 'null'::jsonb),
        nullif(f->>'evidence_chunk_id', '')::uuid
      from jsonb_array_elements(p_fields) as f
      where nullif(f->>'field_key', '') is not null
      on conflict (document_id, field_key) do update
        set service_id = excluded.service_id,
            value = excluded.value,
            evidence_chunk_id = excluded.evidence_chunk_id;
    end if;

    update public.documents
    set status = 'approved',
        wizard_step = 5
    where id = p_document_id
    returning updated_at into v_approved_updated_at;

    select id into v_live_id
    from public.repository_versions
    where status = 'live'
    limit 1;

    v_publication := public.admin_publish_repository(
      p_admin_id,
      p_admin_name,
      jsonb_build_array(
        jsonb_build_object(
          'id', p_document_id,
          'expected_updated_at', v_approved_updated_at
        )
      ),
      v_live_id,
      gen_random_uuid(),
      current_date,
      coalesce(nullif(btrim(coalesce(v_doc.doc_category, '')), ''), 'source')
        || ' ' || coalesce(nullif(btrim(coalesce(v_doc.title, '')), ''), 'document')
        || ' published'
    );

    v_published := true;
    v_version_label := coalesce(v_publication->>'label', '');
    v_published_at := nullif(v_publication->>'published_at', '')::timestamptz;

  elsif p_action = 'changes_requested' then
    v_review_action := 'changes_requested';
    v_status := 'draft';

    update public.documents
    set status = 'draft',
        wizard_step = 3
    where id = p_document_id;

  elsif p_action = 'rejected' then
    v_review_action := 'rejected';
    v_status := 'archived';

    update public.documents
    set status = 'archived'
    where id = p_document_id;

  else
    raise exception 'invalid_action';
  end if;

  insert into public.document_reviews (
    document_id,
    action,
    submission_no,
    actor_id,
    actor_name,
    note,
    fingerprint
  )
  values (
    p_document_id,
    v_review_action,
    v_submission_no,
    p_admin_id,
    p_admin_name,
    p_note,
    null
  );

  return jsonb_build_object(
    'status', v_status,
    'submission_no', v_submission_no,
    'published', v_published,
    'version_label', to_jsonb(v_version_label),
    'published_at', to_jsonb(v_published_at),
    'publication', to_jsonb(v_publication)
  );
end;
$$;

revoke all on function public.admin_review_decide(uuid, text, uuid, text, text, timestamptz, jsonb)
  from public, anon, authenticated;
