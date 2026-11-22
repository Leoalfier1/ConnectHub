-- 009_voice_events.sql
-- Adds privacy-preserving voice dialog analytics. Idempotent: safe to re-run.
-- No transcripts, recognized text, or user identifiers are stored.

create table if not exists public.voice_events (
  id uuid primary key default gen_random_uuid(),
  event_type text not null check (
    event_type in ('started', 'offline', 'timeout', 'error', 'submitted', 'cancelled')
  ),
  language text not null check (language in ('en', 'fil', 'ceb')),
  error_code text,
  duration_ms int check (duration_ms is null or duration_ms >= 0),
  answer_request_id uuid,
  created_at timestamptz not null default now()
);

create index if not exists voice_events_created_at_idx
  on public.voice_events (created_at desc);

create index if not exists voice_events_event_type_created_at_idx
  on public.voice_events (event_type, created_at desc);

create index if not exists voice_events_language_created_at_idx
  on public.voice_events (language, created_at desc);

alter table public.voice_events enable row level security;
