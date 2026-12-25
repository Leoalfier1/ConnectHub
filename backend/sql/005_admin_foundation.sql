create table if not exists public.admin_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null,
  role text not null default 'administrator',
  is_active boolean not null default true,
  created_at timestamptz default now()
);

create table if not exists public.offices (
  code text primary key,
  name text not null unique
);

insert into public.offices (code, name) values
  ('L&P', 'Licensing & Permits Division'),
  ('CSWDO', 'City Social Welfare and Development Office'),
  ('CHO', 'City Health Office'),
  ('Brgy.', 'Barangay Affairs Office'),
  ('LCR', 'Local Civil Registry')
on conflict do nothing;

alter table public.services
  add column if not exists short_name text,
  add column if not exists is_demo boolean not null default false;

alter table public.documents
  add column if not exists office_code text,
  add column if not exists source_type text default 'upload';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.documents'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%source_type%'
  ) then
    alter table public.documents
      add constraint documents_source_type_check
      check (source_type in ('upload', 'city_site', 'other'));
  end if;
end $$;

update public.documents d
set office_code = o.code
from public.offices o
where d.office_code is null
  and d.office = o.name;

update public.documents
set source_type = 'city_site'
where file_path is null
  and source_url is not null;

alter table public.query_logs
  add column if not exists is_demo boolean not null default false;

create table if not exists public.admin_audit_log (
  id uuid primary key default gen_random_uuid(),
  admin_id uuid null,
  admin_name text,
  action text not null,
  entity_type text,
  entity_id uuid null,
  entity_title text,
  summary text,
  ip_hash text,
  is_demo boolean not null default false,
  created_at timestamptz default now()
);

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conrelid = 'public.admin_audit_log'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%entity_type%'
  ) then
    alter table public.admin_audit_log
      add constraint admin_audit_log_entity_type_check
      check (entity_type in ('document', 'repository', 'session'));
  end if;
end $$;

create index if not exists admin_audit_log_created_at_idx
  on public.admin_audit_log (created_at desc);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists documents_set_updated_at on public.documents;

create trigger documents_set_updated_at
before update on public.documents
for each row execute function public.set_updated_at();

alter table public.admin_profiles enable row level security;
alter table public.offices enable row level security;
alter table public.admin_audit_log enable row level security;

create or replace function public.admin_list_documents(
  p_q text,
  p_status text,
  p_service uuid,
  p_office text,
  p_limit int,
  p_offset int
)
returns table (
  id uuid,
  title text,
  doc_type text,
  service_id uuid,
  service_name text,
  service_short_name text,
  office text,
  office_code text,
  source_type text,
  status text,
  is_sample boolean,
  updated_at timestamptz,
  total_count int
)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_pattern text;
begin
  if p_q is null or btrim(p_q) = '' then
    v_pattern := null;
  else
    v_pattern := '%' || replace(replace(replace(btrim(p_q), E'\\', E'\\\\'), '%', E'\\%'), '_', E'\\_') || '%';
  end if;

  return query
    select
      d.id,
      d.title,
      d.doc_type,
      d.service_id,
      s.name as service_name,
      s.short_name as service_short_name,
      d.office,
      d.office_code,
      d.source_type,
      d.status,
      d.is_sample,
      d.updated_at,
      count(*) over ()::int as total_count
    from public.documents d
    left join public.services s on s.id = d.service_id
    where (p_status is null or p_status = '' or d.status = p_status)
      and (p_service is null or d.service_id = p_service)
      and (p_office is null or p_office = '' or d.office_code = p_office)
      and (
        v_pattern is null
        or d.title ilike v_pattern
        or d.description ilike v_pattern
        or s.name ilike v_pattern
        or s.short_name ilike v_pattern
        or d.office ilike v_pattern
        or d.office_code ilike v_pattern
        or d.source_url ilike v_pattern
      )
    order by d.updated_at desc nulls last, d.title asc, d.id asc
    limit coalesce(p_limit, 6)
    offset coalesce(p_offset, 0);
end;
$$;

create or replace function public.admin_dashboard_stats(p_days int default 30)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_days int := coalesce(p_days, 30);
  v_total_documents bigint;
  v_services_with_documents bigint;
  v_pending bigint;
  v_approved bigint;
  v_approved_not_published bigint;
  v_recently_updated bigint;
  v_answered bigint;
  v_limitations bigint;
  v_unsupported bigint;
  v_has_sample_data boolean;
begin
  select count(*) into v_total_documents from public.documents;

  select count(distinct d.service_id) into v_services_with_documents
  from public.documents d
  join public.services s on s.id = d.service_id
  where d.service_id is not null
    and (
      coalesce(s.is_demo, false) = false
      or exists (
        select 1
        from public.documents real_doc
        where real_doc.service_id = d.service_id
          and (
            coalesce(real_doc.metadata->>'demo', '') = 'true'
            or (
              real_doc.title = 'Business Permit Applicant Guide'
              and coalesce(real_doc.is_sample, false) = true
            )
          )
      )
    );

  select count(*) into v_pending
  from public.documents
  where status = 'pending';

  select count(*) into v_approved
  from public.documents
  where status = 'approved';

  select count(*) into v_approved_not_published
  from public.documents
  where status = 'approved'
    and published_at is null;

  select count(*) into v_recently_updated
  from public.documents
  where updated_at >= now() - make_interval(days => v_days);

  select count(*) into v_answered
  from public.query_logs
  where decision = 'answered'
    and created_at >= now() - make_interval(days => v_days);

  select count(*) into v_limitations
  from public.query_logs
  where decision = 'insufficient'
    and created_at >= now() - make_interval(days => v_days);

  select count(*) into v_unsupported
  from public.query_logs
  where decision = 'unsupported'
    and created_at >= now() - make_interval(days => v_days);

  select exists (
    select 1 from public.documents where is_sample
    union all
    select 1 from public.query_logs where is_demo
    union all
    select 1 from public.admin_audit_log where is_demo
  ) into v_has_sample_data;

  return jsonb_build_object(
    'total_documents', v_total_documents,
    'services_with_documents', v_services_with_documents,
    'pending', v_pending,
    'approved', v_approved,
    'approved_not_published', v_approved_not_published,
    'recently_updated', v_recently_updated,
    'answered', v_answered,
    'limitations', v_limitations,
    'unsupported', v_unsupported,
    'has_sample_data', v_has_sample_data
  );
end;
$$;

revoke all on function public.admin_list_documents(text, text, uuid, text, int, int)
  from public, anon, authenticated;

revoke all on function public.admin_dashboard_stats(int)
  from public, anon, authenticated;

grant execute on function public.admin_list_documents(text, text, uuid, text, int, int)
  to service_role;

grant execute on function public.admin_dashboard_stats(int)
  to service_role;
