alter table public.services
  add column if not exists referral_office_name text,
  add column if not exists referral_guidance_i18n jsonb default '{}'::jsonb,
  add column if not exists referral_location text,
  add column if not exists referral_directory_url text,
  add column if not exists referral_contact_url text;

alter table public.query_logs
  add column if not exists reason_code text,
  add column if not exists service_id uuid references public.services(id) on delete set null;
