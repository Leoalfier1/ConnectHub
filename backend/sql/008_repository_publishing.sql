create table if not exists public.repository_versions (
  id uuid primary key default gen_random_uuid(),
  major int not null,
  minor int not null,
  label text not null,
  status text not null check (status in ('live', 'superseded')),
  published_at timestamptz not null default now(),
  published_by uuid,
  published_by_name text,
  passages_count int not null,
  sources_count int not null,
  new_passages int not null default 0,
  retired_passages int not null default 0,
  summary text,
  is_demo boolean not null default false,
  request_id uuid unique,
  constraint repository_versions_major_minor_unique unique (major, minor)
);

create unique index if not exists repository_versions_one_live
  on public.repository_versions (status)
  where status = 'live';

alter table public.repository_versions enable row level security;

create table if not exists public.repository_version_items (
  id uuid primary key default gen_random_uuid(),
  version_id uuid not null references public.repository_versions(id) on delete cascade,
  document_id uuid references public.documents(id) on delete set null,
  document_title text not null,
  action text not null check (action in ('added', 'replaced', 'retired')),
  passages int not null default 0,
  replaced_document_id uuid,
  created_at timestamptz default now()
);

create index if not exists repository_version_items_version_id_idx
  on public.repository_version_items (version_id);

alter table public.repository_version_items enable row level security;

create table if not exists public.demo_passage_counts (
  document_id uuid primary key references public.documents(id) on delete cascade,
  passages int not null check (passages >= 0)
);

alter table public.demo_passage_counts enable row level security;

do $$
declare
  v_trigger record;
begin
  begin
    for v_trigger in
      select t.tgname
      from pg_trigger t
      join pg_proc p on p.oid = t.tgfoid
      where t.tgrelid = 'public.documents'::regclass
        and p.pronamespace = 'public'::regnamespace
        and p.proname = 'set_updated_at'
        and not t.tgisinternal
    loop
      execute format('alter table public.documents disable trigger %I', v_trigger.tgname);
    end loop;

    update public.documents d
    set doc_category = 'applicant_guide'
    from public.services s
    where d.service_id = s.id
      and s.name = 'Business Permit (New Application)'
      and d.title = 'Business Permit Applicant Guide'
      and coalesce(d.is_sample, false) = true
      and d.doc_category is null;
  exception when others then
    for v_trigger in
      select t.tgname
      from pg_trigger t
      join pg_proc p on p.oid = t.tgfoid
      where t.tgrelid = 'public.documents'::regclass
        and p.pronamespace = 'public'::regnamespace
        and p.proname = 'set_updated_at'
        and not t.tgisinternal
    loop
      execute format('alter table public.documents enable trigger %I', v_trigger.tgname);
    end loop;
    raise;
  end;

  for v_trigger in
    select t.tgname
    from pg_trigger t
    join pg_proc p on p.oid = t.tgfoid
    where t.tgrelid = 'public.documents'::regclass
      and p.pronamespace = 'public'::regnamespace
      and p.proname = 'set_updated_at'
      and not t.tgisinternal
  loop
    execute format('alter table public.documents enable trigger %I', v_trigger.tgname);
  end loop;
end $$;

drop function if exists public.admin_repository_counts(date);
drop function if exists public.admin_repository_health(date);
drop function if exists public.admin_publish_repository(uuid, text, jsonb, uuid, uuid, date, text);

create function public.admin_repository_counts(p_today date)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_sources int;
  v_passages int;
begin
  with current_docs as (
    select d.id
    from public.documents d
    where d.status = 'approved'
      and d.published_at is not null
      and (d.validity_until is null or d.validity_until >= p_today)
  ),
  chunk_counts as (
    select c.document_id, count(*)::int as passages
    from public.chunks c
    join current_docs d on d.id = c.document_id
    group by c.document_id
  ),
  demo_counts as (
    select d.document_id, d.passages
    from public.demo_passage_counts d
    join current_docs cd on cd.id = d.document_id
  )
  select count(*)::int,
         coalesce(sum(coalesce(nullif(cc.passages, 0), dc.passages, 0)), 0)::int
  into v_sources, v_passages
  from current_docs cd
  left join chunk_counts cc on cc.document_id = cd.id
  left join demo_counts dc on dc.document_id = cd.id;

  return jsonb_build_object('sources', v_sources, 'passages', v_passages);
end;
$$;

create function public.admin_repository_health(p_today date)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_published_without_passages int;
  v_unembedded int;
  v_wrong_dimension int;
  v_duplicate_published int;
  v_expired_published int;
begin
  with current_docs as (
    select d.id
    from public.documents d
    where d.status = 'approved'
      and d.published_at is not null
      and (d.validity_until is null or d.validity_until >= p_today)
  ),
  chunk_counts as (
    select c.document_id, count(*)::int as passages
    from public.chunks c
    join current_docs d on d.id = c.document_id
    group by c.document_id
  )
  select count(*)::int
  into v_published_without_passages
  from current_docs cd
  left join chunk_counts cc on cc.document_id = cd.id
  where coalesce(cc.passages, 0) = 0
    and not exists (select 1 from public.demo_passage_counts dc where dc.document_id = cd.id);

  select count(distinct d.id)::int
  into v_unembedded
  from public.documents d
  where d.wizard_step is not null
    and d.status = 'approved'
    and d.published_at is not null
    and (d.validity_until is null or d.validity_until >= p_today)
    and exists (
      select 1 from public.chunks c
      where c.document_id = d.id and c.embedding is null
    );

  select count(*)::int
  into v_wrong_dimension
  from public.chunks c
  join public.documents d on d.id = c.document_id
  where d.status = 'approved'
    and d.published_at is not null
    and c.embedding is not null
    and vector_dims(c.embedding) <> 1024;

  select count(*)::int
  into v_duplicate_published
  from (
    select d.service_id, d.doc_category
    from public.documents d
    where d.status = 'approved'
      and d.published_at is not null
      and (d.validity_until is null or d.validity_until >= p_today)
      and d.service_id is not null
      and d.doc_category is not null
    group by d.service_id, d.doc_category
    having count(*) > 1
  ) duplicates;

  select count(*)::int
  into v_expired_published
  from public.documents d
  where d.status = 'approved'
    and d.published_at is not null
    and d.validity_until is not null
    and d.validity_until < p_today;

  return jsonb_build_object(
    'published_without_passages', v_published_without_passages,
    'unembedded', v_unembedded,
    'wrong_dimension', v_wrong_dimension,
    'duplicate_published', v_duplicate_published,
    'expired_published', v_expired_published
  );
end;
$$;

create function public.admin_publish_repository(
  p_admin_id uuid,
  p_admin_name text,
  p_items jsonb,
  p_expected_live uuid,
  p_request_id uuid,
  p_today date,
  p_summary text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_existing public.repository_versions%rowtype;
  v_live public.repository_versions%rowtype;
  v_doc public.documents%rowtype;
  v_published_doc record;
  v_previous_row record;
  v_item jsonb;
  v_new_ids uuid[] := array[]::uuid[];
  v_new_titles text[] := array[]::text[];
  v_new_services uuid[] := array[]::uuid[];
  v_new_categories text[] := array[]::text[];
  v_new_replaces uuid[] := array[]::uuid[];
  v_new_passages_each int[] := array[]::int[];
  v_retire_primaries uuid[] := array[]::uuid[];
  v_retired_ids uuid[] := array[]::uuid[];
  v_retired_titles text[] := array[]::text[];
  v_retired_passages_each int[] := array[]::int[];
  v_counts jsonb;
  v_result_items jsonb;
  v_new_passages int := 0;
  v_retired_passages int := 0;
  v_previous_label text;
  v_major int;
  v_minor int;
  v_label text;
  v_version_id uuid;
  v_published_at timestamptz;
  v_now timestamptz;
  v_doc_id uuid;
  v_expected_updated_at timestamptz;
  v_passages int;
  v_primary_retired uuid;
  v_new_count int;
  i int;
  j int;
begin
  select * into v_existing
  from public.repository_versions
  where request_id = p_request_id;

  if found then
    select coalesce(
      jsonb_agg(
        jsonb_build_object(
          'document_id', vi.document_id,
          'title', vi.document_title,
          'action', vi.action,
          'passages', vi.passages
        )
        order by vi.created_at, vi.id
      ),
      '[]'::jsonb
    ) into v_result_items
    from public.repository_version_items vi
    where vi.version_id = v_existing.id;

    v_previous_label := null;
    select rv.label into v_previous_label
    from public.repository_versions rv
    where (rv.major, rv.minor) < (v_existing.major, v_existing.minor)
    order by rv.major desc, rv.minor desc
    limit 1;

    return jsonb_build_object(
      'version_id', v_existing.id,
      'label', v_existing.label,
      'previous_label', to_jsonb(v_previous_label),
      'published_at', v_existing.published_at,
      'passages', v_existing.passages_count,
      'sources', v_existing.sources_count,
      'new_passages', v_existing.new_passages,
      'retired_passages', v_existing.retired_passages,
      'already_applied', true,
      'items', v_result_items
    );
  end if;

  perform pg_advisory_xact_lock(hashtext('connecthub_repository_publish'));

  select * into v_live
  from public.repository_versions
  where status = 'live'
  limit 1;

  if (v_live.id is null and p_expected_live is not null)
     or (v_live.id is not null and v_live.id <> p_expected_live) then
    raise exception 'plan_changed';
  end if;

  if p_items is null or jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items) = 0 then
    raise exception 'nothing_to_publish';
  end if;

  v_now := now();
  v_new_count := jsonb_array_length(p_items);

  for i in 0..v_new_count - 1 loop
    v_item := p_items->i;
    v_doc_id := nullif(btrim(coalesce(v_item->>'id', '')), '')::uuid;
    v_expected_updated_at := nullif(btrim(coalesce(v_item->>'expected_updated_at', '')), '')::timestamptz;

    if v_doc_id is null then
      raise exception 'not_publishable';
    end if;

    select * into v_doc
    from public.documents
    where id = v_doc_id
    for update;

    if not found
       or v_doc.status <> 'approved'
       or v_doc.published_at is not null
       or v_doc.updated_at is distinct from v_expected_updated_at
       or (v_doc.validity_until is not null and v_doc.validity_until < p_today)
       or not exists (select 1 from public.chunks c where c.document_id = v_doc_id) then
      raise exception 'not_publishable';
    end if;

    if v_doc.wizard_step is not null
       and exists (
         select 1 from public.chunks c
         where c.document_id = v_doc_id and c.embedding is null
       ) then
      raise exception 'not_publishable';
    end if;

    select count(*)::int into v_passages
    from public.chunks c
    where c.document_id = v_doc_id;

    if v_passages = 0 then
      select coalesce(dc.passages, 0) into v_passages
      from public.demo_passage_counts dc
      where dc.document_id = v_doc_id;
    end if;

    v_new_ids := array_append(v_new_ids, v_doc_id);
    v_new_titles := array_append(v_new_titles, coalesce(v_doc.title, ''));
    v_new_services := array_append(v_new_services, v_doc.service_id);
    v_new_categories := array_append(v_new_categories, v_doc.doc_category);
    v_new_replaces := array_append(v_new_replaces, v_doc.replaces_document_id);
    v_new_passages_each := array_append(v_new_passages_each, v_passages);
    v_new_passages := v_new_passages + v_passages;
  end loop;

  for i in 1..v_new_count loop
    for j in i + 1..v_new_count loop
      if (v_new_replaces[i] is not null and v_new_replaces[i] = v_new_ids[j])
         or (v_new_replaces[j] is not null and v_new_replaces[j] = v_new_ids[i])
         or (v_new_services[i] is not null and v_new_categories[i] is not null
             and v_new_services[i] = v_new_services[j]
             and v_new_categories[i] = v_new_categories[j]) then
        raise exception 'conflict_in_batch';
      end if;
    end loop;
  end loop;

  for i in 1..v_new_count loop
    v_primary_retired := null;
    for v_published_doc in
      select d.id, d.title,
             (d.id = v_new_replaces[i]) as direct_match
      from public.documents d
      where d.status = 'approved'
        and d.published_at is not null
        and d.id <> v_new_ids[i]
        and (
          d.id = v_new_replaces[i]
          or (
            v_new_services[i] is not null
            and v_new_categories[i] is not null
            and d.service_id = v_new_services[i]
            and d.doc_category = v_new_categories[i]
          )
        )
      order by (d.id = v_new_replaces[i]) desc, d.published_at desc, d.id
    loop
      if v_published_doc.id = any(v_new_ids) then
        raise exception 'conflict_in_batch';
      end if;

      if not (v_published_doc.id = any(v_retired_ids)) then
        select count(*)::int into v_passages
        from public.chunks c
        where c.document_id = v_published_doc.id;

        if v_passages = 0 then
          select coalesce(dc.passages, 0) into v_passages
          from public.demo_passage_counts dc
          where dc.document_id = v_published_doc.id;
        end if;

        v_retired_ids := array_append(v_retired_ids, v_published_doc.id);
        v_retired_titles := array_append(v_retired_titles, coalesce(v_published_doc.title, ''));
        v_retired_passages_each := array_append(v_retired_passages_each, v_passages);
        v_retired_passages := v_retired_passages + v_passages;
      end if;

      if v_primary_retired is null then
        v_primary_retired := v_published_doc.id;
      end if;
    end loop;
    v_retire_primaries := array_append(v_retire_primaries, v_primary_retired);
  end loop;

  for i in 1..coalesce(array_length(v_retired_ids, 1), 0) loop
    update public.documents
    set status = 'archived'
    where id = v_retired_ids[i];
  end loop;

  for i in 1..v_new_count loop
    update public.documents
    set published_at = v_now
    where id = v_new_ids[i];
  end loop;

  if v_live.id is not null then
    v_major := v_live.major;
    v_minor := v_live.minor + 1;
    v_previous_label := v_live.label;
  else
    select rv.major, rv.minor, rv.label
    into v_major, v_minor, v_previous_label
    from public.repository_versions rv
    order by rv.major desc, rv.minor desc
    limit 1;

    if not found then
      v_major := 1;
      v_minor := 0;
      v_previous_label := null;
    else
      v_minor := v_minor + 1;
    end if;
  end if;

  v_label := 'v' || v_major || '.' || v_minor;
  v_counts := public.admin_repository_counts(p_today);

  if v_live.id is not null then
    update public.repository_versions
    set status = 'superseded'
    where id = v_live.id;
  end if;

  insert into public.repository_versions (
    major, minor, label, status, published_at, published_by, published_by_name,
    passages_count, sources_count, new_passages, retired_passages, summary, request_id
  )
  values (
    v_major, v_minor, v_label, 'live', v_now, p_admin_id, p_admin_name,
    (v_counts->>'passages')::int, (v_counts->>'sources')::int,
    v_new_passages, v_retired_passages, p_summary, p_request_id
  )
  returning id, published_at into v_version_id, v_published_at;

  v_result_items := '[]'::jsonb;

  for i in 1..v_new_count loop
    insert into public.repository_version_items (
      version_id, document_id, document_title, action, passages, replaced_document_id, created_at
    )
    values (
      v_version_id,
      v_new_ids[i],
      v_new_titles[i],
      case when v_retire_primaries[i] is null then 'added' else 'replaced' end,
      v_new_passages_each[i],
      v_retire_primaries[i],
      v_now + make_interval(secs => 0.001 * (i - 1)::double precision)
    );

    v_result_items := v_result_items || jsonb_build_array(
      jsonb_build_object(
        'document_id', v_new_ids[i],
        'title', v_new_titles[i],
        'action', case when v_retire_primaries[i] is null then 'added' else 'replaced' end,
        'passages', v_new_passages_each[i]
      )
    );
  end loop;

  for i in 1..coalesce(array_length(v_retired_ids, 1), 0) loop
    insert into public.repository_version_items (
      version_id, document_id, document_title, action, passages, replaced_document_id, created_at
    )
    values (
      v_version_id,
      v_retired_ids[i],
      v_retired_titles[i],
      'retired',
      v_retired_passages_each[i],
      null,
      v_now + make_interval(secs => 0.001 * (v_new_count + i - 1)::double precision)
    );

    v_result_items := v_result_items || jsonb_build_array(
      jsonb_build_object(
        'document_id', v_retired_ids[i],
        'title', v_retired_titles[i],
        'action', 'retired',
        'passages', v_retired_passages_each[i]
      )
    );
  end loop;

  return jsonb_build_object(
    'version_id', v_version_id,
    'label', v_label,
    'previous_label', to_jsonb(v_previous_label),
    'published_at', v_published_at,
    'passages', (v_counts->>'passages')::int,
    'sources', (v_counts->>'sources')::int,
    'new_passages', v_new_passages,
    'retired_passages', v_retired_passages,
    'already_applied', false,
    'items', v_result_items
  );
end;
$$;

revoke all on function public.admin_repository_counts(date) from public, anon, authenticated;
revoke all on function public.admin_repository_health(date) from public, anon, authenticated;
revoke all on function public.admin_publish_repository(uuid, text, jsonb, uuid, uuid, date, text)
  from public, anon, authenticated;

grant execute on function public.admin_repository_counts(date) to service_role;
grant execute on function public.admin_repository_health(date) to service_role;
grant execute on function public.admin_publish_repository(uuid, text, jsonb, uuid, uuid, date, text)
  to service_role;
