alter table public.services
  add column if not exists name_i18n jsonb default '{}'::jsonb,
  add column if not exists keywords text[] default '{}',
  add column if not exists exclude_keywords text[] default '{}',
  add column if not exists required_fields text[] default '{requirements,office,fees,processing_time,conditions}',
  add column if not exists portal_name text,
  add column if not exists portal_url text,
  add column if not exists portal_display_url text,
  add column if not exists portal_description_i18n jsonb default '{}'::jsonb;

alter table public.documents
  add column if not exists is_sample boolean default false,
  add column if not exists description text;

alter table public.chunks
  add column if not exists position int default 0;

create table if not exists public.document_fields (
  id uuid primary key default gen_random_uuid(),
  document_id uuid references public.documents(id) on delete cascade,
  service_id uuid references public.services(id),
  field_key text not null,
  value jsonb not null,
  evidence_chunk_id uuid references public.chunks(id) on delete set null,
  created_at timestamptz default now(),
  unique (document_id, field_key)
);

alter table public.document_fields enable row level security;
